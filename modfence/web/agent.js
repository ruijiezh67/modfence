/* The Agent page: one conversation with the agent at work in this project.
   It shows three things and nothing else: the task you gave, the questions it asked with your answers, and the files
   it changed outside the part of the project it said it would stay in (each with Undo).

   How it is drawn: /api/story is polled; every event becomes a row with a stable key, and a poll only adds, moves or
   updates the rows that differ, so focus, scroll and running animations survive. The scroller is column-reverse, so
   the browser itself keeps the newest message in place while rows above it resize.

   A question's options are never preselected or marked as better, and their order is shuffled per question id.
   Keys: 1-9 choose, Enter sends, Escape clears the choice. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const el = { top: $(".top"), proj: $("#proj"), now: $("#now"), sub: $("#sub"), aside: $("#aside"), bar: $("#waitbar"),
  stage: $(".stage"), scroller: $("#scroller"), thread: $("#thread"), jump: $("#jump"), composer: $("#composer"), own: $("#own"),
  send: $("#send"), hint: $("#hint"), notify: $("#notify"), notifyLabel: $("#notifyLabel"), toAgent: $("#toAgent"), toMap: $("#toMap") };

const S = {
  p: 0, story: null, down: false,
  rows: new Map(),          // key -> { el, sig }
  live: false,              // false while a project is drawn for the first time: no per-row motion
  cur: null,                // the open question: { id, intent, order }
  pick: null,               // original index of the chosen option of S.cur
  answers: {},              // id -> { text, choice, from } sent from here, until the server shows them
  undone: {},               // n -> true, undone from here, until the server shows it
  shownAt: {},              // id -> ms when the question first appeared here
  why: new Set(), more: new Set(), notified: new Set(),
  note: null,               // { text, until }: a passing line under the state
  sessions: null, typing: null, gen: 0, timer: 0, wait: null,
};

/* ---------- small things ---------- */
function h(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) { if (v === false || v == null) continue; if (k === "class") n.className = v; else n.setAttribute(k, v === true ? "" : v); }
  n.append(...kids.flat(Infinity).filter((x) => x != null && x !== false));
  return n;
}
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Modfence": "1" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j.error || r.statusText), { status: r.status });
  return j;
}

function shuffled(n, seed) { // a fixed order per question id, so nothing jumps between redraws
  const idx = [...Array(n).keys()];
  let h = 0; for (const c of seed) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  for (let i = n - 1; i > 0; i--) { h = (h * 1103515245 + 12345) >>> 0; const j = h % (i + 1); [idx[i], idx[j]] = [idx[j], idx[i]]; }
  return idx;
}

const hm = (at) => new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
function daysAgo(at) { const d = new Date(at * 1000), n = new Date(); return Math.round((new Date(n.getFullYear(), n.getMonth(), n.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5); }
const dayName = (at) => { const k = daysAgo(at); return k === 0 ? "Today" : k === 1 ? "Yesterday" : new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "long" }); };
const list = (a) => (a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1]);
const COUNT = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const secondsLeft = (i) => (i.status !== "waiting" || !i.waiting_at ? 0 : (i.wait_s ?? 110) - (Date.now() - Date.parse(i.waiting_at)) / 1000);

/* ---------- motion: values come from tokens.css, so the Map moves the same way ---------- */
const M = {};
function readMotion() {
  const css = getComputedStyle(document.documentElement), tok = (n) => css.getPropertyValue(n).trim();
  const ms = (n) => { const v = tok(n); return parseFloat(v) * (/ms$/.test(v) ? 1 : 1000) || 200; };
  const ok = (e, or) => { try { document.documentElement.animate([], { easing: e }).cancel(); return e; } catch { return or; } };
  M.reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  M.spring = ok(tok("--spring"), "cubic-bezier(0.22, 1, 0.36, 1)"); M.soft = ok(tok("--spring-soft"), "cubic-bezier(0.3, 1.3, 0.5, 1)");
  M.out = ok(tok("--ease-out"), "ease-out"); M.in = ok(tok("--ease-in"), "ease-in");
  M.fade = ms("--dur-fade"); M.move = ms("--dur-move"); M.arrive = ms("--dur-arrive");
}
readMotion();
matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", readMotion);
const done = (a, fn) => a.finished.then(fn, () => {});
const fadeIn = (n, delay = 0) => n.animate({ opacity: [0, 1] }, { duration: M.fade, easing: M.out, delay, fill: "backwards" });
const pinned = () => el.scroller.scrollTop > -48; // column-reverse: 0 is the bottom, up is negative

