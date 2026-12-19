/* The map: the project's structure, where your agent is working in it (may edit, changed, changed outside where it
   said it would stay), a task given from boxes picked here, and what you tell the agent about a part while it works
   (on the part's card: a sentence, let it change the part, keep it out, send it there next, undo what it changed
   there outside where it started). The conversation with the agent is the Agent page.
   The look is app.css on tokens.css, shared with the Agent page; what the page says is in the agent's first person. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const NODE_W = 220, NODE_H = 76, GAP_X = 36, GAP_Y = 52;
const store = { get(k) { try { return localStorage.getItem(k); } catch { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch {} } };

const S = {
  projects: [], p: 0, graph: null, full: null, focus: "", level: null, roles: null, role: null, calls: null, pos: {}, rows: [], view: "graph",
  marks: { changed: new Set(), ripple: new Set(), stats: {} }, claude: null,
  work: null, fenceSet: new Set(), crossSet: new Set(), basket: new Set(), // where the agent works; the boxes picked for a task
  parts: [], partOf: new Map(), mods: {}, steerKey: null, // the parts on file (name, lines), each box's part, and what you told the agent about each part
  cam: { x: 0, y: 0, k: 1 }, camV: { x: 0, y: 0, k: 0 }, camTarget: null, raf: 0, userCam: false,
};

/* ---------------- api ---------------- */
async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Modfence": "1" }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j.error || r.statusText), { status: r.status, data: j });
  return j;
}
const q = (extra = "") => `p=${S.p}${extra}`;

/* ---------------- boot ---------------- */
function fillPicker() { // the project's name; a list only when this server holds more than one
  const cur = S.projects.find((p) => p.i === S.p) || S.projects[0], b = $("#project"), list = $("#projects");
  b.textContent = cur ? cur.name : ""; b.title = cur ? cur.path : "";
  b.disabled = S.projects.length < 2; list.hidden = true; b.setAttribute("aria-expanded", "false");
  list.innerHTML = S.projects.filter((p) => p.i !== S.p).map((p) => `<li><button type="button" data-p="${p.i}" title="${esc(p.path)}">${esc(p.name)}</button></li>`).join("");
  list.querySelectorAll("[data-p]").forEach((x) => (x.onclick = () => switchProject(+x.dataset.p)));
  $("#toAgent").href = `/#p=${S.p}`;
}
async function boot() {
  const { projects, claude } = await api("/api/projects");
  S.projects = projects; S.claude = claude;
  const saved = Number(store.get("modfence.project") || 0), has = (i) => projects.some((p) => p.i === i);
  S.p = has(saved) ? saved : projects[0]?.i ?? 0;
  const hp = new URLSearchParams(location.hash.slice(1));
  if (hp.get("p") && has(+hp.get("p"))) S.p = +hp.get("p");
  fillPicker();
  await loadGraph(true);
  if (hp.get("at")) showFile(hp.get("at")); // a file named in the agent's conversation: its box
  window.mapReady = true; // from here on a reveal (back from the Agent page, say) brings no chip: nothing would land it
  pollWork(); setInterval(pollWork, 3000); // ponytail: a 3 s poll of small files; an event stream when it matters
  pollSteer(); setInterval(pollSteer, 3000);
  pollAgent(); setInterval(pollAgent, 5000);
}
function showFile(path) {
  const m = S.graph.modules.find((x) => x.files?.includes(path)) || S.graph.modules.find((x) => x.members?.some((id) => mod(id)?.files?.includes(path)));
  const flight = window.flight; window.flight = null;
  if (!m) { flight?.chip.remove(); return; }
  pick(m.id); revealNode(m.id);
  const row = [...document.querySelectorAll("#pick li[data-f]")].find((li) => li.dataset.f === path); // the file itself, in the card
  if (row) { row.classList.add("at"); const d = row.closest("details"); if (d) d.open = true; row.scrollIntoView({ block: "nearest" }); }
  landOn(m.id, flight);
}
// The chip that carries the file's name (made in map.html when the page is revealed inside a view transition) goes to
// the file's box and dissolves into it. The box moves while the camera settles, so the chip follows it frame by frame;
// the transition's own group follows the chip. Without a chip (no transition, reduced motion) the box only answers.
function landOn(id, flight) {
  const node = document.querySelector(`.node[data-id="${CSS.escape(id)}"]`), card = node && $(".card", node);
  const answer = () => { if (!node) return; node.classList.add("landed"); setTimeout(() => node.classList.remove("landed"), 900); };
  if (!flight || !card) { flight?.chip.remove(); answer(); return; }
  const chip = flight.chip, a = chip.getBoundingClientRect(), x0 = a.left + a.width / 2, y0 = a.top + a.height / 2, t0 = performance.now(), D = 720;
  const step = (now) => {
    const t = Math.min(1, (now - t0) / D), e = 1 - (1 + 9 * t) * Math.exp(-9 * t), r = card.getBoundingClientRect(); // a critically damped spring, as --spring
    chip.style.left = x0 + (r.left + r.width / 2 - x0) * e + "px";
    chip.style.top = y0 + (r.top + r.height / 2 - y0) * e + "px";
    chip.style.opacity = t < 0.5 ? 1 : Math.max(0, 1 - (t - 0.5) / 0.4);
    if (t < 1) requestAnimationFrame(step); else chip.remove();
    if (t >= 0.5 && !chip.dataset.said) { chip.dataset.said = "1"; answer(); }
  };
  requestAnimationFrame(step);
}

async function loadGraph(fit) {
  if (!S.full) $("#loading").hidden = false; // a big project's first scan takes seconds: say so where the map will be
  S.full = await api(`/api/graph?${q()}`);
  try { S.roles = await api(`/api/roles?${q()}`); } catch { S.roles = null; }
  try { S.parts = (await api(`/api/mod?${q()}`)).project?.modules || []; } catch { S.parts = []; }
  S.partOf = new Map();
  S.sig = JSON.stringify(S.full) + JSON.stringify(S.roles); S.loadedAt = Date.now(); // a rescan redraws only on a change
  $("#loading").hidden = true;
  if (!S.level) S.level = S.roles?.areas?.length ? "areas" : S.roles && S.roles.roles.length ? "roles" : "modules";
  regroup();
  if (S.roles && S.roles.status === "none" && S.full.modules.length > ROLE_AT && S.claude && !S.proposed) { S.proposed = true; proposeRoles(); }
  else if (S.roles?.roles.length && !S.roles.areas?.length && S.claude && !S.proposedAreas) { S.proposedAreas = true; proposeAreas(); }
  updateStats();
  if (fit) fitView(false);
  paintWork(); paintStatus();
}

function mod(id) { return S.graph && (S.graph.modules.find((m) => m.id === id) || S.full.modules.find((m) => m.id === id)); }
const label = (id) => (id === "." ? "(root)" : id.endsWith("/") ? id.slice(0, -1).split("/").pop() + "/" : id.split("/").pop());
const parent = (id) => (id.includes("/") ? id.slice(0, id.lastIndexOf("/")) : "");
const shown = (id) => (id === "." ? "(root)" : id.startsWith("role:") ? rname(id.slice(5)) : id.startsWith("area:") ? ((S.roles?.areas || []).find((a) => a.id === id.slice(5)) || {}).name || id : id.startsWith("part:") || id.startsWith("dir:") ? (mod(id)?.label || id.slice(id.indexOf(":") + 1)) : id);
const moduleOf = (p) => { // mirrors analyze.module_of
  const d = p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "";
  const own = p.endsWith(".py") && !p.endsWith("/__init__.py") && p !== "__init__.py";
  return d && !(own && (S.graph.split || []).includes(d)) ? d : own ? p : d || ".";
};
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const mdoc = (m) => m.doc || (S.full.ai_purposes || {})[m.id] || "";  // the author's docstring, else a cached summary
const maxLines = () => Math.max(1, ...S.graph.modules.map((m) => m.lines));

function updateStats() {
  const g = S.full, files = Object.keys(g.files).length, lines = g.modules.reduce((a, m) => a + m.lines, 0);
  $("#stats").textContent = `${plural(files, "file")} · ${lines.toLocaleString()} lines`; // golden rule 1: "module" means a box of MODULES.md only
}

