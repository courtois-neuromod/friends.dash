// Button lane: the controller as a horizontal piano roll in the sliding window of the physio
// lane, centred on t. One row per track of config.button_tracks (interval tracks of
// events.json: a bar lasts as long as the button is held); the part already played is
// brighter, and the key cap at the left lights up while the button is down. Off unless
// config.lanes.buttons is set.
import { h } from "../dom.js";
import { fitCanvas } from "../plot.js";
import { activeAt, barsIn, windowHalf } from "../timeline.js";

// Same horizontal extent as the physio and parcel lanes, so all three share one centre cursor.
const LEFT = 150;
const RIGHT_PAD = 10;
const ROW_H = 18;
const ROW_GAP = 4;
const TOP = 4;
const AXIS_H = 14;
const CAP_W = 64;
const BAR_COLOR = "#f0b45a";
const BAR_PLAYED = "#ffd58f";

function roundRect(g, x, y, w, hgt, r) {
  const rr = Math.min(r, w / 2, hgt / 2);
  g.beginPath();
  g.moveTo(x + rr, y);
  g.arcTo(x + w, y, x + w, y + hgt, rr);
  g.arcTo(x + w, y + hgt, x, y + hgt, rr);
  g.arcTo(x, y + hgt, x, y, rr);
  g.arcTo(x, y, x + w, y, rr);
  g.closePath();
}

export function createButtonsLane() {
  const canvas = h("canvas", { class: "buttons-canvas" });
  const element = h("div", { class: "lane lane-buttons", hidden: true },
    h("div", { class: "lane-header" }, h("h2", { text: "Buttons" })), canvas);
  let ctx = null;
  let rows = []; // [{id, label, events, maxDur}]
  let lastT = 0;

  function drawRow(g, row, r, t, x0, x1, xMap, right) {
    const y = TOP + r * (ROW_H + ROW_GAP);
    const down = activeAt(row.events, t) !== null;
    // key cap, lit while the button is held
    roundRect(g, LEFT - CAP_W - 8, y, CAP_W, ROW_H, 4);
    g.fillStyle = down ? BAR_COLOR : "#22262e";
    g.fill();
    g.strokeStyle = down ? BAR_PLAYED : "#3a3f4a";
    g.lineWidth = 1;
    g.stroke();
    g.fillStyle = down ? "#14161a" : "#aab2bf";
    g.textAlign = "center";
    g.fillText(row.label, LEFT - CAP_W / 2 - 8, y + ROW_H / 2 + 4);
    // track background, then the bars split at the cursor
    g.fillStyle = "#181b21";
    g.fillRect(LEFT, y, right - LEFT, ROW_H);
    g.save();
    g.beginPath();
    g.rect(LEFT, y, right - LEFT, ROW_H);
    g.clip();
    for (const bar of barsIn(row.events, x0, x1, row.maxDur)) {
      const xa = xMap(bar.start);
      const xb = Math.max(xMap(bar.end), xa + 2);
      roundRect(g, xa, y + 2, xb - xa, ROW_H - 4, 4);
      g.fillStyle = BAR_COLOR;
      g.globalAlpha = 0.45;
      g.fill();
      const xp = Math.min(xb, xMap(t));
      if (xp > xa) { // the part already played
        g.save();
        g.clip();
        g.globalAlpha = 1;
        g.fillStyle = BAR_PLAYED;
        g.fillRect(xa, y + 2, xp - xa, ROW_H - 4);
        g.restore();
      }
      g.globalAlpha = 1;
    }
    g.restore();
  }

  const lane = {
    element,
    async load(c) {
      ctx = c;
      rows = [];
      const on = c.config.lanes && c.config.lanes.buttons === true;
      const ids = c.config.button_tracks || [];
      const events = on && ids.length ? await c.data.events : null;
      const byId = new Map(((events && events.tracks) || []).map((tr) => [tr.id, tr]));
      rows = ids.filter((id) => byId.has(id)).map((id) => {
        const tr = byId.get(id);
        const evs = [...tr.events].sort((a, b) => a.onset_s - b.onset_s);
        return { id, label: tr.label || id, events: evs, maxDur: evs.reduce((m, ev) => Math.max(m, ev.duration_s || 0), 0) };
      });
      element.hidden = !rows.length;
      canvas.style.height = `${TOP + rows.length * (ROW_H + ROW_GAP) + AXIS_H}px`;
      lane.draw(lastT);
    },
    draw(t) {
      lastT = t;
      if (!ctx || element.hidden) return;
      const { real: halfReal, bundle: half } = windowHalf(ctx.config, ctx.timeScale);
      const { ctx: g, width, height } = fitCanvas(canvas);
      g.clearRect(0, 0, width, height);
      const right = width - RIGHT_PAD;
      const x0 = t - half;
      const x1 = t + half;
      const xMap = (v) => LEFT + ((right - LEFT) * (v - x0)) / (x1 - x0);
      g.font = "11px sans-serif";
      rows.forEach((row, r) => drawRow(g, row, r, t, x0, x1, xMap, right));
      // cursor at the centre and window labels, as in the physio lane
      g.strokeStyle = "#fa4";
      g.lineWidth = 1;
      g.beginPath();
      g.moveTo(xMap(t), 0);
      g.lineTo(xMap(t), height - AXIS_H);
      g.stroke();
      g.fillStyle = "#8a8e97";
      g.font = "12px sans-serif";
      g.textAlign = "left";
      g.fillText(`${-halfReal} s`, LEFT, height - 2);
      g.textAlign = "right";
      g.fillText(`+${halfReal} s`, right, height - 2);
    },
    unload() {
      ctx = null;
      rows = [];
    },
  };
  return lane;
}
