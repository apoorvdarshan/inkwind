"use strict";

const POLL_MS = 20000;
const SVG_NS = "http://www.w3.org/2000/svg";
const fmt = new Intl.NumberFormat("en-GB");
const $ = (id) => document.getElementById(id);
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

let status = null;
let currentId = null;
const view = { s: 1, tx: 0, ty: 0, w: 0, h: 0, fit: 1, bandH: 300 };
const linesCache = new Map();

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
  renderRibbon();
  renderTable();
  renderChallenge();
  renderLog();
  const keep = currentId && status.sections.find((s) => s.id === currentId);
  if (keep) {
    renderSectionFacts(keep);
    refreshImages(keep);
  } else {
    const first = status.sections.find((s) => s.images.ink) || status.sections[0];
    if (first) selectSection(first.id);
  }
}

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k === "style") n.style.cssText = v;
    else n.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) n.append(k);
  return n;
}

function renderSummary() {
  const t = status.totals;
  const proven = t.proven_independently;
  $("summary").replaceChildren(
    "Our tool has traced ", el("strong", {}, fmt.format(t.lines)), " lines of this text, about ",
    el("strong", {}, `${t.line_length_m} m`), " in all, and placed ", el("strong", {}, fmt.format(t.points)),
    " points of them in 3D inside the scroll. ",
    el("strong", {}, proven ? `${fmt.format(proven)} independently proven so far.` : "None is independently proven yet.")
  );
  const u = new Date(status.updated);
  $("updated").textContent =
    `Updated ${u.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} on ` +
    `${u.toLocaleDateString([], { day: "numeric", month: "long" })}. The page refreshes itself every 20 seconds.`;
}

/* ---------------- ribbon ---------------- */

function renderRibbon() {
  const secs = status.sections;
  const widths = secs.map((s) => (s.size ? s.size[0] : 4000));
  const total = widths.reduce((a, b) => a + b, 0);
  const dens = secs.map((s, i) => (s.ours.line_length_m || 0) / widths[i]);
  const maxD = Math.max(1e-9, ...dens);
  $("ribbon").replaceChildren(
    ...secs.map((s, i) => {
      const b = el("button", { type: "button", "aria-pressed": String(s.id === currentId) });
      b.style.setProperty("--grow", widths[i]);
      b.style.setProperty("--density", (0.1 + 0.75 * (dens[i] / maxD)).toFixed(3));
      if (!s.ours.lines) {
        b.style.setProperty("--density", "0");
        b.append(el("span", { class: "none" }));
      }
      const label = s.ours.lines
        ? `Turns ${s.turns[0]} to ${s.turns[1]}: ${fmt.format(s.ours.lines)} text lines found`
        : `Turns ${s.turns[0]} to ${s.turns[1]}: no text lines found`;
      b.title = label;
      b.setAttribute("aria-label", label);
      b.addEventListener("click", () => selectSection(s.id));
      return b;
    })
  );
  // scale: turn numbers at the start of every few stretches, true to position
  const ticks = [];
  let acc = 0;
  secs.forEach((s, i) => {
    if (i % 4 === 0) ticks.push([acc / total, String(s.turns[0])]);
    acc += widths[i];
  });
  ticks.push([1, String(secs[secs.length - 1].turns[1])]);
  $("ribbon-scale").replaceChildren(
    ...ticks.map(([f, txt]) => el("span", { style: `left:${(f * 100).toFixed(2)}%` }, txt))
  );
}

/* ---------------- section ---------------- */

const EMPTY_RAW = "The raw X-ray image for this stretch is still downloading. It appears here when it arrives.";
const EMPTY_INK = "The Vesuvius Challenge has not published a readable ink image for this stretch.";

