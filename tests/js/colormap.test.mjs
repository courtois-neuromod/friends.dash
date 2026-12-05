import test from "node:test";
import assert from "node:assert/strict";
import { coldHot } from "../../player/js/colormap.js";

test("coldHot endpoints and symmetry", () => {
  const c = coldHot(256);
  assert.equal(c.length, 256);
  assert.ok(c.every((p) => p.length === 4 && p.every((v) => Number.isInteger(v) && v >= 0 && v <= 255)));
  assert.deepEqual(c[0], [0, 255, 255, 255]); // most negative: cyan
  assert.deepEqual(c[255], [255, 255, 0, 255]); // most positive: yellow
  // negative side is blue-ish, positive red-ish, mirrored by swapping r and b
  for (let k = 0; k < 128; k++) {
    const neg = c[k];
    const pos = c[255 - k];
    assert.equal(neg[0], 0);
    assert.equal(pos[2], 0);
    assert.equal(neg[2], pos[0]);
    assert.equal(neg[1], pos[1]);
  }
  // near zero is dark
  const mid = c[127];
  assert.ok(mid[0] + mid[1] + mid[2] < 10);
});

test("coldHot other sizes", () => {
  assert.equal(coldHot(5).length, 5);
  assert.deepEqual(coldHot(3)[1].slice(0, 3), [0, 0, 0]);
});