/* A new row grows from nothing while its bubble rises into place: the rows above are pushed up by the same spring. */
function enter(row, soft, delay = 0) {
  const b = row.firstElementChild;
  if (!S.live) return;
  if (M.reduced || !pinned()) { fadeIn(row, delay); return; }
  const cs = getComputedStyle(row), opt = { duration: M.move, easing: M.spring, delay, fill: "backwards" };
  row.animate({ height: ["0px", row.getBoundingClientRect().height + "px"], paddingTop: ["0px", cs.paddingTop], paddingBottom: ["0px", cs.paddingBottom] }, opt);
  (b || row).animate({ opacity: [0, 1], transform: [soft ? "translateY(20px) scale(0.92)" : "translateY(14px) scale(0.985)", "none"] },
    soft ? { ...opt, duration: M.arrive, easing: M.soft } : opt);
  if (soft) row.querySelectorAll(".opts li, .q-foot").forEach((li, k) => li.animate({ opacity: [0, 1], transform: ["translateY(8px)", "none"] }, { duration: M.move, easing: M.spring, delay: delay + 140 + k * 55, fill: "backwards" }));
}
function leave(row) {
  if (!S.live || M.reduced || !pinned()) { row.remove(); return; }
  const cs = getComputedStyle(row);
  row.animate({ opacity: [1, 0] }, { duration: M.fade, easing: M.out, fill: "forwards" });
  done(row.animate({ height: [row.getBoundingClientRect().height + "px", "0px"], paddingTop: [cs.paddingTop, "0px"] }, { duration: M.move, easing: M.spring, fill: "forwards" }), () => row.remove());
}
/* A bubble whose content changes keeps its place and springs to its new size. */
function morph(b, change) {
  if (!S.live || !b.isConnected) { change(); return; }
  const a = b.getBoundingClientRect(); change(); const z = b.getBoundingClientRect();
  [...b.children].forEach((c) => fadeIn(c, M.reduced ? 0 : 70));
  if (M.reduced || (Math.abs(a.height - z.height) < 1 && Math.abs(a.width - z.width) < 1)) return;
  const was = b.style.overflow; b.style.overflow = "hidden";
  done(b.animate({ width: [a.width + "px", z.width + "px"], height: [a.height + "px", z.height + "px"] }, { duration: M.move, easing: M.spring }), () => (b.style.overflow = was));
}
/* Your answer leaves the place you chose it and lands as your own bubble. The real bubble is already in the thread,
   hidden; the copy in flight is steered to wherever that bubble is on each frame, so it lands exactly even while the
   rows around it are still settling. */
function fly(row, from) {
  const b = row.firstElementChild;
  if (!S.live) return;
  if (M.reduced || !from || !pinned()) { fadeIn(b); return; }
  const cs = getComputedStyle(b), g = b.cloneNode(true), r0 = b.getBoundingClientRect();
  const x0 = from.left - parseFloat(cs.paddingLeft), y0 = from.top - parseFloat(cs.paddingTop);
  g.classList.add("ghost", "mine");
  Object.assign(g.style, { width: r0.width + "px", height: r0.height + "px", transform: `translate(${x0}px, ${y0}px)` });
  document.body.append(g); b.style.visibility = "hidden";
  g.animate([
    { backgroundColor: "transparent", color: getComputedStyle(document.body).color, boxShadow: "0 0 0 rgba(40,30,10,0)" },
    { backgroundColor: cs.backgroundColor, color: cs.color, boxShadow: "0 18px 40px -14px rgba(40,30,10,0.45)", offset: 0.28 },
    { backgroundColor: cs.backgroundColor, color: cs.color, boxShadow: "0 0 0 rgba(40,30,10,0)" },
  ], { duration: M.arrive, easing: "linear" });
  const t0 = performance.now(), w = 9.2 / M.arrive; // the same critically damped spring as --spring
  (function frame(now) {
    const t = Math.max(0, now - t0), k = t >= M.arrive || !b.isConnected ? 1 : 1 - (1 + w * t) * Math.exp(-w * t), r = b.getBoundingClientRect();
    g.style.transform = `translate(${x0 + (r.left - x0) * k}px, ${y0 + (r.top - y0) * k}px)`;
    if (k < 1) requestAnimationFrame(frame); else { b.style.visibility = ""; g.remove(); }
  })(t0);
}

