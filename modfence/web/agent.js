/* The Agent page: one mind map of what you asked for and what I did about it. It only grows.
   Drawn from /api/mind (`goals`).

   The project sits at the centre. Every goal you gave me is a main branch that leaves the centre in its own
   direction, thick where it leaves and thinner toward its end, with the goal written on it. My steps (my own task
   list) are thinner branches fanning out from the end of their goal's branch, and the decisions taken on a step are
   fine twigs off that step: a question I asked with your answer, and what you did yourself meanwhile (a new
   direction, my steps rewritten, a note). How thick a branch is, how large its words are and how far it is from the
   centre say where it stands in the whole. A goal that is done is a thin, pale branch in a quiet tint of its own with
   one line on it, its title and when; what came of it shows on hover or focus, and a click or Enter opens its steps
   again. The goal I am on is the strongest branch, in ink: its state, the way in to its menu, and what came of it
   once I stop. Past a handful, the oldest done goals merge into one branch, "N earlier goals". Where in the code I
   work is not on this page: that is the Map's business.

   What you asked for is the objective, and it is checked by evidence (`objective` on a goal, computed by
   modfence/objective.py from the change itself and from what ran, never from what I said). Your words are split into
   the things you asked for: these are the first branches of an open goal, in your words, each with a mark: done (the
   change shows it; what shows it is the tip on hover or focus), not done, or a number of yours that is nowhere in the
   change ("150 not used"). My steps hang under the thing they serve; steps that serve nothing you asked for hang on a
   thin branch of their own, "My additions". A step I marked done that the evidence contradicts says so ("I said
   done. No test ran."). "Values" lists every constant the change touched, before and after, and whose number it is
   ("you said" or "I chose"); click one on the goal I am on to set another value. "My choices" lists what I chose
   that you never said: found in the change, and noted in my own steps ("Chose: ..."); one I did not note is marked
   "not said". What came of a goal is written from the change ("I changed no code.", "No tests ran."); my own line
   about it is only in the hover.

   The question that waits for you hangs on the step I am on, in pink (the one colour that means it is your move), and
   is answered there; settled ones stay as twigs, the question and your answer. Two conversations are two strong
   branches, "This conversation" and "Another conversation". Everything comes from hook data by fixed rules: the
   agent is never asked to narrate.

   The page is English. A goal's title is English already, and what came of a goal is its `outcome`, an English line
   I am asked to end with; my last message itself is never shown. Any other words that hold Chinese, Japanese or
   Korean are replaced by "(not in English)".

   Where things sit (one rule, the same data gives the same picture): the goal I am on always leaves to the right.
   Done goals sit on a ring of six fixed directions around the rest of the centre; a goal keeps the direction of its
   place among the done goals (modulo six), so a new goal moves nothing that was there: it grows out to the right,
   the goal before it swings once to its place on the ring, and the oldest branch on the ring becomes the "earlier
   goals" branch where it stands. Words are always level, and a branch runs on under its words. A main branch with
   everything on it is one rigid group; a group that would touch another is pushed out along its own direction until
   it is clear, so boxes never touch. On a narrow pane the picture is the same, drawn smaller: shorter branches,
   smaller type, decisions hanging under their step, and then the whole map scaled down, to a floor; past that the
   map pans.

   How it is drawn: every node has a stable key and an absolutely positioned element; the branches are SVG shapes. A
   poll whose payload did not change touches nothing. One that did adds, refills or removes only the nodes that
   differ, lays everything out again and springs each node to its place; a new branch grows out of its parent.
   Nothing loops except one quiet pulse in the headline when the agent needs the person.

   Your own words go in a field under the open question. (?talk=a|b|c once compared three ways for words to appear;
   two of them showed my last message, which is no longer on the page, so only this one is left and the parameter is
   ignored.)

   You can also act on the goal I am on while I work (see "telling it things" below): its menu (pause, a new
   direction, edit steps) or my steps edited in place. Each reaches me before my next step.

   Keys: Tab moves through the goals and the questions; 1-9 choose in the open question; Enter sends; Escape clears.
   Enter or Space on a folded goal opens it, on the goal I am on opens its menu; arrows move in it; Escape closes. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const el = { top: $(".top"), proj: $("#proj"), now: $("#now"), sub: $("#sub"), aside: $("#aside"),
  stage: $("#stage"), map: $("#map"), canvas: $("#canvas"), wires: $("#wires"), nodes: $("#nodes"),
  toAgent: $("#toAgent"), toMap: $("#toMap") };


const S = {
  p: 0, mind: null, spec: null, kids: null, key: "", story: null, down: false, live: false,
  nodes: new Map(),         // key -> { el, wire, cur: {x, y, o, s}, parent, geo }
  pick: {},                 // question id -> original index of the chosen option
  own: {},                  // question id -> words typed and not yet sent
  sent: {},                 // question id -> label, answered from here until the server shows it
  open: new Set(),          // done goals you opened again
  allPast: false,           // every done goal shown, not only the latest few
  more: new Set(), shownAt: {},
  note: null, sessions: null, gen: 0, timer: 0, tick: 0, curQ: null, sending: false,
  menu: null,               // { key, text }: the one open menu and what is typed in it
  edit: null,               // { key, v, list, was, add }: my steps while you rewrite them
  val: null,                // { key, v }: the value you are setting anew
  conf: null, confT: 0,     // the latest thing you said on the page: { id, act, steps, phase: "sent" | "has" }
};

/* ---------- small things ---------- */
function h(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) { if (v === false || v == null) continue; if (k === "class") n.className = v; else n.setAttribute(k, v === true ? "" : v); }
  return add(n, ...kids);
}
const add = (n, ...kids) => { n.append(...kids.flat(Infinity).filter((x) => x != null && x !== false)); return n; };
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Modfence": "1" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j.error || r.statusText), { status: r.status });
  return j;
}
function shuffled(n, seed) { // a fixed order per question, so nothing jumps between redraws
  const idx = [...Array(n).keys()];
  let x = 0; for (const c of seed) x = (x * 31 + c.charCodeAt(0)) >>> 0;
  for (let i = n - 1; i > 0; i--) { x = (x * 1103515245 + 12345) >>> 0; const j = x % (i + 1); [idx[i], idx[j]] = [idx[j], idx[i]]; }
  return idx;
}
// the agent's own readings are shuffled and unranked; modfence's yes / no / why keep their order, which is neutral
const ours = (d) => d?.by === "modfence";
const orderOf = (q, d) => (ours(d) ? [...Array(q.options.length).keys()] : shuffled(q.options.length, d.id + q.id));
const splitAsk = (q, d) => { const k = ours(d) ? q.ask.indexOf(" Why: ") : -1; return k < 0 ? [q.ask, ""] : [q.ask.slice(0, k), q.ask.slice(k + 6)]; };
const hm = (at) => new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
function daysAgo(at) { const d = new Date(at * 1000), n = new Date(); return Math.round((new Date(n.getFullYear(), n.getMonth(), n.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5); }
const dayName = (at) => { const k = daysAgo(at); return k === 0 ? "today" : k === 1 ? "yesterday" : new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "long" }); };
const list = (a) => (a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1]);
const COUNT = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
const secondsLeft = (d) => (!d || d.status !== "waiting" || !d.waiting_at ? 0 : (d.wait_s ?? 110) - (Date.now() - Date.parse(d.waiting_at)) / 1000);
const said = (w) => `“${String(w || "").trim()}”`;
const short = (p) => String(p).split("/").pop();
const clamp = (lo, x, hi) => Math.max(lo, Math.min(hi, x));
const treesOf = (m) => (m.trees?.length ? m.trees : [m]);
/* This page is English. Words that came from the agent or the person and hold Chinese, Japanese or Korean (the same
   test as goals.english on the server, plus full-width forms) are shown as one plain placeholder. */
const CJK = /[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]/, NOT_EN = "(not in English)";
const isEn = (t) => !CJK.test(String(t ?? ""));
const en = (t) => (isEn(t) ? String(t ?? "") : NOT_EN);

/* Writes that first look: an unchanged value never touches the DOM, so an unchanged poll makes no mutation at all. */
const attr = (e, k, v) => { if (v == null || v === false) { if (e.hasAttribute(k)) e.removeAttribute(k); } else { v = v === true ? "" : String(v); if (e.getAttribute(k) !== v) e.setAttribute(k, v); } };
const cls = (e, k, on) => { if (e.classList.contains(k) !== !!on) e.classList.toggle(k, !!on); };
const text = (e, t) => { if (e.textContent !== t) e.textContent = t; };
const styled = new WeakMap();
function sty(e, k, v) { let m = styled.get(e); if (!m) styled.set(e, m = new Map()); if (m.get(k) === v) return; m.set(k, v); e.style.setProperty(k, v); }

/* ---------- motion: values come from the stylesheet ---------- */
const M = {};
function readMotion() {
  const css = getComputedStyle(el.stage), tok = (n) => css.getPropertyValue(n).trim();
  const ms = (n, d) => { const v = tok(n); return parseFloat(v) * (/ms$/.test(v) ? 1 : 1000) || d; };
  M.reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  M.fade = ms("--dur-fade", 180); M.move = ms("--map-move", 420); M.arrive = ms("--map-arrive", 500); M.leave = ms("--map-leave", 300);
}
readMotion();
matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", readMotion);
// the same springs as --spring and --spring-soft in tokens.css, as functions of time, so nodes and wires move together
const springAt = (t, dur) => { const w = 9.2 / dur * t; return t >= dur ? 1 : 1 - (1 + w) * Math.exp(-w); };
const softAt = (t, dur) => { if (t >= dur) return 1; const z = 0.72, w = 11.5 / dur, wd = w * Math.sqrt(1 - z * z); return 1 - Math.exp(-z * w * t) * (Math.cos(wd * t) + z / Math.sqrt(1 - z * z) * Math.sin(wd * t)); };

/* ---------- the tree as nodes and wires ---------- */
const lerp = (a, b, k) => a + (b - a) * k;
const inflight = new Map(); // key -> { from, to, t0, dur, ease, after }
let raf = 0;
const moving = (n) => inflight.has(n.key) || (n.parent && inflight.has(n.parent));
function frame(now) {
  raf = 0;
  for (const [k, f] of inflight) {
    const n = S.nodes.get(k); if (!n) { inflight.delete(k); continue; }
    const kk = f.ease(now - f.t0, f.dur);
    n.cur = { x: lerp(f.from.x, f.to.x, kk), y: lerp(f.from.y, f.to.y, kk), o: lerp(f.from.o, f.to.o, kk), s: lerp(f.from.s, f.to.s, kk) };
    paint(n);
    if (now - f.t0 >= f.dur) { inflight.delete(k); n.cur = { ...f.to }; paint(n); f.after?.(); }
  }
  for (const n of S.nodes.values()) if (moving(n)) wire(n);
  if (inflight.size) raf = requestAnimationFrame(frame);
}
function move(n, to, opts = {}) {
  const from = n.cur || to;
  if (!S.live || M.reduced || opts.now) { n.cur = { ...to }; paint(n); wire(n); opts.after?.(); return; }
  inflight.set(n.key, { from, to, t0: performance.now(), dur: opts.dur || (opts.soft ? M.arrive : M.move), ease: opts.soft ? softAt : springAt, after: opts.after });
  if (!raf) raf = requestAnimationFrame(frame);
}
function paint(n) {
  const tf = `translate(${n.cur.x.toFixed(1)}px, ${n.cur.y.toFixed(1)}px)${n.cur.s === 1 ? "" : ` scale(${n.cur.s.toFixed(3)})`}`, op = n.cur.o.toFixed(3);
  if (n.tf !== tf) { n.tf = tf; n.el.style.transform = tf; }
  if (n.op !== op) { n.op = op; n.el.style.opacity = op; }
}
/* The branch from a node's parent to the node: one tapered shape. It leaves the parent wide (the centre along the
   branch's own direction, any other parent from the end of its branch), curves in level, and then runs on under the
   node's words to their far end, thinning all the way. A card (the open question) is met at its side instead. Drawn
   between their current places, so it grows with the node; written only when it moved. */
