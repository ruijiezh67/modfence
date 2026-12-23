"""Just-in-time fence (golden rules 4 and 6). You give Claude Code a task as usual; a UserPromptSubmit hook reads it at
that moment, finds the module of .mod/project.mod it most likely lives in, fences the agent to it and tells the agent where
to start. No model: the task's words against each module's function names and code. You see the guess, its evidence
and the other candidates (in Claude Code and on the map), and switch with one command or click. A fence you set
yourself is never replaced; a short follow-up ("continue", "approved") keeps the fence it has."""
import json, math, os, re, subprocess, sys, time
from datetime import datetime

from . import activity, analyze, mod, modules, scope_guard, story
from .objective import CODE, FILES, HEADER, IDENT, NOT_NAMES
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
    other = re.compile(HEADER.pattern, re.M)  # functions in other languages' files (a JavaScript task picked nothing)
    for path in analyze.walk(root, (".py",) + tuple(CODE)):
        m = modules.owner(mods, path)
        if not m or is_test(path):
            continue
        try:
            text = analyze.read_text(os.path.join(root, path))
        except (OSError, ValueError):
            continue
        in_file = 3 * len(q & _words(os.path.basename(path)))
        defs = ([(d.start(), d.group(1) or d.group(2)) for d in DEF.finditer(text)] if path.endswith(".py") else
                [(d.start(), g) for d in other.finditer(text) for g in [next((x for x in d.groups() if x), None)] if g and g not in NOT_NAMES])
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
    # a file the task names, when it exists, says where outright: its module goes first (picker eval 2026-12-20: "add
    # multiply to tinydb/operations.py" put database first)
    top = max((c["score"] for c in out), default=0)
    for f in re.findall(FILES, task or ""):
        f = f.strip("./").replace("\\", "/")
        m = modules.owner(mods, f) if os.path.isfile(os.path.join(root, f)) else None
        c = next((c for c in out if c["module"] == m), None) if m else None
        if m and c is None:
            out.append(c := {"module": m, "score": 0, "where": [[f, 1, ""]]})
        if c is not None and not c.get("file"):
            c["score"], c["file"] = c["score"] + top + 1, f
    return [{k2: v for k2, v in c.items() if k2 != "file"} for c in sorted(out, key=lambda c: (-c["score"], c["module"]))[:k]]


# A value is left open when a tuning word, or a comparative about a quantity, comes with no number: only then do the
# rules for stopping reach the agent. A comparative about quality ("more convenient", "more verification") is no value
# (dogfood 2026-12-20: both flags on the owner's prompts were such false alarms).
COMPARATIVE = re.compile(r"\b(bigger|smaller|larger|longer|shorter|faster|slower|more|fewer|less|higher|lower|better|"
                         r"cheaper|wider|narrower|increase|decrease|reduce|raise|improve|optimi[sz]e)\b|"
                         r"更大|更小|更快|更慢|更多|更少|更长|更短|调大|调小|调高|调低|提高|降低|减少|增加|优化", re.I)
TUNING = re.compile(r"\b(tune|experiment|train(?:ing)?)\b|调参|实验|训练", re.I)  # "optimize modfence" / "优化" mean improve
QUANTITY = re.compile(r"\b(size|limit|cap|capacity|cache|timeout|ttl|rate|threshold|epochs?|steps?|batch|lr|runs?|rows?|"
                      r"items?|retr(?:y|ies)|delay|interval|depth|width|length|count|number|budget|temperature|seeds?|"
                      r"workers?|threads?|tolerance|window|margin|price|discount|padding|frequency|often|times?)\b|"
                      r"大小|上限|阈值|次数|轮数|批量|学习率|超时|缓存|速率|价格", re.I)  # ponytail: a word list; a project's constants if it misses


def vague(prompt):
    p = str(prompt or "")
    if re.search(r"\d", p):
        return False
    return bool(TUNING.search(p)) or bool(COMPARATIVE.search(p) and QUANTITY.search(p))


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


SESSIONS = 8  # conversations whose own picked place fence.json keeps