function selectSection(id) {
  currentId = id;
  const s = status.sections.find((x) => x.id === id);
  $("stretch-title").textContent = `Turns ${s.turns[0]} to ${s.turns[1]}`;
  for (const b of $("ribbon").children) b.setAttribute("aria-pressed", "false");
  const idx = status.sections.indexOf(s);
  $("ribbon").children[idx]?.setAttribute("aria-pressed", "true");
  renderTable();
  renderSectionFacts(s);
  view.w = s.size ? s.size[0] : 0;
  view.h = s.size ? s.size[1] : 0;
  setImage($("img-raw"), $("empty-raw"), s.images.raw, EMPTY_RAW);
  setImage($("img-ink"), $("empty-ink"), s.images.ink, EMPTY_INK);
  const mini = $("mini-img");
  mini.src = s.images.ink || s.images.raw || "";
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
  $("lines-label").hidden = !s.images.lines;
  if (!s.images.lines) return;
  let data = linesCache.get(s.images.lines + status.updated);
  if (!data) {
    try {
      const res = await fetch(`${s.images.lines}?v=${encodeURIComponent(status.updated)}`);
      data = await res.json();
      linesCache.set(s.images.lines + status.updated, data);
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
    const halo = document.createElementNS(SVG_NS, "polyline");
    halo.setAttribute("points", pts);
    halo.setAttribute("class", "halo");
    const vis = document.createElementNS(SVG_NS, "polyline");
    vis.setAttribute("points", pts);
    vis.setAttribute("class", "line");
    const hit = document.createElementNS(SVG_NS, "polyline");
    hit.setAttribute("points", pts);
    hit.setAttribute("class", "hit");
    hit.addEventListener("pointerenter", (e) => {
      vis.classList.add("hot");
      showTip(e, `Text line ${ln.id}, about ${ln.len_cm} cm long. Found by our tool.`);
    });
    hit.addEventListener("pointermove", (e) => moveTip(e));
    hit.addEventListener("pointerleave", () => { vis.classList.remove("hot"); hideTip(); });
    frag.append(halo, vis, hit);
  }
  svg.append(frag);
  svg.classList.toggle("hidden", !$("show-lines").checked);
}

function showTip(e, text) { const t = $("line-tip"); t.textContent = text; t.hidden = false; moveTip(e); }
function moveTip(e) { const t = $("line-tip"); t.style.left = `${e.clientX + 14}px`; t.style.top = `${e.clientY + 16}px`; }
function hideTip() { $("line-tip").hidden = true; }

function fact(label, value, note, who) {
  const dt = el("dt", {}, label);
  if (who) dt.append(el("span", { class: `tag tag-${who}`, "aria-label": who === "ours" ? "made by us" : who === "raw" ? "raw scan data" : "made by the Vesuvius Challenge" }));
  const dd = el("dd", {}, value);
  if (note) dd.append(el("small", {}, note));
  return el("div", {}, dt, dd);
}

function renderSectionFacts(s) {
  const o = s.ours;
  const rows = [
    fact("Text lines our tool found", o.lines != null ? fmt.format(o.lines) : "Not yet", o.pitch_mm ? `Lines sit about ${o.pitch_mm} mm apart` : null, "ours"),
    fact("Total length of those lines", o.line_length_m != null ? `${o.line_length_m} m` : "Not yet", null, "ours"),
    fact("Placed in 3D inside the scroll",
      o.placed_3d ? `${fmt.format(o.points)} points` : "Not yet",
      o.placed_3d ? `${o.strips} strips${o.wrap_strips != null ? `, ${o.wrap_strips} wrap at least one full turn` : ""}` : "Each line gets mapped onto the 3D surface of the roll",
      "ours"),
    fact("Agrees with human layer marks",
      o.human_check && o.human_check.checked ? `${o.human_check.agree} of ${o.human_check.checked}` : "Not checked",
      o.human_check && o.human_check.checked ? "Not independent: their unrolling was built from these marks"
        : "Only possible where a line wraps a full turn", "ours"),
  ];
  let ind = "Not yet";
  let indNote = "Needs a check that uses neither their unrolling nor human marks";
  if (o.ct_check) {
    const c = o.ct_check;
    ind = "Not trustworthy yet";
    indNote = `First try: ${c.one_turn.as_expected} of ${c.one_turn.conclusive} passed, but the test passed only ` +
      `${c.control_two_turns.as_expected} of ${c.control_two_turns.conclusive} of its own control cases`;
  }
  rows.push(fact("Independent check", ind, indNote, "ours"));
  $("section-facts").replaceChildren(...rows);
}

/* ---------------- table ---------------- */

function stCell(text, cls) {
  return el("td", {}, el("span", { class: `st ${cls}` }, text));
}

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
      const meter = el("td");
      if (o.lines != null && o.lines > 0) {
        const i = el("i");
        i.style.setProperty("--w", `${(100 * (o.line_length_m || 0)) / maxLen}%`);
        meter.append(el("span", { class: "meter" }, el("b", {}, fmt.format(o.lines)), i, el("span", {}, `${o.line_length_m} m`)));
      } else {
        meter.append(el("span", { class: "st none" }, "None found"));
      }
      tr.append(
        el("td", { class: "turns" }, `${s.turns[0]}–${s.turns[1]}`),
        s.images.ink ? stCell("Published", "vc") : stCell("Not published", "none"),
        s.images.raw ? stCell("Downloaded", "raw") : stCell("Downloading", "none"),
        meter,
        o.placed_3d ? stCell(`${fmt.format(o.points)} points`, "ours") : stCell(o.lines ? "Not yet" : "Nothing to place", "none"),
        o.human_check && o.human_check.checked ? stCell(`${o.human_check.agree} of ${o.human_check.checked}`, "ours") : stCell("Not checked", "none"),
        o.ct_check ? stCell("Not trustworthy yet", "none") : stCell("Not yet", "none")
      );
      return tr;
    })
  );
  const t = status.totals;
  $("progress-table").tFoot.replaceChildren(
    el("tr", {},
      el("td", { class: "turns" }, "All"),
      el("td"),
      el("td"),
      el("td", {}, `${fmt.format(t.lines)} lines in ${t.sections_with_lines} stretches, ${t.line_length_m} m`),
      el("td", {}, `${fmt.format(t.points)} points in ${t.sections_placed_3d} stretches`),
      el("td", {}, t.human_checked ? `${t.human_agree} of ${t.human_checked}` : "None yet"),
      el("td", {}, `${t.proven_independently} proven`))
  );
}