function wire(n) {
  if (!n.parent || !n.wire) return;
  const p = S.nodes.get(n.parent), g = n.geo;
  if (!g || !p || !n.cur || !p.cur) { if (n.d) { n.d = ""; n.wire.setAttribute("d", ""); } return; }
  const a = { x: p.cur.x + g.ex, y: p.cur.y + g.ey }, b = { x: n.cur.x + g.nx, y: n.cur.y + g.ny };
  const o = Math.min(n.cur.o, p.cur.o).toFixed(3);
  if (n.wo !== o) { n.wo = o; n.wire.style.opacity = o; }
  const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1, k = g.k === "x" ? Math.abs(dx) * 0.5 : len * g.k; // "x": never swings past the gap between a branch and its fan
  const c1 = g.k === "y" ? { x: a.x, y: a.y + dy * 0.6 } : { x: a.x + g.ux * k, y: a.y + g.uy * k }, c2 = g.k === "y" ? { x: a.x, y: b.y } : { x: b.x - g.vx * k, y: b.y }; // "y": straight down, then in
  const N = 12, up = [], dn = [];
  const put = (x, y, tx, ty, w) => {
    const l = Math.hypot(tx, ty) || 1, nx = -ty / l * w / 2, ny = tx / l * w / 2;
    up.push(`${(x + nx).toFixed(1)} ${(y + ny).toFixed(1)}`); dn.push(`${(x - nx).toFixed(1)} ${(y - ny).toFixed(1)}`);
  };
  for (let i = 0; i <= N; i++) {
    const t = i / N, mt = 1 - t;
    const x = mt * mt * mt * a.x + 3 * mt * mt * t * c1.x + 3 * mt * t * t * c2.x + t * t * t * b.x, y = mt * mt * mt * a.y + 3 * mt * mt * t * c1.y + 3 * mt * t * t * c2.y + t * t * t * b.y;
    const tx = 3 * mt * mt * (c1.x - a.x) + 6 * mt * t * (c2.x - c1.x) + 3 * t * t * (b.x - c2.x), ty = 3 * mt * mt * (c1.y - a.y) + 6 * mt * t * (c2.y - c1.y) + 3 * t * t * (b.y - c2.y);
    put(x, y, i === N ? g.vx : tx, i === N ? 0 : ty, g.w0 + (g.w1 - g.w0) * t);
  }
  if (g.ul) put(b.x + g.ul * n.cur.s, b.y, g.vx, 0, g.w2); // on under the words
  const d = `M${up.join("L")}L${dn.reverse().join("L")}Z`;
  if (n.d !== d) { n.d = d; n.wire.setAttribute("d", d); }
}

const L = { W: 0, H: 0, small: false, k: 1 };
const SMALL = 900, KMIN = 0.72; // below SMALL the map is drawn with shorter branches and smaller type; KMIN: how far the whole map may be scaled down before it pans

/* ---------- the spec: what the map holds, from one poll ---------- */
const SHOWN_PAST = 5; // done goals shown as branches of their own before the older ones merge into one
const CHOSE = /^\s*chose\s*:/i; // a choice I noted in my own steps: listed under "My choices", not as a step
const YOU_ACTS = { direction: "New direction", steps: "You rewrote my steps", note: "Your note" }; // your moves that are decisions; where I may work is the Map's
/* Directions, in degrees clockwise from the right. The goal I am on leaves at 0. RING: the six directions of done
   goals, in the order they fill, so that a few goals already stand apart all round; a done goal's is RING[its place
   among the done goals % 6], which never changes. BESIDE: another conversation's goal, next to mine. */
const RING = [202, 108, 302, 158, 252, 58], BESIDE = [-34, 34, -62, 62];
function spec(m) {
  const trees = treesOf(m), d = m.decision, all = m.goals || [], t0 = trees[0] || {};
  const treeOf = new Map(trees.map((t) => [t.session, t]));
  const main = all.findLast((g) => g.session === t0.session) || all.at(-1) || null; // the goal the menu and the open question belong to
  S.on = main?.session || null; // what the person says goes to this conversation only
  const conf = S.conf, many = all.filter((g) => g.state !== "done").length > 1;
  const dOpen = d ? d.questions.filter((q) => q.status === "open" && !S.sent[q.id]) : [];
  const paused = d?.kind === "pause" && dOpen.length ? (d.waiting_at ? "Paused" : "Pausing") : null;
  const goals = all.map((g) => {
    const isMain = g === main, live = g.state !== "done", key = "g:" + g.id, open = isMain || live || S.open.has(g.id);
    const yours = isMain && conf?.act === "steps" && conf.phase === "sent" && conf.steps?.length ? conf.steps : null; // the list you just sent, until I take it
    const own = g.steps?.length ? g.steps : (live && treeOf.get(g.session)?.steps) || [];
    const steps = yours ? yours.map((t) => ({ text: String(t), status: "pending" })) : own;
    const now = steps.findIndex((s) => s.status === "in_progress");
    const state = !isMain ? g.state : g.state === "done" ? "done" : stateOf(m);
    // the objective: what you asked for, and for each step of mine which of those it serves and whether the evidence bears it out
    const o = g.objective || null, asks = o?.asks || [], pool = (o?.steps || []).slice();
    const meta = steps.map((s) => {
      const k = pool.findIndex((x) => x.text === s.text), x = k >= 0 ? pool.splice(k, 1)[0] : null;
      return { chose: !!o && !yours && CHOSE.test(s.text), proof: x ? x.proof : null,
        serves: !x || !asks.length ? undefined : x.serves == null ? null : x.serves < asks.length ? x.serves : undefined }; // a number: under that ask; null: my addition; undefined: not known, on the goal
    });
    const ch = o?.choices || {}, un = new Set(ch.unnoted || []), named = new Set((ch.found || []).map((t) => /^[\w.]+ = (.*)$/.exec(t)?.[1]).filter((x) => x != null));
    const values = (o?.values || []).map((v) => ({ ...v, unnoted: v.source !== "you" && un.has(`${v.name} = ${v.after}`) })), isVal = new Set(values.map((v) => `${v.name} = ${v.after}`));
    const choices = [...(ch.found || []).filter((t) => { const s = /^text "(.*)"$/.exec(t); return !isVal.has(t) && !(s && named.has(s[1])); }).map((t) => ({ text: t, unnoted: un.has(t) })), // a value I chose is listed once, under Values; so is its text
      ...(ch.noted || []).map((t) => ({ text: t, noted: true }))];
    const allDone = !asks.length || asks.every((a) => a.done && !a.missing?.length);
    const leaves = [];
    if (open) {
      const on = (i) => (!yours && Number.isInteger(i) && i >= 0 && i < steps.length ? i : null);
      for (const x of g.decisions || []) {
        if (isMain && d && x.intent === d.id) continue; // drawn from the question itself, below
        leaves.push({ key: `q:${x.intent}:${x.q}`, at: x.at, step: on(x.step), fixed: true, decision: { id: x.intent, by: x.by, kind: x.kind },
          q: { id: x.q, ask: x.ask || "", options: (x.options || []).map((name) => ({ name })), status: x.status, answer: x.answer != null ? { kind: "own", text: x.answer } : null } });
      }
      if (isMain && d) for (const q of d.questions) { // the one you can answer: it waits on the step I am on
        const x = (g.decisions || []).find((y) => y.intent === d.id && y.q === q.id), waits = q.status === "open" && !S.sent[q.id];
        leaves.push({ key: `q:${d.id}:${q.id}`, at: x?.at ?? Infinity, step: waits && now >= 0 ? now : on(x?.step), q, decision: d });
      }
      for (const y of g.steers || []) if (YOU_ACTS[y.act]) leaves.push({ key: `y:${g.id}:${y.at}:${y.act}`, at: y.at, step: on(y.step), you: y });
      leaves.sort((a, b) => a.at - b.at);
    }
    return { key, g, main: isMain, live, open, state, word: (isMain && paused) || (state === "done" && !allDone ? "Ended" : CARD_STATE[state]) || "", steps, now, leaves, yours: !!yours,
      asks, meta, values, current: o?.current || [], choices, allDone,
      menu: isMain && g.state !== "done", other: live && !isMain, conf: isMain && conf ? conf.phase : null, ang: 0, tint: null };
  });
  // which way each main branch leaves the centre
  const ring = goals.filter((c) => !c.main && !c.live), n = ring.length, fold = n > SHOWN_PAST + 1, all360 = fold && S.allPast;
  const hide = new Set(fold && !S.allPast ? ring.slice(0, n - SHOWN_PAST).map((c) => c.key) : []);
  const arc = (i) => { const u = (i + 0.5) * 280 / (n + 1); return u < 118 ? 202 + u : 40 + u - 118; }; // every done goal shown: evenly round, clear of the right
  ring.forEach((c, j) => { c.ang = all360 ? arc(j + 1) : RING[j % RING.length]; c.tint = j % RING.length; });
  let beside = 0;
  for (const c of goals) if (!c.main && c.live) c.ang = BESIDE[beside++ % BESIDE.length];
  return { name: m.project?.name || m.name || "", goals: goals.filter((c) => !hide.has(c.key)), earlier: hide.size, fewer: all360,
    moreAng: all360 ? arc(0) : RING[n % RING.length], // the one direction on the ring no shown goal has
    main: goals.find((c) => c.main) || null, many };
}

/* ---------- building the nodes ---------- */
/* A node is filled only when its signature changes, so a field being typed in survives the polls. */
function drop(n) { n.el.remove(); n.wire?.remove(); inflight.delete(n.key); }
function node(key, make, parent, sig, fill) {
  let n = S.nodes.get(key);
  if (n?.retired) { drop(n); n = null; }
  if (!n) {
    n = { key, el: make(), parent, cur: null, wire: null, fresh: true };
    if (parent) { n.wire = document.createElementNS("http://www.w3.org/2000/svg", "path"); el.wires.append(n.wire); }
    S.nodes.set(key, n);
  } else { n.parent = parent; n.fresh = false; }
  if (n.sig !== sig) { n.sig = sig; fill(n); }
  return n;
}
const sig = (...xs) => JSON.stringify(xs);
const STATE_WORD = { asking: "needs you", asked: "needs you", answered: "has your answer", working: "working", stopped: "stopped", idle: "no task yet" };
/* A goal. Done and folded: one line, its title and when. Open: whose it is when there are two, its state in
   a word, the goal in a few words (the whole text on hover), when, how far its steps are, and what came of it. */
