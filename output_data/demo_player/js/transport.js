// Transport: play / pause / speed / seek bar / time readout / keyboard.
// The <video> is the master clock; lanes are drawn from here.
import { h, fmtTime } from "./dom.js";
import { realTime } from "./timeline.js";

const icon = (d) => `<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="${d}"/></svg>`;
const ICON_PLAY = icon("M4 2.5v11l9.5-5.5z");
const ICON_PAUSE = icon("M3.5 2.5h3.2v11H3.5zM9.3 2.5h3.2v11H9.3z");

// hooks: {onDraw(t), onSettle(t), onSpeed(x)}
// timeScale: the bundle's time_scale; speeds are labelled against real time (a 4x bundle played
// at rate 1 reads "4x").
export function createTransport(root, video, config, hooks, timeScale = 1) {
  const speeds = config.speeds || [1];
  let segment = null;
  let index = null;
  let duration = 0;
  let handle = null;
  let handleKind = null;
  let dragging = false;
  let lastT = 0;

  const playBtn = h("button", { type: "button", class: "btn play" });
  const speedSel = h("select", { title: "Playback speed, relative to real time", "aria-label": "Playback speed" },
    speeds.map((s) => h("option", { value: String(s), text: `${Number((s * timeScale).toPrecision(3))}x` })));
  const bar = h("input", { type: "range", class: "seekbar", min: 0, max: 1, step: "any", value: 0, "aria-label": "Seek" });
  const readout = h("span", { class: "time-readout", text: "00:00.0 / 00:00" });
  // A single configured speed is not a choice: no selector, the rate is that entry.
  const speedLabel = h("label", { class: "speed", hidden: speeds.length < 2 }, "Speed ", speedSel);
  root.replaceChildren(
    playBtn, bar,
    h("div", { class: "transport-info" },
      readout, speedLabel,
      h("span", { class: "hint", text: "space: play/pause, ← →: ±5 s" })),
  );

  function clampT(t) {
    return Math.min(Math.max(t, 0), duration || video.duration || t);
  }

  function updateReadout(t) {
    let s = `${fmtTime(t, 1)} / ${fmtTime(duration, 0)}`;
    if (index && index.time_scale !== undefined && index.time_scale !== 1 && segment) {
      s += `  (source ${fmtTime(realTime(t, index, segment), 1)})`;
    }
    readout.textContent = s;
  }

  function frame(t) {
    t = clampT(t);
    lastT = t;
    if (!dragging) bar.value = String(t);
    updateReadout(t);
    hooks.onDraw(t);
  }

  function tick(_now, meta) {
    handle = null;
    const t = meta && typeof meta.mediaTime === "number" ? meta.mediaTime : video.currentTime;
    frame(t);
    if (!video.paused && !video.ended) schedule();
  }

  function schedule() {
    if (handle !== null) return;
    if (typeof video.requestVideoFrameCallback === "function") {
      handleKind = "video";
      handle = video.requestVideoFrameCallback(tick);
    } else {
      handleKind = "raf";
      handle = requestAnimationFrame(tick);
    }
  }

  function cancel() {
    if (handle === null) return;
    if (handleKind === "video") video.cancelVideoFrameCallback(handle);
    else cancelAnimationFrame(handle);
    handle = null;
  }

  function setPlayLabel() {
    const action = video.paused ? "Play" : "Pause";
    playBtn.innerHTML = video.paused ? ICON_PLAY : ICON_PAUSE; // static markup, see above
    playBtn.setAttribute("aria-label", action);
    playBtn.title = `${action} (space)`;
  }

  video.addEventListener("play", () => { setPlayLabel(); schedule(); });
  video.addEventListener("playing", schedule);
  video.addEventListener("pause", () => {
    setPlayLabel();
    cancel();
    frame(video.currentTime);
    hooks.onSettle(video.currentTime);
  });
  video.addEventListener("ended", () => { setPlayLabel(); cancel(); frame(video.currentTime); hooks.onSettle(video.currentTime); });
  video.addEventListener("seeked", () => {
    frame(video.currentTime);
    hooks.onSettle(video.currentTime);
  });
  video.addEventListener("loadeddata", () => frame(video.currentTime));
  // Safety net for browsers that do not report frames while paused.
  video.addEventListener("timeupdate", () => { if (video.paused) frame(video.currentTime); });

  const api = {
    setSegment(seg, idx) {
      segment = seg;
      index = idx;
      duration = seg ? seg.duration_s : 0;
      bar.max = String(duration);
      updateReadout(video.currentTime || 0);
    },
    play() { return video.play().catch((e) => console.warn("play() refused:", e)); },
    pause() { video.pause(); },
    toggle() { if (video.paused) api.play(); else api.pause(); },
    seek(t) {
      t = clampT(t);
      video.currentTime = t;
      frame(t); // immediate feedback; the video catches up on `seeked`
    },
    setSpeed(x) {
      if (speeds.length === 1) x = speeds[0];
      if (!(x > 0)) return;
      video.defaultPlaybackRate = x;
      video.playbackRate = x;
      const opt = [...speedSel.options].find((o) => Number(o.value) === x);
      if (opt) speedSel.value = opt.value;
    },
    // Re-run every lane at the current time (option changes while paused).
    redraw() { frame(video.paused ? video.currentTime : lastT); },
    t() { return video.currentTime; },
    get paused() { return video.paused; },
  };

  playBtn.addEventListener("click", () => { api.toggle(); playBtn.blur(); });
  speedSel.addEventListener("change", () => {
    const x = Number(speedSel.value);
    api.setSpeed(x);
    hooks.onSpeed(x);
  });
  bar.addEventListener("pointerdown", () => { dragging = true; });
  const endDrag = () => { dragging = false; };
  bar.addEventListener("pointerup", endDrag);
  bar.addEventListener("change", endDrag);
  bar.addEventListener("input", () => api.seek(Number(bar.value)));

  document.addEventListener("keydown", (e) => {
    const el = e.target;
    if (el && (el.tagName === "SELECT" || el.tagName === "TEXTAREA" || el.isContentEditable)) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === " " || e.code === "Space") {
      e.preventDefault();
      api.toggle();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      api.seek(video.currentTime - 5);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      api.seek(video.currentTime + 5);
    }
  });
  // A focused button would also "click" on space release.
  document.addEventListener("keyup", (e) => {
    if ((e.key === " " || e.code === "Space") && e.target && e.target.tagName !== "SELECT") e.preventDefault();
  });

  api.setSpeed(speeds.length === 1 ? speeds[0] : config.default_speed || 1);
  setPlayLabel();
  return api;
}
