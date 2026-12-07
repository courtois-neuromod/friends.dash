// Boot: config + index, URL hash, lanes, run loading.
import { h } from "./dom.js";
import { fetchJSON, fetchBuffer, decodeBrain, decodeSignalBlock } from "./bundle.js";
import { parseState, serializeState, resolveSelection } from "./state.js";
import { createTransport } from "./transport.js";
import { timeScaleOf } from "./timeline.js";
import { createSelectors } from "./selectors.js";
import { createVideoLane } from "./lanes/video.js";
import { createBrainLane } from "./lanes/brain.js";
import { createPhysioLane } from "./lanes/physio.js";
import { createParcelLane } from "./lanes/parcel.js";
import { createButtonsLane } from "./lanes/buttons.js";

const BUILTIN_LANES = [
  { id: "video", create: createVideoLane },
  { id: "brain", create: createBrainLane },
  { id: "physio", create: createPhysioLane },
  { id: "parcel", create: createParcelLane },
  { id: "buttons", create: createButtonsLane }, // off unless config.lanes.buttons
];

const $ = (id) => document.getElementById(id);
const errorsEl = $("errors");
const statusEl = $("status");
const shown = new Set();

function showError(msg) {
  console.error(msg);
  const text = String(msg && msg.message ? msg.message : msg);
  if (shown.has(text)) return;
  shown.add(text);
  errorsEl.hidden = false;
  errorsEl.append(h("div", { class: "error", text }));
}
function setStatus(msg) {
  statusEl.textContent = msg || "";
  statusEl.hidden = !msg;
}
window.addEventListener("error", (e) => showError(`Error: ${e.message}`));
window.addEventListener("unhandledrejection", (e) => showError(`Error: ${e.reason && e.reason.message ? e.reason.message : e.reason}`));

