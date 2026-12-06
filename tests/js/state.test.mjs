import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  parseHash, parseState, serializeState, resolveSelection,
  seasons, segmentsOf, subjectsWith, runsOf,
} from "../../player/js/state.js";

const index = JSON.parse(readFileSync(new URL("../fixtures/bundle/index.json", import.meta.url), "utf8"));

test("hash round-trip", () => {
  const h = "#sub=sub-01&seg=s01e02a&run=s01e02a&t=123.4&parcel=543&speed=1&shift=0&step=0&view=volume";
  const { state, warnings } = parseState(h);
  assert.deepEqual(warnings, []);
  assert.deepEqual(state, { sub: "sub-01", seg: "s01e02a", run: "s01e02a", t: 123.4, parcel: 543, speed: 1, shift: 0, step: 0, view: "volume" });
  assert.equal(serializeState(state), h);
  assert.deepEqual(parseHash(""), {});
  assert.deepEqual(parseHash("#"), {});
  assert.equal(serializeState({}), "#");
});

test("invalid values are dropped with warnings", () => {
  const seen = [];
  const { state, warnings } = parseState("#sub=sub-01&t=abc&parcel=1.5&speed=0&shift=-5&step=2&bogus=1", (w) => seen.push(w));
  assert.deepEqual(state, { sub: "sub-01", shift: -5 });
  assert.equal(warnings.length, 4);
  assert.deepEqual(seen, warnings);
});

test("view: surface or volume, anything else dropped with a warning", () => {
  assert.deepEqual(parseState("#view=surface").state, { view: "surface" });
  for (const bad of ["#view=Surface", "#view=", "#view=all"]) {
    const { state, warnings } = parseState(bad);
    assert.deepEqual(state, {});
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /view/);
  }
  const { selection } = resolveSelection({ view: "volume" }, index);
  assert.equal(selection.view, "volume");
  assert.equal(resolveSelection({}, index).selection.view, undefined);
});

test("index helpers", () => {
  assert.deepEqual(seasons(index).map((s) => s.id), ["s01", "s02"]);
  assert.deepEqual(segmentsOf(index, "s02").map((s) => s.id), ["s02e01a"]);
  assert.deepEqual(segmentsOf(index, "nope"), []);
  assert.deepEqual(subjectsWith(index, "s01e01a").map((s) => s.id), ["sub-01", "sub-02"]);
  assert.deepEqual(runsOf(index, "sub-02", "s02e01a").map((r) => r.path), ["sub-02/s02e01a"]);
  assert.deepEqual(runsOf(index, "sub-02", "zzz"), []);
});

test("resolveSelection: empty state -> first run", () => {
  const { selection, warnings } = resolveSelection({}, index);
  assert.deepEqual(warnings, []);
  assert.equal(selection.sub, "sub-01");
  assert.equal(selection.seg, "s01e01a");
  assert.equal(selection.run, "s01e01a");
  assert.equal(selection.season, "s01");
});

test("resolveSelection: valid state kept, numeric keys passed through", () => {
  const { selection, warnings } = resolveSelection({ sub: "sub-02", seg: "s02e01a", run: "s02e01a", t: 3, parcel: 7 }, index);
  assert.deepEqual(warnings, []);
  assert.deepEqual([selection.sub, selection.seg, selection.run, selection.t, selection.parcel], ["sub-02", "s02e01a", "s02e01a", 3, 7]);
});

test("resolveSelection: unknown subject / segment / run", () => {
  let r = resolveSelection({ sub: "sub-99", seg: "s02e01a" }, index);
  assert.deepEqual([r.selection.sub, r.selection.seg], ["sub-01", "s02e01a"]);
  assert.ok(r.warnings.length >= 1);
  r = resolveSelection({ sub: "sub-02", seg: "nope" }, index);
  assert.deepEqual([r.selection.sub, r.selection.seg], ["sub-02", "s01e01a"]);
  r = resolveSelection({ sub: "sub-02", seg: "s02e01a", run: "missing" }, index);
  assert.equal(r.selection.run, "s02e01a");
  assert.equal(r.warnings.length, 1);
});

test("resolveSelection: subject without that segment", () => {
  const idx = structuredClone(index);
  idx.runs = idx.runs.filter((r) => !(r.subject === "sub-02" && r.segment === "s02e01a"));
  const seen = [];
  const { selection } = resolveSelection({ sub: "sub-02", seg: "s02e01a" }, idx, (w) => seen.push(w));
  assert.deepEqual([selection.sub, selection.seg], ["sub-01", "s02e01a"]); // segment kept
  assert.equal(seen.length, 1);
  // segment present in the index but with no run at all -> first available
  idx.runs = idx.runs.filter((r) => r.segment !== "s02e01a");
  const r2 = resolveSelection({ sub: "sub-02", seg: "s02e01a" }, idx);
  assert.deepEqual([r2.selection.sub, r2.selection.seg], ["sub-01", "s01e01a"]);
});

test("resolveSelection: multiple runs of a segment", () => {
  const idx = structuredClone(index);
  idx.runs.push({ ...idx.runs[0], run: "s01e01a_run-2", path: "sub-01/s01e01a_run-2" });
  assert.equal(resolveSelection({ sub: "sub-01", seg: "s01e01a", run: "s01e01a_run-2" }, idx).selection.run, "s01e01a_run-2");
  assert.equal(resolveSelection({ sub: "sub-01", seg: "s01e01a" }, idx).selection.run, "s01e01a");
});