const CARD_STATE = { asking: "Waiting for you", asked: "Waiting for you", answered: "Going on", working: "Working", stopped: "Stopped", done: "Done" };
const whenOf = (at) => { const k = daysAgo(at); return k === 0 ? hm(at) : k === 1 ? "yesterday" : new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" }); };
const nOf = (k, w) => `${COUNT[k] || k} ${w}${k === 1 ? "" : "s"}`;
function fillGoal(n, c, sp) {
  const e = n.el, g = c.g, title = en(g.title || g.text), out = g.outcome && isEn(g.outcome) ? g.outcome : ""; e.replaceChildren();
  cls(e, "centre", c.open); cls(e, "folded", !c.open); cls(e, "done", c.state === "done"); cls(e, "stopped", c.state === "stopped"); cls(e, "other", c.other);
  cls(e, "live", c.live); cls(e, "mine", c.main); cls(e, "editing", S.edit?.key === c.key);
  attr(e, "data-tint", c.tint); attr(e, "role", c.open ? null : "button"); attr(e, "aria-expanded", c.open ? null : "false"); attr(e, "aria-haspopup", c.menu ? "dialog" : null);
  const na = c.asks.length, nd = c.asks.filter((a) => a.done && !a.missing?.length).length;
  cls(e, "part", !c.open && !c.allDone); // the tick is for what the change shows, not for my having stopped
  if (!c.open) {
    e.setAttribute("aria-label", `Goal, ${c.allDone ? "done" : "ended"} ${dayName(g.at)}: ${title}.${na ? ` ${nd} of ${na} asked for done.` : ""}${out ? " " + out : ""} Enter opens it.`);
    e.append(h("span", { class: "tick", "aria-hidden": "true" }), h("span", { class: "name" }, title), h("span", { class: "when" }, whenOf(g.at)));
    return;
  }
  const past = !c.main && !c.live, mine = c.steps.filter((s, i) => !c.meta[i].chose), done = mine.filter((s) => s.status === "completed").length;
  e.setAttribute("aria-label", `${c.other ? "Another conversation" : sp.many && c.live ? "This conversation" : past ? "An earlier goal" : c.live ? "What I am doing" : "The last goal"}${c.word ? ", " + c.word.toLowerCase() : ""}`);
  e.append(h("p", { class: "who" }, sp.many && c.live ? h("span", { class: "conv" }, c.other ? "Another conversation" : "This conversation") : null,
    c.word ? h("span", { class: "st" + (c.state === "asking" || c.state === "asked" ? " needs" : "") }, c.word) : null,
    c.conf ? h("span", { class: "tag told" }, c.conf === "sent" ? "sent" : "it has it") : null,
    c.menu ? h("button", { type: "button", class: "more", "aria-label": "Tell it what to do", "aria-haspopup": "dialog", title: "Pause, new direction, edit steps" }, icon("more")) : null,
    past ? h("button", { type: "button", class: "more unfold", "aria-label": "Fold this goal", title: "Fold" }, icon("up")) : null));
  e.append(h("p", { class: "task", title: g.text && g.text !== title && isEn(g.text) ? g.text : null }, h("span", { class: "sr" }, "The goal: "), title));
  e.append(h("p", { class: "meta", title: na ? "Done is what the change shows, not what I said." : null }, [`${daysAgo(g.at) ? dayName(g.at) + ", " : ""}${hm(g.at)}`,
    na ? `${nd} of ${na} done` : "", mine.length ? (na ? `my steps ${done} of ${mine.length}` : `${done} of ${mine.length} steps done`) : ""].filter(Boolean).join(" · ")));
  if (out && (c.state === "done" || c.state === "stopped")) e.append(rich(out, h("p", { class: "outcome", title: g.said && isEn(g.said) ? `I said: ${g.said}` : null }, h("span", { class: "sr" }, "What came of it: "))));
  if (c.current.length) e.append(h("p", { class: "outcome asis" }, "Now: ", ...c.current.flatMap((v, k) => [k ? ", " : "", h("code", null, `${en(v.name)} = ${shown(v.value)}`)]))); // nothing changed: the values your words point at, as they are
  if (S.edit?.key === c.key) e.append(stepsEditor());
}
const shown = (x) => (typeof x === "string" ? `"${en(x)}"` : String(x));
const arrows = (t) => en(t).replace(/ -> /g, " → ");
/* A thing you asked for, in your words, and whether the change shows it. */
const askState = (a) => (a.missing?.length ? "missing" : a.done ? "done" : "open");
function fillAsk(n, a, j, c) {
  const e = n.el, st = askState(a), ended = c.state === "done" || c.state === "stopped", t = en(a.text);
  const flag = st === "missing" ? `${list(a.missing.map(String))} not used` : st === "open" && ended ? "not done" : "";
  e.replaceChildren(); attr(e, "data-mark", st); cls(e, "live", c.live);
  add(e, j === 0 ? h("span", { class: "lead" }, "You asked") : h("span", { class: "sr" }, "You also asked: "),
    h("span", { class: "row" }, h("span", { class: "mk", "aria-hidden": "true" }), h("span", { class: "words" }, t)),
    flag ? h("span", { class: "flag" }, flag) : null,
    h("span", { class: "sr" }, st === "done" ? `. Done: the change shows ${list((a.evidence || []).map(arrows)) || "it"}.` : st === "open" ? (ended ? "" : ". Not done yet.") : "."));
}
function askTip(a, c) {
  const st = askState(a), ended = c.state === "done" || c.state === "stopped", ev = (a.evidence || []).map(arrows);
  return [h("p", { class: "t-name" }, en(a.text)),
    a.done ? h("p", null, ev.length ? `Done. The change shows: ${ev.join(", ")}.` : "Done. The change shows it.") : h("p", null, ended ? "Not done. Nothing in the change shows it." : "Not done yet. Nothing in the change shows it so far."),
    st === "missing" ? h("p", null, `${list(a.missing.map(String))} is in your words and nowhere in the change.`) : null];
}
/* A value the change touched: its name, before and after, and whose number it is. On the goal I am on a click turns
   it into a field: what you type goes to me as a new direction. */
function fillVal(n, v, c) {
  const e = n.el, ed = S.val?.key === n.key, was = v.after == null ? "" : String(v.after); e.replaceChildren(); cls(e, "editing", ed);
  const src = v.source === "you" ? "you said" : "I chose";
  if (!ed) {
    const kids = [h("span", { class: "vn" }, en(v.name)), h("span", { class: "vv" }, v.before == null ? "new " : [shown(v.before), h("span", { "aria-hidden": "true" }, " → "), h("span", { class: "sr" }, " to ")], h("b", null, v.after == null ? "removed" : shown(v.after))),
      h("span", { class: "src" + (v.source === "you" ? "" : " mine") }, src), v.unnoted ? h("span", { class: "flag" }, "not said") : null];
    e.append(c.main ? h("button", { type: "button", class: "vbtn", title: `In ${v.path}.${v.unnoted ? " I chose this without saying so." : ""} Click to set another value.` }, kids) : h("span", { class: "vbtn", title: `In ${v.path}.${v.unnoted ? " I chose this without saying so." : ""}` }, kids));
    return;
  }
  const inp = h("input", { type: "text", maxlength: "80", "aria-label": `Another value for ${en(v.name)}`, autocomplete: "off", enterkeyhint: "send" }); inp.value = isEn(was) ? was : "";
  const go = h("button", { type: "submit", class: "send", "aria-label": "Send" }, icon("send")), ready = () => { go.disabled = !inp.value.trim() || inp.value.trim() === was; };
  const form = h("form", { class: "vform", autocomplete: "off" }, h("label", { class: "vn" }, en(v.name), h("span", { class: "sr" }, `, now ${shown(v.after)}, ${src}. Set it to:`)), h("div", { class: "mfield" }, inp, go));
  const end = () => { if (S.val?.key !== n.key) return; S.val = null; draw(); };
  inp.addEventListener("input", ready);
  inp.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); end(); S.nodes.get(n.key)?.el.querySelector(".vbtn")?.focus({ preventScroll: true }); } });
  form.addEventListener("focusout", (ev) => { if (!form.contains(ev.relatedTarget) && (!inp.value.trim() || inp.value.trim() === was)) end(); });
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault(); const to = inp.value.trim(); if (!to || to === was) return;
    go.disabled = true;
    if (await steer({ kind: "direction", text: `Set ${v.name} to ${to} (was ${was || "not set"}).` })) end(); else ready();
  });
  ready(); e.append(form);
}
/* Something I chose that you never said: found in the change, or noted in my own steps. */
function fillChoice(n, ch) {
  const e = n.el, s = /^text "(.*)"$/.exec(ch.text); e.replaceChildren();
  attr(e, "data-kind", ch.noted ? "noted" : ch.unnoted ? "unnoted" : "found");
  attr(e, "title", ch.noted ? "I noted this choice in my steps." : ch.unnoted ? "I chose this without saying so." : "I chose this, and noted it.");
  add(e, h("span", { class: "words" + (ch.noted ? "" : " code") }, s ? `“${en(s[1])}”` : en(ch.text)),
    ch.unnoted ? h("span", { class: "flag" }, "not said") : null, ch.noted ? h("span", { class: "src" }, "I noted") : null,
    h("span", { class: "sr" }, ch.noted ? "" : ch.unnoted ? ". I chose this without saying so." : ". Found in the change."));
}
/* A step of mine: its words and where it stands. On the goal I am on a click turns the steps into fields. */
function fillStep(n, st) {
  const e = n.el, s = st.s; e.replaceChildren();
  attr(e, "data-status", s.status); cls(e, "mine", st.mine); cls(e, "yours", st.yours); attr(e, "title", st.mine ? "Click to edit the steps" : null);
  const claim = s.status !== "completed" ? "" : st.proof === "stale" ? "I said done. Tests ran before my last edit."
    : st.proof === false ? (/\btests?\b|pytest|unittest/i.test(s.text) ? "I said done. No test ran." : "I said done. No change shows it.") : "";
  attr(e, "data-claim", claim ? "" : null);
  add(e, h("span", { class: "sr" }, `${st.extra ? "My own step" : "My step"}, ${st.yours ? "as you sent it" : s.status === "completed" ? (claim ? "marked done" : "done") : s.status === "in_progress" ? "now" : "next"}: `), en(s.text),
    claim ? h("span", { class: "flag" }, h("span", { class: "sr" }, ". "), claim) : null);
}
/* What you did yourself while I worked: a new direction, my steps rewritten, a note. Settled, like an answered question. */
function fillYou(n, y) {
  n.el.dataset.status = "answered";
  n.el.replaceChildren(h("p", { class: "ask" }, h("span", { class: "dot", "aria-hidden": "true" }), h("span", { class: "sr" }, "You, "), YOU_ACTS[y.act]),
    y.text || y.steps?.length ? h("p", { class: "ans" }, y.text ? en(y.text) : y.steps.map(en).join(" · ")) : null,
    y.act !== "pause" && y.got === false ? h("span", { class: "flag" }, "I get this at my next step.") : null);
}
function decisionWords(d) {
  const n = d.questions.length, left = d.questions.filter((q) => q.status !== "answered" && !S.sent[q.id]).length;
  if (d.kind === "pause") return left ? "I paused. How should I go on?" : "I have your answer.";
  if (ours(d)) return left ? `Before I change ${en(d.module)}, outside where I started: may I?` : `I have your answer on ${en(d.module)}.`;
  if (!left) return n === 1 ? "I have your answer." : "I have your answers.";
  return `Before I go on: ${COUNT[n] || n} ${n === 1 ? "question" : "questions"}${left < n ? `, ${COUNT[left] || left} left` : ""}.`;
}
const PATH = "(?<![\\w/:.@-])((?:[\\w.-]+/)+[\\w.-]*\\.[A-Za-z]\\w*)(:\\d+)?";
const INLINE = new RegExp("`([^`\\n]+)`|\\*\\*([^*\\n]+)\\*\\*|" + PATH, "g");
function rich(text, into) {
  let last = 0, mm; INLINE.lastIndex = 0;
  while ((mm = INLINE.exec(text))) {
    if (mm.index > last) into.append(text.slice(last, mm.index));
    if (mm[1] != null) into.append(h("code", null, mm[1]));
    else if (mm[2] != null) into.append(h("strong", null, mm[2]));
    else into.append(fileLink(mm[3], mm[3] + (mm[4] || "")));
    last = INLINE.lastIndex;
  }
  into.append(text.slice(last));
  return into;
}
function fileLink(path, label) {
  const a = h("a", { class: "file", href: `/map.html#p=${S.p}&at=${encodeURIComponent(path)}`, title: `Show ${path} on the Map` }, label || short(path));
  a.addEventListener("click", () => { a.style.viewTransitionName = "file-fly"; });
  return a;
}

/* What came of a folded goal, on hover or focus: its whole words, the outcome, how long ago, how much it took. Written
   when asked for, never by a poll. */
