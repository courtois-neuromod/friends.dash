// Parcel timeseries + event tracks in the sliding window of the physio lane, centred on t.
import { h, ellipsis } from "../dom.js";
import { fitCanvas, drawPolyline, drawCursor } from "../plot.js";
import { activeAt, pointsIn, tickerAt, tickerLayout, tickerTime, trackColor, windowHalf, windowRange } from "../timeline.js";

// Same horizontal extent as the physio lane's rows, so both share one centre cursor.
const LEFT = 150;
const RIGHT_PAD = 10;
const PLOT_TOP = 26;
const PLOT_H = 120;
const TRACK_H = 16;
// Text tracks (config.text_tracks, default the speech track): the labels run as a ticker, each
// sentence stretched over its speaking time so that the text being said is at the cursor. The x
// axis of that row is text, not time (timeline.js tickerLayout).
const TEXT_H = 22;
const TEXT_FONT = "13px sans-serif";
const TRACK_GAP = 6;
const AUDIO_H = 36;
const AUDIO_COLOR = "#8fa3b8";

// Time of every sample and a fixed y range (0 to the 99th percentile), so the row does not
// rescale as the window slides.
function prepareAudio(block) {
  const rms = block.channels.rms;
  const times = new Float64Array(block.n_samples);
  for (let i = 0; i < times.length; i++) times[i] = block.start_s + (i + 0.5) / block.rate_hz;
  const sorted = Float32Array.from(rms).filter(Number.isFinite).sort();
  const max = sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(0.99 * sorted.length))] : 0;
  return { block, times, max: max > 0 ? max : 1 };
}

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
  let tEnd = 1;
  let audio = null; // {block, times, max}: the segment's loudness envelope, if it has one
  let geom = null; // {width, box, trackTop, x0, x1}: the window last drawn
  let lastT = 0;
  let readoutRows = [];
  let lastText = [];

  // A time-compressed bundle shows real stimulus time; a normal one keeps bundle time.
  // Clip time in real seconds, from 0 at the start of the clip: the transport readout's clock.
  function shown(t) { return t * ctx.timeScale; }

  function validParcel() {
    const p = ctx.state.parcel;
    return brain && Number.isInteger(p) && p >= 0 && p < brain.nParcels ? p : null;
  }

  function audioRowH() { return audio ? AUDIO_H + TRACK_GAP : 0; }

  function canvasHeight() {
    return PLOT_TOP + PLOT_H + 34 + audioRowH() + tracks.reduce((s, tr) => s + tr.h + TRACK_GAP, 0) + 4;
  }

  function timeAt(ev) {
    const r = canvas.getBoundingClientRect();
    const x = ev.clientX - r.left;
    return { x, y: ev.clientY - r.top, t: geom.x0 + ((x - LEFT) / (geom.box.right - LEFT)) * (geom.x1 - geom.x0) };
  }

  // Sentence under pixel x of a text row, and the strip position there.
  function tickerHit(tr, x) {
    if (!tr.ticker) return null;
    const pos = tr.tickerAt0 + (x - geom.cursorX);
    const L = tr.ticker;
    for (let i = 0; i < L.xs.length; i++) {
      if (pos >= L.xs[i] && pos < L.xs[i] + L.widths[i]) return { ev: tr.events[i], pos };
    }
    return { ev: null, pos };
  }

  function itemAt(row, t, x) {
    const tr = tracks[row];
    if (tr.text) { const hit = tickerHit(tr, x); return hit && hit.ev; }
    if (tr.kind === "interval") return activeAt(tr.events, t);
    const tol = (5 / (geom.box.right - LEFT)) * (geom.x1 - geom.x0);
    const hits = pointsIn(tr.events, t - tol, t + tol);
    return hits.length ? hits[0] : null;
  }

  canvas.addEventListener("click", (ev) => {
    if (!geom || !ctx) return;
    const { x, y } = timeAt(ev);
    let { t } = timeAt(ev);
    if (x < LEFT || x > geom.box.right) return;
    // On a text row, a click seeks to when the text under the pointer is said.
    const tr = tracks.find((r) => y >= geom.trackTop + r.top && y <= geom.trackTop + r.top + r.h);
    if (tr && tr.text) { const hit = tickerHit(tr, x); if (hit) t = tickerTime(tr.ticker, hit.pos); }
    ctx.api.seek(Math.min(Math.max(t, 0), tEnd));
  });
  canvas.addEventListener("mousemove", (ev) => {
    if (!geom || !ctx) return;
    const { x, y, t } = timeAt(ev);
    const row = tracks.findIndex((tr) => y >= geom.trackTop + tr.top && y <= geom.trackTop + tr.top + tr.h);
    const inRow = row >= 0;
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
      const [b, events, atlasInfo, env] = await Promise.all([c.data.brain, c.data.events, c.data.parcels, c.data.audioEnvelope]);
      brain = b;
      audio = env && env.channels.rms ? prepareAudio(env) : null;
      parcelList = atlasInfo ? atlasInfo.parcels : [];
      const want = c.config.tracks;
      const textIds = c.config.text_tracks || ["speech"];
      // Tracks drawn by the button lane are not repeated here (nor in the video lane's colours).
      const buttons = c.config.lanes && c.config.lanes.buttons ? c.config.button_tracks || [] : [];
      tracks = ((events && events.tracks) || []) // a segment may have no events.json
        .filter((tr) => (!want || want.includes(tr.id)) && !buttons.includes(tr.id))
        .map((tr) => {
          // n: rank in the track (alternating shades); maxDur: how far back an interval that
          // still reaches into the window can start.
          const evs = [...tr.events].sort((a, b2) => a.onset_s - b2.onset_s).map((ev, n) => ({ ...ev, n }));
          const text = tr.kind === "interval" && textIds.includes(tr.id);
          return { ...tr, events: evs, maxDur: evs.reduce((m, ev) => Math.max(m, ev.duration_s || 0), 0), text, h: text ? TEXT_H : TRACK_H };
        });
      let top = 0;
      for (const tr of tracks) { tr.top = top; top += tr.h + TRACK_GAP; }
      tEnd = c.segment.duration_s;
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
      const { real: halfReal, bundle: half } = windowHalf(ctx.config, ctx.timeScale);
      const x0 = t - half;
      const x1 = t + half;
      const box = { left: LEFT, right: width - RIGHT_PAD, top: PLOT_TOP, bottom: PLOT_TOP + PLOT_H };
      const xMap = (v) => box.left + ((box.right - box.left) * (v - x0)) / (x1 - x0);
      const audioTop = box.bottom + 30;
      const trackTop = audioTop + audioRowH();
      geom = { width, box, trackTop, x0, x1, cursorX: xMap(t) };
      const p = validParcel();
      const clip = brain ? brain.scale * 127 : 4;
      const yMap = (v) => box.bottom - ((box.bottom - box.top) * (v + clip)) / (2 * clip);
      g.clearRect(0, 0, width, height);
      g.font = "12px sans-serif";
      // plot frame, zero line, y range and window labels
      g.fillStyle = "#181b21";
      g.fillRect(box.left, box.top, box.right - box.left, box.bottom - box.top);
      g.strokeStyle = "#3a3f4a";
      g.lineWidth = 1;
      g.strokeRect(box.left + 0.5, box.top + 0.5, box.right - box.left, box.bottom - box.top);
      g.beginPath();
      g.moveTo(box.left, yMap(0));
      g.lineTo(box.right, yMap(0));
      g.stroke();
      g.fillStyle = "#8a8e97";
      g.textAlign = "right";
      g.fillText(String(Number(clip.toPrecision(3))), box.left - 4, box.top + 11);
      g.fillText(String(Number((-clip).toPrecision(3))), box.left - 4, box.bottom);
      g.fillText(`+${halfReal} s`, box.right, box.bottom + 16);
      g.textAlign = "left";
      g.fillText(`${-halfReal} s`, box.left, box.bottom + 16);
      g.fillStyle = "#d8dce3";
      let title = "no brain data for this run";
      if (brain) title = "No parcel selected: click the brain to select one";
      if (p !== null) {
        const info = parcelList[p];
        title = `${info.name} (${info.network})`;
      }
      g.fillText(ellipsis(title, 70), LEFT, 16);
      // parcel signal: the volumes whose centres fall in the window, plus one on each side
      if (p !== null) {
        const pos = (v) => (v - brain.start_s) / brain.dt_s - 0.5;
        const lo = Math.max(0, Math.floor(pos(x0)));
        const hi = Math.min(brain.nFrames - 1, Math.ceil(pos(x1)));
        const xs = [];
        const ys = [];
        for (let i = lo; i <= hi; i++) {
          xs.push(brain.start_s + (i + 0.5) * brain.dt_s);
          ys.push(brain.value(i, p));
        }
        g.save();
        g.beginPath();
        g.rect(box.left, box.top, box.right - box.left, box.bottom - box.top);
        g.clip();
        g.strokeStyle = "#4af";
        g.lineWidth = 1.5;
        drawPolyline(g, xs, ys, xMap, yMap);
        g.fillStyle = "#fff";
        for (let i = 0; i < xs.length; i++) {
          if (!Number.isFinite(ys[i])) continue;
          g.beginPath();
          g.arc(xMap(xs[i]), yMap(ys[i]), 2.5, 0, 2 * Math.PI);
          g.fill();
        }
        g.restore();
      }
      // audio loudness: filled area, fixed range
      if (audio) {
        const { block, times, max } = audio;
        const y1 = audioTop + AUDIO_H;
        g.fillStyle = "#181b21";
        g.fillRect(LEFT, audioTop, box.right - LEFT, AUDIO_H);
        g.fillStyle = "#d8dce3";
        g.textAlign = "right";
        g.fillText("Audio", LEFT - 6, audioTop + 12);
        const [lo, hi] = windowRange(t, half, block);
        if (hi > lo) {
          g.save();
          g.beginPath();
          g.rect(LEFT, audioTop, box.right - LEFT, AUDIO_H);
          g.clip();
          g.fillStyle = AUDIO_COLOR;
          g.beginPath();
          g.moveTo(xMap(times[lo]), y1);
          for (let i = lo; i < hi; i++) {
            const v = Number.isFinite(block.channels.rms[i]) ? block.channels.rms[i] : 0;
            g.lineTo(xMap(times[i]), y1 - (AUDIO_H - 2) * Math.min(v / max, 1));
          }
          g.lineTo(xMap(times[hi - 1]), y1);
          g.closePath();
          g.fill();
          g.restore();
        }
      }
      // event tracks
      tracks.forEach((tr, k) => {
        const y = trackTop + tr.top;
        const color = trackColor(k);
        g.fillStyle = "#181b21";
        g.fillRect(LEFT, y, box.right - LEFT, tr.h);
        g.fillStyle = "#d8dce3";
        g.textAlign = "right";
        g.fillText(ellipsis(tr.label || tr.id, 20), LEFT - 6, y + 12);
        g.save();
        g.beginPath();
        g.rect(LEFT, y, box.right - LEFT, tr.h);
        g.clip();
        if (tr.text) {
          g.font = TEXT_FONT;
          // Strip layout in CSS px, measured once per track (widths do not depend on the canvas).
          if (!tr.ticker) {
            const widths = tr.events.map((ev) => g.measureText(ev.label || "").width);
            tr.ticker = tickerLayout(tr.events, widths, { gap: 28, edgeSpeed: 60 * ctx.timeScale });
          }
          const L = tr.ticker;
          const cx = xMap(t);
          const at = tickerAt(L, t);
          tr.tickerAt0 = at;
          const ty = y + TEXT_H / 2;
          g.textAlign = "left";
          g.textBaseline = "middle";
          for (let i = 0; i < L.xs.length; i++) {
            const xa = cx + L.xs[i] - at;
            const xb = xa + L.widths[i];
            if (xb < LEFT || xa > box.right) continue;
            const ev = tr.events[i];
            const active = t >= ev.onset_s && t < ev.onset_s + ev.duration_s;
            if (active) {
              g.fillStyle = color;
              g.globalAlpha = 0.35;
              g.fillRect(xa - 3, y + 2, L.widths[i] + 6, TEXT_H - 4);
              g.globalAlpha = 1;
            }
            // said text (left of the cursor) dimmer than what is still to come
            g.fillStyle = active ? "#ffffff" : xb <= cx ? "#6b7380" : "#aab2bf";
            g.fillText(ev.label, xa, ty);
          }
          g.textBaseline = "alphabetic";
        } else if (tr.kind === "interval") {
          g.fillStyle = color;
          for (const ev of pointsIn(tr.events, x0 - tr.maxDur, x1)) {
            const xa = xMap(ev.onset_s);
            const w = Math.max(1, xMap(ev.onset_s + ev.duration_s) - xa - 1);
            g.globalAlpha = ev.n % 2 ? 0.55 : 0.85;
            g.fillRect(xa, y + 1, w, TRACK_H - 2);
          }
        } else {
          g.strokeStyle = color;
          g.lineWidth = 1.5;
          g.beginPath();
          for (const ev of pointsIn(tr.events, x0, x1)) {
            const x = Math.round(xMap(ev.onset_s)) + 0.5;
            g.moveTo(x, y + 1);
            g.lineTo(x, y + TRACK_H - 1);
          }
          g.stroke();
        }
        g.restore();
      });
      // video-time cursor at the centre, through the plot and the event tracks
      g.strokeStyle = "#fa4";
      g.lineWidth = 1;
      g.beginPath();
      g.moveTo(xMap(t), box.top);
      g.lineTo(xMap(t), height);
      g.stroke();
      // brain cursor, shifted: the volume shown by the brain viewer
      const shift = ctx.state.shift || 0; // real seconds, as shown
      const tb = t + ctx.shiftBundleS(); // BOLD lags the stimulus
      if (shift) drawCursor(g, box, xMap, tb, "rgba(255, 170, 68, 0.6)");
      if (p !== null && brain) {
        const pos = (tb - brain.start_s) / brain.dt_s - 0.5; // frame centres
        if (pos >= -0.5 && pos <= brain.nFrames - 0.5) {
          const pc = Math.min(Math.max(pos, 0), brain.nFrames - 1);
          const i = Math.floor(pc);
          const j = Math.min(i + 1, brain.nFrames - 1);
          const a = pc - i;
          const v = brain.value(i, p) * (1 - a) + brain.value(j, p) * a;
          if (Number.isFinite(v)) {
            g.fillStyle = "#fa4";
            g.beginPath();
            g.arc(xMap(tb), yMap(v), 5, 0, 2 * Math.PI);
            g.fill();
          }
        }
      }
      g.fillStyle = "#fa4";
      g.font = "12px monospace";
      g.textAlign = "right";
      g.fillText(shift ? `t=${shown(t).toFixed(1)} s, brain t+${shift}` : `t=${shown(t).toFixed(1)} s`, box.right, 16);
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
      tooltip.hidden = true;
      audio = null;
    },
  };
  return lane;
}