async function boot() {
  if (location.protocol === "file:") {
    showError("This player cannot run from a file:// address. Serve it over http, for example with `uv run invoke serve`.");
    setStatus("");
    return;
  }
  let config;
  let index;
  let base;
  try {
    config = await fetchJSON("config.json");
    base = new URL(config.bundle || "bundle/", location.href);
    if (!base.pathname.endsWith("/")) base.pathname += "/";
  } catch (e) {
    showError(`Could not load config.json: ${e.message}`);
    setStatus("");
    return;
  }
  const url = (p) => new URL(p, base).href;
  try {
    index = await fetchJSON(url("index.json"));
  } catch (e) {
    showError(`Could not load the bundle index (${url("index.json")}): ${e.message}`);
    setStatus("");
    return;
  }
  config.brain = { interpolate: true, threshold_z: 0.5, opacity: 0.8, default_view: "surface", ...(config.brain || {}) };
  // The brain lane falls back to the volume when the atlas has no surface pictures.
  const defaultView = config.brain.default_view === "volume" ? "volume" : "surface";
  config.lanes = { video: true, brain: true, physio: true, parcel: true, buttons: false, ...(config.lanes || {}) };
  document.title = config.title || document.title;
  if (config.embedded === true) document.documentElement.dataset.embedded = ""; // iframe in cneuromod.dash
  $("title").textContent = config.title || "Player";
  // A dataset's own notice under the player (e.g. the copyright of its video), from config.json.
  if (config.notice_html) {
    $("copyright").innerHTML = config.notice_html;
    $("copyright").hidden = false;
  }
  const timeScale = timeScaleOf(index);
  const notice = $("demo-notice");
  if (index.kind === "demo") {
    // config.demo_notice replaces the default text; {time_scale} stands for the bundle's.
    const text = config.demo_notice || "Demo: video blurred, silent and stored {time_scale}x faster than real time.";
    notice.textContent = text.replaceAll("{time_scale}", String(timeScale));
    notice.hidden = false;
  }

  const state = {
    speed: config.default_speed || 1,
    // The display shift starts on when config.shift_by_default is set (the address can turn it off).
    shift: config.shift_by_default ? config.hemodynamic_shift_s ?? 5 : 0,
    step: config.brain.interpolate === false ? 1 : 0,
    view: defaultView,
  };
  // The lane registry: the built-in lanes, then a dataset's own (config.extra_lanes:
  // [{id, module, column}], `module` a file of js/lanes/ copied there by build_player from the
  // dataset's player/lanes/, exporting `createLane()`; `column` is "stimulus" or "signals").
  const registry = [...BUILTIN_LANES];
  for (const extra of config.extra_lanes || []) {
    try {
      const mod = await import(`./lanes/${extra.module}`);
      registry.push({ id: extra.id, create: mod.createLane, column: extra.column || "signals" });
    } catch (e) {
      showError(`${extra.id} lane: ${e.message}`);
    }
  }
  const lanes = {};
  for (const entry of registry) {
    lanes[entry.id] = entry.create();
    let mount = $(`mount-${entry.id}`);
    if (!mount) {
      mount = h("section", { id: `mount-${entry.id}`, class: "mount" });
      $(entry.column === "stimulus" ? "col-stimulus" : "col-signals").append(mount);
    }
    mount.append(lanes[entry.id].element);
  }
  const lane = (k) => lanes[k];
  if (!config.lanes.brain) $("mount-brain").hidden = true;
  const order = registry.map((entry) => entry.id);
  const loaded = new Set();

  function writeHash() {
    const s = { ...state, t: Math.round(video.currentTime * 10) / 10 };
    history.replaceState(null, "", serializeState(s));
  }

  const video = lane("video").video;
  const transport = createTransport($("transport"), video, config, {
    onDraw(t) {
      for (const k of order) {
        if (!loaded.has(k)) continue;
        try { lane(k).draw(t); } catch (e) { showError(`${k} lane: ${e.message}`); loaded.delete(k); }
      }
    },
    onSettle() { writeHash(); },
    onSpeed(x) { state.speed = x; writeHash(); },
  }, timeScale);

  const api = {
    seek: (t) => transport.seek(t),
    selectParcel(p) {
      if (state.parcel === p) return;
      state.parcel = p;
      transport.redraw();
      writeHash();
    },
    setOption(o) {
      Object.assign(state, o);
      transport.redraw();
      writeHash();
    },
  };

  const selectors = createSelectors($("selectors"), index, config, (change) => {
    const raw = { sub: state.sub, seg: state.seg };
    if ("seg" in change) Object.assign(raw, change);
    else if ("sub" in change) Object.assign(raw, change);
    else Object.assign(raw, { run: change.run });
    const { selection } = resolveSelection(raw, index, console.warn);
    loadSelection(selection, undefined);
  });

  const events = new Map();
  const cachedJSON = (path) => {
    if (!events.has(path)) {
      const p = fetchJSON(url(path));
      p.catch(() => events.delete(path));
      events.set(path, p);
    }
    return events.get(path);
  };
  const quiet = (p) => { if (p) p.catch(() => {}); return p; };
  const dirOf = (p) => p.slice(0, p.lastIndexOf("/") + 1);

  let token = 0;
  let started = false; // config.autoplay applies to the first run loaded only
  let resumePending = false; // a load that will resume playback is in flight
  async function loadSelection(selection, t0) {
    const my = ++token;
    // A run change keeps playing if it was; the first load plays when config.autoplay is set
    // (the video starts muted, which is what lets browsers allow it).
    const resume = resumePending || (started ? !video.paused : config.autoplay === true);
    resumePending = resume;
    setStatus("Loading...");
    const segChanged = state.seg !== undefined && selection.seg !== state.seg;
    const keepT = t0 !== undefined ? t0 : segChanged ? 0 : video.currentTime;
    transport.pause();
    for (const k of order) { try { await lanes[k].unload(); } catch (e) { console.warn(e); } }
    loaded.clear();
    Object.assign(state, { sub: selection.sub, seg: selection.seg, run: selection.run });
    selectors.set(selection);
    try {
      const run = selection.runEntry;
      const segment = index.segments.find((g) => g.id === selection.seg);
      const subject = index.subjects.find((s) => s.id === selection.sub);
      const meta = await fetchJSON(url(`${run.path}/meta.json`));
      if (my !== token) return;
      const data = {
        brain: run.lanes.brain ? quiet(fetchBuffer(url(`${run.path}/${meta.brain.file}`)).then((b) => decodeBrain(b, meta.brain))) : Promise.resolve(null),
        physio: run.lanes.physio && meta.physio && config.lanes.physio
          ? quiet(fetchBuffer(url(`${run.path}/${meta.physio.file}`)).then((b) => decodeSignalBlock(b, meta.physio))) : Promise.resolve(null),
        gaze: run.lanes.gaze && meta.gaze
          ? quiet(fetchBuffer(url(`${run.path}/${meta.gaze.file}`)).then((b) => decodeSignalBlock(b, meta.gaze))) : Promise.resolve(null),
        gazeModel: segment.gaze_model
          ? quiet(cachedJSON(segment.gaze_model).then(async (desc) => decodeSignalBlock(await fetchBuffer(url(dirOf(segment.gaze_model) + desc.file)), desc))) : Promise.resolve(null),
        audioEnvelope: segment.audio_envelope
          ? quiet(cachedJSON(segment.audio_envelope).then(async (desc) => decodeSignalBlock(await fetchBuffer(url(dirOf(segment.audio_envelope) + desc.file)), desc))) : Promise.resolve(null),
        events: segment.events ? quiet(cachedJSON(segment.events)) : Promise.resolve(null),
        parcels: quiet(cachedJSON(`${subject.atlas.replace(/\/$/, "")}/parcels.json`)),
      };
      // state.shift and the hash stay in real seconds; shiftBundleS() is the offset in bundle
      // seconds (video clock) that the brain and parcel lanes apply.
      const shiftBundleS = () => (state.shift || 0) / timeScale;
      const ctx = { index, segment, run, meta, atlas: subject.atlas, config, bundleUrl: base.href, url, data, state, api, timeScale, shiftBundleS };
      const results = await Promise.allSettled(order.map((k) => lanes[k].load(ctx)));
      if (my !== token) return;
      results.forEach((r, i) => {
        if (r.status === "fulfilled") loaded.add(order[i]);
        else showError(`${order[i]} lane: ${r.reason && r.reason.message ? r.reason.message : r.reason}`);
      });
      if (state.parcel !== undefined) {
        const n = (await data.brain.catch(() => null))?.nParcels;
        if (n !== undefined && !(state.parcel < n)) { console.warn(`parcel ${state.parcel} out of range`); delete state.parcel; }
      }
      transport.setSegment(segment);
      transport.setSpeed(state.speed);
      transport.seek(keepT);
      transport.redraw();
      writeHash();
      setStatus("");
      started = true;
      resumePending = false;
      if (resume) transport.play();
    } catch (e) {
      if (my === token) resumePending = false;
      showError(`Could not load ${selection.sub}/${selection.seg}: ${e.message}`);
      setStatus("");
    }
  }

  async function applyHash() {
    const { state: raw } = parseState(location.hash, console.warn);
    for (const k of ["speed", "shift", "step", "parcel", "view"]) {
      if (raw[k] !== undefined) state[k] = raw[k];
      else if (k === "view") state.view = defaultView;
      else if (k === "parcel") {
        // No parcel in the address: config.default_parcel (a brain.bin column index), if any.
        if (Number.isInteger(config.default_parcel) && config.default_parcel >= 0) state.parcel = config.default_parcel;
        else delete state.parcel;
      }
    }
    const { selection } = resolveSelection(raw, index, console.warn);
    const same = selection.sub === state.sub && selection.seg === state.seg && selection.run === state.run;
    if (same && token > 0) {
      transport.setSpeed(state.speed);
      if (raw.t !== undefined) transport.seek(raw.t);
      transport.redraw();
    } else {
      await loadSelection(selection, raw.t);
    }
  }
  // The canvases size themselves when drawn: redraw when the layout changes while paused.
  window.addEventListener("resize", () => transport.redraw());
  window.addEventListener("hashchange", () => applyHash().catch(showError));

  window.player = { state, lanes, t: () => video.currentTime, transport, config, index };
  await applyHash();
}

boot().catch((e) => { showError(e); setStatus(""); });
