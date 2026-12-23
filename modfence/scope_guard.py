"""Claude Code PreToolUse hook: edits only inside the fence, and in a sealed run, reads only inside it too.

modfence starts each run with:
- MODFENCE_ROOT, the project root;
- MODFENCE_SCOPE, what may be edited: directories or files relative to the root, separated by os.pathsep; "." means
  the files directly in the root;
- for a sealed run (golden rule 4), MODFENCE_SEAL=1 and MODFENCE_FENCE, what may be read the same way.

Edits outside the scope are always denied. In a sealed run the agent also cannot read other modules' code. A Read of a
.py file outside the fence is denied, and the denial carries that file's interface (its stubs), so the agent still
learns what it needs at a fraction of the tokens. Grep must stay inside the fence. Bash may only run tests, git
status/diff/log, ls, and the escape hatch `show.py` (logged in the run).
Tests and non-Python files stay readable. A hook error denies (fail closed), because the fence is the promise.

Without those variables the fence comes from <root>/.modfence/fence.json, written by arm() while the UI has a fence
set, with this hook added to <root>/.claude/settings.local.json. So an agent the user starts by hand (Claude Code,
Cursor, Copilot, Codex) is fenced too. Payloads in Claude Code, Cursor, Copilot (toolName, toolArgs) and Codex
(apply_patch) shapes are read; an unknown tool whose name says it changes files is denied. No fence: allow everything.
"""
import json, os, re, sys, time
from datetime import datetime

EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
ALIAS = {"edit": "Edit", "write": "Write", "create": "Write", "delete": "Write", "multiedit": "MultiEdit",
         "notebookedit": "NotebookEdit", "read": "Read", "view": "Read", "grep": "Grep", "bash": "Bash", "shell": "Bash"}
MUTATING = re.compile(r"write|edit|delete|patch|move|create|rename", re.I)
NOT_FILES = ("TodoWrite", "TaskCreate", "CronCreate")  # ponytail: Claude Code tools named like edits that touch no file
PATCH_PATH = re.compile(r"^\*\*\* (?:Update File|Add File|Delete File|Move to): (.+)$", re.M)
PATH_KEYS = ("file_path", "notebook_path", "path", "filePath", "target_file")
FENCE_FILE = os.path.join(".modfence", "fence.json")
LOCAL_SETTINGS = os.path.join(".claude", "settings.local.json")
# Golden rule 4 (no turns, no time): the hook starts a Python process, about 0.35 s on Windows, so it runs only on the
# tools that can edit; a sealed fence also checks reads, searches and commands.
EDIT_MATCHER = "Edit|Write|MultiEdit|NotebookEdit|mcp__.*"
ASKS_FILE = os.path.join(".modfence", "asks.jsonl")
CROSSED_FILE = os.path.join(".modfence", "crossed.jsonl")  # edits a task's (soft) fence let through on a second try  # edits the fence file's fence denied: the UI shows them for approval
SEAL_TOOLS = ("Read", "Grep", "Bash")
BASH_OK = re.compile(r"^\s*(\S*python[0-9.]*(\.exe)?\"?\s+-m\s+(pytest|unittest)\b|pytest\b|git\s+(status|diff|log)\b|ls\b|"
                     r"\S*python[0-9.]*(\.exe)?\"?\s+\"?\S*show\.py\"?\s)")
BASH_META = re.compile(r"[;&|`<>]|\$\(")  # chaining or redirection could read anything after an allowed prefix


def _rel(path, root):
    full = os.path.normcase(os.path.realpath(os.path.join(root, path)))
    root_n = os.path.normcase(os.path.realpath(root))
    try:
        if os.path.commonpath([full, root_n]) != root_n:
            return None
    except ValueError:  # another drive on Windows: outside the project, not an error that blocks the edit
        return None
    return os.path.relpath(full, root_n).replace(os.sep, "/")