/* ---------- words: light markdown, and file names that lead to the Map ---------- */
function fileLink(path, label) {
  const a = h("a", { class: "file", href: `/map.html#p=${S.p}&at=${encodeURIComponent(path)}`, title: `Show ${path} on the Map` }, label || path);
  a.addEventListener("click", () => { a.style.viewTransitionName = "file-fly"; }); // the Map gives the same name to the file's box
  return a;
}
const PATH = "(?<![\\w/:.@-])((?:[\\w.-]+/)+[\\w.-]*\\.[A-Za-z]\\w*)(:\\d+)?";
const INLINE = new RegExp("`([^`\\n]+)`|\\*\\*([^*\\n]+)\\*\\*|" + PATH, "g"), WHOLE = new RegExp("^" + PATH + "$");
function rich(text, into) {
  text = String(text ?? "");
  let last = 0, m; INLINE.lastIndex = 0;
  while ((m = INLINE.exec(text))) {
    if (m.index > last) into.append(text.slice(last, m.index));
    if (m[1] != null) { const w = WHOLE.exec(m[1]); into.append(w ? fileLink(w[1], m[1]) : h("code", null, m[1])); }
    else if (m[2] != null) into.append(h("strong", null, m[2]));
    else into.append(fileLink(m[3], m[3] + (m[4] || "")));
    last = INLINE.lastIndex;
  }
  into.append(text.slice(last));
  return into;
}
function blocks(text, into) {
  const lines = String(text ?? "").replace(/\r/g, "").split("\n"), UL = /^\s*[-*]\s+(.*)/, OL = /^\s*\d+[.)]\s+(.*)/;
  let i = 0, para = [];
  const flush = () => { if (para.length) into.append(rich(para.join(" "), h("p"))); para = []; };
  while (i < lines.length) {
    const L = lines[i];
    if (/^\s*```/.test(L)) { flush(); const buf = []; i++; while (i < lines.length && !/^\s*```/.test(lines[i])) buf.push(lines[i++]); i++; into.append(h("pre", null, h("code", null, buf.join("\n")))); continue; }
    const re = UL.test(L) ? UL : OL.test(L) ? OL : null;
    if (re) { flush(); const l = h(re === UL ? "ul" : "ol"); let m; while (i < lines.length && (m = re.exec(lines[i]))) { l.append(rich(m[1], h("li"))); i++; } into.append(l); continue; }
    if (/^\s*#{1,6}\s+/.test(L)) { flush(); into.append(h("p", null, rich(L.replace(/^\s*#{1,6}\s+/, ""), h("strong")))); i++; continue; }
    if (!L.trim()) { flush(); i++; continue; }
    para.push(L.trim()); i++;
  }
  flush();
  return into;
}

/* ---------- the story as rows ---------- */
function rowsOf(story) {
  const out = [], evs = story.events || [], answered = new Set(evs.filter((e) => e.kind === "answer").map((e) => e.id));
  const lastAsk = evs.reduce((k, e, j) => (e.kind === "ask" ? j : k), -1);
  let part = "", when = false;
  const push = (r) => { out.push(r); when = r.kind === "when"; };
  evs.forEach((e, j) => {
    if (e.kind === "start") push({ key: `when:${e.at}`, kind: "when", sig: "", text: `${dayName(e.at)}, ${hm(e.at)}` });
    else if (e.kind === "task") {
      if (!when) push({ key: `when:${e.at}:task`, kind: "when", sig: "", text: daysAgo(e.at) ? `${dayName(e.at)}, ${hm(e.at)}` : hm(e.at) });
      push({ key: `task:${e.at}`, kind: "task", side: "you", sig: e.text, text: e.text });
    } else if (e.kind === "fence") {
      if (!(e.modules || []).length) return;
      part = list(e.modules);
      push({ key: `fence:${e.at}`, kind: "fence", side: "agent", sig: part + e.by, e });
    } else if (e.kind === "ask") {
      const i = e.intent || {}, mine = S.answers[e.id], has = answered.has(e.id) || i.status === "answered";
      if (has && mine) delete S.answers[e.id];
      const open = !has && !S.answers[e.id] && j === lastAsk;
      const choice = S.answers[e.id]?.choice || i.choice || null;
      push({ key: `ask:${e.id}`, kind: "ask", side: "agent", id: e.id, i, open, choice, missed: !has && !S.answers[e.id] && !open,
        sig: open ? "open" : `done:${choice?.kind}:${choice?.index}` });
      if (S.answers[e.id]) push({ key: `answer:${e.id}`, kind: "answer", side: "you", sig: S.answers[e.id].text, text: S.answers[e.id].text, from: S.answers[e.id].from });
    } else if (e.kind === "answer") {
      push({ key: `answer:${e.id}`, kind: "answer", side: "you", sig: e.text, text: e.text });
    } else if (e.kind === "cross") {
      const undone = e.undone || !!S.undone[e.n];
      if (e.undone) delete S.undone[e.n];
      push({ key: `cross:${e.n}`, kind: "cross", side: "agent", e, part, undone, sig: `${undone}:${e.can_undo}:${part}` });
    } else if (e.kind === "stop") {
      if (String(e.words || "").trim()) push({ key: `stop:${e.at}`, kind: "stop", side: "agent", sig: e.words, text: e.words });
    }
  });
  return out;
}

