// Physio lane: PPG, HR, RSP, EDA in a sliding window centred on t. HR comes from the PPG
// systolic peaks (steadier than the in-scanner ECG R peaks), from R peaks only without PPG.
import { h } from "../dom.js";
import { fitCanvas, drawPolyline } from "../plot.js";
import { windowRange, heartRate, windowHalf } from "../timeline.js";

const ROW_H = 58;
const LEFT = 150;
// Beat sources of the HR row, in order of preference: [event list, label suffix, QC channel].
const HR_SOURCES = [["systolic_peak", "PPG", "PPG"], ["r_peak", "ECG", "ECG"]];
const ROWS = [
  { key: "PPG", label: "PPG", kind: "raw", channel: "PPG", events: [["systolic_peak", "#e5736a"]] },
  { key: "HR", label: "HR (bpm)", kind: "hr" },
  { key: "RSP", label: "RSP", kind: "raw", channel: "RSP", events: [["inhale_max", "#6aa9ff"], ["exhale_max", "#9fb7d6"]] },
  { key: "EDA", label: "EDA", kind: "raw", channel: "EDA", events: [["scr_onset", "#7fd18b"], ["scr_peak", "#f0b45a"]] },
];

// Fixed y-range: robust 1-99 percentile of the finite values, padded.
function robustRange(values) {
  const finite = [];
  for (let i = 0; i < values.length; i++) if (Number.isFinite(values[i])) finite.push(values[i]);
  if (!finite.length) return [0, 1];
  finite.sort((a, b) => a - b);
  const at = (q) => finite[Math.min(finite.length - 1, Math.max(0, Math.round(q * (finite.length - 1))))];
  let lo = at(0.01);
  let hi = at(0.99);
  if (!(hi > lo)) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.08;
  return [lo - pad, hi + pad];
}