def _module_owner(root, rel):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from modfence import modules
    return modules.owner(modules.load(root), rel)


def allowed(path, root, scope):
    """Is path (absolute or relative to root) inside one of the scope entries? An entry "@module:NAME" is a module of
    MODULES.md: the files whose longest matching line is that module's, new files included, and every test file."""
    rel = _rel(path, root)
    if rel is None:
        return False
    if rel.startswith(".mod/intents/"):  # where the agent asks the person: a fence that blocks it turns a stop into a guess
        return True
    for s in scope:
        if s.startswith("@module:"):
            if _is_test(rel) or _is_doc(rel) or _module_owner(root, rel) == s[len("@module:"):]:
                return True
            continue
        s = s.strip("/")
        if s in ("", "."):
            if "/" not in rel:
                return True
        elif rel == s or rel.startswith(s + "/"):
            return True
    return False


def _is_test(rel):
    parts = rel.split("/")
    return any(p in ("tests", "test") for p in parts[:-1]) or parts[-1].startswith("test_") or parts[-1] == "conftest.py"


def _is_doc(rel):
    """README, CHANGELOG, docs/: like tests, open to every module's fence (they were the main false-alarm questions)."""
    parts = rel.split("/")
    return any(p in ("docs", "doc") for p in parts[:-1]) or parts[-1].lower().endswith((".md", ".rst"))


def _stubs(root, rel):
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from modfence import brief
        return "\n".join(brief.file_stub(root, rel, 40)) or "(nothing public)"
    except Exception as e:  # the denial still stands; only the courtesy failed
        return f"(interface unavailable: {type(e).__name__})"


def normalise(event):
    """(tool, input) in Claude Code's names, from a Claude Code, Cursor, Copilot or Codex payload."""
    tool = event.get("tool_name") or event.get("toolName") or ""
    ti = event.get("tool_input") or event.get("toolArgs") or {}
    if isinstance(ti, str):  # Copilot sends its arguments as a JSON string
        ti = json.loads(ti)
    return ALIAS.get(tool.lower(), tool), ti


def patch_paths(text):
    """Every file an apply_patch text adds, updates, deletes or moves to."""
    return [p.strip() for p in PATCH_PATH.findall(text)]


def _held(root, paths, session=None, sub=False):
    """An open intent of this conversation holds every edit but the intent files: the agent asked, so it changes
    nothing until the answer (TinyDB probe: with no shell to wait in, Haiku wrote its intent and edited the code
    anyway). Another conversation's question holds nobody here."""
    if all((_rel(p, root) or "").startswith(".mod/intents/") for p in paths):
        return None
    _story()
    from modfence import mod
    i = mod.open_intent(root, session)
    if i is None:
        return None
    if sub:  # a subagent: its caller has to know a question is open
        return (f"modfence: a question to the user is open (intent {i['id']}), so change nothing until they answer. End now "
                "and tell the agent that started you, in one line, that the user must answer it first.")
    return (f"modfence: you asked the user (intent {i['id']}), so change nothing until they "
            "answer. End your turn now in one line; their answer comes with their next message.")


