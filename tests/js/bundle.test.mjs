import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { decodeBrain, decodeSignalBlock } from "../../player/js/bundle.js";

const ROOT = new URL("../fixtures/bundle/", import.meta.url);
const json = (p) => JSON.parse(readFileSync(new URL(p, ROOT), "utf8"));
const buf = (p) => {
  const b = readFileSync(new URL(p, ROOT));
  return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
};
const truth = process.env.FRIENDS_DASH_TRUTH
  ? JSON.parse(readFileSync(process.env.FRIENDS_DASH_TRUTH, "utf8"))
  : null;
const near = (a, b, tol) => (Number.isNaN(b) ? Number.isNaN(a) : Math.abs(a - b) <= tol);
// JSON null stands for NaN in the truth file
const num = (v) => (v === null ? NaN : v);

test("brain.bin shapes and views", () => {
  const meta = json("sub-01/s01e01a/meta.json");
  const brain = decodeBrain(buf("sub-01/s01e01a/brain.bin"), meta.brain);
  assert.equal(brain.nFrames, 15);
  assert.equal(brain.nParcels, 300);
  const f = brain.frame(3);
  assert.ok(f instanceof Int8Array);
  assert.equal(f.length, 300);
  assert.equal(f.buffer.byteLength, 15 * 300); // a view, not a copy
  assert.equal(f.byteOffset, 3 * 300);
  assert.throws(() => decodeBrain(new ArrayBuffer(10), meta.brain));
});

test("brain.bin matches read_brain", (t) => {
  const meta = json("sub-01/s01e01a/meta.json");
  const brain = decodeBrain(buf("sub-01/s01e01a/brain.bin"), meta.brain);
  if (!truth) return t.skip("FRIENDS_DASH_TRUTH not set");
  let sawNaN = false;
  for (const { i, p, value } of truth.brain) {
    const want = num(value);
    sawNaN ||= Number.isNaN(want);
    assert.ok(near(brain.value(i, p), want, 1e-6), `brain(${i},${p}): ${brain.value(i, p)} vs ${want}`);
  }
  assert.ok(sawNaN, "truth should include a missing parcel");
});

test("physio.bin decodes", (t) => {
  const meta = json("sub-01/s01e01a/meta.json");
  const block = decodeSignalBlock(buf("sub-01/s01e01a/physio.bin"), meta.physio);
  assert.equal(block.n_samples, 1000);
  assert.equal(block.rate_hz, 50);
  assert.deepEqual(block.names, ["ECG", "PPG", "RSP", "EDA"]);
  assert.ok(block.channels.PPG instanceof Float32Array);
  assert.equal(block.channels.PPG.length, 1000);
  if (!truth) return t.skip("FRIENDS_DASH_TRUTH not set");
  for (const [name, entries] of Object.entries(truth.physio)) {
    for (const { i, value } of entries) {
      const want = num(value);
      assert.ok(near(block.channels[name][i], want, 1e-4), `${name}[${i}]: ${block.channels[name][i]} vs ${want}`);
    }
  }
});

test("gaze.bin decodes", (t) => {
  const meta = json("sub-01/s01e01a/meta.json");
  const block = decodeSignalBlock(buf("sub-01/s01e01a/gaze.bin"), meta.gaze);
  assert.deepEqual(block.names, ["x", "y", "pupil", "confidence"]);
  assert.equal(block.channels.x.length, meta.gaze.n_samples);
  assert.equal(block.channels.x.filter(Number.isNaN).length, 10); // blink
  assert.ok(!Number.isNaN(block.channels.pupil[0]));
  if (!truth) return t.skip("FRIENDS_DASH_TRUTH not set");
  for (const [name, entries] of Object.entries(truth.gaze)) {
    for (const { i, value } of entries) {
      assert.ok(near(block.channels[name][i], num(value), 1e-4), `${name}[${i}]`);
    }
  }
});

test("audio_envelope.bin decodes to the rms channel", (t) => {
  const desc = json("stim/s01e01a/audio_envelope.json");
  const block = decodeSignalBlock(buf("stim/s01e01a/audio_envelope.bin"), desc);
  assert.equal(block.start_s, 0);
  assert.deepEqual(block.names, ["rms"]);
  if (!truth) return t.skip("FRIENDS_DASH_TRUTH not set");
  for (const { i, value } of truth.audio_envelope.rms) {
    assert.ok(near(block.channels.rms[i], num(value), 1e-4), `rms[${i}]`);
  }
});

test("gaze_model.bin decodes and is one sample per video frame", (t) => {
  const desc = json("stim/s01e01a/gaze_model.json");
  const index = json("index.json");
  const seg = index.segments.find((s) => s.id === "s01e01a");
  const block = decodeSignalBlock(buf("stim/s01e01a/gaze_model.bin"), desc);
  assert.equal(block.start_s, 0);
  assert.equal(block.rate_hz, seg.fps);
  assert.equal(block.n_samples, Math.round(seg.duration_s * desc.rate_hz));
  assert.deepEqual(block.names, ["x", "y", "n_peaks"]);
  assert.equal(block.desc.kind, "model");
  if (!truth) return t.skip("FRIENDS_DASH_TRUTH not set");
  for (const [name, entries] of Object.entries(truth.gaze_model)) {
    for (const { i, value } of entries) {
      assert.ok(near(block.channels[name][i], num(value), 1e-4), `${name}[${i}]`);
    }
  }
});
