// Group -> segment -> subject -> run selects, driven by index.json (group_label names groups).
import { h } from "./dom.js";
import { groups, segmentsOf, subjectsWith, runsOf } from "./state.js";

// onChange({sub?, seg?, run?}) is called with the keys the user changed.
export function createSelectors(root, index, config, onChange) {
  const shown = new Set(config.selectors || ["group", "segment", "subject", "run"]);
  const mk = (key, label) => {
    const sel = h("select", { "aria-label": label, id: `sel-${key}` });
    const wrap = h("label", { class: `selector selector-${key}` }, `${label} `, sel);
    return { sel, wrap };
  };
  const group = mk("group", index.group_label || "Group");
  const segment = mk("segment", "Segment");
  const subject = mk("subject", "Subject");
  const run = mk("run", "Run");
  root.replaceChildren(group.wrap, segment.wrap, subject.wrap, run.wrap);

  function fill(sel, items, current) {
    sel.replaceChildren(...items.map(([v, l]) => h("option", { value: v, text: l })));
    if (items.some(([v]) => v === current)) sel.value = current;
  }

  function set(selection) {
    const segs = shown.has("group") ? segmentsOf(index, selection.group) : index.segments;
    fill(group.sel, groups(index).map((s) => [s.id, s.label]), selection.group);
    fill(segment.sel, segs.map((g) => [g.id, g.label || g.id]), selection.seg);
    fill(subject.sel, subjectsWith(index, selection.seg).map((s) => [s.id, s.id]), selection.sub);
    const runs = runsOf(index, selection.sub, selection.seg);
    fill(run.sel, runs.map((r) => [r.run, r.run]), selection.run);
    group.wrap.hidden = !shown.has("group");
    segment.wrap.hidden = !shown.has("segment");
    subject.wrap.hidden = !shown.has("subject");
    run.wrap.hidden = !(shown.has("run") && runs.length > 1);
  }

  group.sel.addEventListener("change", () => {
    const first = segmentsOf(index, group.sel.value)[0];
    if (first) onChange({ seg: first.id });
  });
  segment.sel.addEventListener("change", () => onChange({ seg: segment.sel.value }));
  subject.sel.addEventListener("change", () => onChange({ sub: subject.sel.value }));
  run.sel.addEventListener("change", () => onChange({ run: run.sel.value }));
  return { set };
}
