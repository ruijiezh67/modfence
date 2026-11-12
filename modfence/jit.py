"""Just-in-time fence (golden rules 4 and 6). You give Claude Code a task as usual; a UserPromptSubmit hook reads it at
that moment, finds the module of .mod/project.mod it most likely lives in, fences the agent to it and tells the agent where
to start. No model: the task's words against each module's function names and code. You see the guess, its evidence
and the other candidates (in Claude Code and on the map), and switch with one command or click. A fence you set
yourself is never replaced; a short follow-up ("continue", "approved") keeps the fence it has."""
import json, math, os, re, sys
from datetime import datetime

from . import analyze, mod, modules, scope_guard, story
from .runner import _words, is_test

DEF = re.compile(r"^[ \t]*(?:async[ \t]+)?(?:def|class)[ \t]+(\w+)|^(?: {4})?([A-Za-z_]\w*)[ \t]*(?::[^=\n]+)?=(?!=)", re.M)
# a def, a class, or a constant at module or class level (TinyDB: "make the query cache bigger" is the class attribute
# default_query_cache_capacity = 10, which no function's name holds)
MIN_SCORE = 8      # ponytail: below this the task names nothing in the code; calibrated on the rich and lab tasks
SECOND = 0.5       # a second module at half the first's score is fenced too: a wrong deny costs the whole task (TinyDB T3,
                   # rich r3: a catch-all module outscored the right one 46 to 26), a looser fence costs little
PENDING_FOR = 600  # s: boxes picked on the map wait this long for the task; ponytail: a guess, 10 minutes
WHERE = 3          # likely places shown to the agent; more is a search it does better itself
NAMED = 4          # per task word in a module's name or purpose: the person's (or the map's) own words for it
# Words about how to work and how to answer, not what to work on: "do not run the tests, reply in English" moved rich r1
# to the wrong module (a rare word like "code" hits a few unrelated functions hard). Domain words (file, update) stay.
META = _words("run runs read edit edits code tests scripts reply answer english short paragraph anything please sure "
              "change fix explain check verify commit write summary brief concise")


def candidates(root, task, mods=None, k=3):
    """[{module, score, where: [(path, line, name)]}], best first. A function scores 3 per task word in its name or its
    file's name and 1 per word in its body; a module scores the sum of its best WHERE functions plus NAMED per task
    word in its name and purpose."""
    q = _words(task or "") - META
    mods = mods if mods is not None else modules.load(root)
    if not q or not mods:
        return []
    found, df, n = {}, {}, 0  # df: how many functions use each task word (for where to start, not for the module)
    for path in analyze.walk(root):
        m = modules.owner(mods, path)
        if not m or is_test(path):
            continue
        try:
            text = analyze.read_text(os.path.join(root, path))
        except (OSError, ValueError):
            continue
        in_file = 3 * len(q & _words(os.path.basename(path)))
        defs = [(d.start(), d.group(1) or d.group(2)) for d in DEF.finditer(text)]
        for i, (at, name) in enumerate(defs):
            body = text[at:defs[i + 1][0] if i + 1 < len(defs) else len(text)]
            nw, bw = q & _words(name), q & _words(body)
            n += 1
            for w in bw:
                df[w] = df.get(w, 0) + 1
            s = 3 * len(nw) + len(bw) + in_file
            if s >= 3:
                found.setdefault(m, []).append((s, path, text.count("\n", 0, at) + 1, name, nw, bw))
    out = []
    for mm in mods:
        fs, named = found.get(mm["name"], []), NAMED * len(q & _words(mm["name"] + " " + (mm.get("purpose") or "")))
        if not fs and not named:
            continue
        fs.sort(key=lambda f: (-f[0], f[1], f[2]))
        # where to start: the same words weighted by rarity, so "count" outweighs "table" and "document", and only the
        # places close to the best (TinyDB: count, _read_table and _update_table scored 10, 9, 9; the agent searched all three)
        rare = lambda f: sum(math.log((n + 1) / (df.get(w, 0) + 1)) * (3 if w in f[4] else 1) for w in f[4] | f[5])
        top = sorted(fs[:2 * WHERE], key=lambda f: (-rare(f), f[1], f[2]))
        where = [f for f in top[:WHERE] if rare(f) >= 0.75 * rare(top[0])] if top else []
        out.append({"module": mm["name"], "score": named + sum(f[0] for f in fs[:WHERE]), "where": [list(f[1:4]) for f in where]})
    return sorted(out, key=lambda c: (-c["score"], c["module"]))[:k]