/* ---------------- big projects: folders with many modules shown as one node ---------------- */
const GROUP_AT = 60; // ponytail: fixed; a project with more modules than this opens folder by folder
function viewGraph(full, focus) {
  // Modules outside the open folder are grouped by their first differing path segment, so a 400-module project
  // shows a few dozen nodes. A folder holding one module shows that module.
  if (full.modules.length <= GROUP_AT) return full;
  const f = focus ? focus.split("/") : [];
  const keyOf = (id) => {
    if (id === ".") return id;
    const s = id.split("/");
    let k = 0;
    while (k < f.length && k < s.length && s[k] === f[k]) k++;
    return k >= s.length ? id : s.slice(0, k + 1).join("/");
  };
  const groups = new Map(), idOf = {}, modules = [];
  full.modules.forEach((m) => { const k = keyOf(m.id); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(m); });
  groups.forEach((ms, k) => {
    if (ms.length === 1) { idOf[ms[0].id] = ms[0].id; modules.push(ms[0]); return; }
    const gid = k + "/";
    ms.forEach((m) => (idOf[m.id] = gid));
    modules.push({ id: gid, group: true, kind: ms.every((m) => m.kind === "tests") ? "tests" : "group", members: ms.map((m) => m.id),
      files: ms.flatMap((m) => m.files), lines: ms.reduce((a, m) => a + m.lines, 0), names: [], doc: `${ms.length} parts in this folder`, mtime: 0 });
  });
  const edges = new Map();
  full.edges.forEach((e) => {
    const a = idOf[e.source], b = idOf[e.target];
    if (a === b) return;
    if (!edges.has(a + "\n" + b)) edges.set(a + "\n" + b, { source: a, target: b, receipts: [] });
    edges.get(a + "\n" + b).receipts.push(...e.receipts);
  });
  return { ...full, modules: modules.sort((x, y) => x.id.localeCompare(y.id)), edges: [...edges.values()] };
}
function regroup() {
  if (!(S.roles && S.roles.roles.length) && ["areas", "roles", "parts"].includes(S.level)) S.level = "modules";
  if (S.level === "areas" && !S.roles.areas?.length) S.level = "roles";
  S.hiddenLinks = 0; S.outside = 0;
  if (S.picked) unpick();
  S.graph = S.level === "areas" ? areaGraph() : S.level === "roles" ? roleGraph() : S.level === "parts" ? partGraph(S.role) : viewGraph(S.full, S.focus);
  document.body.dataset.level = S.level;
  layout();
  drawGraph();
  renderCrumbs();
}
/* ---------------- levels: 1 roles → 2 parts of a role → 3 functions and classes ---------------- */
// Roles are what the system does (observer, segmenter ...), proposed by modfence and confirmed or renamed by you.
// A role's parts are the modules its files live in; the lowest level is a graph of functions and classes, across files.
const ROLE_AT = 12; // ponytail: below this many modules the module graph already reads as roles, so none are proposed
const rname = (rid) => (S.roles?.roles.find((r) => r.id === rid) || {}).name || rid;
function fileRoles() {
  const out = {};
  (S.roles?.roles || []).forEach((r) => r.files.forEach((f) => (out[f] = r.id)));
  (S.roles?.unassigned || []).forEach((f) => (out[f] = "?"));
  return out;
}
function aggregate(nodeOf) { // edges between view nodes from the file-level import receipts
  const edges = new Map();
  S.full.edges.forEach((e) => e.receipts.forEach((r) => {
    const a = nodeOf(r.file), b = nodeOf(r.target_file);
    if (!a || !b || a === b) return;
    const k = a + "\n" + b;
    if (!edges.has(k)) edges.set(k, { source: a, target: b, receipts: [] });
    edges.get(k).receipts.push(r);
  }));
  return [...edges.values()];
}
const KEEP_LINKS = 3; // ponytail: roles import each other freely; the 3 strongest links per node keep the picture readable
function prune(edges) { // never drops an edge that closes a loop: those are the ones worth seeing
  const by = new Map(), back = loopEdges(edges);
  edges.forEach((e) => { if (!by.has(e.source)) by.set(e.source, []); by.get(e.source).push(e); });
  const kept = [...by.values()].flatMap((l) => l.sort((a, b) => b.receipts.length - a.receipts.length).filter((e, i) => i < KEEP_LINKS || back.has(e)));
  S.hiddenLinks = edges.length - kept.length;
  return kept;
}
// The imports that close a loop, by structure and strength, never by name: keep the strongest imports while the graph
// stays acyclic (greedy, strongest first); each import that would close a loop is a loop edge, the weakest link of
// that loop and so the cheapest one to cut. ponytail: O(E·(V+E)) reachability, fine for the few hundred edges drawn.
function loopEdges(edges) {
  const adj = {}, back = new Set();
  const reaches = (a, b) => { const seen = new Set([a]), st = [a]; while (st.length) { const v = st.pop(); if (v === b) return true; for (const w of adj[v] || []) if (!seen.has(w)) { seen.add(w); st.push(w); } } return false; };
  [...edges].sort((x, y) => y.receipts.length - x.receipts.length || (x.source + "\n" + x.target).localeCompare(y.source + "\n" + y.target))
    .forEach((e) => { if (reaches(e.target, e.source)) back.add(e); else (adj[e.source] ||= []).push(e.target); });
  return back;
}
// Cross-cutting files (roles.kinds): entry points, doors (HTTP routes) and shared config are not features, so they are
// not boxes, draw no edges and stay out of a role's fence: the side bar lists them with the role they serve.
const kindOf = (f) => (S.roles?.kinds || {})[f];
const ownFiles = (r) => r.files.filter((f) => !kindOf(f));
const doorsOf = (rid) => Object.keys(S.roles?.doors || {}).filter((f) => S.roles.doors[f] === rid).sort();
function roleNode(r, kind = "group") {
  const files = ownFiles(r), doors = doorsOf(r.id), lines = files.reduce((a, f) => a + (S.full.files[f]?.lines || 0), 0);
  return { id: "role:" + r.id, role: r.id, kind: r.name === "shared" ? "tests" : kind, label: r.name,
    meta: plural(files.length, "file"), doors, // doors and roles are in the side bar: the box stays short
    files, lines, names: [], doc: r.purpose || "", members: [...new Set(files.map((f) => S.full.files[f].module))] };
}
// Golden rule 3: a role named like its function ("recorder" in recorder) reads as that function's core, so the two
// levels never show two different boxes with one name.
function boxName(m) {
  const n = m.label || label(m.id);
  if (!m.role || !S.roles?.areas) return n;
  const a = (S.roles.areas || []).find((x) => x.roles.includes(m.role));
  return a && a.name.toLowerCase() === n.toLowerCase() ? `${n} core` : n;
}
function roleGraph() {
  const fr = fileRoles(), rs = [...S.roles.roles];
  if (S.roles.unassigned.length) rs.push({ id: "?", name: "not placed yet", purpose: "New files, not in any part yet.", files: S.roles.unassigned });
  const area = S.area && (S.roles.areas || []).find((a) => a.id === S.area), inArea = area && new Set(area.roles);
  // Inside an area, a role's links often lead out of it: the roles at the other end are drawn too, faded ("ghosts",
  // labelled with their area), so every box shows what it is tied to. Click one to go there.
  const all = rs.filter((r) => ownFiles(r).length).map((r) => roleNode(r));
  const nodeOf = (f) => { const r = S.roles.doors?.[f] || fr[f]; return r && "role:" + r; };
  const raw = aggregate((f) => !kindOf(f) && nodeOf(f));
  const edges = linked(all, inArea ? raw : prune(raw), nodeOf, (r) => "role:" + r); // inside a function: few boxes, every link
  if (!inArea) return { ...S.full, modules: all, edges };
  // The outside is drawn at the level the user came from: each other function (first level) is one faded box, and
  // every link from a role here to anything in it is merged into one line. The function itself is a frame around
  // its roles (drawFrame), so inside and outside read at a glance.
  const mine = new Set(all.filter((b) => inArea.has(b.role)).map((b) => b.id)), ar = areaOf();
  const outer = (id) => (mine.has(id) ? id : ar[id.slice(5)] && ar[id.slice(5)] !== S.area ? "area:" + ar[id.slice(5)] : null);
  const merged = new Map();
  edges.forEach((e) => {
    const a = outer(e.source), b = outer(e.target);
    if (!a || !b || a === b || (!mine.has(a) && !mine.has(b))) return;
    const k = `${a}\n${b}\n${e.kind || ""}`;
    if (!merged.has(k)) merged.set(k, { source: a, target: b, kind: e.kind, n: e.n, receipts: [] });
    merged.get(k).receipts.push(...e.receipts);
  });
  const fns = new Map(areaBoxes().map((b) => [b.id, b]));
  const ghosts = [...new Set([...merged.values()].flatMap((e) => [e.source, e.target]).filter((id) => !mine.has(id)))]
    .filter((id) => fns.has(id)).map((id) => ({ ...fns.get(id), ghost: true, meta: "elsewhere in the project" }));
  return { ...S.full, edges: [...merged.values()].filter((e) => mine.has(e.source) || fns.has(e.source)),
    modules: [...all.filter((b) => mine.has(b.id)), ...ghosts], frame: area.name };
}
function partGraph(rid) {
  const fr = fileRoles(), mine = new Set(Object.keys(fr).filter((f) => fr[f] === rid && !kindOf(f)));
  // Only the role's own parts are drawn: at most 8, grouped on the server by shared file-name words, else folders
  // (roles.role_parts). A small role shows its files.
  const named = (S.roles.roles.find((x) => x.id === rid) || {}).parts || {};
  const key = (f) => "part:" + (named[f] || f);
  const parts = new Map();
  mine.forEach((f) => { const d = key(f); if (!parts.has(d)) parts.set(d, []); parts.get(d).push(f); });
  const short = (p) => (p.endsWith("/") ? p.split("/").slice(-3).join("/") : p); // demo_lab/service/demo/capture/ -> demo/capture/
  const nodes = [...parts].map(([d, fs]) => ({ id: d, kind: "module", label: short(d.slice(5)),
    meta: fs.length === 1 ? fs[0].split("/").slice(-3, -1).join("/") + "/" : plural(fs.length, "file"),
    files: fs.sort(), names: [], doc: fs.map((f) => S.full.files[f].doc).find(Boolean) || "", lines: fs.reduce((a, f) => a + S.full.files[f].lines, 0) }));
  const edges = prune(aggregate((f) => (mine.has(f) ? key(f) : null)));
  S.outside = aggregate((f) => (mine.has(f) ? "in" : fr[f] ? "out" : null)).reduce((a, e) => a + e.receipts.length, 0);
  return { ...S.full, modules: nodes, edges };
}
const ICON = { // drawn at 16 or 12 px, stroked in the current colour
  x: `<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 2.5l7 7M9.5 2.5l-7 7"/></svg>`,
  check: `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.2 8.4l3.1 3.1 6.5-7"/></svg>`,
  copy: `<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5.6" y="5.6" width="8" height="8" rx="2"/><path d="M10.4 3.2A1.6 1.6 0 0 0 9 2.4H4a1.6 1.6 0 0 0-1.6 1.6v5c0 .6.3 1.1.8 1.4"/></svg>`,
};
function pick(id) { // a click only selects; the card says what the box is, and holds the one thing to do with it
  S.picked = id;
  const m = mod(id), card = $("#pick"), area = id.startsWith("area:"), role = id.startsWith("role:") || area, folder = !!m.group;
  const name = m.label || shown(id), mine = S.basket.has(id);
  // read top to bottom: what it is, what to do, then the facts behind it (uses, used by, files)
  // each link in a few plain words, strongest first; the names behind it are in the line's hover text, not here
  const link = (e, other) => `<li><button type="button" class="lk" data-go="${esc(other)}">${esc(shown(other))}</button><span>${esc(linkPhrase(e))}</span></li>`;
  const strong = (a, b) => b.receipts.length - a.receipts.length;
  const out = (S.graph.edges || []).filter((e) => e.source === id).sort(strong), inn = (S.graph.edges || []).filter((e) => e.target === id).sort(strong);
  const own = new Set(m.files), shared = [...new Set(S.full.edges.flatMap((e) => e.receipts).filter((r) => own.has(r.file) && kindOf(r.target_file) === "shared").map((r) => r.target_file))].sort();
  const doc = folder ? "" : m.doc || mdoc(m);
  const fdoc = (f) => S.full.files[f]?.doc || "";
  card.innerHTML = `<header class="pk"><h2>${esc(name)}</h2><button type="button" class="x" data-x aria-label="Close">${ICON.x}</button></header>`
    + `<p class="pm">${plural(m.files.length, "file")} · ${m.lines.toLocaleString()} ${m.lines === 1 ? "line" : "lines"}</p>`
    + (doc ? `<p class="pd">${esc(doc)}</p>` : `<p class="pd none">${folder ? `A folder of ${plural(m.members.length, "part")}.` : "Nothing is written about it in the code."}</p>`)
    // the one thing to do here: give the agent a task in this box (and in any other box added to it)
    + `<div class="pa">${mine ? `<button type="button" class="btn" data-task aria-pressed="true">${ICON.check}In the task</button>`
        : `<button type="button" class="btn primary" data-task aria-pressed="false">${S.basket.size ? "Add to the task" : "Give me a task here"}</button>`}`
      + `${role || folder ? `<button type="button" class="btn" data-open>Look inside</button>` : ""}</div>`
    + (mine ? `<p class="ph">Press again to take it out.</p>` : "")
    + `<div class="steer" id="steer" hidden></div>` // what you tell me about this part while I work: filled by drawSteer
    + (out.length ? `<h4>Uses <i>${out.length}</i></h4><ul class="pl">${out.map((e) => link(e, e.target)).join("")}</ul>` : "")
    + (inn.length ? `<h4>Used by <i>${inn.length}</i></h4><ul class="pl">${inn.map((e) => link(e, e.source)).join("")}</ul>` : "")
    + (area ? `<h4>Inside <i>${m.roles.length}</i></h4><ul class="pf">${m.roles.map((r) => `<li><span class="mono">${esc(r.name)}</span><span>${esc(r.purpose || "")}</span></li>`).join("")}</ul>` : "")
    + (m.doors?.length ? `<h4>Start files and routes <i>${m.doors.length}</i></h4><ul class="pf">${m.doors.map((f) => `<li><span class="mono">${esc(f)}</span><span>${kindOf(f) === "entry" ? "starts the program" : "HTTP routes into it"} · I only read it</span></li>`).join("")}</ul>` : "")
    + (shared.length ? `<h4>Shared config it reads <i>${shared.length}</i></h4><ul class="pf">${shared.map((f) => `<li><span class="mono">${esc(f)}</span><span>${esc(S.full.files[f]?.doc || "")} · I only read it</span></li>`).join("")}</ul>` : "")
    + `<h4>Files <i>${m.files.length}</i></h4>` + (m.files.length <= 8 ? fileList(m.files, fdoc) : fileGroups(m).map(([title, fs]) => `<details class="fg"><summary>${esc(title)} <i>${fs.length}</i></summary>`
      + fileList(fs, fdoc) + `</details>`).join(""));
  const opening = card.hidden;
  card.hidden = false; card.scrollTop = 0;
  if (opening && !S.userCam) fitView();
  card.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => { pick(b.dataset.go); revealNode(b.dataset.go); }));
  $("[data-task]", card).onclick = () => toggleTask(id, true);
  $("[data-open]", card)?.addEventListener("click", () => { unpick(); area ? openArea(id.slice(5)) : role ? openRole(id.slice(5)) : (S.focus = id.slice(0, -1), regroup(), fitView()); });
  $("[data-x]", card).onclick = () => { unpick(); document.querySelector(`.node[data-id="${CSS.escape(id)}"]`)?.focus(); };
  drawSteer();
  paintSelection();
}
async function editModules() { // the project's parts (.mod/project.mod), edited beside the map they draw
  const card = $("#pick");
  let p;
  try { p = (await api(`/api/mod?${q()}`)).project || { modules: [] }; } catch (e) { toast(e.message, false); return; }
  if (S.picked) { S.picked = null; paintSelection(); }
  const draw = (mods) => {
    card.innerHTML = `<header class="pk"><h2>Parts</h2><button type="button" class="x" data-x aria-label="Close">${ICON.x}</button></header>`
      + `<p class="pm">The parts I work by. A name, what it does, then one folder or file per line; the longest matching line wins.</p>`
      + mods.map((m, k) => `<div class="modc" data-k="${k}"><input class="name" value="${esc(m.name)}" aria-label="Name">`
        + `<textarea class="purpose" rows="1" placeholder="What it does, in one line" aria-label="What it does">${esc(m.purpose || "")}</textarea>`
        + `<textarea class="paths" rows="${Math.min(6, Math.max(1, (m.paths || []).length))}" placeholder="folder/ or file.py" aria-label="Folders and files, one per line">${esc((m.paths || []).join("\n"))}</textarea></div>`).join("")
      + `<div class="pa end"><button type="button" class="btn" data-add>Add a part</button><button type="button" class="btn primary" data-save>Save parts</button></div>`;
    const read = () => [...card.querySelectorAll(".modc")].map((c) => ({ name: $(".name", c).value, purpose: $(".purpose", c).value, paths: $(".paths", c).value.split("\n").map((x) => x.trim()).filter(Boolean) }));
    $("[data-x]", card).onclick = () => unpick();
    $("[data-add]", card).onclick = () => { draw([...read(), { name: "new part", purpose: "", paths: [] }]); const last = [...card.querySelectorAll(".modc .name")].pop(); last.focus(); last.select(); };
    $("[data-save]", card).onclick = async () => {
      try { await api(`/api/mod/project?${q()}`, { modules: read() }); } catch (e) { toast(e.message, false); return; }
      toast("Saved. The map follows."); unpick(); await loadGraph(true);
    };
  };
  draw(p.modules || []);
  const opening = card.hidden;
  card.hidden = false; card.scrollTop = 0;
  if (opening && !S.userCam) fitView();
}
function unpick() { const was = !$("#pick").hidden; S.picked = null; $("#pick").hidden = true; paintSelection(); if (was && !S.userCam) fitView(); }
function openRole(rid) {
  if (rid === "?" || !S.roles) { S.level = "parts"; S.role = rid; regroup(); fitView(); return; }
  const r = S.roles.roles.find((x) => x.id === rid);
  S.role = rid; S.area = areaOf()[rid] || S.area;
  S.level = "parts"; regroup(); fitView();
}
async function rolesDo(action, body, okText) {
  try { S.roles = await api(`/api/roles/${action}?${q()}`, body || {}); }
  catch (e) { toast(e.message, false); return false; }
  if (okText) toast(okText);
  regroup();
  return true;
}
async function proposeRoles() {
  $("#crumbs").hidden = false;
  $("#crumbs").innerHTML = `<em>Grouping the project into parts: folders and file names first, then one small-model call names them…</em>`;
  if (await rolesDo("propose", {}, null)) { S.level = "roles"; regroup(); fitView(); toast(`I grouped the files (${S.roles.how}${S.roles.cost_usd != null ? `, $${S.roles.cost_usd.toFixed(3)}` : ""}).`); proposeAreas(); }
}
async function proposeAreas() { // the first level: at most 7 areas of roles, one model call with the imports as evidence
  $("#crumbs").hidden = false;
  $("#crumbs").innerHTML = `<em>Grouping these into about 7 parts…</em>`;
  if (await rolesDo("areas", {}, null)) { S.level = "areas"; S.area = null; regroup(); fitView(); toast(`I grouped the project into ${plural(S.roles.areas?.length || 0, "part")} (${S.roles.areas_how}${S.roles.areas_cost_usd != null ? `, $${S.roles.areas_cost_usd.toFixed(3)}` : ""}).`); }
}
const areaOf = () => Object.fromEntries((S.roles?.areas || []).flatMap((a) => a.roles.map((r) => [r, a.id])));
function openArea(aid) { S.area = aid; S.level = "roles"; regroup(); fitView(); }
function areaGraph() { // level 1: the areas, each the own files of its roles
  const fr = fileRoles(), ar = areaOf(), boxes = areaBoxes();
  const nodeOf = (f) => { const a = S.roles.file_area ? S.roles.file_area[f] : ar[S.roles.doors?.[f] || fr[f]]; return a && "area:" + a; };
  return { ...S.full, modules: boxes, edges: linked(boxes, aggregate((f) => !kindOf(f) && nodeOf(f)), nodeOf, (r) => ar[r] && "area:" + ar[r]) };
}
function areaBoxes() {
  return S.roles.areas.map((a) => {
    const rs = a.roles.map((rid) => S.roles.roles.find((r) => r.id === rid)).filter(Boolean);
    const files = S.roles.file_area ? Object.keys(S.roles.file_area).filter((f) => S.roles.file_area[f] === a.id) : rs.flatMap(ownFiles);
    return { id: "area:" + a.id, area: a.id, kind: "group", label: a.name, meta: plural(files.length, "file"),
      files, lines: files.reduce((n, f) => n + (S.full.files[f]?.lines || 0), 0), names: [], doc: a.purpose || "",
      roles: rs, members: [...new Set(files.map((f) => S.full.files[f].module))] };
  }).filter((b) => b.files.length);
}
// Imports are not the only way boxes talk: programs call each other over HTTP or start each other (roles.runtime_links,
// dashed), and a box with no link at all is tied to the box it most often changed with in git (dotted). Every link
// keeps its evidence: the file and line, the route or file named, or the number of commits.
function linked(boxes, edges, nodeOf, roleBox) {
  const has = new Set(edges.map((e) => e.source + "\n" + e.target)), extra = new Map();
  (S.roles?.links || []).forEach((l) => {
    const a = nodeOf(l.file), b = nodeOf(l.target_file);
    if (!a || !b || a === b || has.has(a + "\n" + b)) return;
    const k = a + "\n" + b;
    if (!extra.has(k)) extra.set(k, { source: a, target: b, kind: l.kind === "copy" ? "copy" : "runtime", receipts: [] });
    extra.get(k).receipts.push({ file: l.file, line: l.line, target_file: l.target_file, name: ({ http: "HTTP ", runs: "runs ", copy: "copy of " })[l.kind] + l.name });
  });
  const all = [...edges, ...extra.values()], linkedBox = new Set(all.flatMap((e) => [e.source, e.target])), ids = new Set(boxes.map((b) => b.id));
  boxes.filter((b) => !linkedBox.has(b.id)).forEach((b) => { // an island: tie it to its strongest co-change partner
    let best = null;
    (S.roles?.cochange || []).forEach(([ra, rb, n]) => {
      const a = roleBox(ra), c = roleBox(rb);
      if (!a || !c || a === c || ![a, c].includes(b.id) || !ids.has(a) || !ids.has(c)) return;
      if (!best || n > best.n) best = { n, other: a === b.id ? c : a };
    });
    if (best) all.push({ source: b.id, target: best.other, kind: "cochange", n: best.n, receipts: [{ name: `changed together in ${best.n} commits` }] });
  });
  return all;
}
function fileList(files, fdoc) {
  return `<ul class="pf">${files.map((f) => `<li data-f="${esc(f)}"><span class="mono">${esc(f.split("/").pop())}</span>${fdoc(f) ? `<span>${esc(fdoc(f))}</span>` : ""}</li>`).join("")}</ul>`;
}
function renderCrumbs() {
  const c = $("#crumbs"), big = S.full.modules.length > GROUP_AT, has = S.roles && S.roles.roles.length;
  const step = (text, attrs, cur) => `<button type="button" ${attrs}${cur ? ' aria-current="true"' : ""}>${esc(text)}</button>`; // a path from the project down, as in a file's path
  let h = "";
  if (S.level === "modules") {
    if (!big && !has && S.full.modules.length <= ROLE_AT) { c.hidden = true; return; }
    const parts = S.focus ? S.focus.split("/") : [];
    h = (has ? step("Parts", `data-lv="${S.roles.areas?.length ? "areas" : "roles"}"`) + `<span>/</span>` : "") + `<button type="button" data-f="" aria-current="${!S.focus}">${esc(S.full.name)}</button>`
      + parts.map((p, i) => `<span>/</span><button type="button" data-f="${esc(parts.slice(0, i + 1).join("/"))}" aria-current="${i === parts.length - 1}">${esc(p)}</button>`).join("")
      + (big ? `<em>${plural(S.full.modules.length, "folder")} and files</em>` : "");
  } else {
    const r = S.roles.roles.find((x) => x.id === S.role), A = (S.roles.areas || []).find((a) => a.id === S.area);
    if (S.roles.areas?.length) {
      h = step(S.full.name, 'data-lv="areas"', S.level === "areas");
      if (S.level !== "areas" && A) h += `<span>/</span>` + step(A.name, `data-area="${esc(A.id)}"`, S.level === "roles");
    } else h = step(S.full.name, 'data-lv="roles"', S.level === "roles");
    if (S.level === "parts") h += `<span>/</span>` + step(S.role === "?" ? "not placed yet" : rname(S.role), `data-role="${esc(S.role)}"`, true);
    if (S.level === "areas") h += `<em>${plural(S.graph.modules.length, "part")}</em>`;
    if (S.hiddenLinks && !S.dense) h += `<em title="Each box keeps its ${KEEP_LINKS} strongest links">${S.hiddenLinks} weak links hidden</em>`;
    if (S.level === "roles" && !A) h += `<em title="${esc(S.roles.how || "")}">${S.roles.status === "confirmed" ? "Grouping confirmed" : "Grouping proposed"}</em>`;
    if (S.level === "parts" && r && S.outside) h += `<em title="${esc(r.purpose || "")}">${plural(S.outside, "import")} to other parts</em>`;
  }
  c.hidden = false;
  c.innerHTML = h + roundLine();
  c.querySelectorAll("[data-f]").forEach((b) => (b.onclick = () => { S.focus = b.dataset.f; regroup(); fitView(); }));
  c.querySelectorAll("[data-lv]").forEach((b) => (b.onclick = () => { S.level = b.dataset.lv; regroup(); fitView(); }));
  c.querySelectorAll("[data-role]").forEach((b) => (b.onclick = () => openRole(b.dataset.role)));
  c.querySelectorAll("[data-area]").forEach((b) => (b.onclick = () => openArea(b.dataset.area)));
}

