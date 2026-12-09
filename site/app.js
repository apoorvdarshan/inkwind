"use strict";

const POLL_MS = 20000;
const fmt = new Intl.NumberFormat("en-GB");
const $ = (id) => document.getElementById(id);

let status = null;
let currentId = null;
let view = { s: 1, tx: 0, ty: 0, w: 0, h: 0, fit: 1 };

/* ---------- data ---------- */

async function load() {
  try {
    const res = await fetch(`data/status.json?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`status.json returned ${res.status}`);
    const next = await res.json();
    const changed = !status || next.updated !== status.updated;
    status = next;
    if (changed) render();
  } catch (err) {
    $("updated").textContent = `Could not read progress (${err.message}). Is the local server running?`;
  }
}

function render() {
  const t = new Date(status.updated);
  $("updated").textContent =
    `Updated ${t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} on ` +
    `${t.toLocaleDateString([], { day: "numeric", month: "long" })}. This page refreshes itself while work runs.`;
  renderStrip();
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

/* ---------- strip ---------- */

function renderStrip() {
  const strip = $("strip");
  const maxDensity = Math.max(
    0.001,
    ...status.sections.map((s) => (s.ours.line_length_m || 0) / ((s.size && s.size[0]) || 1))
  );
  strip.replaceChildren(
    ...status.sections.map((s) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = `${s.turns[0]}–${s.turns[1]}`;
      b.style.setProperty("--grow", s.size ? s.size[0] : 1);
      const density = (s.ours.line_length_m || 0) / ((s.size && s.size[0]) || 1);
      const bar = document.createElement("span");
      bar.className = "bar";
      bar.style.setProperty("--fill", (density / maxDensity).toFixed(3));
      b.append(bar);
      b.setAttribute("aria-pressed", String(s.id === currentId));
      b.title = s.ours.lines
        ? `Turns ${s.turns[0]} to ${s.turns[1]}: ${s.ours.lines} text lines found`
        : `Turns ${s.turns[0]} to ${s.turns[1]}: no text lines found yet`;
      b.addEventListener("click", () => selectSection(s.id));
      return b;
    })
  );
}

/* ---------- section ---------- */

function selectSection(id) {
  currentId = id;
  const s = status.sections.find((x) => x.id === id);
  renderStrip();
  renderTable();
  renderSectionFacts(s);
  view.w = s.size ? s.size[0] : 0;
  view.h = s.size ? s.size[1] : 0;
  setImage($("img-raw"), $("empty-raw"), s.images.raw, "The raw X-ray image for this stretch is still downloading. It appears here when it arrives.");
  setImage($("img-ink"), $("empty-ink"), s.images.ink, "The Vesuvius Challenge has not published a readable ink image for this stretch.");
  setImage($("img-lines"), null, s.images.lines, null);
  fitView();
}

function refreshImages(s) {
  // images can appear while the page is open (downloads, new results)
  for (const [img, empty, src, msg] of [
    [$("img-raw"), $("empty-raw"), s.images.raw, "The raw X-ray image for this stretch is still downloading. It appears here when it arrives."],
    [$("img-ink"), $("empty-ink"), s.images.ink, "The Vesuvius Challenge has not published a readable ink image for this stretch."],
    [$("img-lines"), null, s.images.lines, null],
  ]) {
    if ((src || "") !== (img.dataset.src || "")) setImage(img, empty, src, msg);
  }
}

function setImage(img, empty, src, emptyMsg) {
  img.dataset.src = src || "";
  if (src) {
    img.src = `${src}?v=${encodeURIComponent(status.updated)}`;
    img.hidden = false;
    img.width = view.w;
    img.height = view.h;
    if (empty) empty.hidden = true;
  } else {
    img.removeAttribute("src");
    img.hidden = true;
    if (empty) {
      empty.textContent = emptyMsg;
      empty.hidden = false;
    }
  }
}

function renderSectionFacts(s) {
  const o = s.ours;
  const rows = [];
  rows.push(fact("Turns of the roll", `${s.turns[0]} to ${s.turns[1]}`, null, "vc"));
  rows.push(fact("Text lines our tool found", o.lines != null ? fmt.format(o.lines) : "Not yet", o.pitch_mm ? `Lines are about ${o.pitch_mm} mm apart` : null, "ours"));
  rows.push(fact("Total length of those lines", o.line_length_m != null ? `${o.line_length_m} m` : "Not yet", null, "ours"));
  rows.push(fact("Placed in 3D inside the scroll",
    o.placed_3d ? `${fmt.format(o.points)} points` : "Not yet",
    o.placed_3d ? `${o.strips} strips${o.wrap_strips != null ? `, ${o.wrap_strips} wrap at least one full turn` : ""}` : "Each line gets mapped onto the 3D surface of the roll",
    "ours"));
  rows.push(fact("Agrees with human layer marks",
    o.human_check && o.human_check.checked ? `${o.human_check.agree} of ${o.human_check.checked}` : "Not checked yet",
    o.human_check && o.human_check.checked ? "Not independent: their unrolling was built from these marks" : null,
    "ours"));
  let ind = "Not yet";
  let indNote = "Needs a check that does not use their unrolling or human marks";
  if (o.ct_check) {
    const c = o.ct_check;
    ind = "Not trustworthy yet";
    indNote = `First attempt: ${c.one_turn.as_expected} of ${c.one_turn.conclusive} pass, but the test passed only ` +
      `${c.control_two_turns.as_expected} of ${c.control_two_turns.conclusive} of its own control cases`;
  }
  rows.push(fact("Independent check", ind, indNote, "ours"));
  $("section-facts").replaceChildren(...rows);
}

function fact(label, value, note, who) {
  const div = document.createElement("div");
  const dt = document.createElement("dt");
  dt.textContent = label;
  if (who) {
    const tag = document.createElement("span");
    tag.className = `tag tag-${who}`;
    tag.setAttribute("aria-label", who === "ours" ? "made by us" : who === "raw" ? "raw scan data" : "Vesuvius Challenge");
    dt.append(tag);
  }
  const dd = document.createElement("dd");
  dd.textContent = value;
  if (note) {
    const sm = document.createElement("small");
    sm.textContent = note;
    dd.append(sm);
  }
  div.append(dt, dd);
  return div;
}

/* ---------- table ---------- */

function cell(text, cls) {
  const td = document.createElement("td");
  if (cls) {
    const span = document.createElement("span");
    span.className = `st ${cls}`;
    span.textContent = text;
    td.append(span);
  } else {
    td.textContent = text;
  }
  return td;
}

function renderTable() {
  const tbody = document.querySelector("#progress-table tbody");
  tbody.replaceChildren(
    ...status.sections.map((s) => {
      const o = s.ours;
      const tr = document.createElement("tr");
      if (s.id === currentId) tr.className = "current";
      tr.tabIndex = 0;
      tr.addEventListener("click", () => {
        selectSection(s.id);
        $("viewer-title").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      });
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter") tr.click(); });
      tr.append(
        cell(`${s.turns[0]}–${s.turns[1]}`),
        s.images.ink ? cell("Published", "vc") : cell("Not published", "none"),
        s.images.raw ? cell("Downloaded", "raw") : cell("Downloading", "none"),
        o.lines != null ? cell(fmt.format(o.lines), "ours") : cell("Not yet", "none"),
        cell(o.line_length_m != null ? `${o.line_length_m} m` : ""),
        o.placed_3d ? cell(`${fmt.format(o.points)} points`, "ours") : cell("Not yet", "none"),
        o.human_check && o.human_check.checked ? cell(`${o.human_check.agree} of ${o.human_check.checked}`, "ours") : cell("Not checked", "none"),
        o.ct_check ? cell("Not trustworthy yet", "none") : cell("Not yet", "none")
      );
      return tr;
    })
  );
  const t = status.totals;
  const tf = document.querySelector("#progress-table tfoot");
  const tr = document.createElement("tr");
  tr.append(
    cell(`All ${t.sections}`),
    cell(""),
    cell(""),
    cell(`${fmt.format(t.lines)} in ${t.sections_with_lines} stretches`, "ours"),
    cell(`${t.line_length_m} m`),
    cell(`${t.sections_placed_3d} of ${t.sections} stretches`),
    cell(t.human_checked ? `${t.human_agree} of ${t.human_checked}` : "None yet"),
    cell(`${t.proven_independently} proven`)
  );
  tf.replaceChildren(tr);
}

/* ---------- challenge, scroll, log ---------- */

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
  const ol = $("log");
  const items = [...status.log].reverse();
  if (!items.length) {
    const li = document.createElement("li");
    li.textContent = "Nothing logged yet.";
    ol.replaceChildren(li);
    return;
  }
  ol.replaceChildren(
    ...items.map((e) => {
      const li = document.createElement("li");
      const time = document.createElement("time");
      time.dateTime = e.time;
      const d = new Date(e.time);
      time.textContent = `${d.toLocaleDateString([], { day: "numeric", month: "short" })} ${d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
      const p = document.createElement("span");
      p.textContent = e.text;
      li.append(time, p);
      return li;
    })
  );
}