def decide(event, root, scope, fence=None, asked=None):
    """None to allow, or the reason to deny. fence: what a sealed run may read (None: not sealed). asked: a list that
    gets the project path of an edit denied for being outside the scope."""
    tool, ti = normalise(event)
    text = ti.get("command") or ti.get("input") or ""
    text = "\n".join(text) if isinstance(text, list) else str(text)
    if tool == "apply_patch" or "*** Begin Patch" in text:
        paths = patch_paths(text)
    elif tool in EDIT_TOOLS:
        paths = [next((ti[k] for k in PATH_KEYS if ti.get(k)), None)]
    elif tool not in NOT_FILES and MUTATING.search(tool):
        return f"modfence: {tool} may change files and modfence cannot check where, so it is blocked while a fence is set."
    else:
        paths = None
    if paths is not None:
        if not paths or not all(paths):
            return "modfence: no file path in this edit, so its scope cannot be checked."
        held = _held(root, paths, event.get("session_id"), bool(event.get("agent_id")))
        if held:
            return held
        locked = set((_read_json(os.path.join(root, FENCE_FILE)) or {}).get("locked", ()))
        hit = next((p for p in paths if _rel(p, root) in locked), None)
        if hit:  # the person undid a crossing into this file on the page: hard from then on
            return (f"modfence: the user undid your earlier edit to {_rel(hit, root)} and does not want it edited. Leave it "
                    "as it is. If the task cannot be done without it, stop and tell the user why in one line; it opens again "
                    "when they name the file themselves.")
        path = next((p for p in paths if not allowed(p, root, scope)), None)
        if path is None:
            return None
        if asked is not None and _rel(path, root):
            asked.append(_rel(path, root))
        return (f"modfence scope: {path} is outside the modules you may edit ({', '.join(scope) or '(nothing)'}). Do not try "
                "another way to change it. Finish what you can inside the scope, then end your turn with one line per file "
                "you need, exactly: NEED <path>: <the change and why>. The user approves or refuses each; if approved, "
                "you continue in this same conversation with the file in your scope.")
    if fence is None or tool not in SEAL_TOOLS:
        return None
    if tool == "Read":
        path = next((ti[k] for k in PATH_KEYS if ti.get(k)), "")
        rel = _rel(path, root)
        if rel is None or not rel.endswith(".py") or _is_test(rel) or allowed(path, root, fence):
            return None
        return (f"modfence seal: {rel} is another module's code, hidden in this run so you cannot depend on or break its "
                f"internals. Its interface:\n{_stubs(root, rel)}\nWork from this interface. If you truly need one "
                "definition's docstring, run the show command from your instructions.")
    if tool == "Grep":
        path = ti.get("path") or "."
        if allowed(path, root, fence) and (_rel(path, root) or "") not in ("", "."):
            return None
        return ("modfence seal: search inside the fence only: pass path= one of " + ", ".join(fence[:8])
                + ". Other modules are described in your instructions.")
    cmd = ti.get("command") or ""
    if BASH_OK.match(cmd) and not BASH_META.search(cmd):
        return None
    return ("modfence seal: in this run Bash may only run the tests, git status/diff/log, ls, or the show command from "
            "your instructions (no chaining or redirection).")


def _list(name):
    return [s for s in os.environ.get(name, "").split(os.pathsep) if s]


def _place(f, session):
    """The part of the fence file that is this conversation's: its own picked place, else the file itself (a fence
    the person set is one for every conversation)."""
    mine = ((f or {}).get("sessions") or {}).get(session) if (f or {}).get("by") in ("jit", "map") else None
    return mine if isinstance(mine, dict) and mine.get("files") else f


def load_fence(root, session=None):
    """(root, scope, fence) from the runner's variables, else from root's fence file; None when no fence is set."""
    if "MODFENCE_ROOT" in os.environ:
        sealed = os.environ.get("MODFENCE_SEAL") == "1"
        return os.environ["MODFENCE_ROOT"], _list("MODFENCE_SCOPE"), _list("MODFENCE_FENCE") if sealed else None
    f = _read_json(os.path.join(root, FENCE_FILE))
    return None if f is None else (root, _place(f, session)["files"], f["files"] if f.get("sealed") else None)


def log_ask(root, path):
    """Record a denied file as a request the map shows the person; returns the sentence to add for the agent."""
    with open(os.path.join(root, ASKS_FILE), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"path": path, "at": datetime.now().astimezone().isoformat(timespec="seconds")}) + "\n")
    if soft(root):  # a second try goes through: waiting for an approval would stall the agent
        return ""
    return " modfence shows the user this request; they will tell you when it is approved."


