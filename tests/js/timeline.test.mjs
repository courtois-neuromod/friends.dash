import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { frameAt, sampleAt, windowRange, heartRate, activeAt, pointsIn, realTime, timeScaleOf, windowHalf, flashAt, trackColor, TRACK_COLORS, wordTimes, spokenAt } from "../../player/js/timeline.js";

const index = JSON.parse(readFileSync(new URL("../fixtures/bundle/index.json", import.meta.url), "utf8"));
void index;
const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} vs ${b}`);

test("frameAt basics (dt 1.49, n 15)", () => {
  let f = frameAt(0, 0, 1.49, 15);
  assert.deepEqual([f.i, f.next, f.alpha, f.inside], [0, 1, 0, true]);
  f = frameAt(0.745, 0, 1.49, 15);
  assert.equal(f.i, 0);
  close(f.alpha, 0.5);
  f = frameAt(1.49 * 14 + 0.1, 0, 1.49, 15);
  assert.deepEqual([f.i, f.next, f.alpha, f.inside], [14, 14, 0, true]);
});

test("frameAt outside the run", () => {
  let f = frameAt(-0.5, 0, 1.49, 15);
  assert.deepEqual([f.i, f.next, f.alpha, f.inside], [0, 1, 0, false]);
  f = frameAt(1.49 * 15, 0, 1.49, 15);
  assert.equal(f.inside, false);
  assert.equal(f.i, 14);
  f = frameAt(100, 0, 1.49, 15);
  assert.deepEqual([f.i, f.next, f.inside], [14, 14, false]);
  f = frameAt(4.9, 5, 2, 3);
  assert.equal(f.inside, false);
});

test("frameAt dt 2.0 (s02e01a, 11 frames) and step mode", () => {
  const meta = JSON.parse(readFileSync(new URL("../fixtures/bundle/sub-01/s02e01a/meta.json", import.meta.url), "utf8"));
  assert.equal(meta.brain.dt_s, 2.0);
  assert.equal(meta.brain.n_frames, 11);
  let f = frameAt(5, 0, 2.0, 11);
  assert.deepEqual([f.i, f.next, f.alpha], [2, 3, 0.5]);
  f = frameAt(5, 0, 2.0, 11, { step: true });
  assert.deepEqual([f.i, f.next, f.alpha, f.inside], [2, 3, 0, true]);
  f = frameAt(21.9, 0, 2.0, 11);
  assert.equal(f.i, 10);
  assert.equal(f.inside, true);
  assert.equal(frameAt(22, 0, 2.0, 11).inside, false);
});

test("sampleAt and windowRange", () => {
  const block = { start_s: 1, rate_hz: 10, n_samples: 5, channels: { a: Float32Array.from([0, 1, NaN, 3, 4]) } };
  assert.equal(sampleAt(1, block, "a"), 0);
  assert.equal(sampleAt(1.12, block, "a"), 1);
  assert.ok(Number.isNaN(sampleAt(1.2, block, "a")));
  assert.ok(Number.isNaN(sampleAt(0.9, block, "a")));
  assert.ok(Number.isNaN(sampleAt(1.6, block, "a")));
  close(sampleAt(1.05, block, "a", "linear"), 0.5);
  assert.ok(Number.isNaN(sampleAt(1.15, block, "a", "linear")));
  assert.ok(Number.isNaN(sampleAt(1.2, block, "a", "linear")));
  assert.deepEqual(windowRange(1.2, 0.1, block), [1, 4]);
  assert.deepEqual(windowRange(0, 0.5, block), [0, 0]);
  assert.deepEqual(windowRange(1.2, 100, block), [0, 5]);
});

test("heartRate", () => {
  const hr = heartRate([0, 1, 2, 2.5, 2.52, 5, 6]);
  assert.equal(hr.t.length, 6);
  assert.ok(hr.t instanceof Float64Array);
  assert.ok(hr.bpm instanceof Float32Array);
  assert.equal(hr.bpm[0], 60);
  assert.equal(hr.bpm[2], 120);
  assert.ok(Number.isNaN(hr.bpm[3])); // 3000 bpm
  assert.ok(Number.isNaN(hr.bpm[4])); // 2.48 s -> 24 bpm
  assert.equal(hr.bpm[5], 60);
  assert.deepEqual(Array.from(hr.t), [0, 1, 2, 2.5, 2.52, 5]);
  assert.equal(heartRate([1]).t.length, 0);
  assert.equal(heartRate([]).bpm.length, 0);
  // time-compressed bundle: beats 0.25 bundle s apart at time_scale 4 are 1 real second apart
  const fast = heartRate([0, 0.25, 0.5], { timeScale: 4 });
  assert.deepEqual(Array.from(fast.bpm), [60, 60]);
  assert.deepEqual(Array.from(fast.t), [0, 0.25]);
});

test("activeAt on interval boundaries", () => {
  const items = [
    { onset_s: 0, duration_s: 5, label: "a" },
    { onset_s: 5, duration_s: 5, label: "b" },
    { onset_s: 12, duration_s: 1, label: "c" },
  ];
  assert.equal(activeAt(items, 0).label, "a");
  assert.equal(activeAt(items, 4.999).label, "a");
  assert.equal(activeAt(items, 5).label, "b");
  assert.equal(activeAt(items, 10), null);
  assert.equal(activeAt(items, 11), null);
  assert.equal(activeAt(items, 12).label, "c");
  assert.equal(activeAt(items, 13), null);
  assert.equal(activeAt(items, -1), null);
  assert.equal(activeAt([], 1), null);
  // nested/overlapping intervals
  const ov = [{ onset_s: 0, duration_s: 10, label: "long" }, { onset_s: 2, duration_s: 1, label: "short" }];
  assert.equal(activeAt(ov, 5).label, "long");
  assert.equal(activeAt(ov, 2.5).label, "short");
});

test("pointsIn is [t0, t1)", () => {
  const pts = [0, 1, 2, 3, 4].map((o) => ({ onset_s: o, duration_s: 0, label: "p" + o }));
  assert.deepEqual(pointsIn(pts, 1, 3).map((p) => p.onset_s), [1, 2]);
  assert.deepEqual(pointsIn(pts, 1.5, 1.6), []);
  assert.deepEqual(pointsIn(pts, -5, 100).length, 5);
});

test("realTime: source_start_s + t * time_scale, with defaults", () => {
  assert.equal(realTime(10, { time_scale: 4 }, { source_start_s: 132 }), 172);
  assert.equal(realTime(10, { time_scale: 1 }, { source_start_s: 5 }), 15);
  assert.equal(realTime(10, {}, { source_start_s: 5 }), 15);
  assert.equal(realTime(10, { time_scale: 2 }, undefined), 20);
  assert.equal(realTime(10, undefined, null), 10);
  assert.equal(realTime(10, { time_scale: 0 }, { source_start_s: 1 }), 11);
});

test("timeScaleOf: finite number > 0, else 1", () => {
  assert.equal(timeScaleOf({ time_scale: 4 }), 4);
  assert.equal(timeScaleOf({ time_scale: 0.5 }), 0.5);
  for (const bad of [0, -2, NaN, Infinity, "4", null, undefined]) assert.equal(timeScaleOf({ time_scale: bad }), 1, String(bad));
  assert.equal(timeScaleOf({}), 1);
  assert.equal(timeScaleOf(undefined), 1);
});

test("windowHalf", () => {
  assert.deepEqual(windowHalf({}), { real: 10, bundle: 10 });
  assert.deepEqual(windowHalf({ window_s: 8 }, 4), { real: 8, bundle: 2 });
  assert.deepEqual(windowHalf({ physio_window_s: 6 }), { real: 6, bundle: 6 });
  assert.deepEqual(windowHalf({ window_s: 0 }, 2), { real: 10, bundle: 5 });
});

test("ticker: text spans its speaking time, pauses scroll the gap", async () => {
  const { tickerLayout, tickerAt, tickerTime } = await import("../../player/js/timeline.js");
  // sentence 0: 1-3 s, 100 px; long pause; sentence 1: 5-6 s, 50 px; sentence 2 starts at 6.1 s
  const evs = [{ onset_s: 1, duration_s: 2 }, { onset_s: 5, duration_s: 1 }, { onset_s: 6.1, duration_s: 1 }];
  const L = tickerLayout(evs, [100, 50, 30], { gap: 20, minPause: 0.3, edgeSpeed: 10 });
  assert.deepEqual(L.xs, [0, 120, 190]);
  close(tickerAt(L, 1), 0);
  close(tickerAt(L, 2), 50); // middle of sentence 0 at the middle of its time
  close(tickerAt(L, 3), 100);
  close(tickerAt(L, 4), 110); // the 20 px gap scrolls during the 2 s pause
  close(tickerAt(L, 5), 120);
  // 0.1 s pause < minPause: sentence 1 and its gap span 5 to 6.1 s
  close(tickerAt(L, 6.1), 190);
  close(tickerAt(L, 7.1), 220);
  close(tickerAt(L, 0), -10); // edges at edgeSpeed
  close(tickerAt(L, 8.1), 230);
  for (const t of [0.5, 1.7, 3.5, 5.4, 6.5, 9]) close(tickerTime(L, tickerAt(L, t)), t);
});

test("ticker: overlapping sentences never move the strip backwards", async () => {
  const { tickerLayout, tickerAt } = await import("../../player/js/timeline.js");
  const evs = [{ onset_s: 0, duration_s: 3 }, { onset_s: 1, duration_s: 1 }, { onset_s: 1, duration_s: 1 }];
  const L = tickerLayout(evs, [40, 40, 40], { gap: 10 });
  let prev = -Infinity;
  for (let t = -1; t < 5; t += 0.05) {
    const x = tickerAt(L, t);
    assert.ok(x >= prev - 1e-9, `t=${t}`);
    prev = x;
  }
});

test("flashAt: before, at, during and after a cut", () => {
  const cuts = [{ onset_s: 2 }, { onset_s: 5 }];
  assert.equal(flashAt(cuts, 1.9, 0.5), 0);
  assert.equal(flashAt(cuts, 2, 0.5), 1);
  close(flashAt(cuts, 2.25, 0.5), 0.5);
  assert.equal(flashAt(cuts, 2.5, 0.5), 0);
  assert.equal(flashAt(cuts, 4, 0.5), 0);
  assert.equal(flashAt([], 3, 0.5), 0);
  assert.equal(flashAt(cuts, 2.1, 0), 0);
});

test("flashAt: a second cut within the hold restarts the flash", () => {
  const cuts = [{ onset_s: 2 }, { onset_s: 2.2 }];
  close(flashAt(cuts, 2.1, 0.5), 0.8);
  assert.equal(flashAt(cuts, 2.2, 0.5), 1);
  close(flashAt(cuts, 2.45, 0.5), 0.5);
});

test("trackColor cycles through TRACK_COLORS", () => {
  assert.equal(trackColor(0), TRACK_COLORS[0]);
  assert.equal(trackColor(TRACK_COLORS.length + 1), TRACK_COLORS[1]);
});

test("wordTimes uses the bundle's words when present", () => {
  const words = [{ onset_s: 1, duration_s: 0.5, text: "Hi" }, { onset_s: 2, duration_s: 0.5, text: "there" }];
  assert.equal(wordTimes({ onset_s: 1, duration_s: 1.5, label: "Hi there", words }), words);
});

test("wordTimes falls back to sharing the interval by word length", () => {
  const out = wordTimes({ onset_s: 10, duration_s: 6, label: " ab  cdef\n" });
  assert.deepEqual(out.map((w) => w.text), ["ab", "cdef"]);
  close(out[0].onset_s, 10); close(out[0].duration_s, 2);
  close(out[1].onset_s, 12); close(out[1].duration_s, 4);
  assert.deepEqual(wordTimes({ onset_s: 0, duration_s: 1, label: "" }), []);
  assert.deepEqual(wordTimes({ onset_s: 0, duration_s: 1, label: "a b", words: [] }).map((w) => w.text), ["a", "b"]);
});

test("spokenAt: said, partly said, not yet", () => {
  const words = [{ onset_s: 1, duration_s: 1 }, { onset_s: 3, duration_s: 2 }, { onset_s: 6, duration_s: 0 }];
  assert.deepEqual(spokenAt(words, 0), { index: 0, frac: 0 });
  assert.deepEqual(spokenAt(words, 1.5), { index: 0, frac: 0.5 });
  assert.deepEqual(spokenAt(words, 2.5), { index: 1, frac: 0 }); // the gap between words
  assert.deepEqual(spokenAt(words, 4.5), { index: 1, frac: 0.75 });
  assert.deepEqual(spokenAt(words, 5.5), { index: 2, frac: 0 });
  assert.deepEqual(spokenAt(words, 6), { index: 3, frac: 0 }); // a zero-length word is said at its onset
  assert.deepEqual(spokenAt([], 1), { index: 0, frac: 0 });
});

test("spokenAt on a demo clip: words before the clip are said at its start", () => {
  const words = [{ onset_s: 0, duration_s: 0 }, { onset_s: 0, duration_s: 0.5 }, { onset_s: 15, duration_s: 0 }];
  assert.deepEqual(spokenAt(words, 0), { index: 1, frac: 0 });
  assert.deepEqual(spokenAt(words, 14.9), { index: 2, frac: 0 });
});