/* ---------------- challenge, scroll, log ---------------- */

function renderChallenge() {
  const c = status.challenge;
  $("challenge-facts").replaceChildren(
    fact("Scrolls and fragments X-rayed", fmt.format(c.scanned), null, "vc"),
    fact("Where ink has been found", `${c.with_ink} of ${c.scanned}`, `${c.scanned - c.with_ink} show no readable text yet`, "vc"),
    fact("Read from start to end", String(c.fully_read), c.fully_read_name, "vc"),
    fact("Titles found", String(c.titles_found), null, "vc"),
    fact("Scrolls in the $1M Grand Prize", String(c.grand_prize_scrolls), `Deadline ${c.grand_prize_deadline}`, "vc")
  );
  $("challenge-source").textContent = `Source: ${c.source}.`;
  const sc = status.scroll;
  $("scroll-facts").replaceChildren(
    fact("Turns in the roll", String(sc.turns), "Unrolled stretches published from turn 10 to 129", "vc"),
    fact("X-ray scans", String(sc.scans), sc.scan_note, "raw"),
    fact("Hand-checked surface pieces", fmt.format(sc.human_marks.checked_patches), `${fmt.format(sc.human_marks.unchecked_patches)} more not yet checked`, "vc"),
    fact("Human layer marks", fmt.format(sc.human_marks.layer_points), "Points people placed to say which turn is which", "vc"),
    fact("Title and author", sc.title_known ? "Known" : "Still unknown", sc.title_known ? null : "A $50,000 prize is open for finding the title", "vc")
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

function frameWidth() { return $("frame").clientWidth; }

function layoutFrame(refit) {
  const W = frameWidth();
  const maxH = Math.max(220, Math.round(innerHeight * 0.46));
  const natural = view.w ? W * (view.h / view.w) : 300;
  view.bandH = Math.round(Math.min(maxH, Math.max(150, natural)));
  for (const b of bands) b.style.setProperty("--band-h", `${view.bandH}px`);
  const oldFit = view.fit;
  view.fit = view.w ? Math.min(W / view.w, view.bandH / view.h) : 1;
  if (refit) {
    view.s = view.fit;
  } else {
    view.s = view.fit * (view.s / oldFit);
  }
  apply();
}

function clampView() {
  const W = frameWidth();
  const H = view.bandH;
  const iw = view.w * view.s;
  const ih = view.h * view.s;
  view.tx = iw <= W ? (W - iw) / 2 : Math.min(0, Math.max(W - iw, view.tx));
  view.ty = ih <= H ? (H - ih) / 2 : Math.min(0, Math.max(H - ih, view.ty));
}

function apply() {
  clampView();
  const t = `translate(${view.tx}px, ${view.ty}px) scale(${view.s})`;
  for (const st of stages) st.style.transform = t;
  const W = frameWidth();
  if (!view.w) { $("where").textContent = ""; return; }
  const a = Math.max(0, -view.tx / (view.w * view.s));
  const b = Math.min(1, (W - view.tx) / (view.w * view.s));
  const zoom = Math.round((view.s / view.fit) * 100);
  $("where").textContent = zoom <= 101
    ? "Whole stretch shown"
    : `Showing ${Math.round(a * 100)}% to ${Math.round(b * 100)}% of this stretch at ${zoom}% zoom`;
  // minimap: only useful once zoomed in
  const mini = $("minimap");
  const zoomed = view.s > view.fit * 1.03;
  mini.hidden = !zoomed || !mini.querySelector("img").getAttribute("src");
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
  const W = frameWidth();
  view.tx = W / 2 - fx * view.w * view.s;
  view.ty = view.bandH / 2 - fy * view.h * view.s;
  apply();
}

for (const band of bands) {
  let drag = null;
  band.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".minimap")) return;
    drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty, moved: false };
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
  mini.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); view.s = view.fit; apply(); } });
}

$("zoom-in").addEventListener("click", () => zoomAt(1.6, frameWidth() / 2, view.bandH / 2));
$("zoom-out").addEventListener("click", () => zoomAt(1 / 1.6, frameWidth() / 2, view.bandH / 2));
$("zoom-fit").addEventListener("click", () => { view.s = view.fit; apply(); });
$("show-lines").addEventListener("change", (e) => {
  $("lines-svg").classList.toggle("hidden", !e.target.checked);
  $("lines-label").hidden = !e.target.checked;
});
new ResizeObserver(() => layoutFrame(false)).observe($("frame"));
window.addEventListener("resize", () => layoutFrame(false));

load();
setInterval(load, POLL_MS);
