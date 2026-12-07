// Brain lane: brainsprite viewer with a parcel overlay painted from brain.bin.
import { h } from "../dom.js";
import { frameAt } from "../timeline.js";
import { colormapCanvas } from "../colormap.js";

// atlas path -> Promise<entry>; an entry holds parcels.json, the colormap and its two views.
const atlasCache = new Map();
export const VIEWS = ["surface", "volume"];

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`image failed to load: ${url}`));
    img.src = url;
  });
}

function loadAtlas(ctx) {
  const path = ctx.atlas.replace(/\/$/, "");
  if (!atlasCache.has(path)) {
    const p = (async () => {
      const r = await fetch(ctx.url(`${path}/parcels.json`));
      if (!r.ok) throw new Error(`GET ${path}/parcels.json: ${r.status}`);
      const pj = await r.json();
      return {
        path, pj, cm: colormapCanvas(document), parcelList: pj.parcels,
        names: pj.parcels.map((q) => q.name),
        views: {}, // name -> Promise<view>, made on first use
        onPick: null,
      };
    })();
    p.catch(() => atlasCache.delete(path));
    atlasCache.set(path, p);
  }
  return atlasCache.get(path);
}

// The pictures and the parcel painter of one view. The volume is the three-panel viewer of
// labels.png over the background (parcels.json `bg_file`, default bg.png); the surface is the fsaverage montage (surf_*.png), a one-slice volume
// shown with brainsprite's sagittal view. The viewer itself is made when the view is first shown.
function loadView(entry, name, ctx) {
  if (!entry.views[name]) {
    // A background file name may lead out of the atlas directory (a template shared by players).
    const files = name === "surface"
      ? [entry.pj.surface.bg_file || "surf_bg.png", "surf_labels.png"]
      : [entry.pj.bg_file || "bg.png", "labels.png"];
    const p = (async () => {
      const [bg, labels] = await Promise.all(files.map((f) => loadImage(ctx.url(`${entry.path}/${f}`))));
      // quantized units: -127..127 (z = q * scale); -128 is the missing sentinel
      const parcels = brainspriteParcels({ labels, colorMap: entry.cm, min: -127, max: 127, missing: -128, threshold: 0, names: entry.names });
      const sprites = name === "surface"
        ? { bg: entry.pj.surface.sprite, overlay: entry.pj.surface.sprite }
        : { bg: entry.pj.bg_sprite, overlay: entry.pj.sprite };
      return { name, atlas: entry.path, bg, labels, parcels, sprites, brain: null, wrap: null };
    })();
    p.catch(() => { delete entry.views[name]; });
    entry.views[name] = p;
  }
  return entry.views[name];
}

