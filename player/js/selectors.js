// Season -> segment -> subject -> run selects, driven by index.json.
import { h } from "./dom.js";
import { seasons, segmentsOf, subjectsWith, runsOf } from "./state.js";

// onChange({sub?, seg?, run?}) is called with the keys the user changed.
export function createSelectors(root, index, config, onChange) {
  const shown = new Set(config.selectors || ["season", "segment", "subject", "run"]);
  const mk = (key, label) => {
    const sel = h("select", { "aria-label": label, id: `sel-${key}` });
    const wrap = h("label", { class: `selector selector-${key}` }, `${label} `, sel);
    return { sel, wrap };
  };
  const season = mk("season", "Season");
  const segment = mk("segment", "Segment");
  const subject = mk("subject", "Subject");
  const run = mk("run", "Run");
  root.replaceChildren(season.wrap, segment.wrap, subject.wrap, run.wrap);

  function fill(sel, items, current) {
    sel.replaceChildren(...items.map(([v, l]) => h("option", { value: v, text: l })));
    if (items.some(([v]) => v === current)) sel.value = current;
  }

  function set(selection) {
    const segs = shown.has("season") ? segmentsOf(index, selection.season) : index.segments;
    fill(season.sel, seasons(index).map((s) => [s.id, s.label]), selection.season);
    fill(segment.sel, segs.map((g) => [g.id, g.label || g.id]), selection.seg);
    fill(subject.sel, subjectsWith(index, selection.seg).map((s) => [s.id, s.id]), selection.sub);
    const runs = runsOf(index, selection.sub, selection.seg);
    fill(run.sel, runs.map((r) => [r.run, r.run]), selection.run);
    season.wrap.hidden = !shown.has("season");
    segment.wrap.hidden = !shown.has("segment");
    subject.wrap.hidden = !shown.has("subject");
    run.wrap.hidden = !(shown.has("run") && runs.length > 1);
  }

  season.sel.addEventListener("change", () => {
    const first = segmentsOf(index, season.sel.value)[0];
    if (first) onChange({ seg: first.id });
  });
  segment.sel.addEventListener("change", () => onChange({ seg: segment.sel.value }));
  subject.sel.addEventListener("change", () => onChange({ sub: subject.sel.value }));
  run.sel.addEventListener("change", () => onChange({ run: run.sel.value }));
  return { set };
}