let tipEl = null, tipFor = null;
function ago(at) {
  const s = Math.max(0, Date.now() / 1000 - at), k = daysAgo(at);
  return s < 90 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : k === 0 ? `${Math.round(s / 3600)} h ago` : k === 1 ? `yesterday at ${hm(at)}` : `on ${dayName(at)}`;
}
function showTip(n) {
  const c = n?.card; if (!n || !n.cur || n.retired || S.menu || !(n.ask || (c && !c.open))) return;
  tipEl ||= el.canvas.appendChild(h("div", { class: "tip", "aria-hidden": "true" }));
  if (n.ask) tipEl.replaceChildren(...askTip(n.ask.a, n.ask.c).filter(Boolean)); // a thing you asked for: what in the change shows it
  else {
    const g = c.g, nd = (g.decisions || []).length + (g.steers || []).filter((y) => YOU_ACTS[y.act]).length;
    const took = [g.steps?.length ? nOf(g.steps.length, "step") : "", nd ? nOf(nd, "decision") : ""].filter(Boolean).join(", ");
    tipEl.replaceChildren(h("p", { class: "t-name" }, g.text && isEn(g.text) ? g.text : en(g.title)),
      ...(c.asks.length > 1 ? c.asks.map((a) => h("p", { class: "t-ask", "data-mark": askState(a) }, en(a.text), a.missing?.length ? ` (${list(a.missing.map(String))} not used)` : a.done ? "" : " (not done)"))
        : c.allDone ? [] : [h("p", null, c.asks[0].missing?.length ? `${list(c.asks[0].missing.map(String))} not used.` : "Not done: nothing in the change shows it.")]),
      g.outcome && isEn(g.outcome) ? h("p", null, g.outcome) : null, g.said && isEn(g.said) ? h("p", null, `I said: ${g.said}`) : null,
      h("p", null, `You asked ${ago(g.at)}.${took ? " " + took.charAt(0).toUpperCase() + took.slice(1) + "." : ""}`));
  }
  tipEl.hidden = false; tipFor = n.key;
  const w = tipEl.offsetWidth, hh = tipEl.offsetHeight, nw = n.el.offsetWidth, nh = n.el.offsetHeight, cw = el.canvas.offsetWidth / L.k, ch = el.canvas.offsetHeight / L.k;
  const x = clamp(8, n.cur.x + Math.min(nw, 40), Math.max(8, cw - w - 8)), below = n.cur.y + nh + 8;
  tipEl.style.transform = `translate(${Math.round(x)}px, ${Math.round(below + hh > ch - 4 ? n.cur.y - hh - 6 : below)}px)`;
}
function hideTip() { if (tipEl && !tipEl.hidden) tipEl.hidden = true; tipFor = null; }
const foldedOf = (t) => (t instanceof Element ? t.closest(".goal.folded, .want") : null); // what has a tip: a folded goal, a thing you asked for
el.nodes.addEventListener("pointerover", (e) => { const k = foldedOf(e.target)?.dataset.key; if (k && k !== tipFor) showTip(S.nodes.get(k)); });
el.nodes.addEventListener("pointerout", (e) => { const from = foldedOf(e.target); if (from && !from.contains(e.relatedTarget)) hideTip(); });
el.nodes.addEventListener("focusin", (e) => { const k = foldedOf(e.target)?.dataset.key; if (k) showTip(S.nodes.get(k)); });
el.nodes.addEventListener("focusout", (e) => { const from = foldedOf(e.target); if (from && !from.contains(e.relatedTarget)) hideTip(); });
addEventListener("keydown", (e) => { if (e.key === "Escape") hideTip(); });

function fillQuestion(n, leaf) {
  const e = n.el, q = leaf.q, d = leaf.decision, mine = leaf.fixed ? null : S.sent[q.id];
  const status = mine ? "answered" : q.status, [ask0, why0] = splitAsk(q, d), ask = ask0 ? en(ask0) : "Which did you mean?", why = why0 ? en(why0) : "";
  e.replaceChildren(); e.dataset.status = status;
  if (leaf.fixed) delete e.dataset.q; else e.dataset.q = q.id; // only the question you can answer takes the keys
  cls(e, "ours", ours(d));
  e.append(h("p", { class: "ask" }, h("span", { class: "dot", "aria-hidden": "true" }), ask));
  if (why) e.append(h("p", { class: "why" }, h("span", { class: "sr" }, "My reason: "), why)); // the agent's one line, when you asked why first
  if (status === "answered") {
    const c = q.answer, label = mine || (c?.kind === "own" ? c.text : q.options[c?.index]?.name) || "answered";
    e.append(h("p", { class: "ans" }, h("span", { class: "sr" }, "You: "), en(label)));
    return;
  }
  if (leaf.fixed) { e.dataset.status = "later"; e.append(h("p", { class: "when" }, "not answered")); return; } // from a goal's past: it was left open
  if (status === "later") { e.append(h("p", { class: "when" }, "after the one before")); return; }
  const order = orderOf(q, d);
  const ul = h("div", { class: "opts", role: "group", "aria-label": ask });
  order.forEach((ci, k) => {
    const o = q.options[ci], desc = o.description ? en(o.description) : "";
    const btn = h("button", { type: "button", class: "opt", "aria-pressed": String(S.pick[q.id] === ci), "data-ci": ci, "aria-keyshortcuts": String(k + 1) },
      h("span", { class: "key", "aria-hidden": "true" }, String(k + 1)),
      h("span", { class: "name" }, en(o.name || "")), desc ? h("span", { class: "desc" }, desc) : null);
    const more = [desc, o.evidence && !ours(d) ? en(o.evidence) : ""].filter(Boolean).join("\n");
    if (more) btn.title = more;
    btn.addEventListener("click", () => choose(q.id, S.pick[q.id] === ci ? null : ci));
    ul.append(btn);
  });
  e.append(ul);
  const go = h("button", { type: "button", class: "btn primary q-send", "aria-hidden": "true", tabindex: "-1" });
  go.addEventListener("click", () => send(q.id));
  const foot = h("div", { class: "q-foot" }, h("span", { class: "keys" }, q.options.length > 1 ? `1–${q.options.length} to choose` : "1 to choose"), go);
  e.append(foot);
  e.append(ownField(q.id, "bubble", d.kind === "pause" ? "Or a new direction" : ""));
  sendButton(e, q);
}
function sendButton(e, q) {
  const go = e.querySelector(".q-send"), ci = S.pick[q.id], o = ci != null ? q.options[ci] : null;
  if (!go) return;
  cls(go, "on", !!o); attr(go, "aria-hidden", String(!o)); if (go.tabIndex !== (o ? 0 : -1)) go.tabIndex = o ? 0 : -1;
  if (o) text(go, `Send ${said(en(o.name))}`);
  e.querySelectorAll(".opt").forEach((b) => attr(b, "aria-pressed", String(+b.dataset.ci === ci)));
}
/* Your own words: an ink bubble under the open question, one field per open question. */
function ownField(qid, style, ask) {
  const form = h("form", { class: "own " + style, autocomplete: "off", "data-q": qid });
  const ta = h("textarea", { rows: "1", placeholder: ask || (style === "bubble" ? "Or in your own words" : "In your own words"), "aria-label": "Your answer, in your own words" });
  ta.value = S.own[qid] || "";
  const btn = h("button", { type: "submit", class: "send", "aria-label": "Send" }, h("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" }));
  btn.firstChild.innerHTML = '<path d="M8 13V3.5M3.8 7.4 8 3.2l4.2 4.2"/>';
  btn.disabled = !ta.value.trim();
  const grow = () => { ta.style.height = "auto"; ta.style.height = Math.min(120, ta.scrollHeight) + "px"; };
  ta.addEventListener("input", () => { S.own[qid] = ta.value; btn.disabled = !ta.value.trim(); grow(); if (ta.value.trim() && S.pick[qid] != null) choose(qid, null); relayout(); });
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(qid, ta.value.trim()); } });
  ta.addEventListener("focus", () => { S.curQ = qid; });
  form.addEventListener("submit", (e) => { e.preventDefault(); send(qid, ta.value.trim()); });
  form.append(h("div", { class: "field" }, ta, btn));
  if (ta.value) requestAnimationFrame(grow);
  return form;
}


/* ---------- one poll: sync the nodes, then lay out ---------- */
function draw() {
  const m = S.mind; if (!m) return;
  const sp = spec(m), keep = new Set(), order = [], kids = new Map();
  S.spec = sp; S.kids = kids;
  const open = (m.decision?.questions || []).filter((q) => q.status === "open" && !S.sent[q.id]).map((q) => q.id);
  if (!open.includes(S.curQ)) S.curQ = open[0] || null;
  for (const k of Object.keys(S.pick)) if (!open.includes(k)) delete S.pick[k];
  attr(el.stage, "data-state", m.state);
  const use = (key, parent) => { keep.add(key); order.push(key); if (parent) { if (!kids.has(parent)) kids.set(parent, []); kids.get(parent).push(key); } };
  const leaf = (lf, parent) => {
    use(lf.key, parent);
    if (lf.you) node(lf.key, () => h("div", { class: "node leaf q you" }), parent, sig(lf.you), (n) => fillYou(n, lf.you)).you = lf.you;
    else node(lf.key, () => h("div", { class: "node leaf q", tabindex: "0" }), parent, sig(lf.q, lf.decision.by, lf.decision.kind, !!lf.fixed, !lf.fixed && S.sent[lf.q.id]), (n) => fillQuestion(n, lf)).leaf = lf;
  };
  use("root");
  node("root", () => h("h2", { class: "node root" }), null, sig(sp.name), (n) => { const name = en(sp.name); n.el.replaceChildren(h("span", { class: "sr" }, "The project: "), name); n.el.title = name; });
  if (sp.earlier || sp.fewer) { // the older done goals, merged into one branch
    use("more", "root");
    node("more", () => h("button", { type: "button", class: "node fold" }), "root", sig(sp.earlier), (n) => {
      text(n.el, sp.earlier ? `${sp.earlier} earlier ${sp.earlier === 1 ? "goal" : "goals"}` : "Fewer"); attr(n.el, "aria-expanded", String(!sp.earlier)); }).ang = sp.moreAng;
  }
  for (const c of sp.goals) { // every goal, oldest first; on an open one its steps, and on a step the decisions taken there
    const g = c.g; use(c.key, "root");
    if (S.edit?.key === c.key && !c.menu) S.edit = null;
    const editing = S.edit?.key === c.key; // while you edit its steps the goal holds still and holds them
    node(c.key, () => h("article", { class: "node goal", tabindex: "0", "data-key": c.key }), "root",
      editing ? sig("edit", S.edit.v, sp.many) : sig(c.open, g.title, g.text, g.at, g.outcome, g.said, c.state, c.word, c.main, c.live, c.menu, sp.many, c.conf, c.tint, c.steps.map((s, i) => !c.meta[i].chose && s.status === "completed"), c.asks.map(askState), c.current),
      (n) => fillGoal(n, c, sp)).card = c;
    if (!c.open) continue;
    /* On an open goal, in the order a reader gets them: each thing you asked for with my steps for it under it; my
       additions; my steps whose place is not known (a list you just sent, a goal from before objectives); the values;
       my choices. Whatever hangs on one of these hangs under it, at every width. */
    const step = (i, parent, under) => {
      const s = c.steps[i], k = `s:${g.id}:${i}`, extra = c.meta[i].serves === null; use(k, parent);
      const n = node(k, () => h("div", { class: "node step", "data-key": k }), parent, sig(s, i, c.menu, c.yours, c.meta[i].proof, extra), (n) => fillStep(n, { s, i, mine: c.menu, yours: c.yours, proof: c.meta[i].proof, extra }));
      n.step = { c, i, s }; n.hang = under;
      for (const lf of c.leaves) if (lf.step === i) leaf(lf, k);
    };
    const twig = (k, words, label) => { use(k, c.key); node(k, () => h("p", { class: "node twig" }), c.key, sig(words, label), (n) => n.el.replaceChildren(words, label ? h("span", { class: "sr" }, label) : "")).hang = true; return k; };
    const at = (want) => c.steps.map((s, i) => i).filter((i) => !c.meta[i].chose && c.meta[i].serves === want);
    if (!editing) {
      c.asks.forEach((a, j) => {
        const k = `a:${g.id}:${j}`; use(k, c.key);
        const n = node(k, () => h("div", { class: "node want", tabindex: "0", "data-key": k }), c.key, sig(a, j, c.state, c.live), (n) => fillAsk(n, a, j, c));
        n.ask = { c, a }; n.hang = true;
        for (const i of at(j)) step(i, k, true);
      });
      const extra = at(null);
      if (extra.length) { const k = twig(`x:${g.id}`, "My additions", ": steps you did not ask for"); for (const i of extra) step(i, k, true); }
      for (const i of at(undefined)) step(i, c.key, false);
      if (c.values.length) {
        const k = twig(`v:${g.id}`, "Values", ": what the change set, before and after");
        c.values.forEach((v) => { const vk = `vv:${g.id}:${v.path}:${v.name}`; use(vk, k);
          node(vk, () => h("div", { class: "node val", "data-key": vk }), k, sig(v, c.main, S.val?.key === vk), (n) => fillVal(n, v, c)).val = v; });
      }
      if (c.choices.length) {
        const k = twig(`c:${g.id}`, "My choices", ": what I chose that you did not say");
        c.choices.forEach((x, i) => { const ck = `cc:${g.id}:${i}`; use(ck, k); node(ck, () => h("div", { class: "node choice" }), k, sig(x), (n) => fillChoice(n, x)); });
      }
    }
    for (const lf of c.leaves) if (lf.step == null || editing || c.meta[lf.step]?.chose) leaf(lf, c.key);
  }
  if (S.val && !keep.has(S.val.key)) S.val = null;
  // order in the DOM is the outline a screen reader gets: the project, each goal, its steps, the decisions on each
  let prev = null;
  for (const k of order) { const n = S.nodes.get(k); if (!n || n.retired) continue; const want = prev ? prev.nextSibling : el.nodes.firstChild; if (n.el !== want) el.nodes.insertBefore(n.el, want); prev = n.el; }
  for (const [k, n] of S.nodes) if (!keep.has(k) && !n.retired) retire(n);
  if (tipFor && (!keep.has(tipFor) || S.nodes.get(tipFor)?.card?.open)) hideTip();
  if (S.edit && !keep.has(S.edit.key)) S.edit = null;
  if (S.menu && !S.nodes.get(S.menu.key)?.card?.menu) closeMenu();
  relayout();
}
function retire(n) { // a node that went: it folds back into its parent and fades
  const p = S.nodes.get(n.parent), g = n.geo;
  const at = p?.cur && g ? { x: p.cur.x + g.ex - g.nx, y: p.cur.y + g.ey - g.ny, o: 0, s: 0.7 } : { ...(n.cur || { x: 0, y: 0, s: 1 }), o: 0 };
  n.el.inert = true; n.retired = true;
  const gone = () => { drop(n); if (S.nodes.get(n.key) === n) S.nodes.delete(n.key); };
  if (!S.live || M.reduced || !n.cur) return gone();
  inflight.set(n.key, { from: n.cur, to: at, t0: performance.now(), dur: M.leave, ease: springAt, after: gone });
  if (!raf) raf = requestAnimationFrame(frame);
}