const inSet = (set, id) => set.has(id) || !!(mod(id)?.members && mod(id).members.some((x) => set.has(x))) || !!(id.includes(":") && mod(id)?.files.some((f) => set.has(f)));

/* ---------------- layout: layered, foundations at the bottom ---------------- */
function layout() {
  const g = S.graph, all = g.modules.map((m) => m.id), ids = all;
  S.lone = null; // the last layout's chips must not be looked up in this one's positions
  // Rank on the directed links left once loop edges are set aside (loopEdges): an acyclic graph. A layered map puts high
  // ranks (importers) on top; the free levels put rank 0 (used by others) on top, as a tree from back end to front end.
  const directed = g.edges.filter((e) => !e.kind || e.kind === "runtime"); // copies and co-change have no direction
  S.back = loopEdges(directed);
  const deps = {};
  directed.forEach((e) => { if (!S.back.has(e)) (deps[e.source] ||= new Set()).add(e.target); });
  const crank = {};
  const r = (c) => (c in crank ? crank[c] : (crank[c] = deps[c] ? 1 + Math.max(...[...deps[c]].map(r)) : 0));
  const rank = Object.fromEntries(ids.map((i) => [i, r(i)]));
  const maxRank = Math.max(0, ...ids.filter((i) => mod(i).kind !== "tests").map((i) => rank[i]));
  ids.forEach((i) => { if (mod(i).kind === "tests") rank[i] = Math.max(rank[i], maxRank + 1); });
  const top = Math.max(0, ...Object.values(rank));
  let rows = [];
  ids.forEach((i) => (rows[top - rank[i]] ||= []).push(i));
  rows = rows.filter(Boolean);
  rows.forEach((row) => row.sort());
  const nb = {};
  ids.forEach((i) => (nb[i] = new Set()));
  g.edges.forEach((e) => { nb[e.source].add(e.target); nb[e.target].add(e.source); });
  const idx = () => Object.fromEntries(rows.flatMap((row) => row.map((id, k) => [id, k - (row.length - 1) / 2])));
  for (let it = 0; it < 8; it++) {
    const order = it % 2 ? [...rows.keys()].reverse() : [...rows.keys()];
    for (const ri of order) {
      const at = idx();
      const bc = (id) => { const ns = [...nb[id]].filter((n) => rows[ri].indexOf(n) < 0); return ns.length ? ns.reduce((a, n) => a + at[n], 0) / ns.length : at[id]; };
      rows[ri].sort((a, b) => bc(a) - bc(b) || a.localeCompare(b));
    }
  }
  const WRAP = 10; // ponytail: a wide rank wraps onto extra rows, so a 40-function rank stays on screen
  rows = rows.flatMap((row) => Array.from({ length: Math.ceil(row.length / WRAP) }, (_, i) => row.slice(i * WRAP, (i + 1) * WRAP)));
  // Areas, roles and parts import each other in rings, so any strict layering is one tall column: they get a stress
  // layout instead (stressLayout). A dense module map layers into a tower too: it becomes a grid, edges on focus only.
  S.free = ["areas", "roles", "parts"].includes(S.level);
  S.dense = !S.free && g.edges.length > DENSE;
  if (S.free) return placeFree(g, all, ids, rank);
  if (S.dense) { const order = rows.flat(), cols = Math.ceil(Math.sqrt(order.length * 1.8)); rows = Array.from({ length: Math.ceil(order.length / cols) }, (_, i) => order.slice(i * cols, (i + 1) * cols)); }
  S.rows = rows.map((row) => row.slice());
  S.pos = {};
  rows.forEach((row, ri) => row.forEach((id, k) => {
    S.pos[id] = { x: (k - (row.length - 1) / 2) * (NODE_W + GAP_X) - NODE_W / 2, y: ri * (NODE_H + GAP_Y) };
  }));
}