const said = (words) => `\u201c${String(words || "").trim()}\u201d`;
function questionText(i) {
  const n = (i.candidates || []).length, w = said(i.words);
  if (n >= 2) return `I can read ${w} ${COUNT[n] || n} ways. Which did you mean?`;
  if (n === 1) return `I read ${w} like this. Is that what you meant?`;
  return `I\u2019m not sure what you meant by ${w}. Tell me in your own words.`;
}

function fill(row, r) {
  const b = row.firstElementChild;
  if (r.kind === "when") { row.textContent = r.text; return; }
  b.replaceChildren();
  if (r.kind === "task" || r.kind === "answer") { b.append(h("span", { class: "sr" }, "You: "), r.text); return; }
  if (r.kind === "fence") {
    const p = h("p"), e = r.e, where = (e.where || []).filter((w) => w && w[2]);
    if (e.by === "map") p.append(`You pointed me at ${list(e.modules)}. I\u2019ll stay there.`);
    else {
      p.append(`I\u2019ll stay in ${list(e.modules)}.`);
      if (where.length) {
        p.append(" That\u2019s where ");
        const shown = where.slice(0, 3);
        shown.forEach((w, k) => p.append(k ? (k === shown.length - 1 && where.length <= 3 ? " and " : ", ") : "", fileLink(w[0], w[2])));
        p.append(where.length > 3 ? " and more live." : where.length > 1 ? " live." : " lives.");
      }
    }
    b.append(p); return;
  }
  if (r.kind === "ask") return fillAsk(b, r);
  if (r.kind === "cross") {
    const e = r.e, p = h("p"), inPart = e.module && e.module !== r.part ? e.module : "";
    if (r.undone) {
      p.append("I changed ", fileLink(e.path), r.part ? `, outside ${r.part}. ` : ", outside where I said I\u2019d stay. ", "It\u2019s back the way it was, and I\u2019ll leave it alone.");
      b.append(p); return;
    }
    p.append("I changed ", fileLink(e.path), ". ",
      inPart && r.part ? `That\u2019s in ${inPart}, and I\u2019d said I\u2019d stay in ${r.part}.` : inPart ? `That\u2019s in ${inPart}, outside where I said I\u2019d stay.` : "That\u2019s outside where I said I\u2019d stay.");
    b.append(p);
    if (e.can_undo) {
      const btn = h("button", { type: "button", class: "btn" }, "Undo");
      btn.addEventListener("click", () => undo(e.n, btn, b));
      b.append(h("div", { class: "acts" }, btn));
    } else b.append(h("p", { class: "note" }, "This one can\u2019t be put back from here."));
    return;
  }
  if (r.kind === "stop") {
    const body = blocks(r.text, h("div", { class: "words" }));
    b.append(body);
    if (S.more.has(r.key) || body.scrollHeight <= 250) return; // about ten lines
    body.classList.add("clamp");
    const t = h("button", { type: "button", class: "text-btn", "aria-expanded": "false" }, "More");
    t.addEventListener("click", () => morph(b, () => {
      const open = body.classList.toggle("clamp") === false;
      t.textContent = open ? "Less" : "More"; t.setAttribute("aria-expanded", String(open));
      open ? S.more.add(r.key) : S.more.delete(r.key);
    }));
    b.append(h("div", { class: "acts" }, t));
  }
}

function fillAsk(b, r) {
  const i = r.i, cands = i.candidates || [], order = shuffled(cands.length, r.id || "");
  b.classList.toggle("settled", !r.open); b.classList.toggle("why", r.open && S.why.has(r.id));
  b.append(h("p", { class: "q-text" }, questionText(i)));
  if (!r.open) { // what it asked, and which one you took
    if (cands.length) b.append(h("p", { class: "q-were" }, order.map((ci, k) => [k ? h("br") : null,
      r.choice?.kind === "pick" && r.choice.index === ci ? h("b", null, cands[ci].name) : cands[ci].name])));
    if (r.missed) b.append(h("p", { class: "q-were" }, "This one was left without an answer."));
    return;
  }
  const ul = h("ul", { class: "opts" });
  order.forEach((ci, k) => {
    const c = cands[ci] || {}, pairs = Object.entries(c.differs || {});
    const btn = h("button", { type: "button", class: "opt", "aria-pressed": String(S.pick === ci), "aria-keyshortcuts": String(k + 1), "data-ci": ci },
      h("span", { class: "key", "aria-hidden": "true" }, String(k + 1)),
      h("span", { class: "name" }, c.name || ""),
      c.description ? h("span", { class: "desc" }, c.description) : null,
      pairs.length ? h("span", { class: "pairs" }, pairs.map(([key, v]) => h("span", null, key + " ", h("b", null, String(v))))) : null);
    btn.addEventListener("click", () => choose(S.pick === ci ? null : ci));
    ul.append(h("li", null, btn, c.evidence ? h("div", { class: "ev" }, h("div", null, rich(c.evidence, h("p")))) : null));
  });
  b.append(ul);
  if (cands.some((c) => c.evidence)) {
    const on = S.why.has(r.id), t = h("button", { type: "button", class: "text-btn", "aria-expanded": String(on) }, on ? "Hide why" : "Why I think so");
    t.addEventListener("click", () => {
      const open = b.classList.toggle("why"); open ? S.why.add(r.id) : S.why.delete(r.id);
      t.textContent = open ? "Hide why" : "Why I think so"; t.setAttribute("aria-expanded", String(open));
    });
    b.append(h("div", { class: "q-foot" }, t));
  }
}

