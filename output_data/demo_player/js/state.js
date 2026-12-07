// URL hash state and selection resolution against index.json. Pure.

const KEYS = ["sub", "seg", "run", "t", "parcel", "speed", "shift", "step", "view"];
const NUMERIC = { t: "float", parcel: "int", speed: "float", shift: "float", step: "flag" };
// keys with a fixed set of values
const CHOICES = { view: ["surface", "volume"] };

// "#sub=sub-01&t=12" -> {sub: "sub-01", t: "12"}; raw strings, unknown keys ignored.
export function parseHash(hash) {
  const out = {};
  const s = String(hash || "").replace(/^#/, "");
  if (!s) return out;
  for (const part of s.split("&")) {
    if (!part) continue;
    const eq = part.indexOf("=");
    const k = eq < 0 ? part : part.slice(0, eq);
    let v = eq < 0 ? "" : part.slice(eq + 1);
    try { v = decodeURIComponent(v); } catch { /* keep raw */ }
    if (KEYS.includes(k)) out[k] = v;
  }
  return out;
}

// Raw strings -> typed state {sub, seg, run, t, parcel, speed, shift, step, view}; invalid values
// are dropped and reported in `warnings`.
export function parseState(hash, warn) {
  const raw = parseHash(hash);
  const state = {};
  const warnings = [];
  for (const k of KEYS) {
    if (!(k in raw)) continue;
    const v = raw[k];
    const kind = NUMERIC[k];
    if (CHOICES[k]) {
      if (CHOICES[k].includes(v)) state[k] = v;
      else warnings.push(`invalid ${k}=${v}`);
    } else if (!kind) {
      if (v === "") warnings.push(`empty value for ${k}`);
      else state[k] = v;
    } else if (kind === "flag") {
      if (v === "0" || v === "1") state[k] = Number(v);
      else warnings.push(`invalid ${k}=${v}`);
    } else {
      const x = v.trim() === "" ? NaN : Number(v);
      const ok = Number.isFinite(x) && (kind === "float" || Number.isInteger(x))
        && (k === "parcel" ? x >= 0 : k === "t" || k === "speed" ? x >= 0 : true)
        && (k !== "speed" || x > 0);
      if (ok) state[k] = x;
      else warnings.push(`invalid ${k}=${v}`);
    }
  }
  if (warn) warnings.forEach(warn);
  return { state, warnings };
}

// Typed state -> "#k=v&..." in canonical order; undefined/null/NaN values are omitted.
export function serializeState(state) {
  const parts = [];
  for (const k of KEYS) {
    const v = state[k];
    if (v === undefined || v === null || (typeof v === "number" && !Number.isFinite(v))) continue;
    parts.push(`${k}=${encodeURIComponent(String(v))}`);
  }
  return "#" + parts.join("&");
}

// ---- index.json helpers ---------------------------------------------------
export function groups(index) {
  return index.groups.map((g) => ({ id: g.id, label: g.label, segments: g.segments }));
}

// Segment entries of a group (a season, a movie), in the group's order.
export function segmentsOf(index, group) {
  const s = index.groups.find((x) => x.id === group);
  if (!s) return [];
  return s.segments.map((id) => index.segments.find((g) => g.id === id)).filter(Boolean);
}

// Subject entries that have at least one run of the segment.
export function subjectsWith(index, segment) {
  const ids = new Set(index.runs.filter((r) => r.segment === segment).map((r) => r.subject));
  return index.subjects.filter((s) => ids.has(s.id));
}

// Run entries of a subject for a segment, in index order.
export function runsOf(index, subject, segment) {
  return index.runs.filter((r) => r.subject === subject && r.segment === segment);
}

// Resolve a typed state to a valid selection; returns {selection, warnings}.
// selection = {sub, seg, run, group, runEntry, t, parcel, speed, shift, step, view} (those last
// keys only when present in state).
export function resolveSelection(state, index, warn) {
  const warnings = [];
  const note = (m) => { warnings.push(m); if (warn) warn(m); };
  const runs = index.runs;
  if (!runs.length) throw new Error("index.json has no runs");
  const first = runs[0];
  let { sub, seg, run } = state;

  if (seg !== undefined && !index.segments.some((g) => g.id === seg)) {
    note(`unknown segment ${seg}`);
    seg = undefined;
  }
  if (sub !== undefined && !index.subjects.some((s) => s.id === sub)) {
    note(`unknown subject ${sub}`);
    sub = undefined;
  }
  if (sub === undefined && seg === undefined) {
    if (run !== undefined) note(`run ${run} ignored without subject and segment`);
    sub = first.subject;
    seg = first.segment;
    run = undefined;
  } else if (seg === undefined) {
    seg = runs.find((r) => r.subject === sub).segment; // subject's first run
  } else if (sub === undefined) {
    sub = runs.find((r) => r.segment === seg).subject; // first subject with the segment
  } else if (!runsOf(index, sub, seg).length) {
    const other = runs.find((r) => r.segment === seg);
    if (other) {
      note(`${sub} has no ${seg}; using ${other.subject}`);
      sub = other.subject;
    } else {
      note(`no run of ${seg}; using first available`);
      sub = first.subject;
      seg = first.segment;
    }
    run = undefined;
  }
  // here sub/seg may still lack runs (subject-only branch always has some)
  let candidates = runsOf(index, sub, seg);
  if (!candidates.length) {
    note(`no run for ${sub}/${seg}; using first available`);
    sub = first.subject;
    seg = first.segment;
    candidates = runsOf(index, sub, seg);
  }
  let runEntry = candidates.find((r) => r.run === run);
  if (run !== undefined && !runEntry) note(`unknown run ${run} for ${sub}/${seg}`);
  if (!runEntry) runEntry = candidates[0];

  const segment = index.segments.find((g) => g.id === seg);
  const selection = { sub, seg, run: runEntry.run, group: segment ? segment.group : undefined, runEntry };
  for (const k of ["t", "parcel", "speed", "shift", "step", "view"]) {
    if (state[k] !== undefined) selection[k] = state[k];
  }
  return { selection, warnings };
}
