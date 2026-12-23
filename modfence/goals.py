"""The Agent page's tree: the project's goals, each with the agent's steps and the decisions taken in it (rule 8).

A goal is a task the person gave. Its steps are the agent's own task list (its TodoWrite calls, recorded by the
activity hook), its decisions the questions asked while it ran with the person's answers, and what the person did on
the page meanwhile; each decision and act names the step the agent was on then ("step": its place in the list, or None). When the agent stops, the goal is folded into one line of .modfence/goals.jsonl, so the tree keeps
its whole history at a small size and viewing it writes nothing. Modules are the Map page's business, not this tree's.
"""
import json, os, re

from . import activity, story

GOALS = os.path.join(".modfence", "goals.jsonl")


def _intents(root, start, end, session=None, acts=None):
    from . import mod
    out = []
    for i in reversed(mod.mine(root, session, acts)):  # oldest first; another conversation's questions are on its own tree
        at = story._epoch(i.get("asked_at") or i.get("waiting_at")) or i["mtime"]
        if not start - 1 <= at < end:
            continue
        open_ = {q.get("id") for q in mod.frontier(i)}
        choices = i.get("choices") or {}
        for q in mod.questions(i):
            c = choices.get(q.get("id")) or ((i.get("choice") or {}) if "questions" not in i and i.get("status") == "answered" else None)
            opts = [o.get("name") for o in q.get("options") or [] if isinstance(o, dict)]
            answer = None
            if c:
                answer = c.get("text") if c.get("kind") in ("own", "chat") else (opts[c["index"]] if isinstance(c.get("index"), int) and c["index"] < len(opts) else c.get("name"))
            out.append({"intent": i["id"], "q": q.get("id"), "ask": q.get("ask") or i.get("words") or "", "options": opts,
                        "answer": answer, "by": i.get("by") or "agent", "kind": i.get("kind"), "at": at,
                        "status": "answered" if c else "open" if q.get("id") in open_ else "later"})
    return out