/* ---------- layout: one rule, the same data gives the same picture ----------
   A mind map, placed box by box, so nothing can touch.
   1. A main branch and everything on it is one rigid group, laid out on its own. Its words sit level with the branch
      running under them; they read away from the centre (to the right on the right half, to the left on the left).
      Its children fan out from the far end of the words, in order, top to bottom: each pushed out a little further
      the nearer it is to the middle of the fan, so the fan is an arc and not a column, and each as near the one
      before as its boxes allow (a step sits beside the decisions of the step before it when there is room, never on
      them). The strip the fan's branches run through is kept clear as well. A step's decisions fan from the step
      the same way; on a narrow pane they hang under the step instead.
   2. The project is at the origin. Each group starts where its direction (see RING) crosses an ellipse round the
      project and is pushed out along that direction until none of its boxes is within a margin of a box already
      placed. Order: the goal I am on, other conversations, then done goals, the most level direction first (one that
      points up or down clears its neighbours with a short push; a level one would have to go far). Nothing is random.
   3. The whole is put at the middle of the page. When it is larger than the page it is scaled down, no further than
      KMIN; past that the canvas grows and the map pans. */
let layoutPending = 0;
function relayout() { if (!layoutPending) layoutPending = requestAnimationFrame(() => { layoutPending = 0; layout(); }); }
function measure(n) { const r = n.el.getBoundingClientRect(), s = (n.cur?.s || 1) * L.k; return { w: r.width / s, h: r.height / s }; }
const waits = (n) => !!n.leaf && !n.leaf.fixed && n.leaf.q.status === "open" && !S.sent[n.leaf.q.id]; // the open question: a card, not words on a twig
function layout() {
  const m = S.mind, sp = S.spec, kids = S.kids; if (!m || !sp || !kids) return;
  L.W = el.map.clientWidth; L.H = el.map.clientHeight; L.small = L.W < SMALL;
  const sm = L.small, EDGE = sm ? 10 : 20;
  attr(el.stage, "data-size", sm ? "small" : "full");
  sty(el.canvas, "--live-w", `${Math.round(sm ? 156 : clamp(204, L.W * 0.19, 268))}px`);
  sty(el.canvas, "--goal-w", `${Math.round(sm ? 134 : clamp(172, L.W * 0.16, 228))}px`);
  sty(el.canvas, "--step-w", `${Math.round(sm ? 132 : clamp(166, L.W * 0.16, 226))}px`);
  const live = [...S.nodes.values()].filter((n) => !n.retired), root = S.nodes.get("root"); if (!root || root.retired) return;
  const size = new Map(live.map((n) => [n.key, measure(n)]));
  const kidsOf = (k) => (kids.get(k) || []).filter((c) => size.has(c));

  // 1. a node with everything on it, relative to where its branch meets it. depth 0: a goal; 1: a step; 2: a decision
  const GX = sm ? [18, 12] : [34, 22], BOW = sm ? [14, 0] : [30, 12], GY = sm ? [6, 4] : [10, 6], HANG = sm, IND = 14;
  const clash = (a, b, g) => a.x < b.x + b.w + g && a.x + a.w + g > b.x && a.y < b.y + b.h + g && a.y + a.h + g > b.y;
  const block = (key, side, depth, lean) => {
    const n = S.nodes.get(key), s = size.get(key), card = waits(n), ny = card ? Math.min(s.h / 2, 18) : s.h;
    const boxes = [{ key, x: side > 0 ? 0 : -s.w, y: -ny, w: s.w, h: s.h, side, card, hang: false }];
    const ks = kidsOf(key);
    if (ks.length) {
      const d = Math.min(depth, 1), hang = depth >= 1 && (HANG || !!n.hang), bs = ks.map((k) => block(k, side, depth + 1, 0)), put = [], ys = [];
      let floor = hang ? s.h - ny + 3 : -Infinity; // the foot of the words before: words never pass each other
      bs.forEach((b, i) => {
        const me = b[0], t = bs.length > 1 ? 2 * i / (bs.length - 1) - 1 : 0, ax = side * (hang ? IND : s.w + GX[d] + BOW[d] * Math.sqrt(1 - 0.9 * t * t));
        let ay = floor === -Infinity ? 0 : floor + GY[d] - me.y; // as near the one before as its boxes allow: beside it where there is room
        while (b.some((bx) => put.some((p) => clash({ x: bx.x + ax, y: bx.y + ay, w: bx.w, h: bx.h }, p, bx.ghost || p.ghost ? 1 : GY[d])))) ay += 3;
        me.hang = hang; ys.push(ay); floor = ay + me.y + me.h;
        for (const bx of b) put.push({ ...bx, x: bx.x + ax, y: bx.y + ay });
      });
      if (!hang) { // the fan's middle on the branch's line; a branch that points up fans a little upward, one that points down downward
        const top = ys[0] + bs[0][0].y, span = floor - top, by = (lean * 0.4 - 1) * span / 2 - top;
        for (const p of put) p.y += by;
        const y0 = Math.min(0, ys[0] + by), y1 = Math.max(0, ys.at(-1) + by);
        put.push({ ghost: true, x: side > 0 ? s.w + GX[d] * 0.3 : -s.w - GX[d] + 2, y: y0, w: GX[d] * 0.7 - 2, h: y1 - y0 }); // where its branches run: kept clear too
      }
      boxes.push(...put);
    }
    return boxes;
  };

  // 2. round the project
  const rs = size.get("root"), A = rs.w / 2 + (sm ? 30 : 74), B = rs.h / 2 + (sm ? 62 : 86), PAD = sm ? 6 : 10;
  const at = new Map([["root", { key: "root", x: -rs.w / 2, y: -rs.h / 2, w: rs.w, h: rs.h, side: 1 }]]), placed = [at.get("root")];
  const hit = (b, ox, oy) => placed.some((p) => clash({ x: b.x + ox, y: b.y + oy, w: b.w, h: b.h }, p, b.ghost || p.ghost ? 1 : PAD));
  const groups = kidsOf("root").map((key, i) => {
    const n = S.nodes.get(key), c = n.card, a = (c ? c.ang : n.ang || 0) * Math.PI / 180, cx = Math.cos(a), sy = Math.sin(a);
    return { key, i, cx, sy, pri: c?.main ? 0 : c?.live ? 1 : 2, boxes: block(key, cx >= -1e-9 ? 1 : -1, 0, sy) };
  }).sort((p, q) => p.pri - q.pri || Math.abs(p.sy) - Math.abs(q.sy) || p.i - q.i);
  for (const g of groups) {
    const lift = g.pri === 0 ? Math.min(size.get(g.key).h / 2, 30) : 0; // the goal I am on: the middle of its words level with the project
    let d = 0, ox, oy;
    do { ox = g.cx * (A + d); oy = g.sy * (B + d) + lift; d += 8; } while (d < 8000 && g.boxes.some((b) => hit(b, ox, oy)));
    for (const b of g.boxes) { const r = { ...b, x: b.x + ox, y: b.y + oy }; if (!b.ghost) at.set(b.key, r); placed.push(r); }
  }

  // the branches: how wide, and whose
  for (const n of live) {
    const r = at.get(n.key), pr = n.parent && at.get(n.parent); if (!r || !pr) { n.geo = null; continue; }
    const c = n.card; let top = n; while (top.parent && top.parent !== "root") top = S.nodes.get(top.parent) || { parent: null };
    const tc = top.card, tint = tc && !tc.main && !tc.live ? tc.tint : null;
    const strong = c ? c.open && c.live : n.step ? n.step.s.status === "in_progress" && n.step.c.live : waits(n);
    const nx = r.side > 0 ? 0 : r.w, ny = r.card ? Math.min(r.h / 2, 18) : r.h, f = sm ? 0.82 : 1;
    const w = n.parent === "root" ? (c?.main ? (c.live ? [15, 6.5, 2.8] : [10.5, 4.8, 2.4]) : c?.live ? [10.5, 4.8, 2.4] : c ? [6.5, 3, 1.7] : [4.5, 2.4, 1.5])
      : n.ask ? (tc?.live ? [4.6, 3.2, 1.9] : [3, 2.2, 1.4]) : n.step ? (strong ? [2.8, 2.4, 1.6] : [1.9, 1.5, 1.1]) : strong ? [2.6, 2, 2] : [1.4, 1.1, 0.9]; // what you asked for: the strongest of a goal's own branches
    const g = { nx, ny, ul: r.card ? 0 : r.side * r.w, vx: r.side, w0: w[0] * f, w1: w[1] * f, w2: Math.max(0.9, w[2] * f) };
    if (n.parent === "root") { // out of the project, along the way to the branch
      const dx = r.x + nx, dy = r.y + ny, l = Math.hypot(dx, dy) || 1;
      Object.assign(g, { ux: dx / l, uy: dy / l, ex: pr.w / 2 + dx / l * (pr.w / 2 - 8), ey: pr.h / 2 + dy / l * (pr.h / 2 - 5), k: 0.42 });
    } else if (r.hang) Object.assign(g, { ux: 0, uy: 1, ex: pr.side > 0 ? 7 : pr.w - 7, ey: pr.h, k: "y" }); // down from under the step's words
    else Object.assign(g, { ux: r.side, uy: 0, ex: pr.side > 0 ? pr.w : 0, ey: pr.h, k: "x" });
    n.geo = g; n.strong = strong;
    n.tone = waits(n) ? "pink" : tint != null ? `t${tint}` : c || n.ask ? "ink" : n.step ? (strong ? "ink" : "mid") : null;
    attr(n.el, "data-side", r.side > 0 ? null : "l");
  }

  // 3. at the middle of the page while it fits; then smaller; then the canvas grows and the map pans
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const r of at.values()) { x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y); x1 = Math.max(x1, r.x + r.w); y1 = Math.max(y1, r.y + r.h); }
  const Tw = x1 - x0 + 2 * EDGE, Th = y1 - y0 + 2 * EDGE;
  const k = Math.floor(clamp(KMIN, Math.min(L.W / Tw, L.H / Th), 1) * 100) / 100; L.k = k;
  const vw = L.W / k, vh = L.H / k, ox = EDGE - x0 + Math.max(0, (vw - Tw) / 2), oy = EDGE - y0 + Math.max(0, (vh - Th) / 2);
  sty(el.canvas, "transform", k < 1 ? `scale(${k})` : "");
  sty(el.canvas, "width", k < 1 || Tw > vw + 1 ? `${Math.floor(Math.max(vw, Tw) * k)}px` : ""); sty(el.canvas, "height", k < 1 || Th > vh + 1 ? `${Math.floor(Math.max(vh, Th) * k)}px` : ""); // its box is what the pane scrolls over: the size it is seen at
  for (const n of live) {
    const r = at.get(n.key); if (!r) continue;
    const to = { x: Math.round(r.x + ox), y: Math.round(r.y + oy), o: 1, s: 1 }; n.to = to;
    if (n.geo) sty(n.el, "transform-origin", `${n.geo.nx.toFixed(1)}px ${n.geo.ny.toFixed(1)}px`);
    if (n.fresh) { // grows out of where its branch leaves the parent
      const p = S.nodes.get(n.parent), g = n.geo;
      n.cur = p?.cur && g ? { x: p.cur.x + g.ex - g.nx, y: p.cur.y + g.ey - g.ny, o: 0, s: 0.5 } : { ...to, o: 0, s: 0.92 };
      n.fresh = false; paint(n); move(n, to, { soft: !!p });
    } else if (!n.cur || Math.abs(n.cur.x - to.x) > 0.5 || Math.abs(n.cur.y - to.y) > 0.5 || n.cur.o !== 1 || n.cur.s !== 1) move(n, to);
    else wire(n);
  }
  for (const n of live) {
    if (!n.wire) continue;
    attr(n.wire, "class", n.tone);
    wire(n);
  }
  if (tipFor) showTip(S.nodes.get(tipFor));
  if (S.menu) renderMenu();
  placeSaid();
  // out of sight: a question that just opened, or (when the page opens on a map larger than the pane) the goal I am on. The map goes there, once
  const oq = S.curQ && live.find((n) => n.leaf && !n.leaf.fixed && n.leaf.q.id === S.curQ), qr = oq && at.get(oq.key), mr = sp.main && at.get(sp.main.key);
  let see = null;
  if (qr && S.seenQ !== oq.key) { S.seenQ = oq.key; see = qr; }
  else if (!S.seenMap && mr) { const r0 = at.get("root"); see = { x: Math.min(r0.x, mr.x), y: Math.min(r0.y, mr.y - 40), w: Math.max(r0.x + r0.w, mr.x + mr.w) - Math.min(r0.x, mr.x), h: Math.max(r0.y + r0.h, mr.y + mr.h + 40) - Math.min(r0.y, mr.y - 40) }; }
  S.seenMap = true;
  if (see) {
    const top = (see.y + oy - EDGE) * k, bottom = (see.y + oy + see.h + EDGE) * k, left = (see.x + ox - EDGE) * k, right = (see.x + ox + see.w + EDGE) * k;
    requestAnimationFrame(() => {
      const st = el.map.scrollTop, sl = el.map.scrollLeft;
      const y = bottom > st + L.H ? Math.min(top, bottom - L.H) : top < st ? top : st, x = right > sl + L.W ? Math.min(left, right - L.W) : left < sl ? left : sl;
      if (y !== st || x !== sl) el.map.scrollTo({ top: y, left: x, behavior: S.live && !M.reduced ? "smooth" : "auto" });
    });
  }
}
new ResizeObserver(() => { if (S.mind) relayout(); }).observe(el.map);
document.fonts?.ready.then(() => { if (S.mind) relayout(); });

