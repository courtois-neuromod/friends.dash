// Video lane: <video> (master clock) + overlay canvas with model and measured gaze.
import { h } from "../dom.js";
import { fitCanvas } from "../plot.js";
import { sampleAt } from "../timeline.js";

export function createVideoLane() {
  const video = h("video", { playsinline: true, preload: "auto", muted: true, class: "video" });
  video.muted = true;
  const overlay = h("canvas", { class: "video-overlay" });
  const box = h("div", { class: "video-box" }, video, overlay);

  const muteBtn = h("button", { type: "button", class: "btn small", text: "Sound: off", hidden: true });
  const modelCb = h("input", { type: "checkbox", checked: true });
  const modelLegend = h("label", { class: "legend legend-model", hidden: true },
    modelCb, h("span", { class: "marker marker-model" }), h("span", { class: "legend-text" }));
  const measuredCb = h("input", { type: "checkbox", checked: true });
  const measuredLegend = h("label", { class: "legend legend-measured", hidden: true },
    measuredCb, h("span", { class: "marker marker-measured" }), h("span", { text: "eye tracking" }));
  const header = h("div", { class: "lane-header" }, h("h2", { text: "Video" }), muteBtn, modelLegend, measuredLegend);
  const element = h("div", { class: "lane lane-video" }, header, box);

  let ctx = null;
  let gazeModel = null;
  let gaze = null;
  let lastT = 0;
  let src = null;
  const ro = new ResizeObserver(() => lane.draw(lastT));

  muteBtn.addEventListener("click", () => {
    video.muted = !video.muted;
    muteBtn.textContent = video.muted ? "Sound: off" : "Sound: on";
    muteBtn.blur();
  });
  modelCb.addEventListener("change", () => lane.draw(lastT));
  measuredCb.addEventListener("change", () => lane.draw(lastT));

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
      const [gm, g] = await Promise.all([c.data.gazeModel, c.data.gaze]);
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
      const { ctx: g2, width, height } = fitCanvas(overlay);
      g2.clearRect(0, 0, width, height);
      const r = frameRect(width, height);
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
      overlay.getContext("2d").clearRect(0, 0, overlay.width, overlay.height);
    },
  };
  return lane;
}