def soft(root):
    """A fence the task picked (JIT) is soft: it guessed the module from words, and a wrong guess cost whole tasks. A
    fence the person set is hard."""
    return (_read_json(os.path.join(root, FENCE_FILE)) or {}).get("by") in ("jit", "map")


def cross(root, path, scope):
    """An edit outside a place the task picked: let it through and record it, with the file as it was, so the person
    can undo it on the page. A file already crossed in this task goes through without a new record."""
    if path in crossed(root):
        return True
    snap = _story().snapshot(root, path, len(_crossings(root)))
    with open(os.path.join(root, CROSSED_FILE), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"path": path, "at": datetime.now().astimezone().isoformat(timespec="seconds"), **snap}) + "\n")
    return True


def _crossings(root):
    """Every crossing ever recorded here, oldest first (the Agent page tells them as history)."""
    try:
        with open(os.path.join(root, CROSSED_FILE), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError):
        return []


def crossed(root):
    """The files crossed into under the fence set now: an older task's crossings do not open this one's fence."""
    start = (_read_json(os.path.join(root, FENCE_FILE)) or {}).get("crossed_from", 0)
    return [c["path"] for c in _crossings(root)[start:] if "path" in c]


def pending_asks(root, scope, answered=()):
    """The files an agent was denied since the fence was armed, oldest first, minus those answered or now inside."""
    try:
        with open(os.path.join(root, ASKS_FILE), encoding="utf-8") as f:
            paths = [json.loads(line)["path"] for line in f if line.strip()]
    except (OSError, ValueError, KeyError):
        return []
    gone = set(crossed(root))  # let through on a second try: done, not a request any more
    return [p for p in dict.fromkeys(paths) if p not in answered and p not in gone and not allowed(p, root, scope)]


def _story():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # also when run as a file
    from modfence import story
    return story


def ask_cross(root, rel, session=None, sub=False):
    """A /modfence task's first edit in a module outside where it started: modfence asks the person on the page
    (yes / no / tell me why) and the agent waits. A yes opens that module for the rest of the task. None: go ahead."""
    whole = _read_json(os.path.join(root, FENCE_FILE)) or {}
    f = _place(whole, session)  # this conversation's place and what the person approved for it
    module = _module_owner(root, rel)
    if module is None or module in f.get("approved", []) or module in _steer(root)["allowed"]:  # allowed here or on the map
        return None
    _story()
    from modfence import mod
    start = " and ".join(x.replace("@module:", "") for x in f.get("files", [])) or "the place this task started"
    iid = "cross-" + re.sub(r"[^A-Za-z0-9_.-]", "-", module) + "-" + re.sub(r"\D", "", f.get("since", ""))[:14]
    wait = f"{mod.wait_cmd(root)} {iid}"
    i = mod.load_intent(root, iid)
    if i is None:
        mod.save_intent(root, iid, {"words": f"change {module}, outside {start}", "by": "modfence", "module": module, "settings": [],
                                    "questions": [{"id": "q1", "ask": f"May I change {module}? I started in {start}.", "options": [
                                        {"name": f"Yes, change {module}", "evidence": rel},
                                        {"name": f"No, stay in {start}", "evidence": "where this task started"},
                                        {"name": "Tell me why first", "evidence": "one line from me"}]}],
                                    **({"session": session} if session else {})})
    if (i or {}).get("status") != "answered" and sub:  # a subagent cannot wait in the background: its caller does
        return (f"modfence: the user wants to be asked before {module} is changed, and you are a subagent. Do "
                f"not edit {module}: end now and tell the agent that started you, in one line, that it waits for the user.")
    if (i or {}).get("status") != "answered":
        return (f"modfence: the user wants to be asked before you change {module}. Run `{wait}` as a background command (Bash "
                f"with run_in_background) and do what it prints (with no page open, it says how to ask in your own question tool); when the "
                f"user answers, you are told and go on. Until then do not edit {module}.")
    c = (i.get("choices") or {}).get("q1") or i.get("choice") or {}
    if c.get("kind") == "chat":  # answered in the chat: the agent read it there and follows it
        return None
    if c.get("kind") != "pick":  # in their own words on the page: said once, then the agent follows them
        if i.get("told"):
            return None
        mod.save_intent(root, iid, {**{k: v for k, v in i.items() if k not in ("id", "mtime")}, "told": True})
        return f'modfence: about changing {module}, the user said: "{c.get("text", "")}". Follow it.'
    pick = i["questions"][0]["options"][c["index"]]["name"]
    if pick.startswith("Yes"):
        f["approved"] = sorted(set(f.get("approved", [])) | {module})  # f is whole, or its entry inside whole
        _write_json(os.path.join(root, FENCE_FILE), whole)
        return None
    if pick.startswith("No"):
        return f"modfence: the user said no: stay in {start} and do not change {module}."
    why = wait.replace(" mod wait ", " mod why ")
    return (f'modfence: the user wants to know why first. Run `{why} "<one line: why this task needs {module}>"` as a '
            f"background command and end your turn; when the user answers, you are told and go on.")