/* ---------- the state, in the agent's words ---------- */
function say(text) {
  const olds = [...el.now.children];
  if (olds.at(-1)?.dataset.t === text) return;
  const nu = h("span", { "data-t": text }, text);
  el.now.append(nu);
  olds.forEach((o) => {
    o.setAttribute("aria-hidden", "true");
    if (!S.live) return o.remove();
    o.animate(M.reduced ? { opacity: [1, 0] } : { opacity: [1, 0], transform: ["none", "translateY(-0.28em)"] },
      { duration: M.reduced ? M.fade : 240, easing: "cubic-bezier(0.55, 0, 0.78, 0.4)", fill: "forwards" }).finished.then(() => o.remove(), () => {});
  });
  if (S.live && olds.length) nu.animate(M.reduced ? { opacity: [0, 1] } : { opacity: [0, 1], transform: ["translateY(0.34em)", "none"] },
    { duration: M.reduced ? M.fade : M.arrive, easing: "cubic-bezier(0.22, 1, 0.36, 1)", delay: M.reduced ? 0 : 110, fill: "backwards" });
}
function sub(key, build) { if (el.sub.dataset.k !== key) { el.sub.dataset.k = key; el.sub.replaceChildren(...build().filter(Boolean)); } }
function receiptLine(r) { // what I changed and what broke, in numbers; where is on the Map
  const parts = [];
  parts.push(r.changed?.length ? `I changed ${r.files} ${r.files === 1 ? "file" : "files"}.` : "I changed nothing.");
  parts.push(r.broken?.length ? `${r.broken.length === 1 ? "One thing" : COUNT[r.broken.length] || r.broken.length} broke.` : "Nothing broke.");
  if (r.tests?.length) { const n = r.tests.length === 1 ? "One test" : (COUNT[r.tests.length] || r.tests.length) + " tests"; parts.push(`${n[0].toUpperCase()}${n.slice(1)} to run.`); }
  return parts.join(" ");
}
function othersLine(m) { // a second conversation of mine in the same project
  return treesOf(m).length > 1 ? " Another conversation of mine is here too." : "";
}
function stateOf(m) { // the server's word, corrected by what this page knows (an answer just sent, a wait that ran out)
  if (!m.task) return "empty";
  const d = m.decision, open = d && d.questions.some((q) => q.status === "open" && !S.sent[q.id]);
  if (open) return m.state === "asking" && secondsLeft(d) > 0 ? "asking" : "asked";
  return m.state === "asking" ? "working" : m.state === "asked" ? "answered" : m.state;
}
function showState() {
  const m = S.mind;
  if (S.down) {
    attr(el.top, "data-state", "down");
    if (S.down === "gone") { say("I can’t find this project."); sub("gone", () => ["Nothing is open at this address."]); }
    else { say("I’ve lost the connection."); sub("down", () => ["The local server isn’t answering. I’ll keep trying."]); }
    aside(); return;
  }
  if (!m) return;
  const state = stateOf(m), d = m.decision, others = othersLine(m);
  S.state = state; attr(el.top, "data-state", state);
  if (state === "empty" && m.ready === false) {
    say("I don’t know this project yet.");
    sub("unready", () => ["Open the ", h("a", { href: `/map.html#p=${S.p}` }, "Map"), " and save its parts. Then give me a task in Claude Code."]);
  } else if (state === "empty") { say("No task yet."); sub("empty", () => ["Open Claude Code in this folder and give me one."]); }
  else if (state === "asking") {
    say(d.kind === "pause" ? "I paused." : ours(d) ? `May I change ${en(d.module)}?` : "I’m waiting for your answer.");
    sub("asking:" + d.id, () => [d.kind === "pause" ? "Tell me how to go on." : ours(d) ? "I’m waiting for your answer." : ""]);
  } else if (state === "asked" && d.kind === "pause" && !d.waiting_at) { // you paused me; I have not reached my next step yet
    say("I’ll pause before my next step.");
    sub("pausing:" + d.id, () => ["You can already tell me how to go on."]);
  } else if (state === "asked") {
    say("I still need your answer.");
    sub("asked:" + d.id, () => ["I stopped waiting. Answer here, then send me any message in Claude Code."]);
  } else if (state === "answered") { say("Thanks, I’m going on."); sub("answered", () => [""]); }
  else if (state === "working") {
    const c = S.spec?.main, step = c && c.now >= 0 ? c.steps[c.now] : null;
    say("I’m working.");
    sub("working:" + m.task.at + ":" + (step ? c.now + step.text : "") + others, () => [`Since ${hm(m.task.at)}.`, step ? ` Step ${c.now + 1} of ${c.steps.length}: ${en(step.text)}.` : "", others]);
  } else {
    const at = m.receipt?.at || m.now, k = daysAgo(at);
    say(k === 0 ? `I stopped at ${hm(at)}.` : k === 1 ? `I stopped yesterday at ${hm(at)}.` : `I stopped on ${dayName(at)}.`);
    sub("stopped:" + (m.receipt?.at || "") + others, () => [m.receipt ? receiptLine(m.receipt) : "", others]);
  }
  const title = tabTitle(state, en(m.name), "Agent"); if (document.title !== title) document.title = title;
  aside();
}
// the Map gives its tab the same name, so the strip reads the same whichever page is open
const tabTitle = (state, name, page) => state === "asking" ? `● Answer needed: ${name}` : state === "asked" ? `○ Question open: ${name}`
  : state === "answered" ? `✓ Answered: ${name}` : `${name}: ${page}`;


/* Every project and what I am doing there: a question waiting is pink, work is ink, the rest is quiet. */
function projectsRow() {
  const ps = S.overview || [], box = document.getElementById("projects");
  const key = S.p + "|" + ps.map((p) => p.i + p.state + p.task).join("|");
  if (box.dataset.k === key) return;
  box.dataset.k = key;
  box.replaceChildren(...ps.map((p) => {
    const b = h("button", { type: "button", class: "pj", "data-state": p.state, title: p.task && isEn(p.task) ? `${en(p.name)}: ${p.task}` : en(p.name) },
      h("i", { "aria-hidden": "true" }), en(p.name), h("small", {}, STATE_WORD[p.state] || p.state));
    if (p.i === S.p) b.setAttribute("aria-current", "true");
    b.addEventListener("click", () => goTo(p.i));
    return b;
  }));
}

/* Where else I am, in one quiet line: a question waiting there comes first, then where I work. */
function otherLines(others) {
  const by = (k) => others.filter((o) => k.includes(o.state));
  return [["I need your answer in ", by(["asking", "asked"])], ["I have your answer in ", by(["answered"])], ["I’m also working in ", by(["working"])]].filter((x) => x[1].length);
}
function aside() {
  const others = S.story?.others || [];
  const goBtn = (o) => { const b = h("button", { type: "button", title: `Go to ${en(o.name)}` }, en(o.name)); b.addEventListener("click", () => goTo(o.i)); return b; };
  const sentence = (lead, os) => [lead, ...os.flatMap((o, k) => [k ? (k === os.length - 1 ? " and " : ", ") : "", goBtn(o)]), "."];
  if (S.note && S.note.i === S.p && Date.now() < S.note.until) {
    if (el.aside.dataset.k !== S.note.text) {
      el.aside.dataset.k = S.note.text;
      const go = S.note.go && goBtn(S.note.go); if (go) go.textContent = `Go to ${en(S.note.go.name)}`;
      el.aside.replaceChildren(S.note.text, ...(go ? [" ", go, "."] : []));
    }
    return;
  }
  const key = others.map((o) => o.i + o.name + o.state).join("|");
  if (el.aside.dataset.k === key) return;
  el.aside.dataset.k = key;
  const lines = otherLines(others);
  cls(el.aside, "needs", !!lines.length && lines[0][0].startsWith("I need"));
  el.aside.replaceChildren(...lines.flatMap(([lead, os], k) => [k ? " " : "", ...sentence(lead, os)]));
}

/* ---------- telling it things while it works ----------
   Everything here ends in one POST to /api/steer; the agent gets the sentence before its next step. It acts on the
   goal I am on. (What I may change and where I go next are told on the Map, on the part itself.)
   Click the goal I am on (or Enter or Space on it): one small menu opens beside it, with Pause, Edit steps and a field for a
   new direction. Arrows move, Escape closes, and it never sits on the card.
   Steps: click one (or Edit steps) and the list becomes fields in the card: delete, drag the grip or use the arrow
   keys on it to reorder, add one, then send the whole list.
   After any of these a few words beside the card say it was sent, a small tag stays on it until I have it
   (project.pending turning false), and then nothing. */
const ICON = {
  up: '<svg viewBox="0 0 16 16"><path d="M4.2 10 8 6.2l3.8 3.8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  more: '<svg viewBox="0 0 16 16"><circle cx="3.5" cy="8" r="1.4"/><circle cx="8" cy="8" r="1.4"/><circle cx="12.5" cy="8" r="1.4"/></svg>',
  x: '<svg viewBox="0 0 12 12"><path d="M3 3l6 6M9 3l-6 6" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  grip: '<svg viewBox="0 0 12 12"><circle cx="4.2" cy="3" r="1"/><circle cx="7.8" cy="3" r="1"/><circle cx="4.2" cy="6" r="1"/><circle cx="7.8" cy="6" r="1"/><circle cx="4.2" cy="9" r="1"/><circle cx="7.8" cy="9" r="1"/></svg>',
  send: '<svg viewBox="0 0 16 16"><path d="M8 13V3.5M3.8 7.4 8 3.2l4.2 4.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
};
function icon(k, c) { const s = h("span", { class: "ic" + (c ? " " + c : ""), "aria-hidden": "true" }); s.innerHTML = ICON[k]; return s; }
const SENT = "Sent. It will see this before its next step.", HAS = "It has it.";