def choose(cands):
    """The modules to fence: the best, and the second when it scores nearly as well. None when the task is too vague."""
    if not cands or cands[0]["score"] < MIN_SCORE:
        return None
    return [c["module"] for c in cands[:2] if c["score"] >= SECOND * cands[0]["score"]]


def project_root(cwd):
    """The nearest folder at or above cwd with a .mod/project.mod (or a MODULES.md from before)."""
    d = os.path.abspath(cwd or os.getcwd())
    while True:
        if mod.has_project(d):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def apply(root, task):
    """Fence for this task, as the hook does. Returns (picked modules or None, candidates, current fence file)."""
    f = scope_guard._read_json(os.path.join(root, scope_guard.FENCE_FILE))
    locked = (f or {}).get("locked") or []  # files whose edit the person undid: closed until they name the file themselves
    if locked:
        t = task.lower().replace("\\", "/")
        still = [p for p in locked if p.lower() not in t and os.path.basename(p).lower() not in t]
        if still != locked:
            f = {**f, "locked": still}
            scope_guard._write_json(os.path.join(root, scope_guard.FENCE_FILE), f)
        locked = still
    if f is not None and f.get("by") == "map" and f.get("pending"):  # the task the person gave from the map: its fence
        try:
            fresh = (datetime.now().astimezone() - datetime.fromisoformat(f.get("since", ""))).total_seconds() < PENDING_FOR
        except ValueError:
            fresh = False
        if fresh:
            scope_guard._write_json(os.path.join(root, scope_guard.FENCE_FILE), {**f, "pending": False, "task": task[:300]})
            return None, [], {**f, "taken": True}
        f = {**f, "by": "jit"}  # picked on the map but never used: this task gets its own
    if f is not None and f.get("by") not in ("jit", "map"):  # the person set this fence: theirs to change
        return None, [], f
    cands = candidates(root, task)
    pick = choose(cands)
    if pick:
        try:  # a new task: the requests of the last one are no longer pending
            os.remove(os.path.join(root, scope_guard.ASKS_FILE))
        except OSError:
            pass
        scope_guard.arm(root, ["@module:" + m for m in pick], False, " + ".join(pick), hook=False,
                        extra={"by": "jit", "task": task[:300], "candidates": cands, **({"locked": locked} if locked else {})})
    return pick, cands, f


def message(pick, cands):
    """(for the agent, for the person). Short: the agent reads it on every turn of the task."""
    names = lambda c: ", ".join(dict.fromkeys(w[2] for w in c["where"]))
    agent = (f"modfence: this task belongs in {' and '.join(pick)} (and tests), so edit there. An edit elsewhere is "
             "stopped on the first try; if the task needs it, say why in one line and make the same edit again. Likely start: "
             + "; ".join(f"{p}:{n} {name}" for c in cands if c["module"] in pick for p, n, name in c["where"][:2]))  # each fenced module's
    others = [c for c in cands if c["module"] not in pick]
    person = (f"modfence fenced this task to {' + '.join(pick)} ({names(cands[0])})"
              + ("; other candidates: " + ", ".join(f"{c['module']} ({names(c)})" for c in others) if others else "")
              + ". Switch: /modfence:fence <module>, or on the map.")
    return agent, person