export function createBrainLane() {
  const interpCb = h("input", { type: "checkbox" });
  const shiftCb = h("input", { type: "checkbox" });
  const shiftLabel = h("span", { text: "shift" });
  const viewBtns = {
    surface: h("button", { type: "button", class: "btn small", text: "surface", title: "Cortical surface (fsaverage montage)" }),
    volume: h("button", { type: "button", class: "btn small", text: "volume", title: "Volume: sagittal, coronal and axial slices (every parcel, cortical or not)" }),
  };
  const viewSwitch = h("span", { class: "view-switch", role: "group", "aria-label": "Brain view", hidden: true },
    viewBtns.surface, viewBtns.volume);
  const note = h("div", { class: "note", hidden: true });
  const header = h("div", { class: "lane-header" },
    h("h2", { text: "Brain" }),
    viewSwitch,
    h("label", { class: "opt", title: "Interpolate linearly between two volumes (off: show the volume in effect)" }, interpCb, " interpolate"),
    h("label", { class: "opt", title: "Display-only delay between the stimulus and the BOLD response" }, shiftCb, shiftLabel));
  const box = h("div", { class: "brain-box" });
  const readout = h("div", { class: "brain-readout", text: "Click a parcel to select it." });
  const element = h("div", { class: "lane lane-brain" }, header, box, note, readout);

  let ctx = null;
  let entry = null;
  let data = null;
  let view = null; // the view on screen: {name, parcels, brain, wrap, ...} of `entry`
  let pending = ""; // "<atlas>|<view>" being loaded for a switch
  let thrQ = 0;
  let key = "";
  let lastT = 0;
  let shiftS = 5;
  let shownParcel = null; // last selection the crosshair was checked against

  function validParcel() {
    const p = ctx.state.parcel;
    return Number.isInteger(p) && p >= 0 && p < data.nParcels ? p : null;
  }

  // The view the state asks for; the volume when the atlas has no surface.
  function wanted() {
    return ctx.state.view === "volume" || !entry.pj.surface ? "volume" : "surface";
  }

  function onSurface(p) {
    return !!(entry.pj.surface && entry.pj.surface.centers[p]);
  }

  // Move the crosshair to the parcel when the selection did not come from a click (address,
  // config.default_parcel or a view switch), so that the highlighted parcel is in view. Volume:
  // the centroid through the sprite affine (axis-aligned, analysis/atlas.py, so the inverse is one
  // division per axis). Surface: surface.centers, a pixel inside the parcel (none when it is off
  // the cortical surface).
  function showParcel(p) {
    const brain = view.brain;
    if (view.parcels.pick(brain) === p + 1) return;
    if (view.name === "surface") {
      const c = entry.pj.surface.centers[p];
      if (!c) return;
      brain.numSlice.X = 0;
      [brain.numSlice.Y, brain.numSlice.Z] = c;
      [brain.coordinatesSlice.Y, brain.coordinatesSlice.Z] = c; // identity affine
      brain.refresh();
      return;
    }
    const c = entry.parcelList[p].centroid_mni;
    const a = brain.affine;
    if (!c || !a || !brain.numSlice) return;
    ["X", "Y", "Z"].forEach((axis, i) => {
      const v = Math.round((c[i] - a[i][3]) / a[i][i]);
      if (!Number.isFinite(v)) return;
      brain.numSlice[axis] = Math.min(Math.max(v, 0), brain.nbSlice[axis] - 1);
      brain.coordinatesSlice[axis] = a[i][i] * brain.numSlice[axis] + a[i][3];
    });
    brain.refresh();
  }

  function onPick() {
    if (!ctx || !data || !view) return;
    const label = view.parcels.pick(view.brain);
    if (label >= 1 && label <= data.nParcels) ctx.api.selectParcel(label - 1);
  }

  function makeViewer(v) {
    const canvas = h("canvas", { class: "brain-canvas" });
    v.wrap = h("div", { class: `brain-view brain-view-${v.name}` }, canvas);
    box.append(v.wrap);
    const clip = data.scale * 127;
    const surface = v.name === "surface";
    v.brain = brainsprite({
      canvas,
      sprite: v.bg,
      nbSlice: v.sprites.bg.nb_slice,
      affine: v.sprites.bg.affine,
      overlays: [{
        sprite: v.parcels.canvas,
        nbSlice: v.sprites.overlay.nb_slice,
        opacity: ctx.config.brain.opacity ?? 0.8,
        smooth: false,
        getValue: v.parcels.getValue,
        draw: v.parcels.drawOutline, // outline of the selected parcel (config brain.outline)
      }],
      colorMap: { img: entry.cm, min: -clip, max: clip },
      nbDecimals: 1,
      flagCoordinates: !surface, // surface pixels have no MNI coordinates
      crosshair: true,
      overlayKeys: {}, // arrows belong to the transport
      onclick: onPick,
      // one panel, the montage; the colorbar sits in the empty band above the brains
      ...(surface ? { view: "sagittal", sizeFont: 0.04 } : {}),
    });
  }

  // Put view `v` (of the current entry) on screen; only that view is painted from now on.
  function show(v) {
    for (const other of box.querySelectorAll(".brain-view")) other.hidden = true;
    if (!v.brain) makeViewer(v);
    v.wrap.hidden = false;
    v.brain.resize();
    view = v;
    key = "";
    shownParcel = undefined; // check the crosshair against the selection in this view
    for (const [name, btn] of Object.entries(viewBtns)) btn.setAttribute("aria-pressed", String(name === v.name));
  }

  // Switch to the wanted view if needed; true when it is on screen.
  function syncView() {
    const name = wanted();
    if (view && view.atlas === entry.path && view.name === name && pending === "") return true;
    const tag = `${entry.path}|${name}`;
    if (pending === tag) return false;
    pending = tag;
    const e = entry;
    loadView(e, name, ctx).then((v) => {
      if (pending !== tag) return;
      pending = "";
      if (e !== entry || !ctx) return;
      show(v);
      lane.draw(lastT);
    }, (err) => {
      if (pending === tag) pending = "";
      console.error(err);
      note.hidden = false;
      note.textContent = `Could not load the ${name} view: ${err.message}`;
    });
    return false;
  }

  const lane = {
    element,
    async load(c) {
      ctx = c;
      data = null;
      key = "";
      pending = "";
      shiftS = c.config.hemodynamic_shift_s ?? 5;
      shiftLabel.textContent = ` shift display by ${shiftS} s`;
      const has = c.run.lanes.brain && (!c.config.lanes || c.config.lanes.brain !== false);
      element.hidden = !has;
      if (!has) return;
      const [d, e] = await Promise.all([c.data.brain, loadAtlas(c)]);
      if (d.nParcels !== e.parcelList.length) {
        throw new Error(`brain.bin has ${d.nParcels} parcels but ${e.path} lists ${e.parcelList.length}`);
      }
      data = d;
      entry = e;
      thrQ = (c.config.brain.threshold_z ?? 0.5) / d.scale;
      viewSwitch.hidden = !e.pj.surface;
      show(await loadView(e, wanted(), c));
      lane.draw(lastT);
    },
    draw(t) {
      lastT = t;
      if (!ctx || !data || !entry) return;
      if (!syncView() && !(view && view.atlas === entry.path)) return; // keep the old view until the new one is ready
      const st = ctx.state;
      const shift = st.shift || 0; // real seconds, as shown
      const shiftB = ctx.shiftBundleS(); // bundle seconds, as applied
      const step = !!st.step;
      if (interpCb.checked === step) interpCb.checked = !step;
      if (shiftCb.checked !== (shift !== 0)) shiftCb.checked = shift !== 0;
      note.hidden = shift === 0;
      if (shift !== 0) {
        note.textContent = `Display shifted by ${shift} s: the brain shown at video time t is the BOLD volume of t + ${shift} s (hemodynamic delay, display only).`;
      }
      // A volume is pinned at its frame centre (as the parcel plot's markers): step mode shows
      // the volume being acquired at t, interpolation mixes the two centres around t.
      const tb = t + shiftB; // BOLD lags the stimulus: read the volume acquired shift s later
      let f = frameAt(tb, data.start_s, data.dt_s, data.nFrames, { step: true });
      if (f.inside && !step) {
        const tc = Math.max(tb - data.dt_s / 2, data.start_s);
        f = frameAt(tc, data.start_s, data.dt_s, data.nFrames);
      }
      const p = validParcel();
      if (p !== shownParcel) {
        shownParcel = p;
        // Outline the selected parcel (not the one under the crosshair, which can move without
        // selecting): the parcel whose time series is shown. The repaint below refreshes.
        const outline = ctx.config.brain.outline;
        view.parcels.setOutline({ outlineHighlight: p === null || !outline ? false : { label: p + 1, ...outline } });
        if (p !== null) showParcel(p);
      }
      // A 1134-parcel paintBetween + refresh costs ~12 ms (real bundle): repaint only the view on
      // screen, and only when the frame changes or alpha moves by a 0.05 step (about 13 paints/s
      // at 1x, TR 1.49 s).
      f = { ...f, alpha: Math.round(f.alpha * 20) / 20 };
      const k = `${view.name}|${f.inside ? `${f.i}|${f.alpha}` : "out"}|${p}|${thrQ}`;
      if (k !== key) {
        key = k;
        const opts = { threshold: thrQ };
        if (f.inside) {
          view.parcels.paintBetween(data.frame(f.i), data.frame(f.next), f.alpha, opts);
        } else {
          view.parcels.paint(new Float32Array(data.nParcels).fill(NaN), opts);
        }
        view.brain.refresh();
      }
      if (p === null) {
        readout.textContent = "Click a parcel to select it.";
      } else {
        const info = entry.parcelList[p];
        let z = NaN;
        if (f.inside) {
          const v0 = data.value(f.i, p);
          const v1 = data.value(f.next, p);
          z = f.alpha === 0 ? v0 : (1 - f.alpha) * v0 + f.alpha * v1;
        }
        const off = view.name === "surface" && !onSurface(p) ? " · not on the cortical surface: switch to volume" : "";
        readout.textContent = `${info.name} (${info.network}): ${Number.isFinite(z) ? z.toFixed(2) : "n/a"}${off}`;
      }
    },
    unload() {
      ctx = null;
      data = null;
      key = "";
      pending = "";
      shownParcel = null;
    },
  };

  interpCb.addEventListener("change", () => ctx && ctx.api.setOption({ step: interpCb.checked ? 0 : 1 }));
  shiftCb.addEventListener("change", () => ctx && ctx.api.setOption({ shift: shiftCb.checked ? shiftS : 0 }));
  for (const [name, btn] of Object.entries(viewBtns)) {
    btn.addEventListener("click", () => ctx && ctx.api.setOption({ view: name }));
  }
  return lane;
}