// A tree's logic on top of the stress layout: what others use (back ends, cores) sits on top, what uses them (front
// ends, scripts) below, in at most BANDS rows, so the picture reads top to bottom yet never becomes one tall column.
// Inside a row, boxes keep the left-to-right order the stress layout gave them, so linked boxes stay near.
const BANDS = 4;
function placeFree(g, all, ids0, rank) {
  // Boxes with no link at all are not part of the structure: they go to a row of chips under it (drawChip).
  const linkedIds = new Set(g.edges.flatMap((e) => [e.source, e.target]));
  const lone = ids0.filter((i) => !linkedIds.has(i)), ids = ids0.filter((i) => linkedIds.has(i));
  // Inside a function, the other functions sit outside its frame: those its roles use above, those using them below.
  const ghost = new Set(ids.filter((i) => mod(i)?.ghost)), inner = ids.filter((i) => !ghost.has(i));
  const P = stressLayout(ids, g.edges, rank), maxR = Math.max(0, ...inner.map((i) => rank[i] || 0));
  const B = Math.min(BANDS, maxR + 1), rows = Array.from({ length: B }, () => []);
  const directed = new Set(g.edges.filter((e) => !e.kind || e.kind === "runtime").flatMap((e) => [e.source, e.target]));
  // a box with no directed link is a program on its own: it sits with the users at the bottom, not with the cores
  inner.forEach((i) => rows[!directed.has(i) ? B - 1 : maxR ? Math.round(((rank[i] || 0) / maxR) * (B - 1)) : 0].push(i));
  if (ghost.size) {
    const usedHere = new Set(g.edges.filter((e) => ghost.has(e.target) && !ghost.has(e.source)).map((e) => e.target));
    rows.unshift([...ghost].filter((i) => usedHere.has(i)));
    rows.push([...ghost].filter((i) => !usedHere.has(i)));
  }
  rows.forEach((row, b) => {
    row.sort((a, c) => P[a].x - P[c].x || a.localeCompare(c));
    const mean = row.reduce((t, i) => t + P[i].x, 0) / (row.length || 1);
    for (let k = 1; k < row.length; k++) P[row[k]].x = Math.max(P[row[k]].x, P[row[k - 1]].x + NODE_W + GAP_X);
    const shift = mean - row.reduce((t, i) => t + P[i].x, 0) / (row.length || 1);
    row.forEach((i) => { P[i].x = Math.round(P[i].x + shift); P[i].y = b * (NODE_H + GAP_Y * 1.6) + (ghost.size && b > 0 ? 40 : 0) + (ghost.size && b === rows.length - 1 && b > 0 ? 40 : 0); });
  });
  const ys = ids.map((i) => P[i].y), xs = ids.map((i) => P[i].x), x0 = xs.length ? Math.min(...xs) : 0, y1 = ys.length ? Math.max(...ys) + NODE_H : 0;
  // Chips wrap under the structure, about as wide as it is (alone, in a block): one unbroken row of many ran off the stage.
  const span = xs.length ? Math.max(...xs) + NODE_W - x0 : 0, per = Math.max(3, Math.floor((span + 12) / (CHIP_W + 12)) || Math.ceil(Math.sqrt(lone.length * 2)));
  lone.forEach((i, k) => (P[i] = { x: x0 + (k % per) * (CHIP_W + 12), y: y1 + GAP_Y + 34 + Math.floor(k / per) * (CHIP_H + 12), chip: true }));
  S.pos = P; S.rows = rows.filter((r) => r.length); S.lone = lone;
}
// Stress majorization (Gansner, Koren and North 2004), the per-node update with weights d^-2: boxes that import each
// other sit close, the drawing comes nearest to a hand-made one on small graphs. Distance = import hops. Start from the
// import ranks (deterministic, upstream on top); a light pull keeps each import pointing down unless it closes a loop.
// Then boxes are pushed apart until none overlap. ponytail: O(n^2) per sweep, fine for the 7 to 15 boxes of these levels.
function stressLayout(ids, edges, rank) {
  const n = ids.length, ix = Object.fromEntries(ids.map((id, i) => [id, i])), U = 300; // px per hop; a box is 220 wide
  const adj = ids.map(() => new Set());
  edges.forEach((e) => { if (e.source in ix && e.target in ix) { adj[ix[e.source]].add(ix[e.target]); adj[ix[e.target]].add(ix[e.source]); } });
  const d = ids.map((_, s) => {
    const dist = Array(n).fill(Infinity), q = [s];
    dist[s] = 0;
    while (q.length) { const v = q.shift(); adj[v].forEach((w) => { if (dist[w] === Infinity) { dist[w] = dist[v] + 1; q.push(w); } }); }
    return dist;
  });
  const far = 1.4; // boxes with no import path between them sit just beyond a neighbour, not across the screen
  d.forEach((row) => row.forEach((v, j) => (row[j] = (Number.isFinite(v) ? v : far) * U)));
  const P = ids.map((id, i) => ({ x: Math.cos(i * 2.39996) * U * 0.7 * Math.sqrt(i + 1), y: (rank[id] || 0) * U * 0.8 + Math.sin(i * 2.39996) * 20 }));
  for (let it = 0; it < 300; it++) {
    let moved = 0;
    for (let i = 0; i < n; i++) {
      let sx = 0, sy = 0, sw = 0;
      for (let j = 0; j < n; j++) {
        if (i === j) continue;
        const w = 1 / (d[i][j] * d[i][j]), dx = P[i].x - P[j].x, dy = P[i].y - P[j].y, len = Math.hypot(dx, dy) || 1e-6;
        sx += w * (P[j].x + (d[i][j] * dx) / len); sy += w * (P[j].y + (d[i][j] * dy) / len); sw += w;
      }
      if (!sw) continue;
      moved += Math.abs(sx / sw - P[i].x) + Math.abs(sy / sw - P[i].y);
      P[i].x = sx / sw; P[i].y = sy / sw;
    }
    edges.forEach((e) => { // light flow: a directed link that does not close a loop has its caller half a hop below
      if (e.kind === "copy" || e.kind === "cochange" || S.back.has(e) || !(e.source in ix) || !(e.target in ix)) return;
      const a = P[ix[e.source]], b = P[ix[e.target]], gap = U * 0.5 - (a.y - b.y);
      if (gap > 0) { a.y += gap * 0.2; b.y -= gap * 0.2; }
    });
    if (moved < 0.5) break;
  }
  if (innerWidth < 900) P.forEach((p) => (p.x *= 0.5)); // a narrow pane: squeeze sideways; the overlap pass then stacks boxes, so text stays legible
  const W = NODE_W + 48, H = NODE_H + 56;
  for (let pass = 0; pass < 200; pass++) { // remove box overlaps along the axis that overlaps less
    let any = false;
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      const dx = P[j].x - P[i].x, dy = P[j].y - P[i].y, ox = W - Math.abs(dx), oy = H - Math.abs(dy);
      if (ox <= 0 || oy <= 0) continue;
      any = true;
      if (ox / W < oy / H) { const m = ((dx >= 0 ? 1 : -1) * ox) / 2; P[i].x -= m; P[j].x += m; }
      else { const m = ((dy >= 0 ? 1 : -1) * oy) / 2; P[i].y -= m; P[j].y += m; }
    }
    if (!any) break;
  }
  return Object.fromEntries(ids.map((id, i) => [id, { x: Math.round(P[i].x - NODE_W / 2), y: Math.round(P[i].y - NODE_H / 2) }]));
}
// Every map (golden rule 3): each link leaves a box side square to it, the links on one side spread along it in the
// order of their other ends (so they do not cross at the box), and an S or L curve joins the two ports. A link uses
// only sides that face the other box; it prefers the pair facing each other along the map's main direction, then a
// corner (one side up or down, the other sideways), and leaves those when the curve runs far behind another box.
const NORMAL = { top: [0, -1], bottom: [0, 1], left: [-1, 0], right: [1, 0] };
function port(p, side, f) {
  return side === "top" ? [p.x + NODE_W * f, p.y] : side === "bottom" ? [p.x + NODE_W * f, p.y + NODE_H]
    : side === "left" ? [p.x, p.y + NODE_H * f] : [p.x + NODE_W, p.y + NODE_H * f];
}
function sCurve([sx, sy], ss, [tx, ty], ts) {
  const [ax, ay] = NORMAL[ss], [bx, by] = NORMAL[ts];
  tx += bx * 4; ty += by * 4; // room for the arrow head
  const k = ss === ts ? 0 : !ax === !bx ? 0.5 : 0.6, along = (nx) => (nx ? Math.abs(tx - sx) : Math.abs(ty - sy));
  const ds = k ? Math.max(30, along(ax) * k) : 34 + Math.hypot(tx - sx, ty - sy) * 0.18, dt = k ? Math.max(30, along(bx) * k) : ds;
  return [sx, sy, sx + ax * ds, sy + ay * ds, tx + bx * dt, ty + by * dt, tx, ty];
}
const pathOf = (c) => { const f = c.map((v) => v.toFixed(1)); return `M${f[0]},${f[1]} C${f[2]},${f[3]} ${f[4]},${f[5]} ${f[6]},${f[7]}`; };
function routeEdges(g) {
  const boxes = Object.entries(S.pos).filter(([, p]) => !p.chip);
  const hits = (c, a, b) => { // ponytail: 20 samples per curve against every box; fine for the 7 to 30 boxes of a free map
    let n = 0;
    for (let i = 1; i < 20; i++) {
      const t = i / 20, u = 1 - t, w = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
      const x = w[0] * c[0] + w[1] * c[2] + w[2] * c[4] + w[3] * c[6], y = w[0] * c[1] + w[1] * c[3] + w[2] * c[5] + w[3] * c[7];
      if (boxes.some(([id, p]) => id !== a && id !== b && x > p.x - 6 && x < p.x + NODE_W + 6 && y > p.y - 6 && y < p.y + NODE_H + 6)) n++;
    }
    return n;
  };
  const centre = (id) => [S.pos[id].x + NODE_W / 2, S.pos[id].y + NODE_H / 2];
  g.edges.forEach((e) => {
    const a = S.pos[e.source], b = S.pos[e.target], [ax, ay] = centre(e.source), [bx, by] = centre(e.target), dx = bx - ax, dy = by - ay;
    const faces = (p, side, [ox, oy]) => side === "top" ? oy < p.y : side === "bottom" ? oy > p.y + NODE_H : side === "left" ? ox < p.x : ox > p.x + NODE_W;
    const gapX = Math.abs(dx) > NODE_W + 16, gapY = Math.abs(dy) > NODE_H + 16, upright = Math.abs(dy) * NODE_W > Math.abs(dx) * NODE_H * 0.8;
    const tries = [];
    for (const ss of ["top", "bottom", "left", "right"]) for (const ts of ["top", "bottom", "left", "right"]) {
      if (!faces(a, ss, [bx, by]) || !faces(b, ts, [ax, ay])) continue;
      const vs = ss === "top" || ss === "bottom", vt = ts === "top" || ts === "bottom";
      if (vs === vt && !(vs ? gapY : gapX)) continue; // facing sides with no room between them would curl back
      tries.push([ss, ts, vs !== vt ? 1 : vs === upright ? 0 : 2]);
    }
    if (Math.abs(dy) < NODE_H) tries.push(["bottom", "bottom", 3]); // a U under the row, only for boxes side by side
    if (!tries.length) tries.push(dy > 0 ? ["bottom", "top", 0] : ["top", "bottom", 0]);
    let best = null;
    tries.forEach(([ss, ts, rank]) => { // a graze behind a box is fine, a long run behind one is not
      const score = hits(sCurve(port(a, ss, 0.5), ss, port(b, ts, 0.5), ts), e.source, e.target) * 0.5 + rank;
      if (!best || score < best.score) best = { score, ss, ts };
    });
    e._ss = best.ss; e._ts = best.ts;
  });
  const at = {}; // box and side: the link ends there, in the order of their other ends
  g.edges.forEach((e) => { (at[e.source + "|" + e._ss] ||= []).push([e, "s", e.target]); (at[e.target + "|" + e._ts] ||= []).push([e, "t", e.source]); });
  Object.entries(at).forEach(([key, list]) => {
    const side = key.slice(key.lastIndexOf("|") + 1), axis = side === "top" || side === "bottom" ? 0 : 1, n = list.length, step = Math.min(0.2, 0.72 / n);
    list.sort((x, y) => centre(x[2])[axis] - centre(y[2])[axis]);
    list.forEach(([e, end], k) => (e["_f" + end] = 0.5 + (k - (n - 1) / 2) * step));
  });
  g.edges.forEach((e) => (e._d = pathOf(sCurve(port(S.pos[e.source], e._ss, e._fs), e._ss, port(S.pos[e.target], e._ts, e._ft), e._ts))));
}

/* ---------------- drawing ---------------- */
const SVGNS = "http://www.w3.org/2000/svg";
const el = (tag, attrs = {}, parentEl) => {
  const n = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (parentEl) parentEl.appendChild(n);
  return n;
};

