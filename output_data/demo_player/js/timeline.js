// Time arithmetic shared by the lanes. Pure functions, bundle seconds everywhere.

// The bundle's time_scale when it is a finite number > 0, else 1.
export function timeScaleOf(index) {
  const s = index?.time_scale;
  return typeof s === "number" && Number.isFinite(s) && s > 0 ? s : 1;
}

// Half-width of the sliding window that the physio and parcel lanes share, centred on t:
// {real, bundle} seconds. `window_s` is real seconds (`physio_window_s` is its former name).
export function windowHalf(config, timeScale = 1) {
  const v = config?.window_s ?? config?.physio_window_s;
  const real = typeof v === "number" && Number.isFinite(v) && v > 0 ? v : 10;
  return { real, bundle: real / timeScale };
}

// Frame lookup for a frame-based lane. Frame i covers [start, start + dt).
// `inside` is false before start or at/after the end of the last frame. i, next are always
// clamped into [0, n-1]. `step: true` forces alpha = 0.
export function frameAt(t, start_s, dt_s, n, { step = false } = {}) {
  const rel = (t - start_s) / dt_s;
  const inside = Number.isFinite(rel) && rel >= 0 && rel < n;
  let i = Math.floor(rel);
  if (!Number.isFinite(i)) i = 0;
  i = Math.min(Math.max(i, 0), n - 1);
  const next = Math.min(i + 1, n - 1);
  let alpha = inside ? rel - Math.floor(rel) : 0;
  if (step || i === next) alpha = 0;
  return { i, next, alpha, inside };
}

// Sample of a decoded signal channel at time t. `block` is a decodeSignalBlock result,
// `channel` a name (or a Float32Array). mode: "nearest" (default) or "linear". NaN outside.
export function sampleAt(t, block, channel, mode = "nearest") {
  const data = typeof channel === "string" ? block.channels[channel] : channel;
  if (!data) return NaN;
  const pos = (t - block.start_s) * block.rate_hz;
  const n = data.length;
  if (!(pos >= -0.5) || pos >= n - 0.5) return NaN;
  if (mode === "linear") {
    const p = Math.min(Math.max(pos, 0), n - 1);
    const i = Math.floor(p);
    const j = Math.min(i + 1, n - 1);
    const a = p - i;
    return data[i] * (1 - a) + data[j] * a; // NaN if either is missing
  }
  return data[Math.min(Math.max(Math.round(pos), 0), n - 1)];
}

// Sample index range [lo, hi) of the window [t - half_s, t + half_s] for a block.
export function windowRange(t, half_s, block) {
  const n = block.n_samples;
  const lo = Math.ceil((t - half_s - block.start_s) * block.rate_hz);
  const hi = Math.floor((t + half_s - block.start_s) * block.rate_hz) + 1;
  return [Math.min(Math.max(lo, 0), n), Math.min(Math.max(hi, 0), n)];
}

// Instantaneous heart rate as a step series from sorted beat times in bundle seconds (PPG
// systolic peaks or ECG R peaks). t[k] is the start of interval k; bpm[k] = 60 / interval, NaN
// when outside [minBpm, maxBpm]. `timeScale` is the bundle's time_scale: an interval lasts
// (t[k+1] - t[k]) * timeScale real seconds, so bpm stays physiological in a time-compressed
// bundle. The last beat has no following interval, so the series has length n_beats - 1.
export function heartRate(beatTimes, { minBpm = 30, maxBpm = 200, timeScale = 1 } = {}) {
  const n = Math.max(beatTimes.length - 1, 0);
  const t = new Float64Array(n);
  const bpm = new Float32Array(n);
  for (let k = 0; k < n; k++) {
    const dt = (beatTimes[k + 1] - beatTimes[k]) * timeScale;
    const v = 60 / dt;
    t[k] = beatTimes[k];
    bpm[k] = dt > 0 && v >= minBpm && v <= maxBpm ? v : NaN;
  }
  return { t, bpm };
}

