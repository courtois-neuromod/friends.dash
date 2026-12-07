// Video lane: <video> (master clock) + overlay canvas with model and measured gaze, and DOM
// overlays for the annotation tracks (subtitle, scene chip, flashes such as shot cuts).
import { h } from "../dom.js";
import { fitCanvas } from "../plot.js";
import { activeAt, flashAt, sampleAt, spokenAt, trackColor, wordTimes } from "../timeline.js";

// Track of each overlay role (config.video_events overrides). The flash lasts FLASH_S real seconds.
// `flash` is a track id (badge CUT) or a list [{track, text}], one badge per track, stacked.
const VIDEO_EVENTS = { subtitle: "speech", label: "scenes", flash: "shots" };
const FLASH_S = 0.5;

function flashSpecs(flash) {
  if (!flash) return [];
  if (typeof flash === "string") return [{ track: flash, text: "CUT" }];
  return flash.filter((f) => f && f.track).map((f) => ({ track: f.track, text: f.text || f.track.toUpperCase() }));
}

export function createVideoLane() {
  const video = h("video", { playsinline: true, preload: "auto", muted: true, class: "video" });
  video.muted = true;
  const overlay = h("canvas", { class: "video-overlay" });
  const sceneEl = h("div", { class: "video-scene", hidden: true });
  const subtitleEl = h("div", { class: "video-subtitle", hidden: true });
  const cutEl = h("div", { class: "video-cut", hidden: true }); // frame outline
  const badgesEl = h("div", { class: "video-badges" });
  // Sized to the displayed frame (not the letterbox) in draw(), so the overlays sit on the picture.
  const frameEl = h("div", { class: "video-frame" }, cutEl, badgesEl, sceneEl, subtitleEl);
  const box = h("div", { class: "video-box" }, video, frameEl, overlay); // gaze markers on top

  const muteBtn = h("button", { type: "button", class: "btn small", text: "Sound: off", hidden: true });
  const modelCb = h("input", { type: "checkbox", checked: true });
  const modelLegend = h("label", { class: "legend legend-model", hidden: true },
    modelCb, h("span", { class: "marker marker-model" }), h("span", { class: "legend-text" }));
  const measuredCb = h("input", { type: "checkbox", checked: true });
  const measuredLegend = h("label", { class: "legend legend-measured", hidden: true },
    measuredCb, h("span", { class: "marker marker-measured" }), h("span", { text: "eye tracking" }));
  const annotCb = h("input", { type: "checkbox", checked: true });
  const annotLegend = h("label", { class: "legend legend-annotations", hidden: true }, annotCb, h("span", { text: "annotations" }));
  const header = h("div", { class: "lane-header" }, h("h2", { text: "Video" }), muteBtn, modelLegend, measuredLegend, annotLegend);
  const element = h("div", { class: "lane lane-video" }, header, box);

  let ctx = null;
  let gazeModel = null;
  let gaze = null;
  let lastT = 0;
  let src = null;
  let roles = {}; // {subtitle, label}: {events, color} of the track playing that role
  let flashes = []; // [{events, color, el}]: one badge per flash track
  let shown = { label: null }; // text last written, to touch the DOM on change only
  // Karaoke subtitle: the sentence on screen, its words and one <span> each, and the fill (%)
  // last written on each span, so a draw touches only the words whose fill changed.
  let sub = { item: null, words: [], spans: [], fills: [] };
  let frameKey = "";
  const ro = new ResizeObserver(() => lane.draw(lastT));

  muteBtn.addEventListener("click", () => {
    video.muted = !video.muted;
    muteBtn.textContent = video.muted ? "Sound: off" : "Sound: on";
    muteBtn.blur();
  });
  modelCb.addEventListener("change", () => lane.draw(lastT));
  measuredCb.addEventListener("change", () => lane.draw(lastT));
  annotCb.addEventListener("change", () => lane.draw(lastT));

  // Tracks by overlay role, after the same config.tracks filter as the parcel lane, so that
  // a track keeps the colour of its row there.
  function shownTracks(events, config) {
    const want = config.tracks;
    const hidden = config.lanes && config.lanes.buttons ? config.button_tracks || [] : [];
    return ((events && events.tracks) || []).filter((tr) => (!want || want.includes(tr.id)) && !hidden.includes(tr.id));
  }

  function trackRole(tracks, id) {
    const k = tracks.findIndex((tr) => tr.id === id);
    if (!id || k < 0) return null;
    return { events: [...tracks[k].events].sort((a, b) => a.onset_s - b.onset_s), color: trackColor(k) };
  }

  function pickRoles(events, config) {
    const tracks = shownTracks(events, config);
    const map = { ...VIDEO_EVENTS, ...(config.video_events || {}) };
    const out = {};
    for (const role of ["subtitle", "label"]) {
      const found = trackRole(tracks, map[role]);
      if (found) out[role] = found;
    }
    return out;
  }

  function pickFlashes(events, config) {
    const tracks = shownTracks(events, config);
    const map = { ...VIDEO_EVENTS, ...(config.video_events || {}) };
    return flashSpecs(map.flash).flatMap((spec) => {
      const found = trackRole(tracks, spec.track);
      if (!found) return [];
      const el = h("span", { class: "video-cut-badge", text: spec.text, hidden: true });
      el.style.setProperty("--track-color", found.color);
      return [{ ...found, el }];
    });
  }

  function setText(el, role, item) {
    const text = item ? item.label || "" : "";
    if (shown[role] === text) return;
    shown[role] = text;
    el.textContent = text;
    el.hidden = !text;
  }

  // One span per word, separated by spaces so the subtitle wraps between words.
  function setSentence(item) {
    if (sub.item === item) return;
    const words = item ? wordTimes(item) : [];
    const spans = words.map((w) => h("span", { class: "word", text: w.text }));
    subtitleEl.replaceChildren(...spans.flatMap((el, k) => (k ? [" ", el] : [el])));
    subtitleEl.hidden = !spans.length;
    sub = { item, words, spans, fills: spans.map(() => -1) };
  }

  // Said words full, the word being said partly (1 % steps), the rest empty.
  function fillSentence(t) {
    const { index, frac } = spokenAt(sub.words, t);
    sub.spans.forEach((el, k) => {
      const fill = k < index ? 100 : k > index ? 0 : Math.round(frac * 100);
      if (sub.fills[k] === fill) return;
      sub.fills[k] = fill;
      el.style.setProperty("--fill", `${fill}%`);
    });
  }

  function drawAnnotations(t) {
    const on = annotCb.checked;
    setSentence(on && roles.subtitle ? activeAt(roles.subtitle.events, t) : null);
    fillSentence(t);
    setText(sceneEl, "label", on && roles.label ? activeAt(roles.label.events, t) : null);
    // Each flash track has its own badge; the outline takes the colour of the freshest one.
    let top = null;
    for (const f of flashes) {
      const a = on ? flashAt(f.events, t, FLASH_S / (ctx.timeScale || 1)) : 0;
      f.el.hidden = !(a > 0);
      if (a > 0) f.el.style.opacity = a.toFixed(3);
      if (a > 0 && (!top || a > top.a)) top = { a, color: f.color };
    }
    cutEl.hidden = !top;
    if (top) {
      cutEl.style.opacity = top.a.toFixed(3);
      cutEl.style.setProperty("--track-color", top.color);
    }
  }

  function clearAnnotations() {
    roles = {};
    flashes = [];
    badgesEl.replaceChildren();
    shown = { label: null };
    setSentence(null);
    for (const el of [sceneEl, subtitleEl, cutEl]) { el.hidden = true; }
    sceneEl.textContent = "";
    annotLegend.hidden = true;
  }

  // Rectangle of the displayed frame inside the element box (object-fit: contain).
  function frameRect(w, h2) {
    const vw = video.videoWidth || ctx.segment.width;
    const vh = video.videoHeight || ctx.segment.height;
    const s = Math.min(w / vw, h2 / vh);
    const rw = vw * s;
    const rh = vh * s;
    return { x: (w - rw) / 2, y: (h2 - rh) / 2, w: rw, h: rh };
  }

  const lane = {
    element,
    video,
    async load(c) {
      ctx = c;
      const seg = c.segment;
      element.hidden = c.config.lanes && c.config.lanes.video === false;
      box.style.aspectRatio = `${seg.width} / ${seg.height}`;
      muteBtn.hidden = !seg.has_audio;
      const [gm, g, ev] = await Promise.all([c.data.gazeModel, c.data.gaze,
        Promise.resolve(c.data.events).catch(() => null)]); // no events: the video plays without overlays
      roles = pickRoles(ev, c.config);
      flashes = pickFlashes(ev, c.config);
      badgesEl.replaceChildren(...flashes.map((f) => f.el));
      for (const [role, el] of [["subtitle", subtitleEl], ["label", sceneEl]]) {
        if (roles[role]) el.style.setProperty("--track-color", roles[role].color);
      }
      annotLegend.hidden = !(roles.subtitle || roles.label || flashes.length);
      gazeModel = gm;
      gaze = g;
      modelLegend.hidden = !gazeModel;
      if (gazeModel) modelLegend.querySelector(".legend-text").textContent = gazeModel.desc.label || "model prediction";
      measuredLegend.hidden = !gaze;
      const url = c.url(seg.video);
      if (src !== url) {
        src = url;
        await new Promise((resolve, reject) => {
          const ok = () => { cleanup(); resolve(); };
          const bad = () => { cleanup(); src = null; reject(new Error(`video failed to load: ${url}`)); };
          const cleanup = () => {
            video.removeEventListener("loadeddata", ok);
            video.removeEventListener("error", bad);
          };
          video.addEventListener("loadeddata", ok);
          video.addEventListener("error", bad);
          video.src = url;
          video.load();
        });
      }
      ro.observe(box);
      lane.draw(lastT);
    },
    draw(t) {
      lastT = t;
      if (!ctx) return;
      drawAnnotations(t);
      const { ctx: g2, width, height } = fitCanvas(overlay);
      g2.clearRect(0, 0, width, height);
      const r = frameRect(width, height);
      const key = `${r.x.toFixed(1)},${r.y.toFixed(1)},${r.w.toFixed(1)},${r.h.toFixed(1)}`;
      if (key !== frameKey) {
        frameKey = key;
        Object.assign(frameEl.style, { left: `${r.x}px`, top: `${r.y}px`, width: `${r.w}px`, height: `${r.h}px` });
      }
      const point = (block, label) => {
        const x = sampleAt(t, block, "x");
        const y = sampleAt(t, block, "y");
        if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
        return { x: r.x + x * r.w, y: r.y + y * r.h, label };
      };
      const radius = Math.max(8, r.w * 0.03);
      if (gazeModel && modelCb.checked) {
        const p = point(gazeModel);
        if (p) {
          g2.lineWidth = 3;
          g2.strokeStyle = "#000";
          g2.beginPath(); g2.arc(p.x, p.y, radius, 0, 2 * Math.PI); g2.stroke();
          g2.lineWidth = 2;
          g2.strokeStyle = "#5ee6ff";
          g2.beginPath(); g2.arc(p.x, p.y, radius, 0, 2 * Math.PI); g2.stroke();
        }
      }
      if (gaze && measuredCb.checked) {
        const p = point(gaze);
        if (p) {
          g2.fillStyle = "#ff5a5a";
          g2.strokeStyle = "#000";
          g2.lineWidth = 1.5;
          g2.beginPath(); g2.arc(p.x, p.y, radius * 0.45, 0, 2 * Math.PI); g2.fill(); g2.stroke();
        }
      }
    },
    unload() {
      video.pause();
      ro.disconnect();
      ctx = null;
      gazeModel = null;
      gaze = null;
      clearAnnotations();
      overlay.getContext("2d").clearRect(0, 0, overlay.width, overlay.height);
    },
  };
  return lane;
}
