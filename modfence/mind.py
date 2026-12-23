"""The Agent page's mind map: what the agent is doing, computed by fixed rules (golden rule 8).

Sources, all written by hooks that add nothing to the agent's context: the story (tasks, where each started,
questions, edits outside that place, last words, the receipt), one line per tool call (activity.py), the agent's own
task list when it keeps one, the project's modules and git. No model, no text from the agent beyond what it wrote.

The map stays at the level of modules: files are the human-coding level, and the point here is to see more than a file
at a time. One tree per conversation working in the project (two at once are drawn side by side): the task at the
centre, a branch per module it read, searched or edited, with one word for what it did there and the lines it changed.
A branch is "active" while the agent works there, "done" when its steps are completed or the conversation stopped.
"""
import os, re, subprocess, time

from . import activity, goals, mod, modules, story

ACTIVE_S = 90     # s: a module touched this recently, while the agent works, is where it is now
TOGETHER_S = 900  # s: another conversation active this recently is drawn beside the newest one
_numstat = {}     # root -> (time slot, {path: (plus, minus)})


def _in_git(root):
    d = os.path.abspath(root)
    while not os.path.exists(os.path.join(d, ".git")):  # a folder, or a file in a worktree
        if os.path.dirname(d) == d:
            return False
        d = os.path.dirname(d)
    return True