// Index of the last element with onset <= t, or -1 (items sorted by onset_s).
function lastAtOrBefore(items, t) {
  let lo = 0;
  let hi = items.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (items[mid].onset_s <= t) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

// Item of an interval track active at t: onset <= t < onset + duration. Null when none.
// Tracks may overlap; on overlap the latest-starting active item wins. Zero-duration items
// are never active.
export function activeAt(items, t) {
  const top = lastAtOrBefore(items, t);
  // Earlier items can still be active when intervals overlap; scan back a bounded distance.
  for (let k = top; k >= 0 && k > top - 32; k--) {
    const it = items[k];
    if (t < it.onset_s + it.duration_s) return it;
  }
  return null;
}

// Flash level of a point track at t: 1 at the latest event at or before t, falling linearly
// to 0 at `hold` seconds after it; 0 before the first event or once the hold is over. It
// depends on t only, so a paused or seeked frame shows the same state as during playback.
export function flashAt(items, t, hold) {
  const k = lastAtOrBefore(items, t);
  if (k < 0 || !(hold > 0)) return 0;
  const age = t - items[k].onset_s;
  return age < hold ? 1 - age / hold : 0;
}

// Words of a speech event, [{onset_s, duration_s, text}]: its `words` when the bundle has them
// (format 0.6.0), else the label split on whitespace with the event's interval shared out in
// proportion to each word's length (no gaps), so a bundle without word timings still fills.
export function wordTimes(event) {
  if (Array.isArray(event.words) && event.words.length) return event.words;
  const texts = (event.label || "").split(/\s+/).filter(Boolean);
  const total = texts.reduce((n, w) => n + w.length, 0);
  let onset = event.onset_s;
  return texts.map((text) => {
    const duration_s = total ? (event.duration_s * text.length) / total : 0;
    const word = { onset_s: onset, duration_s, text };
    onset += duration_s;
    return word;
  });
}

// How much of `words` is said at t: {index, frac}. Words before `index` are said, word `index`
// is `frac` (0..1) said, the rest not yet (index = words.length once all are said). A word with
// no duration is said from its onset. A function of t only, like flashAt.
export function spokenAt(words, t) {
  for (let k = 0; k < words.length; k++) {
    const { onset_s, duration_s } = words[k];
    if (t >= onset_s + duration_s) continue;
    const frac = t > onset_s && duration_s > 0 ? (t - onset_s) / duration_s : 0;
    return { index: k, frac };
  }
  return { index: words.length, frac: 0 };
}

// Colour of event track k (its rank among the tracks shown), shared by the parcel lane's rows
// and the video lane's overlays so that both read as the same data.
export const TRACK_COLORS = ["#6aa9ff", "#f0b45a", "#7fd18b", "#d98cd9", "#e5736a", "#5ee6ff"];
export function trackColor(k) {
  return TRACK_COLORS[((k % TRACK_COLORS.length) + TRACK_COLORS.length) % TRACK_COLORS.length];
}

// Items with t0 <= onset_s < t1 (point tracks and ticks), sorted by onset.
export function pointsIn(items, t0, t1) {
  const out = [];
  for (let k = lastAtOrBefore(items, t0 - 1e-12) + 1; k < items.length; k++) {
    if (items[k].onset_s >= t1) break;
    if (items[k].onset_s >= t0) out.push(items[k]);
  }
  return out;
}

// ---- text ticker -----------------------------------------------------------
// A text track drawn as a ticker: sentence i occupies [x, x + width) on one long strip, the
// sentences separated by `gap`, and the strip moves so that the text being said is at the
// cursor. Knots map time to strip position: a sentence's text spans its speaking time (linear
// within it); a silence longer than `minPause` scrolls the gap; a shorter one (or an overlap)
// folds the gap into the sentence. Outside the track the strip moves at `edgeSpeed` (px/s).
// events: sorted [{onset_s, duration_s}], widths: px per event.
export function tickerLayout(events, widths, { gap = 24, minPause = 0.3, edgeSpeed = 60 } = {}) {
  const xs = [];
  const knots = []; // [t, x], t strictly increasing
  const push = (t, x) => {
    const last = knots[knots.length - 1];
    if (last && t <= last[0]) {
      if (x > last[1]) last[1] = x; // same time: keep the furthest position (no jump back)
      return;
    }
    knots.push([t, x]);
  };
  let x = 0;
  events.forEach((ev, i) => {
    xs.push(x);
    push(ev.onset_s, x);
    const end = ev.onset_s + (ev.duration_s || 0);
    const next = events[i + 1];
    if (!next || next.onset_s - end > minPause) push(end, x + widths[i]);
    x += widths[i] + gap;
  });
  return { xs, widths: widths.slice(), knots, edgeSpeed };
}

// Strip position (px) at time t.
export function tickerAt(layout, t) {
  const k = layout.knots;
  if (!k.length) return 0;
  if (t <= k[0][0]) return k[0][1] - (k[0][0] - t) * layout.edgeSpeed;
  const last = k[k.length - 1];
  if (t >= last[0]) return last[1] + (t - last[0]) * layout.edgeSpeed;
  let lo = 0;
  let hi = k.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (k[mid][0] <= t) lo = mid; else hi = mid;
  }
  const [t0, x0] = k[lo];
  const [t1, x1] = k[hi];
  return x0 + ((x1 - x0) * (t - t0)) / (t1 - t0);
}

// Time at which strip position x reaches the cursor (inverse of tickerAt; the earliest time
// for a position held still).
export function tickerTime(layout, x) {
  const k = layout.knots;
  if (!k.length) return 0;
  if (x <= k[0][1]) return k[0][0] - (k[0][1] - x) / layout.edgeSpeed;
  const last = k[k.length - 1];
  if (x >= last[1]) return last[0] + (x - last[1]) / layout.edgeSpeed;
  let lo = 0;
  let hi = k.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (k[mid][1] < x) lo = mid; else hi = mid;
  }
  const [t0, x0] = k[lo];
  const [t1, x1] = k[hi];
  return x1 === x0 ? t0 : t0 + ((t1 - t0) * (x - x0)) / (x1 - x0);
}

// Interval items overlapping the window [t0, t1), clipped to it: [{item, start, end}], by onset.
// `maxDur` (the track's longest duration) bounds how far before t0 an overlapping item can
// start; without it the scan starts at the first item. Zero-duration items are left out.
export function barsIn(items, t0, t1, maxDur = Infinity) {
  const out = [];
  const from = Number.isFinite(maxDur) ? lastAtOrBefore(items, t0 - maxDur - 1e-12) + 1 : 0;
  for (let k = Math.max(from, 0); k < items.length; k++) {
    const it = items[k];
    if (it.onset_s >= t1) break;
    const end = it.onset_s + (it.duration_s || 0);
    if (end > t0 && end > it.onset_s) out.push({ item: it, start: Math.max(it.onset_s, t0), end: Math.min(end, t1) });
  }
  return out;
}