const CHIP_W = 170, CHIP_H = 40, RX = 16; // a box's corner; a chip is a pill
function drawFrame(eg) { // the part around its own boxes, so inside and outside read at a glance
  const ids = S.graph.modules.filter((m) => !m.ghost && !S.pos[m.id]?.chip).map((m) => m.id);
  if (!S.graph.frame || !ids.length) return;
  const xs = ids.map((i) => S.pos[i].x), ys = ids.map((i) => S.pos[i].y), pad = 28;
  const x = Math.min(...xs) - pad, y = Math.min(...ys) - pad - 20, w = Math.max(...xs) + NODE_W + pad - x, h = Math.max(...ys) + NODE_H + pad - y;
  el("rect", { class: "frame", x, y, width: w, height: h, rx: 30 }, eg);
  el("text", { class: "frame-name", x: x + 20, y: y + 24 }, eg).textContent = S.graph.frame;
}
// What every box is made of, back to front: the breath of a box the agent works in, its shadow, the sheet, its tint, the ring of the
// box being read, the revision bar. They sit in one group so the box can answer a press as one thing.
function boxBody(n, w, h, rx, stack) {
  const b = el("g", { class: "body" }, n);
  el("rect", { class: "halo", width: w, height: h, rx }, b);
  el("rect", { class: "shade", y: 2, width: w, height: h, rx }, b); // a contact shadow that costs nothing; the soft one is a filter on the sheet
  if (stack) el("rect", { class: "stack", x: 5, y: 6, width: w, height: h, rx }, b);
  el("rect", { class: "card", width: w, height: h, rx }, b);
  el("rect", { class: "fill", width: w, height: h, rx }, b);
  el("rect", { class: "ring", x: -4.5, y: -4.5, width: w + 9, height: h + 9, rx: rx + 4.5 }, b);
  el("rect", { class: "gut", x: 7, y: h > 50 ? 16 : 11, width: 3, height: h - (h > 50 ? 32 : 22), rx: 1.5 }, b);
  return b;
}
function wireBox(n, id) {
  n.addEventListener("pointerdown", (ev) => ev.stopPropagation());
  n.addEventListener("click", (ev) => onNodeClick(id, ev));
  n.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); onNodeClick(id, ev); } });
}
function drawChip(m, ng) { // a box with no link: a small chip under the map, not a vertex of it
  const { x, y } = S.pos[m.id];
  const n = el("g", { class: "node chip", transform: `translate(${x},${y})`, tabindex: 0, role: "button", "data-id": m.id }, ng);
  const b = boxBody(n, CHIP_W, CHIP_H, CHIP_H / 2);
  el("text", { class: "name", x: 17, y: 25 }, b).textContent = boxName(m);
  el("text", { class: "tag", x: CHIP_W - 14, y: 25, "text-anchor": "end", "data-tag": "" }, b);
  el("title", {}, n).textContent = `${boxName(m)}: no import, call, copy or shared history with the rest`;
  wireBox(n, m.id);
}
function drawGraph() {
  const g = S.graph, eg = $("#edges"), ng = $("#nodes"), mx = maxLines();
  eg.innerHTML = ""; ng.innerHTML = "";
  $("#canvas").classList.toggle("many", g.modules.length > 24); // soft shadows are filters: too many of them and the camera stutters
  if (S.free) drawFrame(eg);
  if (S.lone?.length) {
    const x0 = Math.min(...S.lone.map((i) => S.pos[i].x)), y0 = S.pos[S.lone[0]].y;
    el("text", { class: "lone-cap", x: x0, y: y0 - 12 }, eg).textContent = "On their own: no import, call, copy or shared history with the rest";
  }
  routeEdges(g);
  const counts = g.edges.map((e) => e.receipts.length).sort((x, y) => x - y), weak = counts[Math.floor(counts.length / 2)] || 0, wmax = counts[counts.length - 1] || 1;
  g.edges.forEach((e) => {
    const d = e._d;
    e._back = !S.free && S.back.has(e); // closes a loop: the cheapest import to cut (layered maps only)
    e._base = (mod(e.source).kind === "tests" ? "edge from-tests" : "edge") + (e._back ? " back" : "") + (e.kind ? " " + e.kind : "") + (S.free && !e.kind && e.receipts.length < weak ? " weak" : "");
    const sw = S.free ? 1 + 2.2 * Math.sqrt(e.receipts.length / wmax) : 1.2 + Math.min(1.6, Math.log2(e.receipts.length) * 0.8); // free: grows with every import
    e._sw = sw;
    e._el = el("path", { d, class: e._base, "marker-end": "url(#ah)", style: `stroke-width:${sw.toFixed(2)}px` }, eg); // inline: the .edge CSS rule would override an attribute
    const hit = (e._hit = el("path", { d, class: "edge-hit" }, eg));
    hit.addEventListener("pointerdown", (ev) => ev.stopPropagation());
    hit.addEventListener("pointerenter", (ev) => showEdgeTip(ev, e));
    hit.addEventListener("pointermove", moveTip);
    hit.addEventListener("pointerleave", () => { hideTip(); hotEdge(e, false); });
    hit.addEventListener("click", () => pick(e.target));
  });
  g.modules.forEach((m, k) => {
    if (S.pos[m.id]?.chip) return drawChip(m, ng);
    const { x, y } = S.pos[m.id];
    const n = el("g", { class: `node${m.kind === "tests" ? " tests" : ""}`, transform: `translate(${x},${y})`, tabindex: 0, role: "button", "data-id": m.id, style: `--i:${Math.min(k, 24)}` }, ng);
    if (m.group) n.classList.add("group");
    if (m.ghost) n.classList.add("ghost");
    const b = boxBody(n, NODE_W, NODE_H, RX, m.group);
    el("text", { class: "name", x: 18, y: 31 }, b).textContent = boxName(m);
    const what = m.meta ? m.meta : m.group ? plural(m.members.length, "part") : `${parent(m.id) ? parent(m.id) + "/ · " : ""}${plural(m.files.length, "file")}`;
    el("text", { class: "meta", x: 18, y: 50 }, b).textContent = m.ghost ? what : clip(`${what} · ${m.lines.toLocaleString()} ${m.lines === 1 ? "line" : "lines"}`, 36);
    el("rect", { class: "size-bg", x: 18, y: 60, width: NODE_W - 36, height: 3, rx: 1.5 }, b); // how big it is, beside the biggest box here
    el("rect", { class: "size", x: 18, y: 60, width: Math.max(3, (NODE_W - 36) * (m.lines / mx)), height: 3, rx: 1.5 }, b);
    el("text", { class: "tag", x: NODE_W - 16, y: 31, "text-anchor": "end", "data-tag": "" }, b);
    if (m.files.some((f) => S.graph.files[f].error)) n.classList.add("error");
    if (m.doc) el("title", {}, n).textContent = m.doc;
    wireBox(n, m.id);
    n.addEventListener("pointerenter", () => hoverNode(m.id, true));
    n.addEventListener("pointerleave", () => hoverNode(m.id, false));
    n.addEventListener("focus", () => hoverNode(m.id, true));
    n.addEventListener("blur", () => hoverNode(m.id, false));
  });
  paintSelection();
}
const DENSE = 20; // ponytail: 20 edges is a guess at where a node-link picture stops reading
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

function related(id) {
  const dep = new Set(), use = new Set();
  S.graph.edges.forEach((e) => { if (e.source === id) dep.add(e.target); if (e.target === id) use.add(e.source); });
  return { dep, use };
}
function fenced(id) { return !!mod(id)?.files?.some((f) => S.fenceSet.has(f)); } // the agent may edit here
function crossedInto(id) { return !!mod(id)?.files?.some((f) => S.crossSet.has(f)); } // it changed a file here, outside where it said it would stay
function stateWords(id, rel, focus) {
  const w = [];
  if (id === S.picked) w.push("selected");
  if (S.basket.has(id)) w.push("picked for the task");
  if (fenced(id)) w.push(`I’m ${fenceWord()}`);
  if (crossedInto(id)) w.push("I changed a file here, outside where I said I’d stay");
  const told = toldOf(id);
  if (told === "blocked") w.push("kept out: I will not change it");
  if (told === "allowed") w.push("open: I may change it without asking");
  if (focus && rel.dep.has(id)) w.push(`${shown(focus)} uses it`);
  if (focus && rel.use.has(id)) w.push(`uses ${shown(focus)}`);
  const st = S.marks.stats[id];
  if (inSet(S.marks.changed, id)) w.push(st ? `changed, ${st.plus} added and ${st.minus} removed lines` : "changed");
  return w;
}
function diffTag(id) { // a box's added and removed lines; an area, role or part adds up its modules
  const st = S.marks.stats[id] || (mod(id)?.members || []).reduce((a, m) => (S.marks.stats[m] ? { plus: (a?.plus || 0) + S.marks.stats[m].plus, minus: (a?.minus || 0) + S.marks.stats[m].minus } : a), null);
  return st ? `+${st.plus} −${st.minus}` : "";
}
function roundLine() { // golden rule 5: which boxes at this level the last run changed, and which use changed code
  if (!S.marks.changed.size) return "";
  const at = (set) => S.graph.modules.filter((m) => inSet(set, m.id)).map((m) => shown(m.id));
  const ch = at(S.marks.changed), rp = at(S.marks.ripple).filter((x) => !ch.includes(x));
  return `<em class="round">I changed <b>${esc(ch.join(", ") || "nothing on this level")}</b>${rp.length ? ` · uses changed code: ${esc(rp.join(", "))}` : ""}</em>`;
}

function fitName(n, m) { // a box's name gives way to the word beside it, never runs under it
  const name = $(".name", n), tag = $("[data-tag]", n), key = tag.textContent;
  if (n.dataset.fit === key) return;
  n.dataset.fit = key;
  const room = (n.classList.contains("chip") ? CHIP_W - 31 : NODE_W - 34) - (key ? tag.getComputedTextLength() + 10 : 0);
  let t = boxName(m);
  name.textContent = t;
  while (t.length > 2 && name.getComputedTextLength() > room) { t = t.slice(0, -1); name.textContent = t.trimEnd() + "…"; }
}
function paintSelection(hover) {
  if (!S.graph) return;
  const focus = hover || S.picked;
  const rel = focus ? related(focus) : { dep: new Set(), use: new Set() };
  document.querySelectorAll(".node").forEach((n) => {
    const id = n.dataset.id, m = mod(id);
    const here = fenced(id), out = crossedInto(id), ch = inSet(S.marks.changed, id), told = toldOf(id), shut = told === "blocked", free = told === "allowed";
    n.classList.toggle("selected", id === S.picked);
    n.classList.toggle("blocked", shut); // you keep me out of it: a dashed edge, the name struck
    n.classList.toggle("allowed", free); // you let me change it without asking: an ink edge
    n.classList.toggle("basket", S.basket.has(id));
    n.classList.toggle("fenced", here);
    n.classList.toggle("crossed", out);
    n.classList.toggle("dep", !!focus && rel.dep.has(id));
    n.classList.toggle("use", !!focus && rel.use.has(id));
    n.classList.toggle("faded", !!focus && id !== focus && !rel.dep.has(id) && !rel.use.has(id) && !here && !ch && !S.basket.has(id));
    n.classList.toggle("changed", ch);
    // one word beside the name, with the mark that goes with it: where the agent works, what it changed, what it changed
    // outside where it said it would stay. Which boxes a box uses is said by the lit lines and their arrows.
    const chip = n.classList.contains("chip"); // a chip has room for its name and a mark, not for words
    const tag = $("[data-tag]", n), word = chip ? (out ? "outside" : here ? " " : "") : out ? "changed outside" : shut ? "kept out" : here ? fenceWord() : ch ? diffTag(id) || "changed" : free ? "open to me" : "";
    if (tag.dataset.word !== word) {
      tag.dataset.word = word;
      tag.setAttribute("class", `tag ${out ? "cross" : shut ? "" : here ? "fence" : ""}`);
      tag.textContent = "";
      if (here && !out && !shut) el("tspan", { class: "dot" }, tag).textContent = "\u25CF ";
      tag.append(word.trim());
    }
    fitName(n, m);
    const words = stateWords(id, rel, focus);
    n.setAttribute("aria-label", `${shown(id)}, ${plural(m.files.length, "file")}, ${m.lines} lines${words.length ? ", " + words.join(", ") : ""}`);
  });
  document.querySelectorAll("#edges .flow").forEach((f) => f.remove());
  S.graph.edges.forEach((e) => {
    if (!e._el) return; // a graph not drawn yet (a project switch repaints before its first draw)
    const k = !focus ? "" : e.source === focus ? "dep" : e.target === focus ? "use" : "faded";
    // a dense map draws only the focused box's edges
    const quiet = S.dense && (k === "" || k === "faded");
    e._el.setAttribute("class", `${e._base} ${k}${quiet ? " quiet" : ""}`); e._hit.classList.toggle("quiet", quiet);
    e._el.setAttribute("marker-end", k === "dep" ? "url(#ah-dep)" : k === "use" ? "url(#ah-use)" : "url(#ah)");
    // A short glint travels each lit line in import direction. pathLength=100 makes it the same share of any line.
    if (k === "dep" || k === "use") el("path", { d: e._d, class: `flow ${k}`, pathLength: 100 }, $("#edges"));
  });
  renderLegend();
}
let hoverT = 0;
function hoverNode(id, on) {
  clearTimeout(hoverT);
  if (on) paintSelection(id);
  else hoverT = setTimeout(() => paintSelection(), 120);
}
function renderLegend() { // only what is on the map now; a box's mark is drawn as on the box, a link's as the line
  const items = [], edges = S.graph.edges;
  if (S.fenceSet.size) items.push(["k work", "I\u2019m working here"]);
  if (S.marks.changed.size) items.push(["k chg", "I changed it"]);
  if (S.crossSet.size) items.push(["k out", "I changed it, outside where I said I\u2019d stay"]);
  if (S.basket.size) items.push(["k mine", "picked for the task"]);
  const tolds = S.graph.modules.map((m) => toldOf(m.id));
  if (tolds.includes("blocked")) items.push(["k shut", "you keep me out"]);
  if (tolds.includes("allowed")) items.push(["k free", "you let me change it"]);
  const has = (kind) => edges.some((e) => e.kind === kind), kinds = has("runtime") || has("copy") || has("cochange");
  if (edges.some((e) => !e.kind)) items.push(["arrow", kinds ? "imports" : "uses"]);
  if (has("runtime")) items.push(["dash", "calls over HTTP or starts"]);
  if (has("copy")) items.push(["dashdot", "copied code"]);
  if (has("cochange")) items.push(["dot", "changed together"]);
  if (edges.some((e) => e._back)) items.push(["loop", "closes a loop"]);
  const DASH = { arrow: "", dash: "6 4", dashdot: "8 3 2 3", dot: "1.5 4", loop: "10 4" };
  $("#legend").innerHTML = items.map(([c, t]) => `<span>${c in DASH
    ? `<svg width="26" height="8" viewBox="0 0 26 8" aria-hidden="true"><path d="M1 4H${c === "arrow" ? 20 : 25}" fill="none" stroke="var(${c === "loop" ? "--ink-2" : "--ink-3"})" stroke-width="1.6" stroke-linecap="round" stroke-dasharray="${DASH[c]}"/>${c === "arrow" ? `<path d="M18 1l7 3-7 3 1.8-3z" fill="var(--ink-3)"/>` : ""}</svg>`
    : `<i class="${c}"></i>`}${esc(t)}</span>`).join("");
}