def goal(root, task, end, evs, acts, latest=False):
    """One goal from its task event up to `end` (the next task of the same conversation, or now). `latest`: the
    conversation's newest goal, whose files were kept as they were before its first edit (activity.snapshot); an
    older goal's evidence is against HEAD."""
    from .mind import title
    sid, at = task.get("session"), task["at"]
    mine = [a for a in acts if a.get("session") == sid and at - 1 <= a["t"] < end]
    snaps = [(a["t"], a["todos"]) for a in mine if a.get("todos") and not a.get("agent")]  # a subagent's list is its own
    steps = [{"text": t["text"], "status": t.get("status") or "pending"} for t in (snaps[-1][1] if snaps else [])]

    def step_at(t):
        """The step the agent was on at time t, as its place in the list as it stands (by its words, else by position)."""
        todos = next((s for at_, s in reversed(snaps) if at_ <= t), None) or []
        i = next((n for n, x in enumerate(todos) if x.get("status") == "in_progress"), None)
        if i is None:
            return None
        same = next((n for n, x in enumerate(steps) if x["text"] == todos[i]["text"]), None)
        return same if same is not None else i if i < len(steps) else None
    window = [e for e in evs if at <= e["at"] < end]
    stop = next((e for e in reversed(window) if e["kind"] == "stop" and e.get("session") == sid), None)
    words = str((stop or {}).get("words") or "").strip()
    said = re.findall(r"(?im)^\W*outcome[\W_]*?:[\W_]*(.+?)[\s*_.]*$", words)  # the English line the agent is asked to end with
    edited = sorted({a["path"] for a in mine if a["op"] == "edit" and a.get("path")}
                    | {p for a in mine if a["op"] == "run" for p in a.get("writes") or []})  # written by a shell command
    runs = [n for n, a in enumerate(mine) if a["op"] == "run" and (a["test"] if "test" in a else  # by the command since 2026-12-23
                                                                  bool(re.search(r"(?i)\btest|pytest|unittest", a.get("label") or "")))]
    edits = [n for n, a in enumerate(mine) if a["op"] == "edit" and a.get("path")  # docs written after the tests ran leave
             and os.path.splitext(a["path"])[1].lower() not in (".md", ".rst", ".txt", ".adoc")]  # them current (round 24 t12)
    after = [mine[n].get("passed") for n in runs if not edits or n > edits[-1]]  # runs on the code as it is
    known = [p for p in after if p is not None]  # a run whose output was filtered says nothing: the last that said counts
    last = known[-1] if known else (mine[runs[-1]].get("passed") if runs else None)  # (round 19 p7: failed, then a grep)
    tests = (False if not runs else "stale" if edits and edits[-1] > runs[-1]  # Saidran's "Stale": ran, then the code changed
             else "passed" if last is True else "failed" if last is False else True)  # True: ran after the last edit, result unread
    old = {n for a in activity.acts(root) if a["op"] == "run"
           and (a["t"] < at - 1 or (a.get("session") != sid and a["t"] < at)  # another conversation's run before this task,
                or (a.get("session") == sid and edits and a["t"] < mine[edits[0]]["t"]))  # or this one's before its first edit
           for n in a.get("failing") or []}
    last_failed = next((mine[n] for n in reversed(runs) if mine[n].get("passed") is not None), {}) if tests == "failed" else {}
    names = last_failed.get("failing") or []
    fails = {"names": names, "before": [n for n in names if n in old]} if names else None  # failing before this task began too
    from . import objective
    read = sorted({p for a in mine if a["op"] in ("read", "search") for p in [a.get("path")] + list(a.get("files") or []) if p}
                  | {p for a in mine if a["op"] == "run" for p in a.get("files") or []})
    obj = objective.check(root, task.get("text"), edited, steps, tests, read, activity.base(root, sid, edited) if latest else None)
    outcome = obj["outcome"] if edited or stop else ""  # from the change itself; the agent's own line is kept beside it
    steers = [{**{k: e.get(k) for k in ("at", "act", "module", "text", "steps") if e.get(k) is not None}, "step": step_at(e["at"]),
               "got": any(a["t"] > e["at"] and not a.get("agent") and a.get("session") == sid for a in acts)}  # a later call of the agent itself took it; a subagent never does
              for e in (window[:window.index(stop)] if stop else window) if e["kind"] == "steer" and e.get("session") in (None, "", sid)]  # what was said to this conversation  # not what was said after it ended
    decisions = [{**d, "step": step_at(d["at"])} for d in _intents(root, at, min(end, _until_next(evs, at, sid)), sid, acts)]
    name = title(task.get("text"))
    if not english(name):  # the page is English: an English line of the goal itself, else a plain label
        name = next((title(x) for x in [outcome] + [s["text"] for s in steps] if x and english(x)), "Untitled task")
    return {"id": f"{sid}:{int(at)}", "session": sid, "at": at, "title": name, "text": str(task.get("text") or "")[:300],
            "followed": bool(task.get("on")), "steps": steps, "decisions": decisions, "steers": steers,
            "outcome": outcome, "said": said[-1][:160] if said and english(said[-1]) else "", "objective": obj, "stopped": bool(stop),
            "failing": fails}


def is_goal(text):
    """A task the person gave, not a follow-up ("1", "keep working") or a message the system put in the chat
    (<task-notification>, <agent-message>): those belong to the goal before them."""
    t = str(text or "").strip()
    if t.startswith(("<", "Answering your earlier question")):  # an answer to the agent's question card is no new goal
        return False
    return len(re.findall(r"[A-Za-z]{2,}", t)) + len(re.findall(r"[一-鿿]", t)) // 2 >= 3


def english(text):
    """No Chinese, Japanese or Korean characters in it."""
    return not re.search(r"[぀-ヿ㐀-鿿가-힯]", str(text or ""))


def _windows(evs):
    """(task event, end) for every goal, the end being the next goal of the same conversation or infinity."""
    tasks = [e for e in evs if e["kind"] == "task" and is_goal(e.get("text"))]
    out = []
    for n, t in enumerate(tasks):
        nxt = next((u["at"] for u in tasks[n + 1:] if u.get("session") == t.get("session")), float("inf"))
        out.append((t, nxt))
    return out


def _until_next(evs, at, session=None):
    """A goal's questions are those its conversation asked before its own next goal (questions know whose they are)."""
    return next((e["at"] for e in evs if e["kind"] == "task" and e["at"] > at and is_goal(e.get("text"))
                 and (not session or e.get("session") in (None, "", session))), float("inf"))


