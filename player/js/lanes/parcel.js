// Parcel timeseries + event tracks over the whole run, on one shared time axis.
import { h, ellipsis } from "../dom.js";
import { fitCanvas, drawAxes, drawPolyline, drawCursor } from "../plot.js";
import { activeAt, pointsIn, realTime } from "../timeline.js";

const LEFT = 130;
const RIGHT_PAD = 14;
const PLOT_TOP = 26;
const PLOT_H = 120;
const TRACK_H = 16;
const TRACK_GAP = 6;
const COLORS = ["#6aa9ff", "#f0b45a", "#7fd18b", "#d98cd9", "#e5736a", "#5ee6ff"];

export function createParcelLane() {
  const canvas = h("canvas", { class: "parcel-canvas" });
  const tooltip = h("div", { class: "tooltip", hidden: true });
  const wrap = h("div", { class: "canvas-wrap" }, canvas, tooltip);
  const readouts = h("div", { class: "event-readouts" });
  const element = h("div", { class: "lane lane-parcel" },
    h("div", { class: "lane-header" }, h("h2", { text: "Parcel timeseries and events" })), wrap, readouts);

  let ctx = null;
  let brain = null;
  let parcelList = [];
  let tracks = [];
  let tMin = 0;
  let tMax = 1;
  let off = null;
  let offKey = "";
  let geom = null; // {width, height, xMap, box, trackTop}
  let lastT = 0;
  let readoutRows = [];
  let lastText = [];

  // A time-compressed bundle shows real stimulus time; a normal one keeps bundle time.
  function compressed() { return ctx.timeScale !== 1; }
  function shown(t) { return compressed() ? realTime(t, ctx.index, ctx.segment) : t; }

  function validParcel() {
    const p = ctx.state.parcel;
    return brain && Number.isInteger(p) && p >= 0 && p < brain.nParcels ? p : null;
  }

  function canvasHeight() {
    return PLOT_TOP + PLOT_H + 34 + tracks.length * (TRACK_H + TRACK_GAP) + 4;
  }

  function renderStatic(width, height, ratio, p) {
    if (!off) off = document.createElement("canvas");
    off.width = Math.max(1, Math.round(width * ratio));
    off.height = Math.max(1, Math.round(height * ratio));
    const g = off.getContext("2d");
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, width, height);
    g.font = "12px sans-serif";
    const box = { left: LEFT, right: width - RIGHT_PAD, top: PLOT_TOP, bottom: PLOT_TOP + PLOT_H };
    const clip = brain ? brain.scale * 127 : 4;
    const { xMap, yMap } = drawAxes(g, box, { tMin, tMax, yMin: -clip, yMax: clip, color: "#8a8e97", zeroLine: true, realTime: compressed() ? { offset: realTime(0, ctx.index, ctx.segment), scale: ctx.timeScale } : null });
    g.fillStyle = "#d8dce3";
    g.textAlign = "left";
    let title = "no brain data for this run";
    if (brain) title = "No parcel selected: click the brain to select one";
    if (p !== null) {
      const info = parcelList[p];
      title = `${info.name} (${info.network})`;
    }
    g.fillText(title, LEFT, 16);
    if (p !== null) {
      const n = brain.nFrames;
      const xs = new Float64Array(n);
      const ys = new Float64Array(n);
      for (let i = 0; i < n; i++) {
        xs[i] = brain.start_s + (i + 0.5) * brain.dt_s;
        ys[i] = brain.value(i, p);
      }
      g.strokeStyle = "#4af";
      g.lineWidth = 1.5;
      drawPolyline(g, xs, ys, xMap, yMap);
      g.fillStyle = "#fff";
      for (let i = 0; i < n; i++) {
        if (!Number.isFinite(ys[i])) continue;
        g.beginPath();
        g.arc(xMap(xs[i]), yMap(ys[i]), 2.5, 0, 2 * Math.PI);
        g.fill();
      }
      if (!ys.some(Number.isFinite)) {
        g.fillStyle = "#e5736a";
        g.fillText("no value for this parcel in this run", LEFT + 200, 16);
      }
    }
    // event tracks
    const trackTop = box.bottom + 30;
    tracks.forEach((tr, k) => {
      const y = trackTop + k * (TRACK_H + TRACK_GAP);
      const color = COLORS[k % COLORS.length];
      g.fillStyle = "#181b21";
      g.fillRect(LEFT, y, box.right - LEFT, TRACK_H);
      g.fillStyle = "#d8dce3";
      g.textAlign = "right";
      g.fillText(ellipsis(tr.label || tr.id, 18), LEFT - 6, y + 12);
      g.textAlign = "left";
      if (tr.kind === "interval") {
        tr.events.forEach((ev, j) => {
          const x0 = xMap(ev.onset_s);
          const w = Math.max(1, xMap(ev.onset_s + ev.duration_s) - x0 - 1);
          g.fillStyle = color;
          g.globalAlpha = j % 2 ? 0.55 : 0.85;
          g.fillRect(x0, y + 1, w, TRACK_H - 2);
        });
        g.globalAlpha = 1;
      } else {
        g.strokeStyle = color;
        g.lineWidth = 1;
        g.beginPath();
        for (const ev of tr.events) {
          const x = Math.round(xMap(ev.onset_s)) + 0.5;
          g.moveTo(x, y + 1);
          g.lineTo(x, y + TRACK_H - 1);
        }
        g.stroke();
      }
    });
    geom = { width, height, xMap, box, trackTop };
  }

  function timeAt(ev) {
    const r = canvas.getBoundingClientRect();
    const x = ev.clientX - r.left;
    return { x, y: ev.clientY - r.top, t: tMin + ((x - LEFT) / (geom.box.right - LEFT)) * (tMax - tMin) };
  }

  function itemAt(row, t, x) {
    const tr = tracks[row];
    if (tr.kind === "interval") return activeAt(tr.events, t);
    const tol = (5 / (geom.box.right - LEFT)) * (tMax - tMin);
    const hits = pointsIn(tr.events, t - tol, t + tol);
    return hits.length ? hits[0] : null;
  }

  canvas.addEventListener("click", (ev) => {
    if (!geom || !ctx) return;
    const { x, t } = timeAt(ev);
    if (x < LEFT || x > geom.box.right) return;
    ctx.api.seek(Math.min(Math.max(t, 0), tMax));
  });
  canvas.addEventListener("mousemove", (ev) => {
    if (!geom || !ctx) return;
    const { x, y, t } = timeAt(ev);
    const row = Math.floor((y - geom.trackTop) / (TRACK_H + TRACK_GAP));
    const inRow = row >= 0 && row < tracks.length && (y - geom.trackTop) - row * (TRACK_H + TRACK_GAP) <= TRACK_H;
    const item = inRow && x >= LEFT && x <= geom.box.right ? itemAt(row, t, x) : null;
    if (!item) { tooltip.hidden = true; return; }
    const dur = tracks[row].kind === "interval" ? `, ${(item.duration_s * ctx.timeScale).toFixed(2)} s` : "";
    tooltip.textContent = `${ellipsis(item.label, 160)} (${shown(item.onset_s).toFixed(2)} s${dur})`;
    tooltip.style.left = `${Math.min(x + 12, geom.width - 200)}px`;
    tooltip.style.top = `${y + 14}px`;
    tooltip.hidden = false;
  });
  canvas.addEventListener("mouseleave", () => { tooltip.hidden = true; });

  const lane = {
    element,
    async load(c) {
      ctx = c;
      const on = !c.config.lanes || c.config.lanes.parcel !== false;
      element.hidden = !on;
      brain = null;
      offKey = "";
      const [b, events, atlasInfo] = await Promise.all([c.data.brain, c.data.events, c.data.parcels]);
      brain = b;
      parcelList = atlasInfo ? atlasInfo.parcels : [];
      const want = c.config.tracks;
      tracks = (events.tracks || [])
        .filter((tr) => !want || want.includes(tr.id))
        .map((tr) => ({ ...tr, events: [...tr.events].sort((a, b2) => a.onset_s - b2.onset_s) }));
      tMin = 0;
      tMax = c.segment.duration_s;
      if (brain) {
        tMin = Math.min(tMin, brain.start_s);
        tMax = Math.max(tMax, brain.start_s + brain.nFrames * brain.dt_s);
      }
      readouts.replaceChildren();
      readoutRows = tracks.map((tr) => {
        const text = h("span", { class: "ev-text" });
        readouts.append(h("div", { class: "ev-row" }, h("span", { class: "ev-name", text: tr.label || tr.id }), text));
        return text;
      });
      lastText = [];
      canvas.style.height = `${canvasHeight()}px`;
      lane.draw(lastT);
    },
    draw(t) {
      lastT = t;
      if (!ctx || element.hidden) return;
      const { ctx: g, width, height } = fitCanvas(canvas);
      const ratio = canvas.width / width;
      const p = validParcel();
      const key = `${width}x${height}@${ratio}|${p}`;
      if (key !== offKey || !geom) {
        offKey = key;
        renderStatic(width, height, ratio, p);
      }
      g.clearRect(0, 0, width, height);
      g.drawImage(off, 0, 0, width, height);
      const { box, xMap, trackTop } = geom;
      // video-time cursor through the event tracks
      g.save();
      g.strokeStyle = "rgba(255, 170, 68, 0.85)";
      g.beginPath();
      const xt = xMap(t);
      if (xt >= box.left && xt <= box.right) { g.moveTo(xt, trackTop - 4); g.lineTo(xt, height); g.stroke(); }
      g.restore();
      // brain cursor, shifted
      const shift = ctx.state.shift || 0; // real seconds, as shown
      const tb = t - ctx.shiftBundleS();
      drawCursor(g, box, xMap, tb);
      if (p !== null && brain) {
        const pos = (tb - brain.start_s) / brain.dt_s - 0.5; // frame centres
        if (pos >= -0.5 && pos <= brain.nFrames - 0.5) {
          const pc = Math.min(Math.max(pos, 0), brain.nFrames - 1);
          const i = Math.floor(pc);
          const j = Math.min(i + 1, brain.nFrames - 1);
          const a = pc - i;
          const v = brain.value(i, p) * (1 - a) + brain.value(j, p) * a;
          if (Number.isFinite(v)) {
            const clip = brain.scale * 127;
            const y = box.bottom - ((box.bottom - box.top) * (v + clip)) / (2 * clip);
            g.fillStyle = "#fa4";
            g.beginPath();
            g.arc(xMap(tb), y, 5, 0, 2 * Math.PI);
            g.fill();
          }
        }
      }
      g.fillStyle = "#fa4";
      g.font = "12px monospace";
      g.textAlign = "right";
      g.fillText(shift ? `t=${shown(t).toFixed(1)} s, brain t-${shift}` : `t=${shown(t).toFixed(1)} s`, box.right, 16);
      // current item per track
      tracks.forEach((tr, k) => {
        let txt = "";
        if (tr.kind === "interval") {
          const it = activeAt(tr.events, t);
          if (it) txt = it.label;
        } else {
          const hits = pointsIn(tr.events, t - 1, t + 1e-3);
          if (hits.length) txt = hits[hits.length - 1].label;
        }
        if (lastText[k] !== txt) {
          lastText[k] = txt;
          readoutRows[k].textContent = txt;
          readoutRows[k].title = txt;
        }
      });
    },
    unload() {
      ctx = null;
      brain = null;
      geom = null;
      offKey = "";
      tooltip.hidden = true;
    },
  };
  return lane;
}