/* ---------------- camera: 1:1 pan, zoom at pointer, critically damped spring for fit/focus ---------------- */
function applyCam() { $("#world").setAttribute("transform", `translate(${S.cam.x},${S.cam.y}) scale(${S.cam.k})`); }
function springTo(target) {
  S.camTarget = target;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { Object.assign(S.cam, target); S.camV = { x: 0, y: 0, k: 0 }; applyCam(); return; }
  if (S.raf) return;
  $("#canvas").classList.add("moving"); // soft shadows rest while the camera moves
  let last = performance.now();
  const response = 0.62, stiff = (2 * Math.PI / response) ** 2, damp = (4 * Math.PI) / response;
  const step = (now) => {
    const dt = Math.min(0.032, (now - last) / 1000); last = now;
    let moving = false;
    for (const k of ["x", "y", "k"]) {
      const t = S.camTarget[k], x = S.cam[k];
      S.camV[k] += (-stiff * (x - t) - damp * S.camV[k]) * dt;
      S.cam[k] += S.camV[k] * dt;
      if (Math.abs(S.cam[k] - t) > (k === "k" ? 0.0005 : 0.3) || Math.abs(S.camV[k]) > (k === "k" ? 0.002 : 1)) moving = true;
    }
    applyCam();
    if (moving) S.raf = requestAnimationFrame(step);
    else { Object.assign(S.cam, S.camTarget); S.camV = { x: 0, y: 0, k: 0 }; applyCam(); S.raf = 0; $("#canvas").classList.remove("moving"); }
  };
  S.raf = requestAnimationFrame(step);
}
function stopSpring() { if (S.raf) cancelAnimationFrame(S.raf); S.raf = 0; S.camV = { x: 0, y: 0, k: 0 }; $("#canvas").classList.remove("moving"); }
function bounds() {
  const xs = Object.values(S.pos);
  if (!xs.length) return { x0: 0, y0: 0, x1: 1, y1: 1 };
  return { x0: Math.min(...xs.map((p) => p.x)) - 30, y0: Math.min(...xs.map((p) => p.y)) - 24,
           x1: Math.max(...xs.map((p) => p.x + NODE_W)) + 30, y1: Math.max(...xs.map((p) => p.y + NODE_H)) + 24 };
}
function viewport() { // what is left for the graph: beside the card (above it on a narrow page), above the composer and the legend
  const c = $("#canvas").getBoundingClientRect(), card = $("#pick"), task = $("#task"), foot = $("#foot");
  const w = c.width || innerWidth, h = c.height || innerHeight, open = !card.hidden, sheet = open && card.offsetWidth > w * 0.7;
  const taskH = task.hidden ? 0 : task.offsetHeight, footH = foot.offsetParent ? foot.offsetHeight + 12 : 0;
  return { w: w - (open && !sheet ? card.offsetWidth + 14 : 0), h, bottom: Math.max(20, taskH + (sheet ? card.offsetHeight + 14 : footH) + 10) };
}
function fitView(animate = true) {
  const b = bounds(), v = viewport(), top = $("#crumbs").hidden ? 10 : $("#crumbs").offsetHeight + 14; // below the path
  const most = S.graph.modules.length <= 8 ? 1.4 : 1.2; // a handful of boxes may fill the stage; more than that keep their reading size
  const k = Math.min(most, Math.max(0.35, Math.min((v.w - 28) / (b.x1 - b.x0), (v.h - v.bottom - top) / (b.y1 - b.y0))));
  const t = { k, x: v.w / 2 - ((b.x0 + b.x1) / 2) * k, y: top + (v.h - v.bottom - top) / 2 - ((b.y0 + b.y1) / 2) * k };
  if (animate) springTo(t); else { stopSpring(); Object.assign(S.cam, t); applyCam(); }
}
function revealNode(id) {
  if (!S.pos[id]) return; // not drawn at this level (a function view, say)
  const p = S.pos[id], v = viewport(), k = S.cam.k;
  const sx = S.cam.x + p.x * k, sy = S.cam.y + p.y * k, w = NODE_W * k, h = NODE_H * k;
  let dx = 0, dy = 0;
  if (sx < 20) dx = 20 - sx; else if (sx + w > v.w - 20) dx = v.w - 20 - (sx + w);
  const top = $("#crumbs").hidden ? 16 : $("#crumbs").offsetHeight + 14;
  if (sy < top) dy = top - sy; else if (sy + h > v.h - v.bottom) dy = v.h - v.bottom - (sy + h);
  if (dx || dy) springTo({ x: S.cam.x + dx, y: S.cam.y + dy, k });
}
function zoomAt(f, cx, cy) {
  stopSpring(); S.userCam = true;
  const k = Math.min(2.2, Math.max(0.25, S.cam.k * f));
  S.cam.x = cx - ((cx - S.cam.x) * k) / S.cam.k;
  S.cam.y = cy - ((cy - S.cam.y) * k) / S.cam.k;
  S.cam.k = k;
  applyCam();
}
function wireCanvas() {
  const c = $("#canvas");
  let drag = null;
  c.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    stopSpring();
    c.setPointerCapture(e.pointerId);
    drag = { x: e.clientX, y: e.clientY, cx: S.cam.x, cy: S.cam.y, moved: false };
    c.classList.add("panning");
  });
  c.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) { drag.moved = true; S.userCam = true; }
    S.cam.x = drag.cx + dx; S.cam.y = drag.cy + dy; applyCam();
  });
  const end = (e) => {
    if (!drag) return;
    if (!drag.moved && e.type === "pointerup" && S.picked) unpick();
    drag = null; c.classList.remove("panning");
  };
  c.addEventListener("pointerup", end);
  c.addEventListener("pointercancel", end);
  c.addEventListener("dblclick", () => { S.userCam = false; fitView(); });
  c.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = c.getBoundingClientRect(), cx = e.clientX - r.left, cy = e.clientY - r.top;
    const trackpad = e.deltaMode === 0 && (Math.abs(e.deltaX) > 0 || Math.abs(e.deltaY) < 40);
    if (e.ctrlKey || e.metaKey) zoomAt(Math.exp(-e.deltaY * 0.01), cx, cy);
    else if (trackpad) { stopSpring(); S.userCam = true; S.cam.x -= e.deltaX; S.cam.y -= e.deltaY; applyCam(); }
    else zoomAt(Math.exp(-e.deltaY * (e.deltaMode ? 0.06 : 0.0022)), cx, cy);
  }, { passive: false });
  addEventListener("resize", () => { if (!S.userCam) fitView(false); });
}

/* ---------------- edge tooltip (keyboard users get the same receipts in the panel) ---------------- */
// What one module takes from another, by name: the functions and classes behind an import arrow.
const takes = (e) => [...new Set(e.receipts.map((r) => r.name).filter(Boolean))];
// Golden rule 3: hovering a line says in plain words what the link is and what it means for a change, with its
// evidence counted; the line and its two boxes light up. No lists of names to decode.
function readEdge(e) {
  const a = `<b>${esc(shown(e.source))}</b>`, b = `<b>${esc(shown(e.target))}</b>`, r = e.receipts;
  const few = (xs) => xs.slice(0, 3).map((x) => `<code>${esc(x)}</code>`).join(", ") + (xs.length > 3 ? ` and ${xs.length - 3} more` : "");
  const uniq = (xs) => [...new Set(xs)];
  if (e.kind === "runtime") {
    const http = uniq(r.filter((x) => x.name.startsWith("HTTP ")).map((x) => x.name.slice(5)));
    const runs = uniq(r.filter((x) => x.name.startsWith("runs ")).map((x) => x.name.slice(5)));
    return [http.length && `${a} calls ${plural(http.length, "HTTP route")} of ${b}: ${few(http)}.`,
      runs.length && `${a} starts ${few(runs)} from ${b}.`,
      `If ${b} changes them, ${a} breaks with no import error to warn you. Give me both, or leave them as they are.`].filter(Boolean);
  }
  if (e.kind === "copy") {
    const files = uniq(r.map((x) => x.file.split("/").pop()));
    return [`${a} keeps copies of ${plural(files.length, "file")} from ${b}: ${few(files)}.`, `A fix in one usually belongs in the other too.`];
  }
  if (e.kind === "cochange") {
    const n = e.n || 0;
    return [`${a} and ${b} were changed in the same commit ${n === 1 ? "once" : `${n} times`}.`,
      n < 3 ? "Weak evidence: no import or call links them, so they mostly change apart." : "They tend to change together: a task in one often needs the other."];
  }
  const names = takes(e);
  return [`${a} uses ${names.length ? `${plural(names.length, "name")} from ${b}: ${few(names)}` : `${b} as a whole`} (${plural(r.length, "import line")}).`,
    `Editing ${b} can break ${a}. With a task in ${a} alone, I read ${b} but leave it as it is.`];
}
function showEdgeTip(ev, e) {
  const t = $("#tip");
  t.innerHTML = readEdge(e).map((line, k) => `<p${k ? ' class="so"' : ""}>${line}</p>`).join("");
  t.classList.add("show"); moveTip(ev);
  hotEdge(e, true);
}
function linkPhrase(e) { // the side bar's few words for a link: what kind, how much
  const r = e.receipts, uniq = (xs) => new Set(xs).size;
  if (e.kind === "runtime") {
    const http = uniq(r.filter((x) => x.name.startsWith("HTTP ")).map((x) => x.name)), runs = uniq(r.filter((x) => x.name.startsWith("runs ")).map((x) => x.name));
    return [http && `calls ${plural(http, "HTTP route")}`, runs && `starts ${plural(runs, "file")}`].filter(Boolean).join(" · ");
  }
  if (e.kind === "copy") return `copies of ${plural(uniq(r.map((x) => x.file)), "file")}`;
  if (e.kind === "cochange") return e.n === 1 ? "changed together once" : `changed together ${e.n} times`;
  const n = takes(e).length;
  return `${n ? `uses ${plural(n, "name")}` : "imports it"} · ${plural(r.length, "line")}`;
}
function fileGroups(m) { // files under the level below: a function by role, a role by part, a part by folder
  const by = new Map(), add = (k, f) => (by.get(k) || by.set(k, []).get(k)).push(f);
  const fr = fileRoles(), parts = (S.roles?.roles || []).find((r) => r.id === m.role)?.parts || {};
  m.files.forEach((f) => add(m.area ? rname(fr[f]) : m.role ? parts[f] || "other" : (f.includes("/") ? f.slice(0, f.lastIndexOf("/") + 1) : "./"), f));
  return [...by].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0])).map(([k, fs]) => [k, fs.sort()]);
}
function hotEdge(e, on) { // the hovered line and its two boxes light up a little
  e._el.classList.toggle("hot", on);
  e._el.style.strokeWidth = on ? `${(e._sw || 1.4) + 1.6}px` : `${e._sw || 1.4}px`;
  [e.source, e.target].forEach((id) => document.querySelector(`.node[data-id="${CSS.escape(id)}"]`)?.classList.toggle("hot", on));
}
function moveTip(ev) { const t = $("#tip"); t.style.left = Math.min(ev.clientX + 14, innerWidth - t.offsetWidth - 10) + "px"; t.style.top = Math.min(ev.clientY + 16, innerHeight - t.offsetHeight - 10) + "px"; }
function hideTip() { $("#tip").classList.remove("show"); }