/* ---------- viewer: shared pan and zoom ---------- */

const viewports = [$("vp-raw"), $("vp-ink")];
const stages = viewports.map((vp) => vp.querySelector(".stage"));

function vpSize() {
  const r = viewports[0].getBoundingClientRect();
  return { W: r.width, H: r.height };
}

function clamp() {
  const { W, H } = vpSize();
  const iw = view.w * view.s;
  const ih = view.h * view.s;
  view.tx = iw <= W ? (W - iw) / 2 : Math.min(0, Math.max(W - iw, view.tx));
  view.ty = ih <= H ? (H - ih) / 2 : Math.min(0, Math.max(H - ih, view.ty));
}

function apply() {
  clamp();
  const t = `translate(${view.tx}px, ${view.ty}px) scale(${view.s})`;
  for (const st of stages) st.style.transform = t;
  const { W } = vpSize();
  if (view.w) {
    const a = Math.max(0, -view.tx / (view.w * view.s));
    const b = Math.min(1, (W - view.tx) / (view.w * view.s));
    $("where").textContent = `Showing ${Math.round(a * 100)}% to ${Math.round(b * 100)}% of this stretch, zoom ${Math.round((view.s / view.fit) * 100)}%`;
  }
}

function fitView() {
  const { H } = vpSize();
  view.fit = view.h ? H / view.h : 1;
  view.s = view.fit;
  view.tx = 0;
  view.ty = 0;
  apply();
}