def unattended():
    """Nobody can answer now: Claude Code says so (CLAUDE_CODE_SESSION_ATTENDED=0 in `claude -p`, CI, background runs;
    1 with a person; unset in older versions, read as attended). Asking then only leaves needed work undone."""
    return os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0"


def question(event):
    """The crossing question this edit would raise now, for a client that asks the person itself (the Claude Code mod):
    {"id", "ask", "options", "module", "root"}, after writing the intent as the page would; {} when it raises none, or it
    is answered already (the guard then acts on the answer)."""
    if _closed(event):
        return {}
    fence = load_fence(fence_root(event), event.get("session_id"))
    if fence is None or not soft(fence[0]) or not _active(event.get("session_id"), fence[0]) or unattended():
        return {}
    tool, ti = normalise(event)
    path = next((ti[k] for k in PATH_KEYS if ti.get(k)), None) if tool in EDIT_TOOLS else None
    rel = _rel(path, fence[0]) if path else None
    locked = set((_read_json(os.path.join(fence[0], FENCE_FILE)) or {}).get("locked", ()))
    if not rel or rel in locked or allowed(path, fence[0], fence[1]):  # inside, outside the project, or undone: no question
        return {}
    # not decide(): its hold on an open question would hide this very question once asked and left unanswered (a card
    # dismissed), and the mod would never ask again
    if ask_cross(fence[0], rel, event.get("session_id"), bool(event.get("agent_id"))) is None:
        return {}
    asked = [rel]
    _story()
    from modfence import mod
    module = _module_owner(fence[0], asked[0])
    f = _place(_read_json(os.path.join(fence[0], FENCE_FILE)) or {}, event.get("session_id"))
    iid = "cross-" + re.sub(r"[^A-Za-z0-9_.-]", "-", module) + "-" + re.sub(r"\D", "", f.get("since", ""))[:14]
    i = mod.load_intent(fence[0], iid) or {}
    if i.get("status") == "answered" or not i.get("questions"):
        return {}
    q = i["questions"][0]
    return {"id": iid, "ask": q["ask"], "options": [o["name"] for o in q["options"]], "module": module, "root": fence[0]}


def _steer(root):
    _story()
    from modfence import steer
    return steer.load(root)


def _closed(event):
    ti = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    path = next((ti[k] for k in PATH_KEYS if isinstance(ti.get(k), str) and ti[k]), None)
    if not path or "MODFENCE_ROOT" in os.environ:
        return None
    _story()
    from modfence import activity
    full = os.path.abspath(os.path.join(event.get("cwd") or os.getcwd(), path))
    root = activity.project_of(os.path.dirname(full))
    main = root and activity.main_checkout(root)
    if not root or not any(os.path.exists(os.path.join(r, ".modfence", "steer.json")) for r in (root, main) if r):
        return None
    rel = _rel(full, root)
    module = rel and _module_owner(root, rel)
    from modfence import steer
    if module and module in steer.closed(root):  # closed on the main checkout's map: closed in its worktrees too
        return f"modfence: the user does not want {module} changed. Leave {rel} as it is and do the task without it, or say why in one line."
    return None