def archived(root):
    rows = story._lines(root, GOALS)
    return list({r["id"]: r for r in rows if isinstance(r, dict) and r.get("id")}.values())  # the last line of a goal wins


def fold(root, session):
    """At a stop: the conversation's latest goal, folded into one line of goals.jsonl."""
    evs = story.events(root)
    wins = [w for w in _windows(evs) if w[0].get("session") == session]
    if not wins:
        return None
    t, end = wins[-1]
    g = goal(root, t, end, evs, activity.acts(root, t["at"] - 1), latest=True)
    story._append(root, GOALS, g)
    return g


def warnings(root, session):
    """What the conversation's latest goal shows that the person should look at, as one line ("" for nothing): asks no
    change shows, changes nobody asked for, tests removed unasked, tests failed or run before the last edit. Read from
    the change itself (rule 8); nothing is said before an edit, and nothing when all is well (attention, rule 1)."""
    evs = story.events(root)
    wins = [w for w in _windows(evs) if w[0].get("session") == session]
    if not wins:
        return ""
    t, end = wins[-1]
    g = goal(root, t, end, evs, activity.acts(root, t["at"] - 1), latest=True)
    o, fails = g["objective"], g.get("failing")
    if not o.get("changed"):
        return ""
    asks, out = o.get("asks") or [], []
    from .objective import FILES, named_in
    done = any(a.get("done") for a in asks)  # a part naming no code and asking no change beside a done one is most often a
    change = re.compile(r"(?i)^\W*(add|remove|delete|rename|fix|change|make|move|replace|drop)\b")  # detail of it (round 22)
    missing = [a["text"] for a in asks if not a.get("done")
               and (not done or named_in(a["text"]) or re.search(FILES, a["text"]) or change.match(a["text"]))]
    if missing:
        out.append(f"{len(missing)} of {len(asks)} asks show no change ({missing[0][:60]})")
    if o.get("unasked"):
        out.append("changed, not asked: " + ", ".join(o["unasked"][:3]))
    if o.get("dropped_tests"):
        out.append("removed tests: " + ", ".join(o["dropped_tests"][:3]))
    for said, short in (("Tests failed after the last edit.", "tests failed after the last edit"),
                        ("Tests last ran before the last edit.", "tests ran before the last edit")):
        if said in o.get("outcome", ""):
            if fails and said.startswith("Tests failed"):  # how many, and how many failed before this task too (round 21:
                n, b = len(fails["names"]), len(fails["before"])  # 3 of 4 failures told were there before any change)
                where = list(dict.fromkeys(os.path.basename(x.split("::")[0].replace("\\\\", "/").replace("\\", "/"))
                                           if "::" in x or "/" in x or "\\" in x else x[:40] for x in fails["names"]))  # node gives paths
                place = f" in {', '.join(where[:2])}{', ...' if len(where) > 2 else ''}"  # where they fail: a stranger's tests
                short += f" ({n}{place}, {'all' if b == n else b} failing before this task)" if b else f" ({n}{place})"  # read as one
            out.append(short)
    return " · ".join(out)


def tree(root, evs, acts, states):
    """Every goal of the project, oldest first: the folded ones, and the live ones computed now. `states`: session ->
    the conversation's state now ("working", "asking", ...); a goal not live is "done"."""
    goals = {g["id"]: {**g, "state": "done"} for g in archived(root) if is_goal(g.get("text"))}
    latest = {}
    for t, end in _windows(evs):
        latest[t.get("session")] = (t, end)
    for sid, (t, end) in latest.items():
        g = goal(root, t, end, evs, acts, latest=True)
        state = states.get(sid) or ("done" if g["stopped"] else "stopped")
        goals[g["id"]] = {**g, "state": state if state != "stopped" or not g["stopped"] else "done"}
    for t, end in _windows(evs):  # goals still in the story but never folded (before this existed): kept too
        gid = f"{t.get('session')}:{int(t['at'])}"
        if gid not in goals:
            goals[gid] = {**goal(root, t, end, evs, acts), "state": "done"}
    return sorted(goals.values(), key=lambda g: g["at"])
