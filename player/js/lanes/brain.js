// Brain lane: brainsprite viewer with a parcel overlay painted from brain.bin.
import { h } from "../dom.js";
import { frameAt } from "../timeline.js";
import { colormapCanvas } from "../colormap.js";

// atlas path -> Promise<entry>; entries hold the images, the parcel painter and the viewer.
const atlasCache = new Map();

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
      const [pj, bg, labels] = await Promise.all([
        fetch(ctx.url(`${path}/parcels.json`)).then((r) => {
          if (!r.ok) throw new Error(`GET ${path}/parcels.json: ${r.status}`);
          return r.json();
        }),
        loadImage(ctx.url(`${path}/bg.png`)),
        loadImage(ctx.url(`${path}/labels.png`)),
      ]);
      const cm = colormapCanvas(document);
      const names = pj.parcels.map((q) => q.name);
      // quantized units: -127..127 (z = q * scale); -128 is the missing sentinel
      const parcels = brainspriteParcels({ labels, colorMap: cm, min: -127, max: 127, missing: -128, threshold: 0, names });
      return { path, pj, bg, labels, cm, parcels, parcelList: pj.parcels, brain: null, canvas: null, onPick: null };
    })();
    p.catch(() => atlasCache.delete(path));
    atlasCache.set(path, p);
  }
  return atlasCache.get(path);
}

export function createBrainLane() {
  const interpCb = h("input", { type: "checkbox" });
  const shiftCb = h("input", { type: "checkbox" });
  const shiftLabel = h("span", { text: "shift" });
  const note = h("div", { class: "note", hidden: true });
  const header = h("div", { class: "lane-header" },
    h("h2", { text: "Brain" }),
    h("label", { class: "opt", title: "Interpolate linearly between two volumes (off: show the volume in effect)" }, interpCb, " interpolate"),
    h("label", { class: "opt", title: "Display-only delay between the stimulus and the BOLD response" }, shiftCb, shiftLabel));
  const box = h("div", { class: "brain-box" });
  const readout = h("div", { class: "brain-readout", text: "Click a parcel to select it." });
  const element = h("div", { class: "lane lane-brain" }, header, box, note, readout);

  let ctx = null;
  let entry = null;
  let data = null;
  let thrQ = 0;
  let key = "";
  let lastT = 0;
  let shiftS = 5;
  let shownParcel = null; // last selection the crosshair was checked against

  function validParcel() {
    const p = ctx.state.parcel;
    return Number.isInteger(p) && p >= 0 && p < data.nParcels ? p : null;
  }

  // Move the crosshair to a parcel's centroid when the selection did not come from a click
  // (address or config.default_parcel), so that the highlighted parcel is in view. The sprite
  // affines are axis-aligned (analysis/atlas.py), so the inverse is one division per axis.
  function showParcel(p) {
    const brain = entry.brain;
    if (entry.parcels.pick(brain) === p + 1) return;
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
    const label = entry.parcels.pick(entry.brain);
    if (label >= 1 && label <= data.nParcels) ctx.api.selectParcel(label - 1);
  }

  const lane = {
    element,
    async load(c) {
      ctx = c;
      data = null;
      key = "";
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
      for (const other of box.querySelectorAll("canvas")) other.hidden = true;
      if (!entry.brain) {
        const canvas = h("canvas", { class: "brain-canvas" });
        box.append(canvas);
        const clip = d.scale * 127;
        entry.canvas = canvas;
        entry.brain = brainsprite({
          canvas,
          sprite: entry.bg,
          nbSlice: entry.pj.bg_sprite.nb_slice,
          affine: entry.pj.bg_sprite.affine,
          overlays: [{
            sprite: entry.parcels.canvas,
            nbSlice: entry.pj.sprite.nb_slice,
            opacity: c.config.brain.opacity ?? 0.8,
            smooth: false,
            getValue: entry.parcels.getValue,
          }],
          colorMap: { img: entry.cm, min: -clip, max: clip },
          nbDecimals: 1,
          flagCoordinates: true,
          crosshair: true,
          overlayKeys: {}, // arrows belong to the transport
          onclick: () => { if (entry.onPick) entry.onPick(); },
        });
      } else {
        entry.canvas.hidden = false;
        entry.brain.resize();
      }
      entry.canvas.hidden = false;
      entry.onPick = onPick;
      entry.brain.resize();
      lane.draw(lastT);
    },
    draw(t) {
      lastT = t;
      if (!ctx || !data || !entry) return;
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
        if (p !== null) showParcel(p);
      }
      // A 1134-parcel paintBetween + refresh costs ~12 ms (real bundle): repaint only when the
      // frame changes or alpha moves by a 0.05 step (about 13 paints/s at 1x, TR 1.49 s).
      f = { ...f, alpha: Math.round(f.alpha * 20) / 20 };
      const k = `${f.inside ? `${f.i}|${f.alpha}` : "out"}|${p}|${thrQ}`;
      if (k !== key) {
        key = k;
        const opts = { threshold: thrQ };
        if (f.inside) {
          entry.parcels.paintBetween(data.frame(f.i), data.frame(f.next), f.alpha, opts);
        } else {
          entry.parcels.paint(new Float32Array(data.nParcels).fill(NaN), opts);
        }
        entry.brain.refresh();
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
        readout.textContent = `${info.name} (${info.network}): ${Number.isFinite(z) ? z.toFixed(2) : "n/a"}`;
      }
    },
    unload() {
      if (entry) entry.onPick = null;
      ctx = null;
      data = null;
      key = "";
      shownParcel = null;
    },
  };

  interpCb.addEventListener("change", () => ctx && ctx.api.setOption({ step: interpCb.checked ? 0 : 1 }));
  shiftCb.addEventListener("change", () => ctx && ctx.api.setOption({ shift: shiftCb.checked ? shiftS : 0 }));
  return lane;
}