function zoomAt(factor, cx, cy) {
  const s2 = Math.min(view.fit * 12, Math.max(view.fit, view.s * factor));
  const k = s2 / view.s;
  view.tx = cx - (cx - view.tx) * k;
  view.ty = cy - (cy - view.ty) * k;
  view.s = s2;
  apply();
}

for (const vp of viewports) {
  let drag = null;
  vp.addEventListener("pointerdown", (e) => {
    drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty };
    vp.setPointerCapture(e.pointerId);
    vp.classList.add("dragging");
  });
  vp.addEventListener("pointermove", (e) => {
    if (!drag) return;
    view.tx = drag.tx + (e.clientX - drag.x);
    view.ty = drag.ty + (e.clientY - drag.y);
    apply();
  });
  const end = () => { drag = null; vp.classList.remove("dragging"); };
  vp.addEventListener("pointerup", end);
  vp.addEventListener("pointercancel", end);
  vp.addEventListener("wheel", (e) => {
    const r = vp.getBoundingClientRect();
    if (e.ctrlKey || e.metaKey) {
      // pinch on a trackpad, or Ctrl/Cmd + wheel: zoom the image
      e.preventDefault();
      zoomAt(Math.exp(-e.deltaY * 0.01), e.clientX - r.left, e.clientY - r.top);
      return;
    }
    const sideways = Math.abs(e.deltaX) > Math.abs(e.deltaY);
    if (!sideways && !e.shiftKey) return; // up/down scrolling belongs to the page
    e.preventDefault();
    view.tx -= sideways ? e.deltaX : e.deltaY;
    apply();
  }, { passive: false });
  vp.addEventListener("dblclick", (e) => {
    const r = vp.getBoundingClientRect();
    zoomAt(2, e.clientX - r.left, e.clientY - r.top);
  });
  vp.addEventListener("keydown", (e) => {
    const { W, H } = vpSize();
    const step = W * 0.25;
    const keys = {
      ArrowLeft: () => { view.tx += step; apply(); },
      ArrowRight: () => { view.tx -= step; apply(); },
      ArrowUp: () => { view.ty += H * 0.25; apply(); },
      ArrowDown: () => { view.ty -= H * 0.25; apply(); },
      "+": () => zoomAt(1.5, W / 2, H / 2),
      "=": () => zoomAt(1.5, W / 2, H / 2),
      "-": () => zoomAt(1 / 1.5, W / 2, H / 2),
      "0": () => fitView(),
    };
    if (keys[e.key]) { e.preventDefault(); keys[e.key](); }
  });
}

$("zoom-in").addEventListener("click", () => { const { W, H } = vpSize(); zoomAt(1.6, W / 2, H / 2); });
$("zoom-out").addEventListener("click", () => { const { W, H } = vpSize(); zoomAt(1 / 1.6, W / 2, H / 2); });
$("zoom-fit").addEventListener("click", fitView);
$("show-lines").addEventListener("change", (e) => $("img-lines").classList.toggle("hidden", !e.target.checked));
window.addEventListener("resize", () => {
  const ratio = view.s / view.fit;
  const { H } = vpSize();
  view.fit = view.h ? H / view.h : 1;
  view.s = view.fit * ratio;
  apply();
});

load();
setInterval(load, POLL_MS);