/* ---------------- where the agent works, and a task given from here ---------------- */
function onNodeClick(id, ev) { // a click reads the box; with Shift (or Ctrl, Cmd) it goes into the task, or out of it
  if (ev && (ev.shiftKey || ev.ctrlKey || ev.metaKey)) toggleTask(id);
  else pick(id);
}
function toggleTask(id, fromCard) {
  const adding = !S.basket.has(id);
  adding ? S.basket.add(id) : S.basket.delete(id);
  const sheet = fromCard && adding && $("#pick").offsetWidth > $("#canvas").offsetWidth * 0.7; // a narrow page: the card makes way for the composer
  if (sheet) unpick(); else if (S.picked) pick(S.picked); // the card's button follows
  drawTask();
  if (adding) { if (S.userCam) revealNode(id); if (fromCard && !sheet) $("#tasktext")?.focus({ preventScroll: true }); }
}
const fwd = (s) => String(s || "").replace(/\\/g, "/");
async function pollAgent() { // what the agent is doing, from the same story the Agent page tells: the status line is driven by it
  if (document.hidden) return;
  let r;
  try { r = await api(`/api/story?${q()}`); } catch { return; }
  S.story = r;
  const waits = r.state === "asking" || r.state === "asked", a = $("#toAgent");
  a.classList.toggle("waiting", waits); // a pink mark inside the pill: the header keeps the Agent page's measure
  a.title = waits ? "I\u2019m waiting for your answer" : "";
  const asks = (r.others || []).find((o) => o.state === "asking" || o.state === "asked"); // the tab says it whichever project is shown
  document.title = ["asking", "asked", "answered"].includes(r.state) || !asks ? tabTitle(r.state, r.name, "Map") : tabTitle(asks.state, asks.name, "Map");
  paintWork();
}
// the Agent page's tab names, so the strip reads the same whichever page is open
const tabTitle = (state, name, page) => state === "asking" ? `\u25cf Answer needed: ${name}` : state === "asked" ? `\u25cb Question open: ${name}`
  : state === "answered" ? `\u2713 Answered: ${name}` : `${name}: ${page}`;
const BUSY = ["working", "asking", "asked", "answered"];
function agentState() { // one word for the page: the story's, or what this page knows before the story does
  const w = S.work, st = S.story?.state || "";
  if (!S.full || !w || !S.story) return "";
  if (!w.may.length && S.roles?.modules_file === false) return "new"; // its parts were never saved: the hooks are silent here
  if (w.pending && w.by === "map" && !BUSY.includes(st)) return "ready"; // a task given here, not pasted into Claude Code yet
  return st;
}
const fenceWord = () => ({ working: "working here", ready: "ready", answered: "ready", asking: "waiting here", asked: "waiting here" })[agentState()] || "";
async function pollWork() {
  if (document.hidden || !S.full) return;
  let r;
  try { r = await api(`/api/work?${q()}`); } catch { return; }
  const key = JSON.stringify(r);
  if (key === S.workKey) return;
  S.workKey = key; S.work = r; paintWork();
}
function paintWork() { // the boxes the agent may edit, the ones it changed, and the ones it changed outside its place
  const w = S.work;
  if (!w || !S.full) return;
  const under = (paths) => new Set(Object.keys(S.full.files).filter((f) => paths.some((p) => { p = fwd(p).replace(/\/$/, ""); return f === p || f.startsWith(p + "/") || (p === "." && !f.includes("/")); })));
  S.fenceSet = fenceWord() ? under(w.may) : new Set(); // the fence file outlives the agent: a stopped agent is nowhere
  S.crossSet = new Set(w.crossed.filter((c) => !c.undone).map((c) => c.path));
  S.marks = { changed: new Set([...w.changed, ...w.changed.filter((f) => f.endsWith(".py")).map((f) => moduleOf(f))]), ripple: new Set(), stats: {} };
  document.body.dataset.agent = agentState(); // the boxes breathe only while it works
  paintSelection(); renderCrumbs(); paintStatus();
}
const hm = (at) => new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
function daysAgo(at) { const d = new Date(at * 1000), n = new Date(); return Math.round((new Date(n.getFullYear(), n.getMonth(), n.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5); }
const dayName = (at) => new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "long" });
// One line under the header, in the agent's words, as the Agent page's state line: what it is doing and where, what it
// changed, a question waiting for you (here or in another project); or, in a project whose parts were never saved, the
// question that starts everything (it can only stay in a part once the project has parts on file).
let statusWas = null;
function paintStatus() {
  const bar = $("#runbar"), w = S.work, state = agentState(), s = S.story, evs = s?.events || [];
  $("#editparts").hidden = !S.full || state === "new";
  const n = (k, word) => `<span class="num">${k}</span> ${word}${k === 1 ? "" : "s"}`;
  const where = w ? esc(w.label || w.may.join(", ")) : "", changed = w?.changed.length ? `${n(w.changed.length, "file")} changed` : "";
  const answer = `<a class="others" href="/#p=${S.p}">Answer<span class="go"> on the Agent page</span></a>`;
  let h = "";
  if (state === "new") h = `<p class="now">I don\u2019t know this project yet.</p><span class="sub">Are these its parts?</span>`
    + `<button type="button" class="btn primary" data-save>Yes, save them</button><span class="sub quiet">You can rename, split or merge them later.</span>`;
  else if (state === "working") {
    const out = S.crossSet.size;
    h = `<p class="now">I\u2019m working${where ? ` in ${where}` : ""}.</p>`
      + `<span class="sub">${[w.task && `\u201C${esc(clip(w.task, 90))}\u201D`, changed].filter(Boolean).join(" \u00b7 ")}</span>`
      + (out ? `<a class="others" href="#p=${S.p}" data-out>${plural(out, "change")} outside it.<span class="go"> Show me where</span></a>` : "");
  } else if (state === "asking") h = `<p class="now">I need your answer.</p><span class="sub">I\u2019m waiting${where ? ` in ${where}` : ""}.</span>${answer}`;
  else if (state === "asked") h = `<p class="now">I still need your answer.</p><span class="sub">I stopped waiting${where ? ` in ${where}` : ""}.</span>${answer}`;
  else if (state === "answered") h = `<p class="now">I have your answer.</p><span class="sub">Send me any message in Claude Code and I\u2019ll start.</span>`;
  else if (state === "ready") h = `<p class="now">Ready in ${where}.</p><span class="sub">Paste the task into Claude Code.</span>`;
  else if (state) {
    const at = (evs.findLast((e) => e.kind === "stop") || evs.at(-1))?.at || s.seen, k = at ? daysAgo(at) : 0;
    h = `<p class="now">${!at ? "I\u2019m not working right now." : k === 0 ? `I stopped at ${hm(at)}.` : k === 1 ? `I stopped yesterday at ${hm(at)}.` : `I stopped on ${dayName(at)}.`}</p>`
      + `<span class="sub">${[at && where ? `I was in ${where}.` : "Pick a box and give me a task there.", changed].filter(Boolean).join(" \u00b7 ")}</span>`;
  }
  if (state && state !== "new") { // where else I am: a question first, then work; a project where I stopped is not news
    const by = (ks) => (s.others || []).filter((o) => ks.includes(o.state));
    const line = (lead, os, cls) => os.length ? `<a class="others${cls}" href="/#p=${os[0].i}">${lead}${esc(os.map((o) => o.name).join(" and "))}.</a>` : "";
    h += line("I need your answer in ", by(["asking", "asked"]), "") + line("I have your answer in ", by(["answered"]), " also") + line("I\u2019m also working in ", by(["working"]), " also");
  }
  if (h === statusWas) return; // the same words: nothing arrives again
  statusWas = h; bar.dataset.state = state; bar.innerHTML = h;
  $("[data-out]", bar)?.addEventListener("click", (ev) => { ev.preventDefault(); const f = [...S.crossSet][0]; if (f) showFile(f); }); // the part's card holds Undo
  $("[data-save]", bar)?.addEventListener("click", async (ev) => {
    ev.currentTarget.disabled = true;
    if (await rolesDo("save_modules", {}, "Saved. I\u2019ll work by these parts. Change them any time with Edit parts.")) await loadGraph(false);
    paintStatus();
  });
  if (S.graph && !S.userCam) fitView(); // the line may have changed the stage's height
}
/* ---------------- telling the agent about a part, while it works ----------------
   A box stands for one part of .mod/project.mod when every file in it that has a part has the same one: at the top
   level that is the box itself, deeper down it is the part the box sits in, and what you say there goes for the whole
   part. A box that spans several parts, or none (tests), has nothing to tell. On the part's card: a sentence, let it
   change the part, keep it out (or let it back in), send it there next, and Undo when the agent changed the part
   outside where it started. Each is one POST to /api/steer (or /api/undo); the agent gets it before its next step. */
const isTest = (p) => { const s = p.split("/"); return s.slice(0, -1).some((x) => x === "tests" || x === "test") || s.at(-1).startsWith("test_") || s.at(-1) === "conftest.py"; };
function lineMatches(line, path) { // mirrors modules.match
  let p = line.replace(/\\/g, "/");
  p = p === "." || p === "./" ? "" : p.startsWith("./") ? p.slice(2) : p;
  if (p.endsWith("/")) return path.startsWith(p);
  if (/[*?[]/.test(p)) return new RegExp("^" + p.replace(/[.+^${}()|\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".") + "$").test(path);
  return path === p || path.startsWith(p + "/");
}
function ownerOf(path) { // mirrors modules.owner: the part whose longest line matches; none for a test file
  if (isTest(path)) return null;
  let best = null, len = -1;
  for (const m of S.parts) for (const p of m.paths || []) if (p.length > len && lineMatches(p, path)) { best = m.name; len = p.length; }
  return best;
}
function partOf(id) {
  if (S.partOf.has(id)) return S.partOf.get(id);
  const owners = new Set((mod(id)?.files || []).map(ownerOf).filter(Boolean)), part = owners.size === 1 ? [...owners][0] : null;
  S.partOf.set(id, part);
  return part;
}
const toldOf = (id) => { const p = partOf(id); return (p && S.mods[p]?.steer) || null; }; // "blocked", "allowed" or nothing
async function pollSteer() { // what you told me about each part, and what I changed outside where I started: from the Agent page's data
  if (document.hidden || !S.full) return;
  const p = S.p;
  let m;
  try { m = await api(`/api/mind?${q()}`); } catch { return; }
  if (p !== S.p) return;
  const mods = {};
  for (const x of m.project?.modules || []) mods[x.id] = { steer: x.steer || null, outside: false, undo: [], undone: false };
  for (const t of m.trees || []) for (const b of t.branches || []) if (b.outside && mods[b.id] && !mods[b.id].outside) Object.assign(mods[b.id], { outside: true, undo: b.undo || [], undone: !!b.undone });
  const key = JSON.stringify(mods);
  if (key === S.steerKey) return;
  S.steerKey = key; S.mods = mods;
  paintSelection(); drawSteer();
}
const SEND_UP = `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 13V3.5M3.8 7.4 8 3.2l4.2 4.2"/></svg>`;
function drawSteer() {
  const box = $("#steer"), id = S.picked;
  if (!box) return;
  const part = id && agentState() !== "new" ? partOf(id) : null;
  if (!part) { box.hidden = true; box.dataset.k = ""; box.innerHTML = ""; return; }
  const st = S.mods[part] || { steer: null, outside: false, undo: [], undone: false }, key = JSON.stringify([id, part, st]);
  if (box.dataset.k === key) return; // the same as drawn: a sentence being typed stays as it is
  const was = $("input", box), typed = was?.value || "", focused = !!was && document.activeElement === was;
  const shut = st.steer === "blocked", free = st.steer === "allowed", whole = shown(id) !== part;
  const act = (kind, text, title) => `<button type="button" class="btn" data-kind="${kind}" title="${esc(title)}">${text}</button>`;
  const go = act("goto", "Work here next", `It goes to ${part} next, and may change it.`), let_ = act("allow", "Let it change this", `It may change ${part} without asking first.`);
  box.dataset.k = key; box.hidden = false;
  box.setAttribute("role", "group"); box.setAttribute("aria-label", `Tell the agent about ${part}`);
  box.innerHTML = `<h4>While it works${shut ? "<i>kept out</i>" : free ? "<i>it may change this</i>" : ""}</h4>`
    + (whole ? `<p class="sw">This is in ${esc(part)}. What you say goes for all of ${esc(part)}.</p>` : "")
    + `<div class="sfield"><input type="text" maxlength="500" autocomplete="off" enterkeyhint="send" placeholder="Tell it something" aria-label="Tell it something about ${esc(part)}"><button type="button" aria-label="Send" disabled>${SEND_UP}</button></div>`
    + `<div class="sacts">${shut ? act("unblock", "Let it back in", `It may change ${part} again, and asks first as before.`) + let_ + go
        : go + (free ? "" : let_) + act("block", "Keep it out", `It will not change ${part}.`)}</div>`
    + (st.outside ? `<p class="sundo">${st.undone ? "I put it back as it was." : `<span>I changed it, outside where I started.</span>${st.undo.length ? `<button type="button" class="btn primary" data-undo>Undo</button>` : ""}`}</p>` : "");
  const inp = $("input", box), send = $(".sfield button", box);
  inp.value = typed; send.disabled = !typed.trim();
  if (focused) inp.focus({ preventScroll: true });
  const say = () => { const t = inp.value.trim(); if (!t) return; inp.value = ""; send.disabled = true; steerDo({ kind: "note", module: part, text: t }); };
  inp.oninput = () => { send.disabled = !inp.value.trim(); };
  inp.onkeydown = (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); say(); } };
  send.onclick = say;
  box.querySelectorAll("[data-kind]").forEach((b) => (b.onclick = () => steerDo({ kind: b.dataset.kind, module: part }, b)));
  const un = $("[data-undo]", box);
  if (un) un.onclick = async () => { // every edit it made in this part outside where it started, put back at once
    un.disabled = true;
    try { await api(`/api/undo?${q()}`, { ns: st.undo }); } catch (e) { un.disabled = false; toast(`I couldn’t put it back: ${e.message}`, false); return; }
    toast("Put back as it was."); S.workKey = null; pollWork(); pollSteer();
  };
}
async function steerDo(body, btn) {
  if (btn) btn.disabled = true;
  try { await api(`/api/steer?${q()}`, body); } catch (e) { if (btn) btn.disabled = false; toast(`That didn’t go through (${e.message}). Try again.`, false); return; }
  toast("Sent. It will see this before its next step.");
  pollSteer();
}