def _changed_lines(root, now):
    """{path: (added, removed)} against HEAD, untracked files counted whole; asked of git once per 3 s."""
    slot = int(now // 3)
    if _numstat.get(root, (None,))[0] == slot:
        return _numstat[root][1]
    out = {}
    try:
        run = lambda *a: subprocess.run(["git", *a], cwd=root, capture_output=True, timeout=10).stdout.decode("utf-8", "replace")
        for row in run("diff", "--numstat", "HEAD").splitlines():
            plus, minus, path = (row.split("\t") + ["", "", ""])[:3]
            out[path] = (int(plus) if plus.isdigit() else 0, int(minus) if minus.isdigit() else 0)
        for path in run("ls-files", "--others", "--exclude-standard").splitlines():
            try:
                with open(os.path.join(root, path), "rb") as f:
                    out[path] = (f.read().count(b"\n"), 0)
            except OSError:
                pass
    except (OSError, subprocess.SubprocessError):
        pass
    _numstat[root] = (slot, out)
    return out


# a clause made only of these says how or where to work, not what: it is skipped for the title
STOP = set("""work working on in at this that the a an to of for me please folder project repo repository named change
nothing just tell do don't not reply answer english one line only edit run anything with and here there it""".split())


def title(text, words=7):
    """The task in a few words, by fixed rules (no model): no paths, no "the project named X", no instructions about
    how to answer; the first clause with substance, at most `words` words. The full text stays on hover."""
    t = re.sub(r"(?:^|\s)/(?:modfence:)?modfence\S*", " ", str(text or ""))
    t = re.sub(r"https?://\S+|[A-Za-z]:[\\/]\S*|(?<!\w)/[\w.-]+/\S*", " ", t)
    t = re.sub(r"(?i)\b(?:in|at|for)\s*,", " ", t)
    t = re.sub(r"(?i)\b(?:in\s+)?the\s+project\s+named\s+[\w.-]+\s*", " ", t)
    t = re.sub(r"^\s*\d+[.)]\s+", "", t.strip())  # "1. more interactive ui": a list, not a sentence
    parts = [p.strip(" ,;:-") for p in re.split(r"[.;:!?](?=\s|$)|\n|,\s", t)]
    first = next((p for p in parts if {w.lower() for w in re.findall(r"[\w']+", p)} - STOP), "") or " ".join(t.split())
    w = first.split()
    out = " ".join(w[:words]) + ("…" if len(w) > words else "")
    return out[:1].upper() + out[1:]


def _steps(acts):
    """The agent's task list as it last wrote it, and which step each tool call happened under (by position)."""
    steps, under, ids, current = [], [], {}, None
    for a in acts:
        if a.get("agent"):  # a subagent's own task list is not the steps of the goal the person gave
            pass
        elif a.get("todos"):
            steps = [{"text": t["text"], "status": t.get("status") or "pending"} for t in a["todos"]]
        elif a.get("task"):
            t = a["task"]
            key = str(t.get("taskId") or t.get("id") or "")
            if t.get("subject") and a["tool"] == "TaskCreate":
                ids[key or str(len(steps) + 1)] = len(steps)
                steps.append({"text": str(t["subject"])[:120], "status": "pending"})
            elif key in ids and t.get("status"):
                steps[ids[key]]["status"] = t["status"]
        live = [i for i, s in enumerate(steps) if s["status"] == "in_progress"]
        current = live[0] if live else current if current is not None and current < len(steps) else None
        under.append(current)
    return steps, under


def _tree(root, sid, evs, acts, mods, state, crossed, lines, now):
    """One conversation's tree, from its latest task on."""
    task = next((e for e in reversed(evs) if e["kind"] == "task" and goals.is_goal(e.get("text"))), None)
    since = task["at"] if task else 0
    acts = [a for a in acts if a["t"] >= since - 1]
    steps, under = _steps(acts)
    fence = next((e for e in reversed(evs) if e["kind"] == "fence" and e["at"] >= since), None)
    start = list(fence.get("modules") or []) if fence else []
    purpose = {m["name"]: m.get("purpose") or "" for m in mods}
    branches, looks, runs, elsewhere = {}, [], [], set()

    def touch(a, step, path, op):
        if path.split("/")[0].startswith("."):  # .mod, .modfence, .claude, .git: tooling, not the project
            return
        m = modules.owner(mods, path) or ("tests" if modules._is_test(path) else "other")
        b = branches.setdefault(m, {"id": m, "purpose": purpose.get(m, ""), "start": m in start, "first": a["t"], "last": a["t"],
                                    "read": 0, "search": 0, "edit": 0, "steps": set(), "edited": set()})
        b["last"] = a["t"]
        b[op] += 1
        if step is not None:
            b["steps"].add(step)
        if op == "edit":
            b["edited"].add(path)

    for a, step in zip(acts, under):
        if a.get("elsewhere"):
            elsewhere.add(a["elsewhere"])
        if a["op"] == "run":
            runs.append({"label": a["label"], "at": a["t"]})
            for p in a.get("files") or []:  # files a command printed count as read
                touch(a, step, p, "read")
        elif a["op"] in ("read", "search", "edit") and a.get("path") and a["path"] != ".":
            touch(a, step, a["path"], a["op"])
        elif a["op"] == "search" and a.get("label"):
            looks.append({"label": a["label"], "at": a["t"]})

    working = state == "working"
    latest = max((b["last"] for b in branches.values()), default=0)
    out = []
    for b in sorted(branches.values(), key=lambda b: b["first"]):
        done_steps = b["steps"] and all(steps[i]["status"] == "completed" for i in b["steps"])
        b["status"] = ("active" if working and (now - b["last"] < ACTIVE_S or b["last"] == latest) and not done_steps
                       else "done" if done_steps or state == "stopped" else "quiet")
        b["outside"] = bool(start) and b["edit"] > 0 and not b["start"] and b["id"] not in ("tests", "other")
        b["verb"] = ("changing" if b["status"] == "active" and b["edit"] else "changed" if b["edit"]
                     else "reading" if b["status"] == "active" else "looked")
        b["plus"] = sum(lines.get(p, (0, 0))[0] for p in b["edited"])
        b["minus"] = sum(lines.get(p, (0, 0))[1] for p in b["edited"])
        mine = [crossed[p] for p in sorted(b.pop("edited")) if p in crossed]
        b["undo"] = [c["n"] for c in mine if c.get("can_undo")]  # the whole module's outside edits, in one Undo
        b["undone"] = bool(mine) and all(c.get("undone") for c in mine)
        b["steps"] = sorted(b["steps"])
        out.append(b)
    for s in start:  # where the task said to start, before the agent got there
        if s not in branches:
            out.insert(0, {"id": s, "purpose": purpose.get(s, ""), "start": True, "status": "next", "verb": "next",
                           "read": 0, "search": 0, "edit": 0, "plus": 0, "minus": 0, "steps": [], "outside": False,
                           "undo": [], "undone": False})
    receipt = next((e for e in reversed(evs) if e["kind"] == "receipt" and e["at"] >= since), None)
    stop = next((e for e in reversed(evs) if e["kind"] == "stop" and e["at"] >= since), None)
    return {"session": sid, "state": state, "task": {"text": task.get("text") or "", "title": title(task.get("text")), "at": task["at"],
                                                     "on": bool(task.get("on"))} if task else None,
            "start": start, "where": (fence or {}).get("where") or [], "steps": [{**s, "i": n} for n, s in enumerate(steps)],
            "branches": out, "looks": looks[-5:], "runs": runs[-5:], "receipt": receipt, "words": (stop or {}).get("words"),
            "elsewhere": sorted(elsewhere), "last": max([latest, since] + [e["at"] for e in evs[-1:]])}


def _decision(evs, since):
    ask = next((e for e in reversed(evs) if e["kind"] == "ask" and e["at"] >= since), None)
    if not ask:
        return None
    i, open_ = ask["intent"], {q.get("id") for q in mod.frontier(ask["intent"])}
    choices, qs = i.get("choices") or {}, []
    for q in mod.questions(i):
        c = choices.get(q.get("id")) or ((i.get("choice") or {}) if "questions" not in i and i.get("status") == "answered" else None)
        qs.append({"id": q.get("id"), "ask": q.get("ask") or "", "after": q.get("after") or [],
                   "options": [{"name": o.get("name"), "description": o.get("description") or "", "evidence": o.get("evidence") or ""}
                               for o in q.get("options") or [] if isinstance(o, dict)],
                   "answer": c, "status": "answered" if c else "open" if q.get("id") in open_ else "later"})
    return {"id": ask["id"], "words": i.get("words") or "", "status": i.get("status"), "questions": qs, "by": i.get("by"),
            "kind": i.get("kind"), "module": i.get("module"), "waiting_at": i.get("waiting_at"), "wait_s": i.get("wait_s")}


def build(root, now=None, active=True):
    """{"trees": one per conversation drawn now, newest first, "shared": modules two of them touch, "decision"} and the
    newest tree's fields at the top level."""
    now = now or time.time()
    evs = story.events(root)
    mods = modules.load(root) or []
    acts = activity.acts(root, now - 24 * 3600)
    whose = {e["id"]: mod.owner(root, {**e["intent"], "id": e["id"]}, acts) for e in evs if e["kind"] == "ask" and not e.get("session")}
    for e in evs:  # an agent's own question is its conversation's, as the hooks and /api/needs see it
        if e["kind"] in ("ask", "answer") and whose.get(e.get("id")):
            e["session"] = whose[e["id"]]
    crossed = {e["path"]: e for e in evs if e["kind"] == "cross"}
    lines = _changed_lines(root, now)
    sessions = list(dict.fromkeys(e.get("session") for e in reversed(evs) if e["kind"] == "task" and e.get("session")))
    trees = []
    for n, sid in enumerate(sessions[:3]):
        mine = [e for e in evs if e.get("session") == sid or (n == 0 and not e.get("session"))]  # questions and crossings: the newest
        state = story.state(evs if n == 0 else mine, active, now)
        t = _tree(root, sid, mine, [a for a in acts if a.get("session") == sid], mods, state, crossed, lines, now)
        if n == 0 or (now - t["last"] < TOGETHER_S and state != "stopped"):
            trees.append(t)
    if not trees:  # recorded before tasks had sessions, or nothing yet
        trees = [_tree(root, None, evs, acts, mods, story.state(evs, active, now), crossed, lines, now)]
    seen = {}
    for t in trees:
        for b in t["branches"]:
            seen[b["id"]] = seen.get(b["id"], 0) + 1
    # files still changed against HEAD that two conversations changed since their own latest task, whether or not a
    # conversation is mid-turn: they take turns, so "both working now" almost never held (overlap_e2e, 2026-12-23).
    # A commit takes the file out of `lines`, and the overlap ends there.
    edits, git = {}, _in_git(root)  # outside git there is no HEAD to compare with: every edit counts
    for sid in sessions:
        start = max((e["at"] for e in evs if e["kind"] == "task" and e.get("session") == sid and goals.is_goal(e.get("text"))),
                    default=0) - 1
        for a in acts:
            if a.get("session") == sid and a.get("op") == "edit" and a.get("path") and (a["path"] in lines or not git) and a["t"] >= start:
                edits.setdefault(a["path"], set()).add(sid)
    overlap = [{"path": p, "sessions": sorted(ss)} for p, ss in sorted(edits.items()) if len(ss) > 1]
    for t in trees:  # on each tree: the files another conversation drawn now also changed (no tool warns before a merge)
        t["overlap"] = [o["path"] for o in overlap if t["session"] in o["sessions"]]
    since = (trees[0]["task"] or {}).get("at", 0)
    return {**trees[0], "trees": trees, "shared": sorted(m for m, k in seen.items() if k > 1), "overlap": overlap,
            "decision": _decision([e for e in evs if e.get("session") in (None, "", trees[0]["session"])], since), "project": project(root, mods, evs, trees, lines, now),
            "goals": goals.tree(root, evs, activity.acts(root), {t["session"]: t["state"] for t in trees}), "now": now}


NEEDS = ("asking", "paused", "answered", "overlap", "crossed", "review", "working", "stopped")  # who needs you first
WAITED = 600  # s: a question asked this long ago goes before smaller ones (shortest first, but nobody starves)


def needs(root, m, now=None):
    """One row per conversation drawn now: what it needs from the person, by fixed rules and no model. An agent waiting
    on you comes first (Olsen & Wood: a waiting agent is lost work), then one you paused, an answer it has not read,
    two conversations on one file, edits outside its place, a finished round to review, work, and rest. Within a kind
    the smallest answer goes first (shortest job first; Mau & Dolan 2007), but a question older than WAITED goes ahead."""
    now = now or time.time()
    rows, every, acts = [], mod.intents(root), None
    if any(not i.get("session") for i in every):
        acts = activity.acts(root)  # once: whose question an agent's own intent is
    whose = [(i, mod.owner(root, i, acts)) for i in every]
    for n, t in enumerate(m["trees"]):
        sid = t["session"]
        mine = [i for i, o in whose if o == sid or (n == 0 and not o)]
        waiting = [i for i in mine if i.get("status") != "answered" and now - i["mtime"] < mod.OPEN_FOR]
        ask = next((i for i in waiting if i.get("kind") != "pause"), None)
        kind = ("asking" if ask else "paused" if waiting else
                "answered" if any(i.get("status") == "answered" and not i.get("delivered") for i in mine[:1]) else
                "overlap" if t.get("overlap") else
                "crossed" if any(b.get("outside") and not b.get("undone") for b in t["branches"]) else
                "review" if t["state"] == "stopped" and (t.get("receipt") or t.get("words")) else
                "working" if t["state"] == "working" else "stopped")
        at = (ask or (waiting or [None])[0] or {}).get("mtime") or t.get("last") or now
        rows.append({"session": sid, "kind": kind, "task": (t.get("task") or {}).get("title") or "", "since": at,
                     "size": len(mod.frontier(ask)) if ask else 0, "intent": (ask or (waiting or [{}])[0]).get("id"),
                     "files": t.get("overlap") or []})
    return rows


def order(rows, now=None):
    """The rows of every project in the order the person should look at them."""
    now = now or time.time()
    return sorted(rows, key=lambda r: (NEEDS.index(r["kind"]), not (r["kind"] == "asking" and now - r["since"] > WAITED),
                                       r["size"], r["since"]))


def project(root, mods, evs, trees, lines, now):
    """The whole project as one picture that only grows: every module, always, with its history folded into a few
    numbers (how often the agent changed and read it, when last, under which task), and what the agent intends now
    laid over it (where each conversation works or will start). Old tasks are not listed: they live on in the modules."""
    tasks = [e for e in evs if e["kind"] == "task"]
    per = {m["name"]: {"id": m["name"], "purpose": m.get("purpose") or "", "edits": 0, "reads": 0, "last": None,
                       "last_task": "", "plus": 0, "minus": 0, "now": None} for m in mods}

    def add(path, edit, read, at):
        m = modules.owner(mods, path)
        if m in per:
            per[m]["edits"] += edit
            per[m]["reads"] += read
            if edit and (per[m]["last"] or 0) < (at or 0):
                per[m]["last"] = at
    for path, h in activity.history(root).items():
        add(path, h.get("edit", 0), h.get("read", 0) + h.get("search", 0), _epoch(h.get("last")) if h.get("edit") else None)
    for a in activity.acts(root):
        for p in ([a["path"]] if a.get("path") else []) + list(a.get("files") or []):
            if not p.split("/")[0].startswith("."):
                add(p, a["op"] == "edit", a["op"] in ("read", "search"), a["t"])
    for path, (plus, minus) in lines.items():  # what is not yet committed: the part to review
        m = modules.owner(mods, path)
        if m in per:
            per[m]["plus"] += plus
            per[m]["minus"] += minus
    for m in per.values():
        if m["last"]:
            t = next((e for e in reversed(tasks) if e["at"] <= m["last"]), None)
            m["last_task"] = title((t or {}).get("text"))
    for t in reversed(trees):  # the newest conversation's intent wins where two touch one module
        for b in t["branches"]:
            if b["id"] in per and b["status"] in ("active", "next", "quiet"):
                per[b["id"]]["now"] = {"verb": b["verb"], "status": b["status"], "start": b["start"], "outside": b["outside"],
                                       "undo": b["undo"], "undone": b["undone"], "session": t["session"]}
    from . import steer
    s = steer.load(root)
    for m in per.values():
        m["steer"] = "blocked" if m["id"] in s["blocked"] else "allowed" if m["id"] in s["allowed"] else None
    steers = [{k: e.get(k) for k in ("at", "act", "module", "text", "steps")} for e in evs if e["kind"] == "steer"][-5:]
    pending = os.path.exists(os.path.join(root, story.NOTICES))  # said on the page, not yet handed to the agent
    return {"name": os.path.basename(root), "modules": list(per.values()), "steers": steers, "pending": pending}


def _epoch(iso):
    from datetime import datetime
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return None
