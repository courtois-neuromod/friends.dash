// Canvas helpers. Only niceTicks is DOM-free; the rest take canvases or contexts as arguments.

const STEPS = [1, 2, 5];

// Ticks for a seconds axis covering [min, max], at most maxTicks (>= 2) of them, on multiples of
// 1/2/5 x 10^k. Returns {ticks: number[], step, format(v) -> string}; format gives m:ss when the
// span is >= 60 s, else plain seconds (with decimals when step < 1).
export function niceTicks(min, max, maxTicks = 10) {
  const span = max - min;
  const format = makeFormat(span, 0);
  if (!(span > 0) || !Number.isFinite(span)) return { ticks: Number.isFinite(min) ? [min] : [], step: 0, format };
  maxTicks = Math.max(2, Math.floor(maxTicks));
  let k = -6;
  let step;
  for (;; k++) {
    step = STEPS[((k % 3) + 3) % 3] * Math.pow(10, Math.floor(k / 3));
    if (Math.floor(max / step + 1e-9) - Math.ceil(min / step - 1e-9) + 1 <= maxTicks) break;
  }
  const ticks = [];
  const first = Math.ceil(min / step - 1e-9);
  const last = Math.floor(max / step + 1e-9);
  for (let i = first; i <= last; i++) ticks.push(Number((i * step).toPrecision(12)));
  return { ticks, step, format: makeFormat(span, step) };
}

// Ticks for a bundle-time axis [tMin, tMax] labelled in real stimulus time, real = offset +
// t * scale (a time-compressed bundle). Ticks are nice numbers of REAL seconds; `ticks` holds
// their bundle times (where to draw them) and `labels` the text. offset 0, scale 1 gives
// exactly niceTicks.
export function realAxisTicks(tMin, tMax, { offset = 0, scale = 1, maxTicks = 10 } = {}) {
  const { ticks, format } = niceTicks(offset + tMin * scale, offset + tMax * scale, maxTicks);
  return { ticks: ticks.map((v) => (v - offset) / scale), labels: ticks.map(format) };
}

function makeFormat(span, step) {
  if (span >= 60) {
    return (v) => {
      const neg = v < 0;
      const s = Math.round(Math.abs(v));
      const out = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
      return neg ? "-" + out : out;
    };
  }
  const decimals = step > 0 && step < 1 ? Math.min(6, Math.ceil(-Math.log10(step) - 1e-9)) : 0;
  return (v) => v.toFixed(decimals);
}

// Size the backing store to clientWidth x clientHeight x devicePixelRatio and return a 2d context
// whose units are CSS pixels. Returns {ctx, width, height} (CSS pixels).
export function fitCanvas(canvas, dpr) {
  const ratio = dpr || (typeof window !== "undefined" && window.devicePixelRatio) || 1;
  const width = canvas.clientWidth || canvas.width;
  const height = canvas.clientHeight || canvas.height;
  const w = Math.max(1, Math.round(width * ratio));
  const h = Math.max(1, Math.round(height * ratio));
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  return { ctx, width, height };
}

// Polyline of (xs[i], ys[i]) mapped through xMap / yMap, broken at NaN (in either coordinate).
export function drawPolyline(ctx, xs, ys, xMap, yMap) {
  ctx.beginPath();
  let pen = false;
  for (let i = 0; i < xs.length; i++) {
    const x = xs[i];
    const y = ys[i];
    if (!Number.isFinite(x) || !Number.isFinite(y)) { pen = false; continue; }
    if (pen) ctx.lineTo(xMap(x), yMap(y));
    else { ctx.moveTo(xMap(x), yMap(y)); pen = true; }
  }
  ctx.stroke();
}

// Frame, optional zero line, seconds ticks along the bottom and optional y labels.
// box = {left, top, right, bottom}; opts = {tMin, tMax, yMin, yMax, color, zeroLine, maxTicks}.
export function drawAxes(ctx, box, opts) {
  const { tMin, tMax, yMin, yMax, color = "#888", zeroLine = false, maxTicks = 10, realTime = null } = opts;
  const xMap = (t) => box.left + ((box.right - box.left) * (t - tMin)) / (tMax - tMin);
  const yMap = (v) => box.bottom - ((box.bottom - box.top) * (v - yMin)) / (yMax - yMin);
  ctx.save();
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = 1;
  ctx.strokeRect(box.left, box.top, box.right - box.left, box.bottom - box.top);
  if (zeroLine && yMin < 0 && yMax > 0) {
    ctx.beginPath();
    ctx.moveTo(box.left, yMap(0));
    ctx.lineTo(box.right, yMap(0));
    ctx.stroke();
  }
  // realTime {offset, scale}: label the ticks in real stimulus time (time-compressed bundle).
  const { ticks, labels } = realAxisTicks(tMin, tMax, { ...(realTime || {}), maxTicks });
  ctx.textAlign = "center";
  ticks.forEach((v, i) => {
    ctx.beginPath();
    ctx.moveTo(xMap(v), box.bottom);
    ctx.lineTo(xMap(v), box.bottom + 4);
    ctx.stroke();
    ctx.fillText(labels[i], xMap(v), box.bottom + 16);
  });
  if (Number.isFinite(yMin) && Number.isFinite(yMax)) {
    ctx.textAlign = "right";
    ctx.fillText(String(Number(yMax.toPrecision(3))), box.left - 4, box.top + 4);
    ctx.fillText(String(Number(yMin.toPrecision(3))), box.left - 4, box.bottom);
  }
  ctx.restore();
  return { xMap, yMap };
}

// Vertical cursor at time t.
export function drawCursor(ctx, box, xMap, t, color = "#fa4") {
  const x = xMap(t);
  if (!(x >= box.left && x <= box.right)) return;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(x, box.top);
  ctx.lineTo(x, box.bottom);
  ctx.stroke();
  ctx.restore();
}
