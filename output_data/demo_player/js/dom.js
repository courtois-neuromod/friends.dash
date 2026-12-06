// Tiny element builder shared by the UI modules.

const PROPS = new Set(["checked", "value", "hidden", "disabled", "min", "max", "step", "selected"]);

export function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k === "style") Object.assign(e.style, v);
    else if (k.startsWith("on") && typeof v === "function") e.addEventListener(k.slice(2), v);
    else if (PROPS.has(k)) e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    e.append(kid);
  }
  return e;
}

export function fmtTime(s, decimals = 1) {
  if (!Number.isFinite(s)) return "--:--";
  const neg = s < 0;
  const a = Math.abs(s);
  const m = Math.floor(a / 60);
  const sec = a - m * 60;
  const secStr = sec.toFixed(decimals).padStart(decimals ? decimals + 3 : 2, "0");
  return `${neg ? "-" : ""}${String(m).padStart(2, "0")}:${secStr}`;
}

export function ellipsis(s, n) {
  s = String(s);
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}
