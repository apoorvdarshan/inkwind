"use strict";

const POLL_MS = 20000;
const LOCAL = ["localhost", "127.0.0.1", ""].includes(location.hostname);   // only the local copy follows running work
const SVG_NS = "http://www.w3.org/2000/svg";
const fmt = new Intl.NumberFormat("en-GB");
const $ = (id) => document.getElementById(id);
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
const smooth = reduceMotion ? "auto" : "smooth";

let status = null;
let currentId = null;
let genId = (() => { try { return localStorage.getItem("gen"); } catch { return null; } })();

/* which published unrolling the page shows; every section reads status.sections etc. */
function applyGen() {
  const gens = status.generations || [];
  if (!gens.length) return;
  const g = gens.find((x) => x.id === genId) || gens.find((x) => x.id === status.default_gen) || gens[0];
  genId = g.id;
  status.gen = g;
  status.sections = g.sections;
  status.totals = g.totals;
  status.ct_check = g.ct_check;
}

function renderGenSwitch() {
  const gens = status.generations || [];
  const box = $("gen-switch");
  box.hidden = gens.length < 2;
  if (gens.length < 2) return;
  box.replaceChildren(el("span", { class: "gen-label" }, "Unrolling"), ...gens.map((g) => {
    const b = el("button", { type: "button", role: "radio", "aria-checked": String(g.id === genId) }, `${g.short}`);
    b.title = `The Vesuvius Challenge's unrolling of ${g.label}`;
    b.addEventListener("click", () => {
      if (g.id === genId) return;
      genId = g.id;
      try { localStorage.setItem("gen", g.id); } catch {}
      applyGen();
      render();
    });
    return b;
  }));
}
const view = { s: 1, tx: 0, ty: 0, w: 0, h: 0, fit: 1, home: 1, bandH: 320 };
const linesCache = new Map();

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else n.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) n.append(k);
  return n;
}
function svgEl(tag, attrs = {}) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
}

/* ---------------- data ---------------- */

