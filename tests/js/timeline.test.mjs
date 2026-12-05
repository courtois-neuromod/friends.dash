import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { frameAt, sampleAt, windowRange, heartRate, activeAt, pointsIn, realTime, timeScaleOf, windowHalf } from "../../player/js/timeline.js";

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