function stateOf(s) { // the server's word, corrected by what this page knows (an answer just sent, a wait that just ran out)
  if (!(s.events || []).some((e) => e.kind !== "start")) return "empty";
  if (S.cur) return s.state === "asking" && secondsLeft(S.cur.intent) > 0 ? "asking" : "asked";
  return s.state === "asking" ? "working" : s.state === "asked" ? "stopped" : s.state;
}
function place(node, prev) { const want = prev ? prev.nextSibling : el.thread.firstChild; if (want !== node) el.thread.insertBefore(node, want); }

function draw() {
  const story = S.story || { events: [] }, rows = rowsOf(story), seen = new Set(), wasCur = S.cur;
  const open = rows.findLast((r) => r.kind === "ask" && r.open);
  S.cur = open ? { id: open.id, intent: open.i, order: shuffled((open.i.candidates || []).length, open.id || "") } : null;
  if (S.cur && S.cur.id !== wasCur?.id) { S.pick = null; S.shownAt[S.cur.id] ||= Date.now(); }
  if (!S.cur) S.pick = null;
  S.state = stateOf(story);
  el.stage.classList.toggle("answering", !!S.cur); el.composer.inert = !S.cur; // the composer comes and goes with the question

  let prev = null, fresh = 0;
  for (const r of rows) {
    seen.add(r.key);
    let x = S.rows.get(r.key);
    if (!x) {
      const row = h("div", { class: `row ${r.kind === "when" ? "when" : r.side}`, "data-key": r.key }, r.kind === "when" ? null : h("div", { class: `bubble${r.kind === "ask" ? " q" : ""}` }));
      x = { el: row, sig: r.sig }; S.rows.set(r.key, x);
      place(row, prev); fill(row, r);
      if (r.kind === "answer" && r.from) { fly(row, r.from); delete S.answers[r.key.slice(7)]?.from; }
      else enter(row, r.kind === "ask" && r.open, 70 * fresh++);
    } else {
      place(x.el, prev);
      if (x.sig !== r.sig) { x.sig = r.sig; r.kind === "when" ? fill(x.el, r) : morph(x.el.firstElementChild, () => fill(x.el, r)); }
    }
    prev = x.el;
  }
  for (const [k, x] of S.rows) if (!seen.has(k)) { x.el.remove(); S.rows.delete(k); }

  const working = S.state === "working";
  if (working && !S.typing) {
    S.typing = h("div", { class: "row agent typing" }, h("div", { class: "bubble", role: "img", "aria-label": "The agent is working" }, h("i"), h("i"), h("i")));
    el.thread.append(S.typing); enter(S.typing, false, 70 * fresh);
  } else if (!working && S.typing) { leave(S.typing); S.typing = null; }
  if (S.typing && el.thread.lastElementChild !== S.typing) el.thread.append(S.typing);
  composer();
}

/* ---------- the state, in the agent's words ---------- */
function say(text) {
  const olds = [...el.now.children];
  if (olds.at(-1)?.dataset.t === text) return;
  const nu = h("span", { "data-t": text }, text);
  el.now.append(nu);
  olds.forEach((o) => {
    o.setAttribute("aria-hidden", "true");
    if (!S.live) return o.remove();
    done(o.animate(M.reduced ? { opacity: [1, 0] } : { opacity: [1, 0], transform: ["none", "translateY(-0.28em)"], filter: ["blur(0)", "blur(5px)"] },
      { duration: M.reduced ? M.fade : 240, easing: M.in, fill: "forwards" }), () => o.remove());
  });
  if (S.live && olds.length) nu.animate(M.reduced ? { opacity: [0, 1] } : { opacity: [0, 1], transform: ["translateY(0.34em)", "none"], filter: ["blur(5px)", "blur(0)"] },
    { duration: M.reduced ? M.fade : M.arrive, easing: M.spring, delay: M.reduced ? 0 : 110, fill: "backwards" });
}
function sub(key, build) { if (el.sub.dataset.k !== key) { el.sub.dataset.k = key; el.sub.replaceChildren(...build().filter(Boolean)); } }