def _active(session, root):
    _story()
    from modfence import activity
    return activity.active(session) or activity.project_on(root)


def _notices(root, session=None):
    try:
        return _story().take_notices(root, session) if root else None
    except Exception:  # noqa: BLE001 - a notice never costs the agent an edit
        return None


def fence_root(event):
    """The project whose fence applies: the nearest folder with a fence file above the file being edited, else above
    the session's folder. A session started elsewhere that edits this project is seen too."""
    ti = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    starts = [os.path.dirname(os.path.abspath(ti[k])) for k in PATH_KEYS if isinstance(ti.get(k), str) and os.path.isabs(ti[k])]
    for d in starts + [event.get("cwd") or os.getcwd()]:
        d = os.path.abspath(d)
        while True:
            if os.path.isfile(os.path.join(d, FENCE_FILE)):
                return d
            if os.path.exists(os.path.join(d, ".git")):  # a checkout's top: a worktree inside the main one is not under its fence
                if os.path.isfile(os.path.join(d, ".git")) and d != os.path.abspath(event.get("cwd") or os.getcwd()):
                    return d  # a worktree with no fence of its own: not the main checkout the session sits in
                break
            up = os.path.dirname(d)
            if up == d:
                break
            d = up
    return os.getcwd()


def main():
    fence = None
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {"tool_name": "Edit"}  # unreadable input: treat as an edit, so it is denied below
    try:
        from . import activity
        activity.snapshot(event)  # the file before this goal's first edit of it: the goal's own evidence
    except Exception:  # noqa: BLE001 - a baseline that cannot be kept never holds an edit; HEAD stands in
        pass
    try:
        closed = _closed(event)  # a module the person closed on the map: for every conversation, task or not
        if closed:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": closed}}))
            return 0
        fence = load_fence(sys.argv[1] if len(sys.argv) > 1 else fence_root(event), event.get("session_id"))
        if fence is None:
            return 0
        asked = None if "MODFENCE_ROOT" in os.environ else []  # an agent the user started: modfence's UI asks the user
        quiet = asked is not None and soft(fence[0]) and not _active(event.get("session_id"), fence[0])
        reason = decide(event, *fence, asked=asked)
        if quiet:  # not a /modfence task: recorded, never stopped or told
            if asked:
                cross(fence[0], asked[0], fence[1])
            return 0
        if asked == [] and soft(fence[0]) and (reason or "").startswith("modfence scope:"):
            reason = None  # a picked place fences this project's parts; a file outside the project is none of them
        elif asked and soft(fence[0]):  # a /modfence task: the person is asked once per module
            # nobody to ask (claude -p, CI): the picked place only shows; the edit goes through, recorded for Undo (rule 4).
            # Asking there left needed crossings undone and code broken (tick-accuracy round 2, s3)
            reason = None if unattended() else ask_cross(fence[0], asked[0], event.get("session_id"), bool(event.get("agent_id")))
            if reason is None:
                cross(fence[0], asked[0], fence[1])
        elif asked:
            reason += log_ask(fence[0], asked[0])
    except Exception as e:  # fail closed
        reason = f"modfence scope guard error ({type(e).__name__}: {e}); blocked."
    told = _notices(fence[0] if fence and not event.get("agent_id") else None, event.get("session_id"))  # a subagent never takes its parent's note
    if not reason:
        if told:  # what the person did on the page, said without blocking this edit
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": told}}))
        return 0
    if told:
        reason += "\n" + told
    # Claude Code and Cursor read hookSpecificOutput, Copilot and others the top-level keys; exit 2 with stderr blocks in all
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason},
                      "permissionDecision": "deny", "permissionDecisionReason": reason, "decision": "block", "reason": reason}))
    sys.stderr.write(reason + "\n")
    return 2