async function steer(body) {
  const gen = S.gen;
  try { await api(`/api/steer?p=${S.p}`, S.on ? { ...body, session: S.on } : body); }
  catch (err) { S.note = { i: S.p, text: `That didn’t go through (${err.message}). Try again.`, until: Date.now() + 8000 }; aside(); return false; }
  if (gen !== S.gen) return true;
  if (body.kind !== "pause") saidAt(SENT); // a pause answers with its own question
  poll();
  return true;
}
/* A few words beside the thing you acted on, for a moment. They float: nothing in the layout moves for them. */
let saidEl = null, saidT = 0, liveEl = null;
function saidAt(words) {
  const n = S.nodes.get(S.spec?.main?.key) || S.nodes.get("root"); if (!n || n.retired) return;
  saidEl ||= el.canvas.appendChild(h("div", { class: "said", "aria-hidden": "true" }));
  liveEl ||= document.body.appendChild(h("p", { class: "sr", role: "status" }));
  S.said = n.key; saidEl.hidden = false; text(saidEl, words); liveEl.textContent = words; placeSaid();
  clearTimeout(saidT); saidT = setTimeout(() => { S.said = null; if (saidEl) saidEl.hidden = true; }, 4500);
}
function placeSaid() {
  const n = S.said && S.nodes.get(S.said), p = n && (n.to || n.cur); if (!p || !saidEl || saidEl.hidden) return;
  const w = saidEl.offsetWidth, hh = saidEl.offsetHeight, above = p.y - hh - 6;
  saidEl.style.transform = `translate(${Math.round(clamp(4, p.x + 2, Math.max(4, el.canvas.offsetWidth / L.k - w - 4)))}px, ${Math.round(above < 4 ? p.y + n.el.offsetHeight + 6 : above)}px)`;
}
/* The latest thing said on this page: "sent" while it waits for the agent's next step, "has" for a few seconds once it
   was handed over. Read from the poll, so a second tab shows the same. What was said on the Map about a part of the
   project is shown there, not here. */
function confOf(m) {
  const pr = m.project || {}, last = (pr.steers || []).filter((s) => s.act !== "pause").at(-1), was = S.conf;
  if (pr.pending && last && !last.module) {
    clearTimeout(S.confT);
    if (was?.id !== last.at || was.phase !== "sent") S.conf = { id: last.at, act: last.act, steps: last.steps || null, phase: "sent" };
  } else if (was?.phase === "sent") {
    S.conf = { ...was, phase: "has" };
    clearTimeout(S.confT);
    const gen = S.gen;
    S.confT = setTimeout(() => { if (gen !== S.gen || S.conf?.phase !== "has") return; S.conf = null; if (S.mind) draw(); }, 4500);
    requestAnimationFrame(() => { if (gen === S.gen && S.conf?.phase === "has") saidAt(HAS); });
  }
}

/* ----- the menu ----- */
let menuEl = null;
function menuModel() { // what the open menu offers, from the latest poll
  const n = S.menu && S.nodes.get(S.menu.key); if (!n || n.retired) return null;
  if (n.card?.menu) {
    const d = S.mind?.decision, paused = d?.kind === "pause" && d.questions.some((q) => q.status === "open" && !S.sent[q.id]);
    return { title: "This goal", state: paused ? "pausing" : "", items: [paused ? null : { label: "Pause", title: "It stops before its next step and asks how to go on.", body: { kind: "pause" } },
      { label: "Edit steps", title: "Delete, reorder or add steps, then send the list.", run: () => startEdit(n.key) }].filter(Boolean),
      field: { placeholder: "New direction", label: "Give it a new direction", body: (t) => ({ kind: "direction", text: t }) } };
  }
  return null;
}
function openMenu(key, focusFirst) {
  if (S.menu?.key !== key) { closeMenu(); S.menu = { key, text: "" }; }
  hideTip(); renderMenu();
  if (focusFirst && menuEl) menuEl.querySelector(".mi, input")?.focus({ preventScroll: true });
}
function closeMenu(refocus) {
  if (!S.menu) return;
  const n = S.nodes.get(S.menu.key), inside = menuEl?.contains(document.activeElement);
  S.menu = null; menuEl?.remove(); menuEl = null;
  if (n) { attr(n.el, "aria-expanded", null); cls(n.el, "menu-open", false); }
  if ((refocus || inside) && n && !n.retired) n.el.focus({ preventScroll: true });
}
function renderMenu() {
  const mo = menuModel(); if (!mo) return closeMenu();
  const n = S.nodes.get(S.menu.key), sg = sig(S.menu.key, mo.title, mo.state, mo.items.map((i) => i.label));
  if (!menuEl) {
    menuEl = el.canvas.appendChild(h("div", { class: "menu", role: "dialog" }));
    menuEl.addEventListener("keydown", menuKeys);
    menuEl.addEventListener("focusout", (e) => { if (e.relatedTarget instanceof Node && !menuEl?.contains(e.relatedTarget) && !S.nodes.get(S.menu?.key)?.el.contains(e.relatedTarget)) closeMenu(); });
  }
  if (menuEl.dataset.sig !== sg) {
    const at = [...menuEl.querySelectorAll(".mi, input")].indexOf(document.activeElement);
    menuEl.dataset.sig = sg; menuEl.setAttribute("aria-label", mo.field.label);
    const inp = h("input", { type: "text", maxlength: "500", placeholder: mo.field.placeholder, "aria-label": mo.field.label, autocomplete: "off", enterkeyhint: "send" });
    inp.value = S.menu.text || "";
    const go = h("button", { type: "button", class: "send", "aria-label": "Send" }, icon("send")); go.disabled = !inp.value.trim();
    const sendField = () => { const t = inp.value.trim(); if (!t) return; closeMenu(true); steer(mo.field.body(t)); };
    inp.addEventListener("input", () => { if (S.menu) S.menu.text = inp.value; go.disabled = !inp.value.trim(); });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); sendField(); } });
    go.addEventListener("click", sendField);
    menuEl.replaceChildren(h("p", { class: "mt" }, h("b", null, mo.title), mo.state ? h("span", null, mo.state) : null),
      ...mo.items.map((it) => { const b = h("button", { type: "button", class: "mi", title: it.title }, it.label);
        b.addEventListener("click", () => { closeMenu(true); it.run ? it.run() : steer(it.body); }); return b; }),
      h("div", { class: "mfield" }, inp, go));
    if (at >= 0) [...menuEl.querySelectorAll(".mi, input")][Math.min(at, mo.items.length)]?.focus({ preventScroll: true });
  }
  attr(n.el, "aria-expanded", "true"); cls(n.el, "menu-open", true);
  placeMenu(n);
}
function menuKeys(e) {
  if (!menuEl) return; // it closed on this very key
  const items = [...menuEl.querySelectorAll(".mi, input")], k = items.indexOf(document.activeElement);
  if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMenu(true); }
  else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); items[(Math.max(k, e.key === "ArrowDown" ? -1 : 0) + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus({ preventScroll: true }); }
  else if (e.key === "Home" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); items[0]?.focus({ preventScroll: true }); }
  else if (e.key === "End" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); items.at(-1)?.focus({ preventScroll: true }); }
}
/* Beside the thing, never on it: below, above, right or left of it, the first that is whole inside what you can see;
   among those, the one that covers the least of anything else. */
function placeMenu(n) {
  const p0 = n.to || n.cur; if (!p0 || !menuEl) return;
  const mw = menuEl.offsetWidth, mh = menuEl.offsetHeight, w = n.el.offsetWidth, hh = n.el.offsetHeight, G = 8, E = 6, p = p0;
  const vx0 = el.map.scrollLeft / L.k, vy0 = el.map.scrollTop / L.k, vx1 = vx0 + el.map.clientWidth / L.k, vy1 = vy0 + el.map.clientHeight / L.k; // what you can see, in the map's own measure
  const cx = clamp(vx0 + E, p.x + w / 2 - mw / 2, Math.max(vx0 + E, vx1 - mw - E)), cy = clamp(vy0 + E, p.y + hh / 2 - mh / 2, Math.max(vy0 + E, vy1 - mh - E));
  const cands = [{ x: cx, y: p.y + hh + G }, { x: cx, y: p.y - mh - G }, { x: p.x + w + G, y: cy }, { x: p.x - mw - G, y: cy }];
  const others = [...S.nodes.values()].filter((o) => o !== n && !o.retired && (o.to || o.cur)).map((o) => { const q = o.to || o.cur; return { x: q.x, y: q.y, w: o.el.offsetWidth, h: o.el.offsetHeight }; });
  let best = null;
  for (const c of cands) {
    c.fits = c.x >= vx0 + E - 1 && c.x + mw <= vx1 - E + 1 && c.y >= vy0 + E - 1 && c.y + mh <= vy1 - E + 1;
    c.over = others.reduce((t, o) => t + Math.max(0, Math.min(c.x + mw, o.x + o.w) - Math.max(c.x, o.x)) * Math.max(0, Math.min(c.y + mh, o.y + o.h) - Math.max(c.y, o.y)), 0);
    if (c.fits && (!best || c.over < best.over)) best = c;
  }
  const none = !best; best ||= cands[0];
  menuEl.style.transform = `translate(${Math.round(best.x)}px, ${Math.round(best.y)}px)`;
  if (none && S.menu && !S.menu.shown) requestAnimationFrame(() => menuEl?.scrollIntoView({ block: "nearest", inline: "nearest" }));
  if (S.menu) S.menu.shown = true;
}
el.nodes.addEventListener("click", (e) => {
  const t = e.target instanceof Element ? e.target : null; if (!t) return;
  if (t.closest(".fold")) { S.allPast = !S.allPast; hideTip(); return draw(); }
  const vb = t.closest("button.vbtn"), vk = vb?.closest(".val")?.dataset.key;
  if (vk) { closeMenu(); S.val = { key: vk }; draw(); const inp = S.nodes.get(vk)?.el.querySelector("input"); inp?.focus({ preventScroll: true }); inp?.select(); return; } // a value: it becomes a field
  const st = S.nodes.get(t.closest(".step")?.dataset.key)?.step;
  if (st?.c.menu && !S.edit && getSelection().isCollapsed) { closeMenu(); return startEdit(st.c.key, st.i); } // a step of the goal I am on: the steps become fields
  const ge = t.closest(".goal"), c = ge && S.nodes.get(ge.dataset.key)?.card; if (!c) return;
  if (!c.open) { S.open.add(c.g.id); hideTip(); return draw(); }
  if (t.closest(".unfold")) { S.open.delete(c.g.id); draw(); return ge.focus({ preventScroll: true }); }
  if (!c.menu || !(t.closest(".more") || (!t.closest("button, a, input, textarea, .steps-ed") && getSelection().isCollapsed))) return;
  if (S.menu?.key === c.key) closeMenu(); else openMenu(c.key, e.detail === 0); // a click made with the keyboard puts the focus in the menu
});
el.nodes.addEventListener("keydown", (e) => {
  if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
  const t = e.target, c = t instanceof Element && t.classList.contains("goal") ? S.nodes.get(t.dataset.key)?.card : null;
  if (!c) return;
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    if (!c.open) { S.open.add(c.g.id); hideTip(); draw(); }
    else if (c.menu) { if (S.menu?.key === c.key) closeMenu(); else openMenu(c.key, true); }
    else if (!c.live) { S.open.delete(c.g.id); draw(); }
  } else if (e.key === "ArrowDown" && S.menu?.key === c.key) { e.preventDefault(); menuEl?.querySelector(".mi, input")?.focus({ preventScroll: true }); }
});
addEventListener("pointerdown", (e) => {
  if (!S.menu || !(e.target instanceof Node) || menuEl?.contains(e.target)) return;
  const a = S.nodes.get(S.menu.key)?.el; if (a?.contains(e.target)) return; // the click on the thing itself closes it
  closeMenu();
}, true);
addEventListener("keydown", (e) => { if (e.key === "Escape" && S.menu && !e.defaultPrevented) closeMenu(true); });

