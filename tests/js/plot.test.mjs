import test from "node:test";
import assert from "node:assert/strict";
import { niceTicks, realAxisTicks } from "../../player/js/plot.js";

test("niceTicks: 1/2/5 steps, bounded count, inside range", () => {
  for (const [min, max, k] of [[0, 20, 10], [0, 3600, 10], [0, 1500, 8], [3, 47, 5], [0, 0.5, 6], [0, 1, 2]]) {
    const { ticks, step } = niceTicks(min, max, k);
    assert.ok(ticks.length >= 1 && ticks.length <= k, `${min}-${max}: ${ticks.length}`);
    assert.ok(ticks.every((v) => v >= min - 1e-9 && v <= max + 1e-9));
    const m = step / Math.pow(10, Math.floor(Math.log10(step)));
    assert.ok([1, 2, 5].some((s) => Math.abs(s - m) < 1e-9), `step ${step}`);
  }
  assert.deepEqual(niceTicks(0, 20, 10).ticks, [0, 5, 10, 15, 20]);
  assert.equal(niceTicks(0, 20, 10).step, 5);
  assert.equal(niceTicks(0, 1500, 10).step, 200);
});

test("niceTicks formatter: m:ss from 60 s spans, plain seconds below", () => {
  const long = niceTicks(0, 1500, 10);
  assert.equal(long.format(0), "0:00");
  assert.equal(long.format(65), "1:05");
  assert.equal(long.format(1500), "25:00");
  const short = niceTicks(0, 20, 10);
  assert.equal(short.format(8), "8");
  assert.equal(niceTicks(0, 1, 10).format(0.5), "0.5");
  assert.equal(niceTicks(0, 59.9, 10).format(10), "10");
});

test("niceTicks degenerate spans", () => {
  assert.deepEqual(niceTicks(5, 5).ticks, [5]);
  assert.deepEqual(niceTicks(NaN, 5).ticks, []);
});

test("realAxisTicks: identity by default, real-time labels for a compressed axis", () => {
  const plain = niceTicks(0, 20, 10);
  const same = realAxisTicks(0, 20);
  assert.deepEqual(same.ticks, plain.ticks);
  assert.deepEqual(same.labels, plain.ticks.map(plain.format));
  // 15 bundle s = 60 real s from 132 s: ticks every 10 real s, i.e. every 2.5 bundle s
  const r = realAxisTicks(0, 15, { offset: 132, scale: 4, maxTicks: 10 });
  assert.equal(r.ticks.length, r.labels.length);
  assert.ok(r.ticks.every((v) => v >= -1e-9 && v <= 15 + 1e-9));
  assert.equal(r.labels[0], "2:20");
  assert.ok(Math.abs(r.ticks[0] - 2) < 1e-9);
});