function showState() {
  const s = S.story, evs = s?.events || [];
  if (S.down) { // "gone": the server answered, but not for this project; "net": no answer at all
    el.top.dataset.state = "down";
    if (S.down === "gone") { say("I can\u2019t find this project."); sub("gone", () => ["Nothing is open at this address."]); }
    else { say("I\u2019ve lost the connection."); sub("down", () => ["The local server isn\u2019t answering. I\u2019ll keep trying."]); }
    aside(); return;
  }
  if (!s) return;
  const ask = S.cur, state = S.state;
  el.top.dataset.state = state;
  if (state === "empty" && s.ready === false) { // the hooks stay silent in a project whose parts were never saved
    say("I don’t know this project yet.");
    sub("unready", () => ["Open the ", h("a", { href: `/map.html#p=${S.p}` }, "Map"), " and save its parts. Then give me a task in Claude Code."]);
  } else if (state === "empty") { say("No task yet."); sub("empty", () => ["Open Claude Code in this folder and give me one."]); }
  else if (state === "asking") {
    say("I need your answer.");
    sub("asking:" + ask.id, () => ["I\u2019ll wait another ", h("span", { class: "num", id: "left" }), "."]);
  } else if (state === "asked") { say("I stopped waiting."); sub("asked", () => ["The question is still open. Answer here and I\u2019ll get it with your next message in Claude Code."]); }
  else if (state === "working") {
    const t = evs.findLast((e) => e.kind === "task");
    say("I\u2019m working."); sub("working:" + (t?.at || ""), () => [t ? `Since ${hm(t.at)}.` : ""]);
  } else {
    const at = (evs.findLast((e) => e.kind === "stop") || evs.at(-1))?.at || s.seen, k = at ? daysAgo(at) : 0;
    say(!at ? "I\u2019ve stopped." : k === 0 ? `I stopped at ${hm(at)}.` : k === 1 ? `I stopped yesterday at ${hm(at)}.` : `I stopped on ${dayName(at)}.`);
    const q = evs.findLast((e) => e.kind === "ask"), held = q && (S.answers[q.id] || (q.intent?.status === "answered" && q.intent.delivered === false));
    sub(held ? "held" : "stopped", () => [held ? "I have your answer. I\u2019ll start on it with your next message in Claude Code." : ""]);
  }
  tick();
  // the page's name in the tab strip: it changes when the agent needs you
  document.title = state === "asking" ? `\u25cf Answer needed: ${s.name}` : state === "asked" ? `\u25cb Question open: ${s.name}` : `${s.name}: Agent`;
  if (state === "asking" && !S.notified.has(ask.id)) { S.notified.add(ask.id); notify(s.name, ask); }
  aside();
}

function tick() { // the countdown: a number each second, and a line that runs out
  const ask = S.cur, asking = el.top.dataset.state === "asking" && ask;
  const left = asking ? secondsLeft(ask.intent) : 0, total = asking ? ask.intent.wait_s ?? 110 : 1, num = $("#left");
  if (num) {
    const t = left > 0 ? clock(left) : "";
    if (!t && el.sub.dataset.k.startsWith("asking")) sub("asking-over", () => ["I\u2019ll wait a moment longer."]);
    else if (num.textContent !== t) num.textContent = t;
  }
  if (!asking || left <= 0) { S.wait?.a.cancel(); S.wait = null; el.bar.style.transform = "scaleX(0)"; return; }
  if (M.reduced) { el.bar.style.transform = `scaleX(${Math.max(0, left / total)})`; return; }
  if (S.wait?.id === ask.id && Math.abs(S.wait.end - (Date.now() + left * 1000)) < 1500) return;
  S.wait?.a.cancel();
  S.wait = { id: ask.id, end: Date.now() + left * 1000,
    a: el.bar.animate({ transform: [`scaleX(${Math.min(1, left / total)})`, "scaleX(0)"] }, { duration: left * 1000, easing: "linear", fill: "forwards" }) };
}
setInterval(tick, 1000);

function aside() { // one quiet line: where else an agent is at work, or why the page just moved
  const others = S.story?.others || [];
  if (S.note && S.note.i === S.p && Date.now() < S.note.until) { if (el.aside.dataset.k !== S.note.text) { el.aside.dataset.k = S.note.text; el.aside.replaceChildren(S.note.text); } return; }
  const key = others.map((o) => o.i + o.name).join("|");
  if (el.aside.dataset.k === key) return;
  el.aside.dataset.k = key;
  if (!others.length) return el.aside.replaceChildren();
  const names = others.map((o) => { const b = h("button", { type: "button", title: `Go to ${o.name}` }, o.name); b.addEventListener("click", () => goTo(o.i)); return b; });
  el.aside.replaceChildren(others.length > 1 ? "Agents are also at work in " : "An agent is also at work in ",
    ...names.flatMap((b, k) => [k ? (k === names.length - 1 ? " and " : ", ") : "", b]), ".");
}