async function load() {
  try {
    const res = await fetch(`data/status.json?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`status.json returned ${res.status}`);
    const next = await res.json();
    const changed = !status || next.updated !== status.updated;
    status = next;
    applyGen();
    if (changed) render();
  } catch (err) {
    $("summary").textContent = `Could not load the results (${err.message}). Try reloading the page.`;
  }
}

function render() {
  renderSummary();
  renderFilmstrip();
  renderTable();
  renderCheck();
  renderGenSwitch();
  renderCompare();
  renderContext();
  renderLog();
  const keep = currentId && status.sections.find((s) => s.id === currentId);
  if (keep) {
    renderFindings(keep);
    refreshImages(keep);
    renderRoll();
  } else {
    const first = status.sections.find((s) => s.images.ink) || status.sections[0];
    if (first) selectSection(first.id, false);
  }
}

function renderSummary() {
  const t = status.totals;
  $("summary").replaceChildren(
    "So far our tool has traced ", el("b", {}, fmt.format(t.lines)), " lines of this text, ",
    el("b", {}, `${t.line_length_m} m`), " of writing in all, and placed ", el("b", {}, fmt.format(t.points)),
    " points of them in 3D inside the scroll. ",
    ...(t.ct_pairs ? ["A program that reads only the X-ray agrees with ", el("b", {}, `${fmt.format(t.ct_agree)} of ${fmt.format(t.ct_pairs)}`),
      " of the turn counts our lines make, about as often as with the unrolling's own."] : ["None of it is checked against the X-ray yet."])
  );
  const u = new Date(status.updated);
  $("updated").textContent =
    `Updated ${u.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} on ` +
    `${u.toLocaleDateString([], { day: "numeric", month: "long", year: "numeric" })}.` + (LOCAL ? " The page refreshes itself every 20 seconds." : "");
}

/* our real traced lines on the opening film, drawn like china marker */
async function renderHeroMarks() {
  try {
    const d = await (await fetch("data/hero-lines.json", { cache: "no-store" })).json();
    const svg = $("hero-marks");
    svg.setAttribute("viewBox", `0 0 ${d.w} ${d.h}`);
    svg.replaceChildren(...d.lines.map((pts, i) => {
      const pl = svgEl("polyline", { points: pts.map((p) => p.join(",")).join(" ") });
      pl.style.setProperty("--i", i);
      return pl;
    }));
    for (const pl of svg.children) pl.style.setProperty("--len", Math.ceil(pl.getTotalLength() + 4));
  } catch {
    /* the marks are a bonus; the film reads without them */
  }
}

/* ---------------- the roll as a spiral ---------------- */

const ROLL = { C: 280, r0: 12, R: 262, squash: 0.82, rot: -0.35 };

function rollGeometry() {
  const N = status.scroll.turns;
  const k = (ROLL.R - ROLL.r0) / (2 * Math.PI * N);
  const cr = Math.cos(ROLL.rot);
  const sr = Math.sin(ROLL.rot);
  const pt = (theta) => {
    const r = ROLL.r0 + k * theta;
    const x = r * Math.cos(theta);
    const y = r * Math.sin(theta) * ROLL.squash;
    return [ROLL.C + x * cr - y * sr, ROLL.C + x * sr + y * cr];
  };
  // which turn is nearest a point in svg coordinates
  const turnAt = (px, py) => {
    const dx = px - ROLL.C;
    const dy = py - ROLL.C;
    const x = dx * cr + dy * sr;
    const y = (-dx * sr + dy * cr) / ROLL.squash;
    const r = Math.hypot(x, y);
    let phi = Math.atan2(y, x);
    if (phi < 0) phi += 2 * Math.PI;
    const n = Math.round((r - ROLL.r0 - k * phi) / (2 * Math.PI * k));
    return n >= 0 && n < N ? n : null;
  };
  return { N, k, pt, turnAt };
}

const rollPaths = new Map();

function spiralPath(t0, t1) {
  const { pt } = rollGeometry();
  const a = 2 * Math.PI * t0;
  const b = 2 * Math.PI * (t1 + 1);
  const steps = Math.max(32, (t1 - t0 + 1) * 72);
  let d = "";
  for (let i = 0; i <= steps; i++) {
    const [x, y] = pt(a + ((b - a) * i) / steps);
    d += `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
  }
  return d;
}

function renderRoll() {
  const svg = $("roll-svg");
  const { N, k, pt } = rollGeometry();
  const band = (2 * Math.PI * k).toFixed(2); // one turn's width: turns touch, so each stretch reads as one band
  const secs = status.sections;
  const dens = secs.map((s) => (s.ours.line_length_m || 0) / Math.max(1, s.turns[1] - s.turns[0] + 1));
  const maxD = Math.max(1e-9, ...dens);
  rollPaths.clear();
  const base = svgEl("g", { class: "turns" });
  const first = Math.min(...secs.map((s) => s.turns[0]));
  if (first > 0) base.append(svgEl("path", { d: spiralPath(0, first - 1), class: "ring-dash", "stroke-width": "1.3" }));
  secs.forEach((s, i) => {
    const d = spiralPath(s.turns[0], s.turns[1]);
    rollPaths.set(s.id, d);
    const p = svgEl("path", { d, "stroke-width": band });
    if (s.ours.lines > 0) {
      p.style.stroke = "var(--marker)";
      p.style.strokeOpacity = (0.3 + 0.7 * (dens[i] / maxD)).toFixed(3);
    } else {
      p.classList.add("ring-none");
    }
    base.append(p);
  });
  // thin gaps where one stretch ends and the next begins
  const seams = svgEl("g", { class: "seams" });
  for (const s of secs) seams.append(svgEl("path", { d: spiralPath(s.turns[0] - 0.5, s.turns[0] - 0.5 + 0.999) }));
  const sel = svgEl("path", { class: "sel", d: rollPaths.get(currentId) || "", "stroke-width": band });
  const hov = svgEl("path", { class: "hov", id: "roll-hover", d: "", "stroke-width": band });
  const ticks = svgEl("g", { class: "ticks" });
  for (const t of [10, 40, 70, 100, N - 1]) {
    const [x, y] = pt(2 * Math.PI * t + 0.12);
    const label = svgEl("text", { x: (x + 7).toFixed(1), y: (y - 5).toFixed(1) });
    label.textContent = t === N - 1 ? `turn ${t}` : String(t);
    ticks.append(svgEl("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: "2.2" }), label);
  }
  svg.replaceChildren(base, seams, sel, hov, ticks);
  // crop the drawing box to the spiral itself: the roll is a flattened oval, not a circle
  const bb = base.getBBox();
  const tb = ticks.getBBox();
  const x0 = Math.min(bb.x, tb.x) - 8;
  const y0 = Math.min(bb.y, tb.y) - 8;
  const x1 = Math.max(bb.x + bb.width, tb.x + tb.width) + 8;
  const y1 = Math.max(bb.y + bb.height, tb.y + tb.height) + 8;
  svg.setAttribute("viewBox", `${x0.toFixed(1)} ${y0.toFixed(1)} ${(x1 - x0).toFixed(1)} ${(y1 - y0).toFixed(1)}`);
}

function sectionForTurn(t) {
  return status.sections.find((s) => t >= s.turns[0] && t <= s.turns[1]) || null;
}

{
  const svg = $("roll-svg");
  let hot = null;
  const toSvg = (e) => {
    const p = svg.createSVGPoint();
    p.x = e.clientX;
    p.y = e.clientY;
    return p.matrixTransform(svg.getScreenCTM().inverse());
  };
  const setHot = (id) => {
    if (hot === id) return;
    const h = $("roll-hover");
    if (h) h.setAttribute("d", id ? rollPaths.get(id) || "" : "");
    svg.classList.toggle("hovering", Boolean(id));
    hot = id;
  };
  svg.addEventListener("pointermove", (e) => {
    if (!status) return;
    const { x, y } = toSvg(e);
    const t = rollGeometry().turnAt(x, y);
    if (t == null) { setHot(null); hideTip(); return; }
    const s = sectionForTurn(t);
    if (!s) { setHot(null); showTip(e, `Turn ${t}: not unrolled yet`); return; }
    setHot(s.id);
    showTip(e, s.ours.lines
      ? `Turns ${s.turns[0]} to ${s.turns[1]}: ${s.ours.lines} text lines, ${s.ours.line_length_m} m. Click to open.`
      : `Turns ${s.turns[0]} to ${s.turns[1]}: no text lines found. Click to open.`);
  });
  svg.addEventListener("pointerleave", () => { setHot(null); hideTip(); });
  svg.addEventListener("click", (e) => {
    if (!status) return;
    const { x, y } = toSvg(e);
    const t = rollGeometry().turnAt(x, y);
    const s = t == null ? null : sectionForTurn(t);
    if (!s) return;
    hideTip();
    selectSection(s.id, true);
    $("lightbox").scrollIntoView({ behavior: smooth, block: "start" });
  });
}

function renderRollLedger() {
  const t = status.totals;
  $("roll-ledger").replaceChildren(
    row("Text lines traced", fmt.format(t.lines), { ours: true }),
    row("Length of writing traced", `${t.line_length_m} m`, { ours: true }),
    row("Placed in 3D inside the scroll", `${fmt.format(t.points)} points`, { ours: true }),
    row("Agrees with human layer marks", t.human_checked ? `${t.human_agree} of ${t.human_checked}` : "Not checked", { ours: true, sub: "Not independent: their unrolling was built from these marks." }),
    t.ct_pairs
      ? row("X-ray model agrees with our turn counts", `${fmt.format(t.ct_agree)} of ${fmt.format(t.ct_pairs)}`, { ours: true,
          sub: status.ct_check ? `The same model agrees with ${status.ct_check.human.pct}% of human-labelled pairs. See the X-ray check below.` : null })
      : row("X-ray model agrees with our turn counts", "Not yet", { ours: true })
  );
}

/* ---------------- filmstrip ---------------- */

function renderFilmstrip() {
  $("filmstrip").replaceChildren(
    ...status.sections.map((s) => {
      const has = s.ours.lines > 0;
      const b = el("button", { type: "button", class: "frame", "aria-pressed": String(s.id === currentId),
        "aria-label": `Turns ${s.turns[0]} to ${s.turns[1]}: ${has ? `${s.ours.lines} text lines found by our tool` : "no text lines found"}` });
      const img = el("img", { alt: "", loading: "lazy" });
      if (s.images.thumb) img.src = `${s.images.thumb}?v=${encodeURIComponent(status.updated)}`;
      const circle = svgEl("svg", { class: "circle", viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" });
      circle.append(svgEl("ellipse", { cx: "50", cy: "50", rx: "48.5", ry: "47", "vector-effect": "non-scaling-stroke" }));
      b.append(
        el("span", { class: "frame-img" }, img),
        el("span", { class: "frame-label" },
          el("span", {}, `${s.turns[0]}–${s.turns[1]}`),
          el("span", { class: has ? "frame-count" : "frame-count none" }, has ? `${s.ours.lines} lines` : "no text")),
        circle
      );
      b.addEventListener("click", () => selectSection(s.id, true));
      return el("li", {}, b);
    })
  );
}

/* ---------------- a stretch on the lightbox ---------------- */

const EMPTY_RAW = "The raw X-ray for this stretch is still downloading. It appears here when it arrives.";
const EMPTY_INK = "The Vesuvius Challenge has not published a readable ink film for this stretch.";

function selectSection(id, userPicked) {
  currentId = id;
  const s = status.sections.find((x) => x.id === id);
  const idx = status.sections.indexOf(s);
  $("stretch-title").textContent = `Turns ${s.turns[0]} to ${s.turns[1]}`;
  const frames = document.querySelectorAll("#filmstrip .frame");
  frames.forEach((f, i) => f.setAttribute("aria-pressed", String(i === idx)));
  const li = frames[idx]?.parentElement;
  if (li && userPicked) {
    const strip = $("filmstrip");
    strip.scrollTo({ left: Math.max(0, li.offsetLeft - strip.clientWidth / 2 + li.clientWidth / 2), behavior: smooth });
  }
  renderTable();
  renderFindings(s);
  renderRoll();
  view.w = s.size ? s.size[0] : 0;
  view.h = s.size ? s.size[1] : 0;
  $("raw-tr").textContent = `Turns ${s.turns[0]} to ${s.turns[1]}`;
  $("ink-tr").textContent = s.ours.lines ? `${fmt.format(s.ours.lines)} text lines traced by our tool` : "";
  setImage($("img-raw"), $("empty-raw"), s.images.raw, EMPTY_RAW);
  setImage($("img-ink"), $("empty-ink"), s.images.ink, EMPTY_INK);
  $("mini-img").src = s.images.ink || s.images.raw || "";
  loadLines(s);
  layoutFrame(true);
}

function refreshImages(s) {
  if ((s.images.raw || "") !== ($("img-raw").dataset.src || "")) setImage($("img-raw"), $("empty-raw"), s.images.raw, EMPTY_RAW);
  if ((s.images.ink || "") !== ($("img-ink").dataset.src || "")) setImage($("img-ink"), $("empty-ink"), s.images.ink, EMPTY_INK);
  if ((s.images.lines || "") !== ($("lines-svg").dataset.src || "")) loadLines(s);
}

function setImage(img, empty, src, emptyMsg) {
  img.dataset.src = src || "";
  img.classList.remove("ready");
  if (src) {
    img.onload = () => img.classList.add("ready");
    img.src = `${src}?v=${encodeURIComponent(status.updated)}`;
    img.width = view.w;
    img.height = view.h;
    img.hidden = false;
    empty.hidden = true;
  } else {
    img.removeAttribute("src");
    img.hidden = true;
    empty.textContent = emptyMsg;
    empty.hidden = false;
  }
}

async function loadLines(s) {
  const svg = $("lines-svg");
  svg.dataset.src = s.images.lines || "";
  svg.replaceChildren();
  if (!s.images.lines) return;
  const key = s.images.lines + status.updated;
  let data = linesCache.get(key);
  if (!data) {
    try {
      data = await (await fetch(`${s.images.lines}?v=${encodeURIComponent(status.updated)}`)).json();
      linesCache.set(key, data);
    } catch {
      return;
    }
  }
  if (currentId !== s.id) return;
  svg.setAttribute("viewBox", `0 0 ${data.w} ${data.h}`);
  svg.setAttribute("width", data.w);
  svg.setAttribute("height", data.h);
  const frag = document.createDocumentFragment();
  for (const ln of data.lines) {
    const pts = ln.pts.map((p) => `${p[0]},${p[1]}`).join(" ");
    const halo = svgEl("polyline", { points: pts, class: "halo" });
    const vis = svgEl("polyline", { points: pts, class: "line" });
    const hit = svgEl("polyline", { points: pts, class: "hit" });
    hit.addEventListener("pointerenter", (e) => { vis.classList.add("hot"); showTip(e, `Text line ${ln.id}, about ${ln.len_cm} cm long`); });
    hit.addEventListener("pointermove", moveTip);
    hit.addEventListener("pointerleave", () => { vis.classList.remove("hot"); hideTip(); });
    frag.append(halo, vis, hit);
  }
  svg.append(frag);
  svg.classList.toggle("hidden", !$("show-lines").checked);
}

function showTip(e, text) { const t = $("line-tip"); t.textContent = text; t.hidden = false; moveTip(e); }
function moveTip(e) {
  const t = $("line-tip");
  const x = Math.min(e.clientX + 14, innerWidth - t.offsetWidth - 8);
  t.style.left = `${x}px`;
  t.style.top = `${e.clientY + 16}px`;
}
function hideTip() { $("line-tip").hidden = true; }

/* ---------------- printed reports ---------------- */

function row(label, value, { ours = false, sub = null } = {}) {
  const r = el("div", { class: "row" }, el("dt", {}, label), el("span", { class: "lead", "aria-hidden": "true" }),
    el("dd", { class: ours ? "ours" : "" }, value));
  if (sub) r.append(el("div", { class: "sub" }, sub));
  return r;
}

function renderFindings(s) {
  const o = s.ours;
  const rows = [
    row("Text lines traced", o.lines != null ? fmt.format(o.lines) : "Not yet", { ours: true, sub: o.pitch_mm ? `Lines sit about ${o.pitch_mm} mm apart on the papyrus.` : null }),
    row("Total length of those lines", o.line_length_m != null ? `${o.line_length_m} m` : "Not yet", { ours: true }),
    row("Placed in 3D inside the scroll", o.placed_3d ? `${fmt.format(o.points)} points` : "Not yet", {
      ours: true,
      sub: o.placed_3d ? `${o.strips} strips; ${o.wrap_strips ?? 0} of them wrap at least one full turn of the roll.` : "Each line gets mapped onto the 3D surface of the roll.",
    }),
    row("Agrees with human layer marks", o.human_check && o.human_check.checked ? `${o.human_check.agree} of ${o.human_check.checked}` : "Not checked", {
      ours: true,
      sub: o.human_check && o.human_check.checked ? "Not independent: their unrolling was built from these marks." : "Only possible where a line wraps a full turn.",
    }),
  ];
  if (o.ct_check) {
    const c = o.ct_check;
    rows.push(row("X-ray model agrees with our turn counts", `${c.agree} of ${c.pairs} (${Math.round(c.observed_pct)}%)`, { ours: true,
      sub: `Pairs of points a whole turn apart on ${c.lines} line${c.lines === 1 ? "" : "s"}.` +
        (c.row_twin ? ` From the same start points, the unrolling's own claims score ${c.row_twin.agree} of ${c.row_twin.pairs} (${Math.round(c.row_twin.pct)}%).` : "") }));
  } else {
    rows.push(row("X-ray model agrees with our turn counts", "Nothing to test", { ours: true,
      sub: "Only lines that run a full turn around the roll make a turn count, and none does in this stretch." }));
  }
  $("section-facts").replaceChildren(...rows);
}

/* ---------------- progress table ---------------- */

const COLS = ["Turns", "Their readable ink", "Raw X-ray", "Text lines we found", "Placed in 3D", "Agrees with human marks", "X-ray model agrees"];
function td(text, cls) { return el("td", cls ? { class: cls } : {}, text); }
function labelCells(tr) { [...tr.children].forEach((c, i) => c.setAttribute("data-label", COLS[i] || "")); return tr; }

function renderTable() {
  const maxLen = Math.max(0.001, ...status.sections.map((s) => s.ours.line_length_m || 0));
  $("progress-table").tBodies[0].replaceChildren(
    ...status.sections.map((s) => {
      const o = s.ours;
      const tr = el("tr", { tabindex: "0" });
      if (s.id === currentId) tr.className = "current";
      tr.addEventListener("click", () => {
        selectSection(s.id, true);
        $("lightbox").scrollIntoView({ behavior: smooth, block: "start" });
      });
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter") tr.click(); });
      let lines;
      if (o.lines > 0) {
        const bar = el("i");
        bar.style.setProperty("--w", `${Math.round((120 * (o.line_length_m || 0)) / maxLen)}px`);
        lines = el("td", { class: "ours" }, el("span", { class: "meter" }, `${fmt.format(o.lines)}`, bar, el("span", { class: "len" }, `${o.line_length_m} m`)));
      } else {
        lines = td("None found", "dim");
      }
      tr.append(
        td(`${s.turns[0]}–${s.turns[1]}`, "turns"),
        s.images.ink ? td("Published") : td("Not published", "dim"),
        s.images.raw ? td("Downloaded") : td("Downloading", "dim"),
        lines,
        o.placed_3d ? td(`${fmt.format(o.points)} points`, "ours") : td(o.lines ? "Not yet" : "Nothing to place", "dim"),
        o.human_check && o.human_check.checked ? td(`${o.human_check.agree} of ${o.human_check.checked}`, "ours") : td("Not checked", "dim"),
        o.ct_check ? td(`${o.ct_check.agree} of ${o.ct_check.pairs}`, "ours") : td(o.placed_3d ? "Nothing to test" : "Not yet", "dim")
      );
      return labelCells(tr);
    })
  );
  const t = status.totals;
  $("progress-table").tFoot.replaceChildren(
    labelCells(el("tr", {},
      td("All stretches", "turns"), td("", "blank"), td("", "blank"),
      td(`${fmt.format(t.lines)} lines, ${t.line_length_m} m`, "ours"),
      td(`${fmt.format(t.points)} points`, "ours"),
      td(t.human_checked ? `${t.human_agree} of ${t.human_checked}` : "None yet", "ours"),
      td(t.ct_pairs ? `${fmt.format(t.ct_agree)} of ${fmt.format(t.ct_pairs)}` : "Not yet", "ours")))
  );
  renderRollLedger();
}

/* ---------------- the X-ray check ---------------- */

const CARD_GROUPS = {
  "ours-agree": { label: "Our line: agrees", cls: "yes" },
  "ours-flagged": { label: "Our line: flagged for review", cls: "flag" },
  "ours-disagree": { label: "Our line: disagrees", cls: "no" },
  "human-agree": { label: "Human label: agrees", cls: "yes" },
  "human-disagree": { label: "Human label: disagrees", cls: "no" },
};

function renderCheck() {
  const c = status.ct_check;
  $("check").hidden = !c;
  if (!c) return;
  const bar = (label, who, pct, detail, cls) => {
    const fill = el("i");
    fill.style.setProperty("--p", `${pct}%`);
    return el("div", { class: `bar-row ${cls}`, role: "listitem" },
      el("div", { class: "bar-label" }, el("span", {}, label), el("span", { class: "who" }, who)),
      el("div", { class: "bar-value" }, `${pct.toFixed(1)}%`, el("small", {}, detail)),
      el("div", { class: "bar-track" }, fill));
  };
  const bars = [bar("Pairs labelled by people", "Vesuvius Challenge human marks", c.human.pct,
    `${fmt.format(c.human.agree)} of ${fmt.format(c.human.pairs)} pairs`, "vc")];
  const tw = c.twins || {};
  if (tw.random_twin) bars.push(bar("The unrolling's own claims, random places", "Vesuvius Challenge unrolling, same stretches", tw.random_twin.pct,
    `${fmt.format(tw.random_twin.agree)} of ${fmt.format(tw.random_twin.pairs)} pairs`, "fit"));
  if (tw.row_twin) bars.push(bar("The unrolling's own claims, from our points", "Same start points, following the unrolled surface", tw.row_twin.pct,
    `${fmt.format(tw.row_twin.agree)} of ${fmt.format(tw.row_twin.pairs)} pairs`, "fit"));
  bars.push(bar("Pairs on our text lines", "Made by us", c.ours.pct, `${fmt.format(c.ours.agree)} of ${fmt.format(c.ours.pairs)} pairs on ${c.ours.lines} lines`, "ours"));
  $("check-bars").replaceChildren(...bars);

  const k1 = c.human.by_k["1"];
  const flagged = c.cards.filter((x) => x.group === "ours-flagged").length;
  $("check-facts").replaceChildren(
    row("Model vs people, points one turn apart", k1 ? `${Math.round((100 * k1.agree) / k1.n)}%` : "-", { sub: "How often the model matches a human label when the two points are neighbouring layers." }),
    c.paired
      ? row("Our lines vs the unrolling, same start points", `${c.paired.line_pct.toFixed(1)}% vs ${c.paired.row_pct.toFixed(1)}%`, { ours: true,
          sub: "Same points, following the unrolled surface instead of our line. " +
            (c.paired.p >= 0.05
              ? `No significant difference (paired test, p = ${c.paired.p.toFixed(2)}): our lines are as consistent with the X-ray as the unrolling itself is there.`
              : `Our lines agree a little ${c.paired.line_pct < c.paired.row_pct ? "less" : "more"} often (paired test, p = ${c.paired.p.toFixed(2)}).`) +
            " Most misses are points in the gap between two layers or long slanted paths, where the model is unsure." })
      : row("Our lines, if they were as right as human labels", `about ${Math.round(c.ours.expected_pct)}%`, { ours: true }),
    row("Places flagged for an expert to look at", String(flagged), { ours: true,
      sub: "Both points on papyrus and the model off by exactly one turn. In folded or crushed papyrus, so not proven errors." })
  );

  const order = ["ours-agree", "ours-flagged", "ours-disagree", "human-agree", "human-disagree"];
  const cards = [...c.cards].sort((x, y) => order.indexOf(x.group) - order.indexOf(y.group));
  $("check-cards").replaceChildren(...cards.map((x) => {
    const g = CARD_GROUPS[x.group] || { label: x.group, cls: "" };
    const who = x.source === "ours" ? "Our text line" : "Human label";
    const est = x.estimate == null ? "no count" : x.estimate.toFixed(2);
    return el("figure", { class: "card" },
      el("a", { href: x.src, target: "_blank", rel: "noopener" }, el("img", { src: x.src, alt: `X-ray cut through two points ${x.k} turn${x.k === 1 ? "" : "s"} apart`, loading: "lazy" })),
      el("figcaption", {},
        el("span", { class: `verdict ${g.cls}` }, g.label),
        el("span", {}, `${who} says ${x.k} turn${x.k === 1 ? "" : "s"} apart. The model counts ${est}` +
          (x.estimate == null ? "." : `, which rounds to ${Math.round(x.estimate)}.`)),
        el("span", { class: "made" }, x.source === "ours" ? "Made by us, cut from the Vesuvius Challenge X-ray" : "Vesuvius Challenge label, cut from their X-ray by us")));
  }));
}

function renderCompare() {
  const gens = status.generations || [];
  $("gen-compare").hidden = gens.length < 2;
  if (gens.length < 2) return;
  const pct = (a, b) => (b ? `${Math.round((100 * a) / b)}%` : "-");
  const rows = [
    ["Text lines our tool traced", (g) => `${fmt.format(g.totals.lines)} (${g.totals.line_length_m} m)`],
    ["Points placed in 3D", (g) => fmt.format(g.totals.points)],
    ["X-ray model agrees with our turn counts", (g) => g.totals.ct_pairs ? `${pct(g.totals.ct_agree, g.totals.ct_pairs)} of ${fmt.format(g.totals.ct_pairs)}` : "Not checked yet"],
    ["X-ray model agrees with the unrolling's own turn counts, random places", (g) => {
      const r = g.ct_check && g.ct_check.twins && g.ct_check.twins.random_twin;
      return r ? `${Math.round(r.pct)}% of ${fmt.format(r.pairs)}` : "Not checked yet";
    }],
    ["Of our text on this unrolling, the share the other unrolling's surface also runs over (within 50 µm)", (g) => {
      const q = g.quality || {};
      return q.text_kept_by_other_pct != null ? `${q.text_kept_by_other_pct}% of ${fmt.format(q.text_compared_points)} points` : "Not compared yet";
    }],
    ["Surface where two turns pinch within 30 µm (over the height both cover)", (g) => {
      const q = g.quality || {};
      if (q.pinch_pct == null) return "Not checked yet";
      return `${q.pinch_pct}%` + (q.pinch_pct_all != null ? ` (${q.pinch_pct_all}% over its full height)` : "");
    }],
  ];
  const head = el("tr", {}, el("th", { scope: "col" }, ""), ...gens.map((g) => el("th", { scope: "col" }, g.label)));
  $("gen-table").replaceChildren(el("thead", {}, head), el("tbody", {}, ...rows.map(([label, f]) =>
    el("tr", {}, el("th", { scope: "row" }, label), ...gens.map((g) => el("td", { class: "ours" }, f(g)))))));
}

/* ---------------- context and log ---------------- */

function renderContext() {
  const c = status.challenge;
  $("challenge-facts").replaceChildren(
    row("Scrolls and fragments X-rayed", fmt.format(c.scanned)),
    row("Where ink has been found", `${c.with_ink} of ${c.scanned}`, { sub: `${c.scanned - c.with_ink} show no readable text yet.` }),
    row("Read from start to end", String(c.fully_read), { sub: c.fully_read_name }),
    row("Titles found", String(c.titles_found)),
    row("Scrolls in the $1M Grand Prize", String(c.grand_prize_scrolls), { sub: `Deadline ${c.grand_prize_deadline}.` })
  );
  $("challenge-source").textContent = `Source: ${c.source}.`;
  const sc = status.scroll;
  $("scroll-facts").replaceChildren(
    row("Turns in the roll", String(sc.turns), { sub: "Unrolled stretches are published from turn 10 to 129." }),
    row("X-ray scans", String(sc.scans), { sub: sc.scan_note + "." }),
    row("Hand-checked surface pieces", fmt.format(sc.human_marks.checked_patches), { sub: `${fmt.format(sc.human_marks.unchecked_patches)} more are not yet checked.` }),
    row("Human layer marks", fmt.format(sc.human_marks.layer_points), { sub: "Points people placed to say which turn is which." }),
    row("Title and author", sc.title_known ? "Known" : "Still unknown", { sub: sc.title_known ? null : "A $50,000 prize is open for finding the title." })
  );
  $("scroll-source").textContent = `Source: ${sc.source}.`;
}

function renderLog() {
  const items = [...status.log].reverse();
  $("log").replaceChildren(
    ...(items.length ? items : [{ time: null, text: "Nothing logged yet." }]).map((e) => {
      const li = el("li");
      if (e.time) {
        const d = new Date(e.time);
        li.append(el("time", { datetime: e.time },
          `${d.toLocaleDateString([], { day: "numeric", month: "short" })}, ${d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`));
      } else {
        li.append(el("span"));
      }
      li.append(el("span", {}, e.text));
      return li;
    })
  );
}

/* ---------------- viewer: shared pan and zoom ---------------- */

const bands = [$("band-raw"), $("band-ink")];
const stages = bands.map((b) => b.querySelector(".stage"));

function frameWidth() { return bands[0].clientWidth; }

function isNarrow() { return frameWidth() < 700; }

function layoutFrame(refit) {
  const W = frameWidth();
  let H;
  if (isNarrow()) {
    H = Math.round(Math.min(340, Math.max(210, innerHeight * 0.34)));
  } else {
    const maxH = Math.max(220, Math.round(innerHeight * 0.42));
    const natural = view.w ? W * (view.h / view.w) : 320;
    H = Math.round(Math.min(maxH, Math.max(150, natural)));
  }
  view.bandH = H;
  for (const b of bands) b.style.setProperty("--band-h", `${H}px`);
  const oldFit = view.fit;
  view.fit = view.w ? Math.min(W / view.w, H / view.h) : 1;        // whole stretch visible
  view.home = view.w && isNarrow() ? H / view.h : view.fit;          // phones open filled to height
  view.s = refit ? view.home : view.fit * (view.s / oldFit);
  if (refit) view.tx = 0;
  apply();
}

function clampView() {
  const W = frameWidth();
  const iw = view.w * view.s;
  const ih = view.h * view.s;
  view.tx = iw <= W ? (W - iw) / 2 : Math.min(0, Math.max(W - iw, view.tx));
  view.ty = ih <= view.bandH ? (view.bandH - ih) / 2 : Math.min(0, Math.max(view.bandH - ih, view.ty));
}

function apply() {
  clampView();
  const t = `translate(${view.tx}px, ${view.ty}px) scale(${view.s})`;
  for (const st of stages) st.style.transform = t;
  if (!view.w) { $("raw-br").textContent = ""; return; }
  const W = frameWidth();
  const a = Math.max(0, -view.tx / (view.w * view.s));
  const b = Math.min(1, (W - view.tx) / (view.w * view.s));
  const zoom = Math.round((view.s / view.fit) * 100);
  $("raw-br").textContent = zoom <= 101 ? "Whole stretch" : `${Math.round(a * 100)}% to ${Math.round(b * 100)}% of the stretch`;
  const mini = $("minimap");
  const zoomed = view.s > view.fit * 1.03;
  mini.hidden = !zoomed || !$("mini-img").getAttribute("src");
  if (zoomed) {
    const top = Math.max(0, -view.ty / (view.h * view.s));
    const bot = Math.min(1, (view.bandH - view.ty) / (view.h * view.s));
    const win = $("mini-window");
    win.style.left = `${a * 100}%`;
    win.style.width = `${(b - a) * 100}%`;
    win.style.top = `${top * 100}%`;
    win.style.height = `${(bot - top) * 100}%`;
  }
}

function zoomAt(factor, cx, cy) {
  const s2 = Math.min(view.fit * 14, Math.max(view.fit, view.s * factor));
  const k = s2 / view.s;
  view.tx = cx - (cx - view.tx) * k;
  view.ty = cy - (cy - view.ty) * k;
  view.s = s2;
  apply();
}

function centreOn(fx, fy) {
  view.tx = frameWidth() / 2 - fx * view.w * view.s;
  view.ty = view.bandH / 2 - fy * view.h * view.s;
  apply();
}

for (const band of bands) {
  let drag = null;
  let pinch = null;
  let lastTap = null;
  const touches = new Map();
  const local = (e) => { const r = band.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  band.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".minimap")) return;
    hideTip();
    if (e.pointerType === "touch") {
      touches.set(e.pointerId, local(e));
      if (touches.size === 2) {
        const [p, q] = [...touches.values()];
        pinch = { d: Math.hypot(p.x - q.x, p.y - q.y) || 1, s: view.s, tx: view.tx, ty: view.ty, mx: (p.x + q.x) / 2, my: (p.y + q.y) / 2 };
        drag = null;
        return;
      }
      const now = performance.now();
      const pt = local(e);
      if (lastTap && now - lastTap.t < 320 && Math.hypot(pt.x - lastTap.x, pt.y - lastTap.y) < 30) {
        zoomAt(2, pt.x, pt.y);
        lastTap = null;
        return;
      }
      lastTap = { t: now, ...pt };
    }
    drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty };
    band.setPointerCapture(e.pointerId);
    band.classList.add("dragging");
  });
  band.addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch" && touches.has(e.pointerId)) touches.set(e.pointerId, local(e));
    if (pinch && touches.size >= 2) {
      const [p, q] = [...touches.values()];
      const d = Math.hypot(p.x - q.x, p.y - q.y) || 1;
      view.s = pinch.s; view.tx = pinch.tx; view.ty = pinch.ty;
      zoomAt(d / pinch.d, pinch.mx, pinch.my);
      return;
    }
    if (!drag) return;
    view.tx = drag.tx + (e.clientX - drag.x);
    view.ty = drag.ty + (e.clientY - drag.y);
    apply();
  });
  const end = (e) => {
    touches.delete(e.pointerId);
    if (touches.size < 2) pinch = null;
    drag = null;
    band.classList.remove("dragging");
  };
  band.addEventListener("pointerup", end);
  band.addEventListener("pointercancel", end);
  band.addEventListener("wheel", (e) => {
    const r = band.getBoundingClientRect();
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      zoomAt(Math.exp(-e.deltaY * 0.01), e.clientX - r.left, e.clientY - r.top);
      return;
    }
    const sideways = Math.abs(e.deltaX) > Math.abs(e.deltaY);
    if (!sideways && !e.shiftKey) return; // up and down scrolling belongs to the page
    e.preventDefault();
    view.tx -= sideways ? e.deltaX : e.deltaY;
    apply();
  }, { passive: false });
  band.addEventListener("dblclick", (e) => {
    if (e.target.closest(".minimap")) return;
    const r = band.getBoundingClientRect();
    zoomAt(2, e.clientX - r.left, e.clientY - r.top);
  });
  band.addEventListener("keydown", (e) => {
    const W = frameWidth();
    const H = view.bandH;
    const keys = {
      ArrowLeft: () => { view.tx += W * 0.25; apply(); },
      ArrowRight: () => { view.tx -= W * 0.25; apply(); },
      ArrowUp: () => { view.ty += H * 0.25; apply(); },
      ArrowDown: () => { view.ty -= H * 0.25; apply(); },
      "+": () => zoomAt(1.5, W / 2, H / 2),
      "=": () => zoomAt(1.5, W / 2, H / 2),
      "-": () => zoomAt(1 / 1.5, W / 2, H / 2),
      "0": () => { view.s = view.fit; apply(); },
    };
    // (keys only matter with a keyboard)
    if (keys[e.key]) { e.preventDefault(); keys[e.key](); }
  });
}