# ----- arm / disarm: the fence for agents the user starts by hand -----
def _read_json(path):
    for k in range(50):  # Windows: the moment another hook replaces the file, opening it is refused
        if not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except PermissionError:
            time.sleep(0.01 * (k + 1))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, obj):
    """Whole or not at all: another conversation's hook may read the fence file at this moment (a half-written one
    failed closed and blocked its edit, 71 of 201 reads in the 2026-11-29 review)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2)
    for k in range(50):  # Windows refuses to replace a file another process has open for a moment
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.01 * (k + 1))
    os.replace(tmp, path)


def _ours(entry):
    return any("scope_guard" in (h.get("command") or "") for h in entry.get("hooks") or [])


def hook_command(root):
    q = lambda p: '"' + os.path.abspath(p).replace("\\", "/") + '"'  # quoted, forward slashes: works in a POSIX shell on Windows too
    return f"{q(sys.executable)} {q(__file__)} {q(root)}"


def arm(root, files, sealed, label="", hook=True, extra=None):
    """Write the fence file and add this hook to root's .claude/settings.local.json, keeping everything else there.
    hook=False: the fence file only, for the plugin, whose own hook reads it. extra: more fields for the file (the
    just-in-time fence keeps the task and the candidates there, for the map)."""
    root = os.path.abspath(root)
    fence_path, settings_path = os.path.join(root, FENCE_FILE), os.path.join(root, LOCAL_SETTINGS)
    settings = _read_json(settings_path)
    made = (_read_json(fence_path) or {}).get("made_settings", settings is None)  # kept across re-arms
    _write_json(fence_path, {"files": sorted({f.split("::")[0] for f in files}), "sealed": bool(sealed), "label": label,
                             "since": datetime.now().astimezone().isoformat(timespec="seconds"), "made_settings": made,
                             "crossed_from": len(_crossings(root)), **(extra or {})})  # a new fence: earlier crossings are history
    gi = os.path.join(root, ".modfence", ".gitignore")
    if not os.path.exists(gi):  # as runner.state_dir does: modfence's state stays out of git
        with open(gi, "w", newline="\n") as f:
            f.write("*\n")
    if not hook:
        return
    settings = settings or {}
    pre = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
    entry = {"matcher": "*" if sealed else EDIT_MATCHER, "hooks": [{"type": "command", "command": hook_command(root), "timeout": 10}]}
    if entry not in pre:  # one entry of ours, matching what this fence must see
        pre[:] = [e for e in pre if not _ours(e)] + [entry]
        _write_json(settings_path, settings)


def disarm(root):
    """Remove the fence file and only modfence's hook; delete settings.local.json if modfence made it and it is now empty."""
    root = os.path.abspath(root)
    fence_path, settings_path = os.path.join(root, FENCE_FILE), os.path.join(root, LOCAL_SETTINGS)
    made = (_read_json(fence_path) or {}).get("made_settings", False)
    for p in (fence_path, os.path.join(root, ASKS_FILE)):
        if os.path.exists(p):
            os.remove(p)
    settings = _read_json(settings_path)
    pre = ((settings or {}).get("hooks") or {}).get("PreToolUse") or []
    if not any(_ours(e) for e in pre):
        return
    settings["hooks"]["PreToolUse"] = [e for e in pre if not _ours(e)]
    for key, d in (("PreToolUse", settings["hooks"]), ("hooks", settings)):
        if not d[key]:
            del d[key]
    if made and not settings:
        os.remove(settings_path)
        try:
            os.rmdir(os.path.dirname(settings_path))  # only if empty
        except OSError:
            pass
    else:
        _write_json(settings_path, settings)


if __name__ == "__main__":
    sys.exit(main())