/* ---------- answering ---------- */
function choose(ci, focus) {
  if (!S.cur) return;
  S.pick = ci;
  if (ci != null && el.own.value) { el.own.value = ""; grow(); }
  const b = S.rows.get(`ask:${S.cur.id}`)?.el;
  b?.querySelectorAll(".opt").forEach((o) => { const on = +o.dataset.ci === ci; o.setAttribute("aria-pressed", String(on)); if (on && focus) o.focus(); });
  composer();
}
function composer() {
  const cur = S.cur, text = el.own.value.trim(), n = cur ? cur.order.length : 0, c = cur && S.pick != null ? cur.intent.candidates[S.pick] : null;
  el.send.disabled = !cur || S.sending || !(text || c);
  el.send.setAttribute("aria-label", c && !text ? `Send: ${c.name}` : "Send");
  el.own.placeholder = n ? "Or say it in your own words" : "Say it in your own words";
  if (!cur || el.hint.classList.contains("bad")) return;
  el.hint.textContent = text ? "Enter sends your own words." : c ? `Enter sends ${said(c.name)}.` : n > 1 ? `Press 1\u2013${n} to choose, or write your own.` : n ? "Press 1 to choose, or write your own." : "";
}
function grow() { el.own.style.height = "40px"; el.own.style.height = Math.min(128, el.own.scrollHeight) + "px"; }

async function send() {
  const cur = S.cur, text = el.own.value.trim();
  if (!cur || S.sending || !(text || S.pick != null)) return;
  const ms = Date.now() - (S.shownAt[cur.id] || Date.now()), pick = S.pick, gen = S.gen;
  let choice, label, from;
  if (text) {
    const r = el.own.getBoundingClientRect();
    choice = { kind: "own", text, ms }; label = text; from = { left: r.left, top: r.top + 9 };
  } else {
    const name = S.rows.get(`ask:${cur.id}`)?.el.querySelector(`.opt[data-ci="${pick}"] .name`);
    choice = { kind: "pick", index: pick, shown: cur.order.indexOf(pick) + 1, ms }; label = cur.intent.candidates[pick].name; from = name?.getBoundingClientRect();
  }
  S.sending = true; el.hint.classList.remove("bad");
  S.answers[cur.id] = { text: label, choice, from };
  el.own.value = ""; grow();
  if (el.composer.contains(document.activeElement) || el.thread.contains(document.activeElement)) el.scroller.focus({ preventScroll: true });
  draw(); showState();
  try { await api(`/api/mod/answer?p=${S.p}`, { id: cur.id, choice }); }
  catch (e) { // it did not arrive: the question opens again with what you had
    if (gen !== S.gen) return;
    delete S.answers[cur.id]; S.sending = false; draw();
    if (text) { el.own.value = text; grow(); } else choose(pick);
    el.hint.classList.add("bad"); el.hint.textContent = `That didn\u2019t go through (${e.message}). Try again.`; composer(); showState();
    return;
  }
  S.sending = false;
  if (gen === S.gen) poll();
}

async function undo(n, btn, b) {
  btn.disabled = true;
  try { await api(`/api/undo?p=${S.p}`, { n }); S.undone[n] = true; draw(); }
  catch (e) {
    btn.disabled = false;
    let note = $(".note", b); if (!note) { note = h("p", { class: "note", role: "alert" }); b.append(note); }
    note.textContent = `I couldn\u2019t put it back: ${e.message}`;
  }
}

el.composer.addEventListener("submit", (e) => { e.preventDefault(); send(); });
el.own.addEventListener("input", () => { grow(); el.hint.classList.remove("bad"); if (el.own.value.trim() && S.pick != null) choose(null); else composer(); });
el.own.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
addEventListener("keydown", (e) => {
  if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || !S.cur) return;
  const t = e.target instanceof Element ? e.target : document.body;
  if (t.closest("textarea, input, select, [contenteditable]")) return;
  if (/^[1-9]$/.test(e.key)) { const ci = S.cur.order[+e.key - 1]; if (ci !== undefined) { e.preventDefault(); choose(ci, true); } }
  else if (e.key === "Escape" && S.pick != null) choose(null);
  else if (e.key === "Enter") {
    const o = t.closest(".opt");
    if (o ? o.getAttribute("aria-pressed") !== "true" : t.closest("button, a, summary")) return; // that control's own action
    if (S.pick != null) { e.preventDefault(); send(); }
  }
});

