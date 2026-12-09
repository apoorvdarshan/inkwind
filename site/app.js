"use strict";

const POLL_MS = 20000;
const SVG_NS = "http://www.w3.org/2000/svg";
const fmt = new Intl.NumberFormat("en-GB");
const $ = (id) => document.getElementById(id);
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

let status = null;
let currentId = null;
const view = { s: 1, tx: 0, ty: 0, w: 0, h: 0, fit: 1, bandH: 320 };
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
    if (changed) render();
  } catch (err) {
    $("summary").textContent = `Could not read progress (${err.message}). Start the local server and reload.`;
  }
}

function render() {
  renderSummary();
  renderContact();
  renderTable();
  renderContext();
  renderLog();
  const keep = currentId && status.sections.find((s) => s.id === currentId);
  if (keep) {
    renderFindings(keep);
    refreshImages(keep);
  } else {
    const first = status.sections.find((s) => s.images.ink) || status.sections[0];
    if (first) selectSection(first.id);
  }
}

function renderSummary() {
  const t = status.totals;
  $("summary").replaceChildren(
    "So far our tool has traced ", el("b", {}, fmt.format(t.lines)), " lines of this text, ",
    el("b", {}, `${t.line_length_m} m`), " of writing in all, and placed ", el("b", {}, fmt.format(t.points)),
    " points of them in 3D inside the scroll. ",
    t.proven_independently ? el("b", {}, `${fmt.format(t.proven_independently)} independently proven.`)
      : "None of it is independently proven yet."
  );
  const u = new Date(status.updated);
  $("updated").textContent =
    `Updated ${u.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} on ` +
    `${u.toLocaleDateString([], { day: "numeric", month: "long" })}. The page refreshes itself every 20 seconds.`;
}

/* our real traced lines on the opening film, drawn like china marker */
async function renderHeroMarks() {
  try {
    const d = await (await fetch("data/hero-lines.json", { cache: "no-store" })).json();
    const svg = $("hero-marks");
    svg.setAttribute("viewBox", `0 0 ${d.w} ${d.h}`);
    svg.setAttribute("preserveAspectRatio", "none");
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

/* ---------------- contact sheet ---------------- */

function renderContact() {
  $("contact").replaceChildren(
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
      b.addEventListener("click", () => {
        selectSection(s.id);
        $("stretch-title").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
      });
      return el("li", {}, b);
    })
  );
}

/* ---------------- section on the lightbox ---------------- */

const EMPTY_RAW = "The raw X-ray for this stretch is still downloading. It appears here when it arrives.";
const EMPTY_INK = "The Vesuvius Challenge has not published a readable ink film for this stretch.";

function selectSection(id) {
  currentId = id;
  const s = status.sections.find((x) => x.id === id);
  $("stretch-title").textContent = `Turns ${s.turns[0]} to ${s.turns[1]}`;
  for (const f of document.querySelectorAll("#contact .frame")) f.setAttribute("aria-pressed", "false");
  document.querySelectorAll("#contact .frame")[status.sections.indexOf(s)]?.setAttribute("aria-pressed", "true");
  renderTable();
  renderFindings(s);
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
function moveTip(e) { const t = $("line-tip"); t.style.left = `${e.clientX + 14}px`; t.style.top = `${e.clientY + 16}px`; }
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
    rows.push(row("Independent check", "Not trustworthy yet", { ours: true,
      sub: `First try: ${c.one_turn.as_expected} of ${c.one_turn.conclusive} passed, but the test passed only ${c.control_two_turns.as_expected} of ${c.control_two_turns.conclusive} of its own control cases.` }));
  } else {
    rows.push(row("Independent check", "Not yet", { ours: true, sub: "Needs a check that uses neither their unrolling nor human marks." }));
  }
  $("section-facts").replaceChildren(...rows);
}

/* ---------------- worksheet ---------------- */

function td(text, cls) { return el("td", cls ? { class: cls } : {}, text); }

function renderTable() {
  const maxLen = Math.max(0.001, ...status.sections.map((s) => s.ours.line_length_m || 0));
  $("progress-table").tBodies[0].replaceChildren(
    ...status.sections.map((s) => {
      const o = s.ours;
      const tr = el("tr", { tabindex: "0" });
      if (s.id === currentId) tr.className = "current";
      tr.addEventListener("click", () => {
        selectSection(s.id);
        $("stretch-title").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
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
        o.ct_check ? td("Not trustworthy yet", "dim") : td("Not yet", "dim")
      );
      return tr;
    })
  );
  const t = status.totals;
  $("progress-table").tFoot.replaceChildren(
    el("tr", {},
      td("All", "turns"), td(""), td(""),
      td(`${fmt.format(t.lines)} lines, ${t.line_length_m} m`, "ours"),
      td(`${fmt.format(t.points)} points`, "ours"),
      td(t.human_checked ? `${t.human_agree} of ${t.human_checked}` : "None yet", "ours"),
      td(`${t.proven_independently} proven`, "ours"))
  );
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

function layoutFrame(refit) {
  const W = frameWidth();
  const maxH = Math.max(220, Math.round(innerHeight * 0.44));
  const natural = view.w ? W * (view.h / view.w) : 320;
  view.bandH = Math.round(Math.min(maxH, Math.max(150, natural)));
  for (const b of bands) b.style.setProperty("--band-h", `${view.bandH}px`);
  const oldFit = view.fit;
  view.fit = view.w ? Math.min(W / view.w, view.bandH / view.h) : 1;
  view.s = refit ? view.fit : view.fit * (view.s / oldFit);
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
  $("raw-br").textContent = zoom <= 101 ? "Whole stretch" : `${Math.round(a * 100)}% to ${Math.round(b * 100)}% of the stretch, ${zoom}%`;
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
  band.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".minimap")) return;
    drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty };
    band.setPointerCapture(e.pointerId);
    band.classList.add("dragging");
    hideTip();
  });
  band.addEventListener("pointermove", (e) => {
    if (!drag) return;
    view.tx = drag.tx + (e.clientX - drag.x);
    view.ty = drag.ty + (e.clientY - drag.y);
    apply();
  });
  const end = () => { drag = null; band.classList.remove("dragging"); };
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

/* the lightbox dimmer, remembered between visits */
for (const r of document.querySelectorAll('.dimmer input')) {
  r.checked = r.value === (document.documentElement.dataset.light || "dim");
  r.addEventListener("change", () => {
    document.documentElement.dataset.light = r.value;
    try { localStorage.setItem("lightbox", r.value); } catch { /* private mode */ }
  });
}

renderHeroMarks();
load();
setInterval(load, POLL_MS);