def fence_for(task, root=None, fence=True):
    """For an agent you run yourself (the Claude API, the Agent SDK, any tool loop): the fence for this task, as the
    plugin's hook sets it. {"modules": [...] or None, "context": text to give the model or None, "message": line for
    the person or None, "candidates": [...]}. fence=False only looks. root: the project or a folder in it."""
    root = project_root(root)
    if not root:
        return {"modules": None, "context": None, "message": None, "candidates": []}
    if fence:
        pick, cands, _ = apply(root, task or "")
    else:
        cands = candidates(root, task)
        pick = choose(cands)
    agent, person = message(pick, cands) if pick else (None, None)
    return {"modules": pick, "context": agent, "message": person, "candidates": cands}


def check_edit(path, root=None):
    """For a tool loop you run yourself: None if the fence lets this file be written (or no fence is set), else the
    reason to send the model instead of writing. A denied file is recorded as a request, shown on the map."""
    root = project_root(root) or os.path.abspath(root or os.getcwd())
    fence = scope_guard.load_fence(root)
    if fence is None:
        return None
    asked = []
    reason = scope_guard.decide({"tool_name": "Write", "tool_input": {"file_path": path}}, *fence, asked=asked)
    if asked and scope_guard.soft(fence[0]):  # as the hook: a task's fence lets a second try through
        if scope_guard.cross(fence[0], asked[0], fence[1]):
            return None
        reason = reason.split(" Do not try")[0] + " " + scope_guard.SOFT
    return reason + scope_guard.log_ask(fence[0], asked[0]) if asked else reason


def hook(raw):
    """UserPromptSubmit: fence the task's module and tell both sides. Silent without .mod/project.mod, on a fence the person
    set, and on a follow-up too vague to point anywhere (the fence it has stays)."""
    try:
        ev = json.loads(raw or "{}")
    except ValueError:
        return 0
    root = project_root(ev.get("cwd"))
    if not root:
        return 0
    sid = ev.get("session_id")
    mod.report(root, sid, "prompt")  # the page shows this project as active
    answer = mod.undelivered(root)  # answered on the page after the agent stopped waiting: hand it over now
    if not mod.answer_in_chat(root, ev.get("prompt")):  # or this message is the answer: the open intent no longer holds edits
        story.add(root, "task", sid, text=str(ev.get("prompt") or "")[:2000])
    pick, cands, f = apply(root, ev.get("prompt") or "")
    agent, person = message(pick, cands) if pick else (None, None)
    if pick:
        story.add(root, "fence", sid, modules=pick, by="jit",
                  where=[w for c in cands if c["module"] in pick for w in c["where"][:2]])
    elif f and f.get("taken"):
        story.add(root, "fence", sid, modules=[x.replace("@module:", "") for x in f["files"]], label=f.get("label", ""), by="map")
        agent = (f"modfence: the user picked where this task belongs: {f.get('label') or ', '.join(f['files'])} (and tests). Edit "
                 "there. An edit elsewhere is blocked on the first try; if the task needs it, say why in one line and "
                 "make the same edit again: it goes through, and the user sees it.")
    agent = "\n".join(x for x in (answer, story.take_notices(root), agent) if x)
    if not agent:
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": agent}}
    print(json.dumps({**out, "systemMessage": person} if person else out))
    return 0


def main(argv):
    """modfence jit "<task>" [--project P]: what the hook would fence for this task, without fencing. --hook: the hook."""
    if argv[:1] == ["--hook"]:
        return hook(sys.stdin.read())
    root = os.path.abspath(argv[argv.index("--project") + 1]) if "--project" in argv else project_root(os.getcwd())
    task = " ".join(a for i, a in enumerate(argv) if a != "--project" and (i == 0 or argv[i - 1] != "--project"))
    if not root:
        print("modfence: no .mod/project.mod here or above; save the modules from the map first.", file=sys.stderr)
        return 2
    cands = candidates(root, task)
    pick = choose(cands)
    for c in cands:
        print(f"{c['module']:16} {c['score']:>4}  " + "; ".join(f"{p}:{n} {name}" for p, n, name in c["where"]))
    print("would fence: " + (" + ".join(pick) if pick else "nothing (too vague: the fence it has stays)"))
    return 0