function lowerBound(arr, x) {
  let lo = 0;
  let hi = arr.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (arr[mid] < x) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export function createPhysioLane() {
  const canvas = h("canvas", { class: "physio-canvas" });
  const element = h("div", { class: "lane lane-physio" }, h("div", { class: "lane-header" }, h("h2", { text: "Physiology" })), canvas);
  let ctx = null;
  let block = null;
  let events = {};
  let rows = [];
  let times = null;
  let lastT = 0;

  function qcOf(row) {
    const names = row.qcFrom || [row.channel];
    for (const n of names) if (block.info[n] && block.info[n].qc) return block.info[n].qc;
    return null;
  }

  const lane = {
    element,
    async load(c) {
      ctx = c;
      block = null;
      rows = [];
      const has = c.run.lanes.physio && (!c.config.lanes || c.config.lanes.physio !== false);
      element.hidden = !has;
      if (!has) return;
      block = await c.data.physio;
      if (!block) { element.hidden = true; return; }
      events = (c.meta.physio && c.meta.physio.events) || {};
      times = new Float64Array(block.n_samples);
      for (let i = 0; i < times.length; i++) times[i] = block.start_s + i / block.rate_hz;
      for (const def of ROWS) {
        const row = { ...def, qc: null };
        if (def.kind === "raw") {
          const ch = block.channels[def.channel];
          if (!ch) continue;
          row.data = ch;
          row.range = robustRange(ch);
        } else {
          const source = HR_SOURCES.find(([name]) => events[name] && events[name].length >= 2);
          if (!source) continue;
          const [name, suffix, channel] = source;
          row.label = `HR (bpm, ${suffix})`;
          row.events = [[name, "#e5736a"]];
          row.qcFrom = [channel];
          row.hr = heartRate(events[name], { timeScale: c.timeScale });
          row.range = robustRange(row.hr.bpm);
        }
        row.qc = qcOf(row);
        rows.push(row);
      }
      canvas.style.height = `${rows.length * ROW_H}px`;
      lane.draw(lastT);
    },
    draw(t) {
      lastT = t;
      if (!ctx || !block || element.hidden) return;
      // real seconds for the axis labels, bundle seconds for drawing
      const { real: halfReal, bundle: half } = windowHalf(ctx.config, ctx.timeScale);
      const { ctx: g, width, height } = fitCanvas(canvas);
      g.clearRect(0, 0, width, height);
      const right = width - 10;
      const x0 = t - half;
      const x1 = t + half;
      const xMap = (v) => LEFT + ((right - LEFT) * (v - x0)) / (x1 - x0);
      g.font = "12px sans-serif";
      rows.forEach((row, r) => {
        const top = r * ROW_H + 4;
        const bottom = (r + 1) * ROW_H - 4;
        const failed = row.qc && row.qc.pass === false;
        const col = failed ? "#6b6f78" : "#8ecbff";
        const [yMin, yMax] = row.range;
        const yMap = (v) => bottom - ((bottom - top) * (v - yMin)) / (yMax - yMin);
        g.fillStyle = failed ? "#1d1f24" : "#181b21";
        g.fillRect(LEFT, top, right - LEFT, bottom - top);
        g.strokeStyle = "#3a3f4a";
        g.lineWidth = 1;
        g.strokeRect(LEFT + 0.5, top + 0.5, right - LEFT, bottom - top);
        // label and QC badge
        g.textAlign = "left";
        g.fillStyle = failed ? "#8a8e97" : "#d8dce3";
        g.fillText(row.label, 8, top + 14);
        if (row.qc) {
          g.fillStyle = failed ? "#e5736a" : "#7fd18b";
          g.fillText(`QC ${failed ? "fail" : "pass"}, ${Number(row.qc.percent_valid).toFixed(0)}% valid`, 8, top + 30);
        }
        g.save();
        g.beginPath();
        g.rect(LEFT, top, right - LEFT, bottom - top);
        g.clip();
        // signal
        g.strokeStyle = col;
        g.lineWidth = 1.5;
        if (row.kind === "raw") {
          const [lo, hi] = windowRange(t, half, block);
          if (hi > lo) drawPolyline(g, times.subarray(lo, hi), row.data.subarray(lo, hi), xMap, yMap);
        } else {
          const xs = [];
          const ys = [];
          const { t: ts, bpm } = row.hr;
          for (let k = Math.max(0, lowerBound(ts, x0) - 1); k < ts.length && ts[k] <= x1; k++) {
            xs.push(ts[k], ts[k] + 0);
            const end = k + 1 < ts.length ? ts[k + 1] : ts[k] + 1;
            xs[xs.length - 1] = end;
            ys.push(bpm[k], bpm[k]);
          }
          drawPolyline(g, xs, ys, xMap, yMap);
        }
        // event ticks along the bottom of the row
        for (const [name, color] of row.events) {
          const list = events[name];
          if (!list) continue;
          g.strokeStyle = color;
          g.lineWidth = 1.5;
          g.beginPath();
          for (let k = lowerBound(list, x0); k < list.length && list[k] <= x1; k++) {
            const x = xMap(list[k]);
            g.moveTo(x, bottom);
            g.lineTo(x, bottom - 9);
          }
          g.stroke();
        }
        g.restore();
        // y range labels
        g.fillStyle = "#8a8e97";
        g.textAlign = "right";
        g.fillText(String(Number(yMax.toPrecision(3))), LEFT - 4, top + 11);
        g.fillText(String(Number(yMin.toPrecision(3))), LEFT - 4, bottom);
      });
      // cursor at the centre
      g.strokeStyle = "#fa4";
      g.lineWidth = 1;
      g.beginPath();
      g.moveTo(xMap(t), 0);
      g.lineTo(xMap(t), height);
      g.stroke();
      g.fillStyle = "#8a8e97";
      g.textAlign = "left";
      g.fillText(`${(-halfReal)} s`, LEFT, height - 1);
      g.textAlign = "right";
      g.fillText(`+${halfReal} s`, right, height - 1);
      // clip time at the cursor, in real seconds from 0: the transport readout's clock
      const label = `t=${(t * ctx.timeScale).toFixed(1)} s`;
      const w = g.measureText(label).width + 8;
      g.fillStyle = "#181b21";
      g.fillRect(xMap(t) - w / 2, height - 13, w, 13);
      g.fillStyle = "#fa4";
      g.textAlign = "center";
      g.fillText(label, xMap(t), height - 1);
    },
    unload() {
      ctx = null;
      block = null;
      rows = [];
    },
  };
  return lane;
}