/* Boxes picked on the map and one sentence: the task you paste into Claude Code. The agent stays in those boxes; if the
   task needs a file outside them it says why and goes on, and the Agent page shows it with an undo. */
function scopeOf(id) { // what a box means to the guard: a module of .mod/project.mod by name, else its folder or files
  const m = mod(id);
  if (id.startsWith("area:")) return ["@module:" + ((S.roles?.areas || []).find((a) => a.id === id.slice(5))?.name || id.slice(5))];
  if (id.includes(":") || m?.group) return m.files;
  return [id.endsWith("/") ? id.slice(0, -1) : id];
}
// The composer is the Agent page's: one field, one ink button. The boxes it is for sit in the field as ink chips. Once
// the task is copied the boxes are the agent's (pink on the map, pink here) and the field keeps the line until closed.
const T = { draft: "", sent: null, chips: new Set() };
const allOf = (xs) => (xs.length < 2 ? xs[0] || "" : xs.length === 2 ? xs.join(" and ") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
function drawTask() {
  const form = $("#task"), ids = [...S.basket].filter((id) => mod(id));
  if (ids.length) T.sent = null; // picking again starts a new task
  const open = !!(ids.length || T.sent), was = !form.hidden;
  form.hidden = !open; $("#stage").classList.toggle("tasking", open);
  paintSelection();
  if (!open) { T.chips.clear(); taskRoom(); return; }
  const names = T.sent ? T.sent.names : ids.map((id) => mod(id).label || shown(id)), where = allOf(names);
  if (T.sent) {
    const { line, ok } = T.sent;
    form.innerHTML = `<div class="field sent"><div class="in"><span class="tboxes">${names.map((x) => `<span class="tbox there"><span>${esc(x)}</span></span>`).join("")}</span>`
      + `<textarea id="tasktext" rows="1" readonly aria-label="The line to paste into Claude Code"></textarea></div>`
      + (line ? ok ? `<button type="button" class="send done" id="tasksend" title="Copy it again">${ICON.check}<span>Copied</span></button>`
        : `<button type="button" class="send" id="tasksend" title="Copy for Claude Code">${ICON.copy}<span>Copy</span></button>` : "") + `</div>`
      + `<p class="hint" id="tasknote">${!line ? `Now tell me what to do in Claude Code. I\u2019ll stay in ${esc(where)}.` : ok ? `Copied. Paste it into Claude Code. I\u2019ll stay in ${esc(where)}.` : `I couldn\u2019t copy it. Press Ctrl+C, then paste it into Claude Code. I\u2019ll stay in ${esc(where)}.`}`
      + ` <button type="button" class="text-btn" data-done>Close</button></p>`;
    const t = $("#tasktext");
    t.value = line; growTask(t);
    if ($("#tasksend")) $("#tasksend").onclick = () => { // the button says only what happened
      t.select(); let did = false; try { did = document.execCommand("copy"); } catch {}
      if (did !== ok) { T.sent.ok = did; drawTask(); }
    };
    $("[data-done]", form).onclick = () => { T.sent = null; drawTask(); };
    taskRoom();
    return;
  }
  form.innerHTML = `<div class="field"><div class="in"><span class="tboxes">${ids.map((id, k) => `<span class="tbox${T.chips.has(id) ? "" : " new"}"><span>${esc(names[k])}</span>`
      + `<button type="button" data-drop="${esc(id)}" aria-label="Take ${esc(names[k])} out of the task">${ICON.x}</button></span>`).join("")}</span>`
    + `<textarea id="tasktext" rows="1" placeholder="${esc(ids.length > 2 ? "What should I do in these?" : `What should I do in ${where}?`)}" aria-label="What I should do there"></textarea></div>`
    + `<button type="button" class="send" id="tasksend" title="Copy for Claude Code (Enter)">${ICON.copy}<span>Copy for Claude Code</span></button></div>`
    + `<p class="hint" id="tasknote">I\u2019ll stay in ${esc(where)}. If the task needs more, I\u2019ll say why.<span class="more"> Shift-click a box to add it.</span></p>`;
  T.chips = new Set(ids);
  const t = $("#tasktext");
  t.value = T.draft; growTask(t);
  t.addEventListener("input", () => { T.draft = t.value; growTask(t); });
  t.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#tasksend").click(); } });
  form.querySelectorAll("[data-drop]").forEach((b) => (b.onclick = () => { S.basket.delete(b.dataset.drop); if (S.picked) pick(S.picked); drawTask(); }));
  $("#tasksend").onclick = async () => {
    const label = allOf(names);
    let r;
    try { r = await api(`/api/dispatch?${q()}`, { files: [...new Set(ids.flatMap(scopeOf))], label, task: t.value }); }
    catch (e) { toast(e.message, false); return; }
    let ok = false;
    if (r.line) { t.value = r.line; t.select(); try { ok = document.execCommand("copy"); } catch {} } // works where the async clipboard is not allowed (an editor's web view)
    T.sent = { names, line: r.line || "", ok }; T.draft = "";
    S.basket.clear(); if (S.picked) pick(S.picked); // handed over: the boxes are the agent's now
    drawTask();
    if (r.line && !ok) $("#tasktext").select();
    S.workKey = null; await pollWork(); pollAgent();
  };
  if (!was) taskRoom();
}
function growTask(t) { t.style.height = "40px"; t.style.height = Math.min(128, t.scrollHeight) + "px"; }
function taskRoom() { // the map keeps clear of the composer: the stage knows its height, and a view the person has not moved fits again
  const form = $("#task"), h = form.hidden ? 0 : form.offsetHeight;
  document.documentElement.style.setProperty("--task-h", h + "px");
  if (S.graph && !S.userCam) fitView();
}

/* ---------------- tests, toast, theme, search, resize ---------------- */
let toastT = 0;
function toast(text, ok = true, ms = 4200, onclick) {
  const t = $("#toast");
  $("#ttext").textContent = text;
  t.classList.toggle("bad", !ok);
  t.classList.add("show");
  t.onclick = onclick || (() => t.classList.remove("show"));
  clearTimeout(toastT);
  toastT = setTimeout(() => t.classList.remove("show"), ms);
}
function wireSearch() {
  const input = $("#find"), list = $("#findlist");
  let hits = [], at = 0;
  const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); };
  const draw = () => {
    const t = input.value.trim().toLowerCase();
    if (!S.graph) return; // a big project's first scan is still running
    hits = S.graph.modules.filter((m) => !t || boxName(m).toLowerCase().includes(t) || (m.doc || "").toLowerCase().includes(t)).slice(0, 12); // the boxes on screen
    at = Math.min(at, Math.max(0, hits.length - 1));
    list.innerHTML = hits.map((m, i) => `<li role="option" id="fo${i}" aria-selected="${i === at}" data-id="${esc(m.id)}">${esc(boxName(m))}<span>${m.lines.toLocaleString()} lines</span></li>`).join("") || `<li aria-disabled="true">No box by that name here.</li>`;
    list.hidden = false; input.setAttribute("aria-expanded", "true");
    input.setAttribute("aria-activedescendant", hits.length ? `fo${at}` : "");
  };
  const choose = (id) => { close(); input.value = ""; pick(id); revealNode(id); };
  input.addEventListener("input", () => { at = 0; draw(); });
  input.addEventListener("focus", draw);
  input.addEventListener("blur", () => setTimeout(close, 150));
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { at = Math.min(hits.length - 1, at + 1); draw(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { at = Math.max(0, at - 1); draw(); e.preventDefault(); }
    else if (e.key === "Enter" && hits[at]) { choose(hits[at].id); e.preventDefault(); }
    else if (e.key === "Escape") { close(); input.blur(); }
  });
  list.addEventListener("mousedown", (e) => { const li = e.target.closest("li[data-id]"); if (li) choose(li.dataset.id); });
}

/* ---------------- wiring ---------------- */
const typing = () => /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable;
async function switchProject(p) {
  S.p = p; store.set("modfence.project", p); location.hash = `p=${p}`; fillPicker();
  unpick(); S.basket.clear(); T.sent = null; T.draft = ""; drawTask(); S.marks = { changed: new Set(), ripple: new Set(), stats: {} }; S.userCam = false; S.focus = ""; S.level = null; S.role = null; S.area = null; S.proposed = false; S.proposedAreas = false;
  S.work = null; S.workKey = null; S.story = null; S.fenceSet = new Set(); S.crossSet = new Set(); S.roles = null; S.mods = {}; S.steerKey = null; paintStatus(); pollAgent();
  await loadGraph(true);
  pollWork(); pollSteer();
}
// No refresh button: the map reads the project again when you come back to it (after editing MODULES.md, say), and
// redraws only if something changed, so a card you just opened stays open.
async function rescan() {
  if (document.hidden || !S.full || Date.now() - (S.loadedAt || 0) < 3000) return;
  S.loadedAt = Date.now();
  try {
    const [g, r] = await Promise.all([api(`/api/graph?${q()}`), api(`/api/roles?${q()}`).catch(() => null)]);
    if (JSON.stringify(g) + JSON.stringify(r) === S.sig) return;
  } catch { return; }
  await loadGraph(false);
}
function wire() {
  wireCanvas(); wireSearch();
  $("#editparts").onclick = editModules;
  new ResizeObserver(taskRoom).observe($("#task")); // the field grows with what is typed and with the boxes added
  $("#project").onclick = () => { const l = $("#projects"); l.hidden = !l.hidden; $("#project").setAttribute("aria-expanded", String(!l.hidden)); };
  addEventListener("click", (e) => { if (!e.target.closest(".where")) { $("#projects").hidden = true; $("#project").setAttribute("aria-expanded", "false"); } });
  addEventListener("focus", rescan);
  document.addEventListener("visibilitychange", rescan);
  addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!$("#projects").hidden) { $("#projects").hidden = true; return; }
      if (S.picked || !$("#pick").hidden) unpick();
      else if (T.sent) { T.sent = null; drawTask(); }
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); $("#find").focus(); $("#find").select(); return; }
    if (typing() || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "/") { e.preventDefault(); $("#find").focus(); }
  });
}

wire();
boot().catch((e) => { window.flight?.chip.remove(); $("#loading").hidden = true; toast(`I could not read the project: ${e.message}`, false, 10000); });