{
  const mini = $("minimap");
  let down = false;
  const go = (e) => {
    const r = mini.getBoundingClientRect();
    centreOn(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)));
  };
  mini.addEventListener("pointerdown", (e) => { down = true; mini.setPointerCapture(e.pointerId); go(e); e.stopPropagation(); });
  mini.addEventListener("pointermove", (e) => { if (down) go(e); });
  mini.addEventListener("pointerup", () => { down = false; });
}

$("zoom-in").addEventListener("click", () => zoomAt(1.6, frameWidth() / 2, view.bandH / 2));
$("zoom-out").addEventListener("click", () => zoomAt(1 / 1.6, frameWidth() / 2, view.bandH / 2));
$("zoom-fit").addEventListener("click", () => { view.s = view.fit; apply(); });
$("show-lines").addEventListener("change", (e) => {
  $("lines-svg").classList.toggle("hidden", !e.target.checked);
  $("ink-tr").hidden = !e.target.checked;
});
new ResizeObserver(() => layoutFrame(false)).observe(bands[0]);

/* ---------------- top bar: current section ---------------- */
{
  const links = new Map([...document.querySelectorAll(".bar-links a")].map((a) => [a.getAttribute("href").slice(1), a]));
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      for (const [id, a] of links) a.setAttribute("aria-current", String(id === en.target.id));
    }
  }, { rootMargin: "-40% 0px -55% 0px" });
  for (const id of links.keys()) { const sec = $(id); if (sec) io.observe(sec); }
}

/* ---------------- appearance ---------------- */
{
  const saved = (() => { try { return localStorage.getItem("theme"); } catch { return null; } })();
  const current = saved === "light" || saved === "dark" ? saved : "system";
  for (const r of document.querySelectorAll('.dimmer input[name="theme"]')) {
    r.checked = r.value === current;
    r.addEventListener("change", () => {
      if (r.value === "system") delete document.documentElement.dataset.theme;
      else document.documentElement.dataset.theme = r.value;
      try { localStorage.setItem("theme", r.value); localStorage.removeItem("lightbox"); } catch { /* private mode */ }
    });
  }
}

renderHeroMarks();
load();
if (LOCAL) setInterval(load, POLL_MS);