def apply(root, task, session=None):
    """Fence for this task, as the hook does. Returns (picked modules or None, candidates, current fence file).
    A picked place is also kept per conversation (fence.json "sessions"), so a second conversation's task in this
    checkout never moves the first one's place or what the person approved for it."""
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
        places = {k: v for k, v in ((f or {}).get("sessions") or {}).items() if k != session}
        # a pick from plain words is a guess (intent-only prompts: first pick right 6/12, in the top three 11/12): the
        # other top candidates count as allowed, so only an edit beyond them asks. A named file or name is no guess.
        also = [] if re.search(FILES, task) or IDENT.search(task) else [c["module"] for c in cands[:3] if c["module"] not in pick]
        if session:  # the newest few conversations; an older one falls back to the project's last place
            places = dict(list(places.items())[-(SESSIONS - 1):]) | {session: {
                "files": ["@module:" + m for m in pick], "label": " + ".join(pick),
                "since": datetime.now().astimezone().isoformat(timespec="seconds"), "approved": also}}
        scope_guard.arm(root, ["@module:" + m for m in pick], False, " + ".join(pick), hook=False,
                        extra={"by": "jit", "task": task[:300], "candidates": cands, "approved": also, **({"locked": locked} if locked else {}),
                               **({"sessions": places} if places else {})})
    return pick, cands, f


def message(pick, cands):
    """(for the agent, for the person). Short: the agent reads it on every turn of the task."""
    names = lambda c: ", ".join(dict.fromkeys(w[2] for w in c["where"]))
    where = "; ".join(f"{p}:{n} {name}" for c in cands if c["module"] in pick for p, n, name in c["where"][:2])
    agent = (f"modfence: likely start ({' and '.join(pick)}): {where}" if where else f"modfence: likely in {' and '.join(pick)}")
    agent += ('. Before you start, write your plan as a task list in English with TodoWrite (load it with ToolSearch '
              '"select:TodoWrite") and keep it current: the user follows it. Add each choice the user did not specify as a completed '
              'task-list item starting "Chose: ", in English.')
    others = [c for c in cands if c["module"] not in pick]
    person = (f"modfence: starting in {' and '.join(pick)} ({names(cands[0])})"
              + ("; also possible: " + ", ".join(c["module"] + (f" ({names(c)})" if names(c) else "") for c in others) if others else "")
              + ". If it is another part, say so.")  # no page: the band above the prompt and this line are the view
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
    if asked and scope_guard.soft(fence[0]):  # as the hook: a place the task picked is shown, not enforced
        scope_guard.cross(fence[0], asked[0], fence[1])
        return None
    return reason + scope_guard.log_ask(fence[0], asked[0]) if asked else reason


# /modfence as typed, or the command's body "modfence: <task>"; never /modfence-off or /modfence:fence
# /modfence anywhere in what the person typed; "modfence: " only at the start, where the slash command puts it
TRIGGER = re.compile(r"(?:(?:^|(?<=\s))/(?:modfence:)?modfence(?![-\w:])|^modfence:(?=\s))\s*", re.I)
SYSTEM = ("<task-notification", "<agent-message")  # messages Claude Code puts in the chat: never a command
REPLY = "Answering your earlier question"  # the person's pick in the agent's question card, sent after a restart
PASTE = re.compile(r"<pasted_content\b.*?</pasted_content[^>]*>", re.S)  # quoted material the person pasted
# context the editor puts before the person's words (VS Code: the open file, the selection): not their words
CONTEXT = re.compile(r"^\s*(?:<(ide_opened_file|ide_selection|system-reminder)\b[^>]*>.*?</\1>\s*)+", re.S)


def _say(person):
    print(json.dumps({"systemMessage": person}))
    return 0