/* ----- the steps, edited in place ----- */
function startEdit(key, at) {
  const n = S.nodes.get(key), c = n?.card; if (!c?.menu) return;
  S.edit = { key, v: 0, list: c.steps.map((s) => ({ text: s.text, status: s.status })), was: JSON.stringify(c.steps.map((s) => s.text)), add: "" };
  draw();
  const row = n.el.querySelectorAll(".steps.editing li input")[at ?? 0] || n.el.querySelector(".step-add input");
  row?.focus({ preventScroll: true });
}
function endEdit() { const n = S.nodes.get(S.edit?.key); S.edit = null; draw(); n?.el.focus({ preventScroll: true }); }
function editAgain(focusSel) { const n = S.nodes.get(S.edit.key); S.edit.v++; draw(); if (focusSel) n?.el.querySelector(focusSel)?.focus({ preventScroll: true }); }
const editSteps = () => [...S.edit.list.map((s) => s.text.trim()), S.edit.add.trim()].filter(Boolean);
function stepsEditor() {
  const ed = S.edit, ol = h("ol", { class: "steps editing", "aria-label": "The steps, as you want them" });
  const send = h("button", { type: "button", class: "btn primary" }, "Send the new steps"), cancel = h("button", { type: "button", class: "btn" }, "Cancel");
  const ready = () => { const now = editSteps(); send.disabled = !now.length || JSON.stringify(now) === ed.was; };
  const shift = (i, by) => { const j = i + by; if (j < 0 || j >= ed.list.length) return; ed.list.splice(j, 0, ed.list.splice(i, 1)[0]); editAgain(`.grip[data-i="${j}"]`); };
  ed.list.forEach((s, i) => {
    const grip = h("button", { type: "button", class: "grip", "data-i": i, "aria-label": `Move step ${i + 1}. Up and down arrows move it.`, title: "Drag to reorder" }, icon("grip"));
    const inp = h("input", { type: "text", maxlength: "160", "aria-label": `Step ${i + 1}`, "data-i": i, autocomplete: "off" }); inp.value = isEn(s.text) ? s.text : ""; if (!isEn(s.text)) inp.placeholder = NOT_EN; // kept as it is unless you type over it
    const del = h("button", { type: "button", class: "del", "aria-label": `Delete step ${i + 1}`, title: "Delete" }, icon("x"));
    const li = h("li", { "data-status": s.status }, grip, inp, del);
    inp.addEventListener("input", () => { s.text = inp.value; ready(); });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); (li.nextElementSibling?.querySelector("input") || add).focus(); } });
    del.addEventListener("click", () => { ed.list.splice(i, 1); editAgain(ed.list.length ? `.del[data-k="${Math.min(i, ed.list.length - 1)}"]` : ".step-add input"); });
    del.dataset.k = i;
    grip.addEventListener("keydown", (e) => { if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); e.stopPropagation(); shift(i, e.key === "ArrowUp" ? -1 : 1); } });
    grip.addEventListener("pointerdown", (e) => { if (e.button === 0) { e.preventDefault(); grip.focus({ preventScroll: true }); stepDrag(e, i, li, ol); } });
    ol.append(li);
  });
  const add = h("input", { type: "text", maxlength: "160", placeholder: "Add a step", "aria-label": "Add a step", autocomplete: "off" }); add.value = ed.add;
  add.addEventListener("input", () => { ed.add = add.value; ready(); });
  add.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing && add.value.trim() && ed.list.length < 12) { e.preventDefault(); ed.list.push({ text: add.value.trim(), status: "pending" }); ed.add = ""; editAgain(".step-add input"); } });
  send.addEventListener("click", async () => { const steps = editSteps(); if (!steps.length) return; send.disabled = true; if (await steer({ kind: "steps", steps })) endEdit(); else send.disabled = false; });
  cancel.addEventListener("click", endEdit);
  const box = h("div", { class: "steps-ed", role: "group", "aria-label": "Edit the steps" }, ol, h("div", { class: "step-add" }, add), h("div", { class: "step-acts" }, send, cancel));
  box.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); endEdit(); } });
  ready();
  return box;
}
function stepDrag(e0, i, li, ol) { // the grip, dragged: the other rows make room, the list is rewritten on release
  const rows = [...ol.children], box = rows.map((r) => r.getBoundingClientRect()), hgt = box[i].height, id = e0.pointerId; let to = i;
  const mv = (e) => {
    if (e.pointerId !== id) return;
    const dy = clamp(box[0].top - box[i].top, e.clientY - e0.clientY, box.at(-1).bottom - box[i].bottom), y = box[i].top + hgt / 2 + dy;
    to = box.filter((b, k) => k !== i && b.top + b.height / 2 < y).length;
    li.classList.add("lifting"); li.style.transform = `translateY(${dy.toFixed(1)}px)`;
    rows.forEach((r, k) => { if (k !== i) r.style.transform = k > i && k <= to ? `translateY(${-hgt}px)` : k < i && k >= to ? `translateY(${hgt}px)` : ""; });
  };
  const up = (e) => {
    if (e.pointerId !== id) return;
    removeEventListener("pointermove", mv); removeEventListener("pointerup", up); removeEventListener("pointercancel", up);
    if (e.type === "pointerup" && to !== i && S.edit) { S.edit.list.splice(to, 0, S.edit.list.splice(i, 1)[0]); editAgain(`.grip[data-i="${to}"]`); }
    else { rows.forEach((r) => { r.style.transform = ""; }); li.classList.remove("lifting"); }
  };
  addEventListener("pointermove", mv); addEventListener("pointerup", up); addEventListener("pointercancel", up);
}

/* ---------- answering ---------- */
function questionEl(qid) { return el.nodes.querySelector(`.leaf.q[data-q="${CSS.escape(qid)}"]`); }
function questionOf(qid) { return S.mind?.decision?.questions.find((q) => q.id === qid); }
function choose(qid, ci, focus) {
  const q = questionOf(qid), e = questionEl(qid); if (!q || !e) return;
  S.curQ = qid;
  if (ci == null) delete S.pick[qid]; else S.pick[qid] = ci;
  if (ci != null && S.own[qid]) { delete S.own[qid]; document.querySelectorAll(`.own[data-q="${CSS.escape(qid)}"] textarea`).forEach((t) => { t.value = ""; t.dispatchEvent(new Event("input")); }); }
  sendButton(e, q);
  if (focus) e.querySelector(`.opt[data-ci="${ci}"]`)?.focus();
}
async function send(qid, text) {
  const d = S.mind?.decision, q = questionOf(qid), pick = S.pick[qid];
  if (!d || !q || S.sending || !(text || pick != null)) return;
  const ms = Date.now() - (S.shownAt[qid] || Date.now()), gen = S.gen;
  const choice = text ? { kind: "own", text, ms } : { kind: "pick", index: pick, shown: orderOf(q, d).indexOf(pick) + 1, ms };
  const label = text || q.options[pick].name;
  S.sending = true; S.sent[qid] = label; delete S.own[qid]; delete S.pick[qid];
  const e = questionEl(qid); if (e?.contains(document.activeElement)) el.map.focus({ preventScroll: true });
  draw(); showState();
  try { await api(`/api/mod/answer?p=${S.p}`, { id: d.id, q: qid, choice }); }
  catch (err) { // it did not arrive: the question opens again with what you had
    if (gen !== S.gen) return;
    delete S.sent[qid]; S.sending = false;
    if (text) S.own[qid] = text; else S.pick[qid] = pick;
    draw(); showState();
    const again = questionEl(qid);
    again?.append(h("p", { class: "bad", role: "alert" }, `That didn’t go through (${err.message}). Try again.`));
    relayout();
    return;
  }
  S.sending = false;
  if (gen === S.gen) poll();
}
addEventListener("keydown", (e) => {
  if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
  const t = e.target instanceof Element ? e.target : document.body;
  if (t.closest("textarea, input, select, [contenteditable], .menu, .steps-ed")) return;
  const inQ = t.closest(".leaf.q")?.dataset.q, qid = inQ || S.curQ, q = qid && questionOf(qid);
  if (!q || q.status !== "open" || S.sent[qid]) return;
  if (/^[1-9]$/.test(e.key)) { const ci = orderOf(q, S.mind.decision)[+e.key - 1]; if (ci !== undefined) { e.preventDefault(); choose(qid, ci, true); } }
  else if (e.key === "Escape" && S.pick[qid] != null) choose(qid, null);
  else if (e.key === "Enter") {
    const o = t.closest(".opt");
    if (o ? o.getAttribute("aria-pressed") !== "true" : t.closest("button, a, summary")) return; // that control's own action
    if (S.pick[qid] != null) { e.preventDefault(); send(qid); }
  }
});
el.nodes.addEventListener("focusin", (e) => { const q = e.target.closest(".leaf.q")?.dataset.q; if (q && questionOf(q)?.status === "open") S.curQ = q; });

/* ---------- which project ---------- */
function links() { el.toAgent.href = `/#p=${S.p}`; el.toMap.href = `/map.html#p=${S.p}`; }
function goTo(i) { if (i !== S.p) location.hash = `p=${i}`; }
function openProject(i) { // another project: a clean sheet, drawn without motion
  S.p = i; S.gen++; S.mind = null; S.spec = null; S.kids = null; S.key = ""; S.story = null; S.live = false; S.pick = {}; S.own = {}; S.sent = {}; S.sending = false; S.curQ = null;
  S.open = new Set(); S.allPast = false;
  closeMenu(); S.edit = null; S.val = null; S.conf = null; clearTimeout(S.confT); clearTimeout(saidT); S.said = null; if (saidEl) saidEl.hidden = true;
  inflight.clear(); S.nodes.clear(); el.nodes.replaceChildren(); el.wires.replaceChildren(); hideTip(); S.seenMap = false;
  links(); poll();
}
addEventListener("hashchange", () => { const i = +new URLSearchParams(location.hash.slice(1)).get("p") || 0; if (i !== S.p) openProject(i); });

async function follow() { // a task that starts in another project brings the page there, once
  let r;
  try { r = await api("/api/activity"); } catch { return; }
  const key = (a) => a.i + ":" + a.session, first = !S.sessions;
  S.sessions ||= new Set();
  const fresh = first ? null : r.sessions.find((a) => a.active && !S.sessions.has(key(a)));
  r.sessions.forEach((a) => S.sessions.add(key(a)));
  if (!fresh || fresh.i === S.p) return;
  if (S.curQ || Object.values(S.own).some((t) => t.trim())) { // never out from under an open question or words being typed
    S.note = { i: S.p, text: `You just started me in ${en(fresh.name)}. I stayed here for your answer.`, go: fresh, until: Date.now() + 15000 }; aside(); return;
  }
  S.note = { i: fresh.i, text: `You just started me in ${en(fresh.name)}, so this page came along.`, until: Date.now() + 9000 }; goTo(fresh.i);
}

async function poll() {
  clearTimeout(S.timer);
  const gen = S.gen;
  let m = null, down = false;
  try { m = await api(`/api/mind?p=${S.p}`); } catch (e) { down = e.status ? "gone" : "net"; }
  if (gen !== S.gen) return;
  S.down = down;
  if (m) {
    for (const q of m.decision?.questions || []) { if (q.status === "answered") delete S.sent[q.id]; else if (q.status === "open") S.shownAt[q.id] ||= Date.now(); }
    // what this page draws and nothing else: the same as last time means nothing to redraw (where I work in the code is not here)
    const key = JSON.stringify([m.name, m.ready, m.state, m.task, m.goals, m.decision, m.receipt, treesOf(m).map((t) => [t.session, t.state, t.steps]), m.project?.name, m.project?.pending, m.project?.steers]);
    S.mind = m; text(el.proj, en(m.name));
    if (key !== S.key) { S.key = key; confOf(m); draw(); }
    showState();
    if (!S.live) { document.body.classList.add("ready"); requestAnimationFrame(() => { S.live = true; }); }
    if (S.tick++ % 3 === 0) {
      try { S.story = await api(`/api/story?p=${S.p}`); } catch { /* the line of other projects waits */ }
      try { S.overview = (await api("/api/overview")).projects; } catch { /* the row of projects waits */ }
      if (gen === S.gen) { aside(); projectsRow(); }
    }
  } else showState();
  follow();
  S.timer = setTimeout(poll, document.hidden ? 5000 : 1500);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });

(async function boot() {
  const want = +new URLSearchParams(location.hash.slice(1)).get("p") || 0;
  try { const { projects } = await api("/api/projects"); S.p = projects.some((x) => x.i === want) ? want : projects[0]?.i ?? 0; } catch { S.p = want; }
  links(); poll();
})();