/* ---------- staying at the newest message ---------- */
el.scroller.addEventListener("scroll", () => { el.jump.hidden = el.scroller.scrollTop > -220; }, { passive: true });
el.jump.addEventListener("click", () => el.scroller.scrollTo({ top: 0, behavior: M.reduced ? "auto" : "smooth" }));
new ResizeObserver(() => el.stage.style.setProperty("--composer-h", el.composer.offsetHeight + "px")).observe(el.composer);

/* ---------- telling you when it needs you ---------- */
const NOTE = "Notification" in window, PREF = "modfence.notify";
const pref = () => { try { return localStorage.getItem(PREF) !== "0"; } catch { return true; } };
function notifyButton() {
  if (!NOTE) return;
  const p = Notification.permission, on = p === "granted" && pref();
  el.notify.hidden = false; el.notify.disabled = p === "denied";
  el.notify.setAttribute("aria-pressed", String(on));
  el.notifyLabel.textContent = p === "denied" ? "Notifications blocked" : on ? "Notifications on" : "Notify me";
  el.notify.title = p === "denied" ? "This browser blocks notifications from this page. Allow them in the site settings."
    : on ? "You get a system notification when the agent needs an answer. Click to turn it off." : "Get a system notification when the agent needs an answer";
}
el.notify.addEventListener("click", async () => {
  if (Notification.permission === "default") { try { await Notification.requestPermission(); } catch { /* dismissed */ } try { localStorage.setItem(PREF, "1"); } catch { /* private mode */ } }
  else if (Notification.permission === "granted") { try { localStorage.setItem(PREF, pref() ? "0" : "1"); } catch { /* private mode */ } }
  notifyButton();
});
function notify(name, ask) {
  if (!NOTE || Notification.permission !== "granted" || !pref() || (!document.hidden && document.hasFocus())) return;
  try {
    const n = new Notification(`${name}: I need your answer`, { body: questionText(ask.intent), tag: `modfence-${S.p}-${ask.id}` });
    n.onclick = () => { window.focus(); n.close(); };
  } catch { /* some browsers only allow this from a service worker */ }
}

/* ---------- which project ---------- */
function links() { el.toAgent.href = `/#p=${S.p}`; el.toMap.href = `/map.html#p=${S.p}`; }
function goTo(i) { if (i !== S.p) location.hash = `p=${i}`; }
function openProject(i) { // another project: a clean sheet, drawn without motion
  S.p = i; S.gen++; S.story = null; S.live = false; S.cur = null; S.pick = null; S.answers = {}; S.undone = {}; S.sending = false; S.typing = null;
  S.rows.clear(); el.thread.replaceChildren(); el.thread.setAttribute("aria-live", "off"); el.own.value = ""; el.hint.classList.remove("bad");
  links(); poll();
}
addEventListener("hashchange", () => { const i = +new URLSearchParams(location.hash.slice(1)).get("p") || 0; if (i !== S.p) openProject(i); });

async function follow() { // a conversation that starts in another project brings the page there, once
  let r;
  try { r = await api("/api/activity"); } catch { return; }
  const key = (a) => a.i + ":" + a.session, first = !S.sessions;
  S.sessions ||= new Set();
  const fresh = first ? null : r.sessions.find((a) => a.active && !S.sessions.has(key(a)));
  r.sessions.forEach((a) => S.sessions.add(key(a)));
  if (fresh && fresh.i !== S.p) { S.note = { i: fresh.i, text: `You just started me in ${fresh.name}, so this page came along.`, until: Date.now() + 9000 }; goTo(fresh.i); }
}

async function poll() {
  clearTimeout(S.timer);
  const gen = S.gen;
  let s = null, down = false;
  try { s = await api(`/api/story?p=${S.p}`); } catch (e) { down = e.status ? "gone" : "net"; }
  if (gen !== S.gen) return;
  S.down = down;
  if (s) {
    S.story = s; el.proj.textContent = s.name;
    draw(); showState();
    if (!S.live) { // first drawing of this project is done: from here on, changes move
      document.body.classList.add("ready");
      requestAnimationFrame(() => { S.live = true; el.thread.setAttribute("aria-live", "polite"); });
    }
  } else showState();
  follow();
  S.timer = setTimeout(poll, document.hidden ? 5000 : 2000); // slower in a background tab, but it must still learn that the agent asks
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });

(async function boot() {
  const want = +new URLSearchParams(location.hash.slice(1)).get("p") || 0;
  try { const { projects } = await api("/api/projects"); S.p = projects.some((x) => x.i === want) ? want : projects[0]?.i ?? 0; } catch { S.p = want; }
  links(); notifyButton(); poll();
})();