def hook(raw):
    """UserPromptSubmit. Every task in a project is recorded for the page. Only a task that starts with /modfence, and
    whose words point at a place in one of the person's projects, gets modfence's words: where to start, and the rules
    for asking when its words leave a value open. Everything else costs the agent nothing."""
    try:
        ev = json.loads(raw or "{}")
    except ValueError:
        return 0
    sid, prompt = ev.get("session_id"), CONTEXT.sub("", str(ev.get("prompt") or ""), count=1)
    typed = PASTE.sub(lambda x: " " * len(x.group()), prompt)  # same length, so the match's offsets fit the prompt
    m = None if prompt.lstrip().startswith(SYSTEM) else TRIGGER.search(typed)
    task = (prompt[:m.start()] + prompt[m.end():]).strip() if m else prompt
    root = project_root(ev.get("cwd")) or activity.attached(sid)
    if m and task.lower().strip(" .") in ("off", "stop"):
        if root:
            activity.set_project(root, False)
        activity.deactivate(sid)
        return _say("modfence: I stopped following this project. /modfence starts again.")
    if not root:  # a session started outside any project: the task may name one
        known = [p for p in mod.page_projects() if os.path.isdir(p)]
        root = activity.named_project(task, known)
        if not root and m:
            started = _first_map(ev.get("cwd"))
            if started:
                return _say(started)
        if not root:
            return _say("modfence: this task names none of your projects, so I am not following it. Name the project's folder.") if m else 0
        activity.attach(sid, root)
        mod.report(root, sid, "prompt")  # once: the background ping may have looked before this session was attached
    on = bool(m) or activity.active(sid) or activity.project_on(root)  # said once, it holds for the project until /modfence off
    answer = mod.undelivered(root, sid)  # answered on the page after the agent stopped waiting: hand it over now
    system = not m and task.startswith(("<", REPLY))  # a message the system put in the chat (<task-notification>): not the person's
    # task; nor is an answer to the agent's own question (Claude Code delivers it as "Answering your earlier question ...")
    answered = None if system else mod.answer_in_chat(root, task, sid)  # this message is the answer: it holds edits no longer
    if not answered:
        story.add(root, "task", sid, text=task[:2000], **({"on": True} if on else {}))
        from .goals import is_goal
        if is_goal(task):  # a new goal: what it changes is measured from here
            activity.reset_base(root, sid)
    if not on or system or answered:  # an answer is no new task: the place and what was approved stay  # recorded, not told: only an answer the agent is owed goes through; a system message keeps the place
        if answer:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": answer}}))
        return 0
    pick, cands, f = apply(root, task, sid)
    mine = bool(f) and (f.get("by") not in ("jit", "map") or f.get("taken"))  # a place the person set, here or on the map
    if not (pick or mine or cands):  # the task's words point at nothing in this project
        if not m:  # a follow-up in a followed conversation: the place it has stays
            return 0
        return _say(f"modfence: nothing in {os.path.basename(root)} matches this task's words, so I am not following it. "
                    "Name a file, a function or a part of the project.")
    activity.activate(sid)
    activity.set_project(root, True)
    agent, person = message(pick, cands) if pick else (None, None)
    if pick:
        story.add(root, "fence", sid, modules=pick, by="jit",
                  where=[w for c in cands if c["module"] in pick for w in c["where"][:2]])
    elif f and f.get("taken"):
        story.add(root, "fence", sid, modules=[x.replace("@module:", "") for x in f["files"]], label=f.get("label", ""), by="map")
        agent = f"modfence: the user picked where this task belongs: {f.get('label') or ', '.join(f['files'])}."
    rules = (mod.PROTOCOL.format(dir=root.replace(os.sep, "/") + "/" + mod.DIR, wait=mod.wait_cmd(root))
             if vague(task) and not scope_guard.unattended() else None)  # nobody to answer: the rules would only cost tokens
    agent = "\n".join(x for x in (answer, story.take_notices(root, sid), agent, rules) if x)
    if not agent:
        return 0
    out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": agent}}
    print(json.dumps({**out, "systemMessage": person} if person else out))
    return 0


def _first_map(cwd):
    """/modfence in a git repository with no modules yet: draw them once in the background (`modfence modules
    --propose`), so nobody has to open a page first. The line to tell the person, or None outside a repository."""
    d = os.path.abspath(cwd or os.getcwd())
    while not os.path.exists(os.path.join(d, ".git")):
        if os.path.dirname(d) == d:
            return None
        d = os.path.dirname(d)
    os.makedirs(os.path.join(d, ".modfence"), exist_ok=True)
    flag = os.path.join(d, ".modfence", "proposing")
    try:
        os.close(os.open(flag, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        if time.time() - os.path.getmtime(flag) < 600:
            return "modfence: I am still drawing this project's modules; I follow from your next message."
        os.utime(flag)  # ponytail: a run that died leaves its flag; after 10 minutes the next /modfence starts again
    cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
    detach = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}  # outlives the hook
    subprocess.Popen([sys.executable, cli, "modules", "--propose", d], cwd=d, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detach)
    model = os.environ.get("MODFENCE_MODEL", "haiku")
    return (f"modfence: {os.path.basename(d)} has no modules yet. I am drawing them once in the background (one small "
            f"{model} call through your own CLI, else by folders); I follow from your next message.")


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
