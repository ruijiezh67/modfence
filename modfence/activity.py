"""What the agent does, one line per tool call, for the Agent page's mind map (golden rule 8).

A PostToolUse hook that runs in the background: it adds nothing to the agent's context and costs no tokens. Each line
says which tool ran, whether it read, searched, edited or ran something, on which file of the project, and the label
the agent already gave it (a command's description, a search pattern, a task's subject). The project is found from the
file the tool touched, else from the session's folder, so a session started elsewhere is seen too.
Stdlib only, and nothing else of modfence imported: it starts on every tool call.
"""
import json, os, re, time

try:
    from _sha1 import sha1  # hashlib (OpenSSL) and tempfile cost about 80 ms on a hook that runs before every tool call
except ImportError:
    from hashlib import sha1
from datetime import datetime

ACTS = os.path.join(".modfence", "acts.jsonl")
TRIM_AT, KEEP = 1_500_000, 3000  # bytes, lines: ponytail: trimmed by size so a call reads the file only rarely
OPS = {"Read": "read", "NotebookRead": "read", "Grep": "search", "Glob": "search", "LS": "search",
       "Edit": "edit", "Write": "edit", "MultiEdit": "edit", "NotebookEdit": "edit", "Bash": "run", "PowerShell": "run",
       "TodoWrite": "plan", "TaskCreate": "plan", "TaskUpdate": "plan", "Task": "agent", "Agent": "agent",
       "WebFetch": "web", "WebSearch": "web"}
PATH_KEYS = ("file_path", "notebook_path", "path")
WORD = re.compile(r"[^\s'\"&|;<>()]+")


def _relto(full, root):
    """full as a project path, or None when it is outside root (another drive on Windows included)."""
    try:
        r = os.path.relpath(full, root)
    except ValueError:
        return None
    return None if r.startswith("..") else r.replace(os.sep, "/")


def files_in(command, cwd, root):
    """The project's files a shell command names (cat cart/basket.py, sed -n 1,9p x.py), as paths in the project."""
    out = []
    for w in WORD.findall(command or ""):
        if "/" not in w and "." not in w:
            continue
        w = re.sub(r"^/([a-zA-Z])/", lambda m: m.group(1) + ":/", w)  # Git Bash's /d/x is D:/x
        full = os.path.abspath(os.path.join(cwd, w))
        if os.path.isfile(full):
            r = _relto(full, root)
            if r and r not in out:
                out.append(r)
    return out[:20]


def writes_in(command, named):
    """Which of the named files a shell command writes: after > or >>, tee, or sed -i / perl -i. A heuristic: a script
    that writes a file it does not name on the line is not seen (round 19 p2 appended a test with a heredoc and >>)."""
    cmd = command or ""
    out = []
    for r in named:
        base = re.escape(os.path.basename(r))
        if re.search(r">>?\s*['\"]?[^\s'\"]*" + base + r"\b", cmd) or re.search(r"\btee\b[^|;&]*" + base + r"\b", cmd) \
                or (re.search(r"\b(sed|perl)\b[^|;&]*\s-(i|pi)\b", cmd) and re.search(base + r"\b", cmd)):
            out.append(r)
    return out


def main_checkout(d):
    """The main checkout of a git worktree (its .git is a file "gitdir: <main>/.git/worktrees/<name>"), else None."""
    try:
        with open(os.path.join(d, ".git"), encoding="utf-8") as f:
            line = f.read().strip()
    except OSError:  # no .git, or a folder: a main checkout or none
        return None
    if not line.startswith("gitdir:"):
        return None
    g = os.path.normpath(os.path.join(d, line[len("gitdir:"):].strip()))
    parts = g.replace("\\", "/").split("/")
    return os.path.dirname(os.path.dirname(os.path.dirname(g))) if parts[-3:-1] == [".git", "worktrees"] else None


def _has_map(d):
    return os.path.isfile(os.path.join(d, ".mod", "project.mod")) or os.path.isfile(os.path.join(d, "MODULES.md"))


def project_of(start):
    """The nearest folder at or above start with .mod/project.mod (or a MODULES.md), else None. A git worktree of
    such a project is a project of its own (its fence, questions and story), on its main checkout's map: .mod is
    git-ignored, so a worktree an agent works in would otherwise be filed under the main checkout."""
    d = os.path.abspath(start)
    while True:
        if _has_map(d) or (main_checkout(d) and _has_map(main_checkout(d))):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


BASE = os.path.join(".modfence", "base")  # per conversation: each file as it was before its goal's first edit
BASE_MAX = 2_000_000  # bytes: a bigger file keeps HEAD as its baseline


def _base_dir(root, session):
    return os.path.join(root, BASE, sha1((session or "").encode()).hexdigest()[:16])


def snapshot(event):
    """PreToolUse, before an edit: keep the file as it is now, once per goal, so the goal's evidence is what this goal
    changed and not every uncommitted change before it (two tasks on one file between commits: the second was told
    the first one's function was "changed, not asked", 2026-12-23)."""
    ti = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    path = next((ti[k] for k in ("file_path", "notebook_path") if isinstance(ti.get(k), str) and ti[k]), None)
    if not path:
        return
    path = os.path.abspath(path if os.path.isabs(path) else os.path.join(event.get("cwd") or os.getcwd(), path))
    root = project_of(os.path.dirname(path)) or attached(event.get("session_id"))
    if not root:
        return
    rel = os.path.relpath(path, root).replace(os.sep, "/")
    if rel.startswith((".", "..")):  # outside the project, or modfence's and the editor's own files
        return
    blob = os.path.join(_base_dir(root, event.get("session_id")), sha1(rel.encode()).hexdigest())
    if os.path.exists(blob) or os.path.exists(blob + ".none"):
        return  # kept already: this goal edited it before
    try:
        size = os.path.getsize(path)
    except OSError:
        size = None
    if size is not None and size > BASE_MAX:
        return
    os.makedirs(os.path.dirname(blob), exist_ok=True)
    if size is None:  # a file this goal creates
        open(blob + ".none", "w").close()
        return
    with open(path, "rb") as f, open(blob, "wb") as out:
        out.write(f.read())


def reset_base(root, session):
    """A new goal: its baselines start over. Conversations idle for a week lose theirs (the folder stays small)."""
    mine, top = _base_dir(root, session), os.path.join(root, BASE)
    for d in [os.path.join(top, n) for n in (os.listdir(top) if os.path.isdir(top) else [])]:
        try:
            stale = d != mine and time.time() - os.path.getmtime(d) > 7 * 86400
        except OSError:
            continue
        if d != mine and not stale:
            continue
        for name in os.listdir(d):
            try:
                os.remove(os.path.join(d, name))
            except OSError:
                pass
        if stale:
            try:
                os.rmdir(d)
            except OSError:
                pass


def base(root, session, paths):
    """{path: its content before the goal's first edit, None if the goal created it} for the paths kept."""
    d, out = _base_dir(root, session), {}
    for p in paths:
        blob = os.path.join(d, sha1(p.replace(os.sep, "/").encode()).hexdigest())
        if os.path.exists(blob + ".none"):
            out[p] = None
        elif os.path.exists(blob):
            with open(blob, "rb") as f:
                out[p] = f.read()
    return out


def _tmp():
    """tempfile.gettempdir() without importing tempfile: the same variables in the same order."""
    for k in ("TMPDIR", "TEMP", "TMP"):
        v = os.environ.get(k)
        if v and os.path.isdir(v):
            return os.path.abspath(v)
    import tempfile
    return tempfile.gettempdir()


SESSIONS = os.path.join(_tmp(), "modfence-sessions")
PATHS = re.compile(r"[A-Za-z]:[\\/][^\s\"'<>|,;]*|/[a-zA-Z]/[^\s\"'<>|,;]*")


def attach(session, root):
    """A session started outside any project works on this one (named in its task): later hooks follow it there."""
    if session and root:
        os.makedirs(SESSIONS, exist_ok=True)
        with open(os.path.join(SESSIONS, sha1(session.encode()).hexdigest()), "w", encoding="utf-8") as f:
            f.write(root)


def project_on(root):
    """/modfence was said once in this project: every conversation working in it is followed, until /modfence off."""
    return bool(root) and os.path.exists(os.path.join(root, ".modfence", "on"))


def set_project(root, on):
    path = os.path.join(root, ".modfence", "on")
    if on:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").close()
    elif os.path.exists(path):
        os.remove(path)


def _on(session):
    return os.path.join(SESSIONS, sha1((session or "").encode()).hexdigest() + ".on")


def activate(session):
    """/modfence started a task in this session: modfence speaks to the agent until it stops."""
    if session:
        os.makedirs(SESSIONS, exist_ok=True)
        open(_on(session), "w").close()


def deactivate(session):
    try:
        os.remove(_on(session))
    except OSError:
        pass


def active(session):
    return bool(session) and os.path.exists(_on(session))


def attached(session):
    try:
        with open(os.path.join(SESSIONS, sha1((session or "").encode()).hexdigest()), encoding="utf-8") as f:
            root = f.read().strip()
        return root if os.path.isdir(root) else None
    except OSError:
        return None


def named_project(prompt, known=()):
    """The project a task names when the session is not in one: a path inside a project, or a project's folder name
    said as a word, among the projects under the paths it gives and those the page serves. The first named wins."""
    text = str(prompt or "")
    found = []
    for raw in PATHS.findall(text):
        p = re.sub(r"^/([a-zA-Z])/", lambda m: m.group(1) + ":/", raw.rstrip(".)"))
        if not os.path.exists(p):
            continue
        inside = project_of(p if os.path.isdir(p) else os.path.dirname(p))
        if inside:
            return inside
        if os.path.isdir(p):
            found += [os.path.join(p, c) for c in sorted(os.listdir(p)) if project_of(os.path.join(p, c)) == os.path.join(os.path.abspath(p), c)]
    low = text.lower()
    hits = []
    for root in dict.fromkeys(found + list(known)):
        m = re.search(r"(?<![\w-])" + re.escape(os.path.basename(os.path.normpath(root)).lower()) + r"(?![\w-])", low)
        if m:
            hits.append((m.start(), root))
    return min(hits)[1] if hits else None


def record(ev):
    """The line for one tool call, and the project it belongs to: (root, line), or (None, None)."""
    tool = str(ev.get("tool_name") or "")
    ti = ev.get("tool_input") if isinstance(ev.get("tool_input"), dict) else {}
    cwd = ev.get("cwd") or os.getcwd()
    path = next((ti[k] for k in PATH_KEYS if isinstance(ti.get(k), str) and ti[k]), None)
    full = os.path.abspath(os.path.join(cwd, path)) if path else None
    root = (project_of(os.path.dirname(full) if full and not os.path.isdir(full) else full or cwd)
            or (project_of(cwd) if full else None) or (attached(ev.get("session_id")) if not full else None))
    if root is None:
        return None, None
    rel = None
    if full:
        rel = _relto(full, root)
    op = OPS.get(tool) or ("edit" if tool.startswith("mcp__") and any(w in tool.lower() for w in ("write", "edit")) else "other")
    label = ti.get("description") or ti.get("pattern") or ti.get("subject") or ti.get("query") or ti.get("url") or ""
    named = files_in(str(ti.get("command") or ""), cwd, root) if op == "run" else []
    if op == "run":
        label = label or str(ti.get("command") or "")[:120]
    line = {"at": datetime.now().astimezone().isoformat(timespec="seconds"), "session": ev.get("session_id") or "",
            "tool": tool, "op": op, "path": rel, "label": str(label)[:160]}
    if named:
        line["files"] = named
        written = writes_in(str(ti.get("command") or ""), named)
        if written:
            line["writes"] = written
    if ev.get("agent_id"):
        line["agent"] = ev["agent_id"]
    if os.path.normcase(os.path.abspath(cwd)) != os.path.normcase(root) and not os.path.normcase(os.path.abspath(cwd)).startswith(os.path.normcase(root) + os.sep):
        line["elsewhere"] = cwd  # a session started outside the project
    if tool == "TodoWrite" and isinstance(ti.get("todos"), list):
        line["todos"] = [{"text": str(t.get("content") or t.get("activeForm") or "")[:300], "status": t.get("status")}
                         for t in ti["todos"] if isinstance(t, dict)][:20]
    elif tool in ("TaskCreate", "TaskUpdate"):
        line["task"] = {k: ti[k] for k in ("taskId", "id", "subject", "status", "activeForm") if k in ti}
    failed = ev.get("hook_event_name") == "PostToolUseFailure"  # Claude Code sends a failed call here, not to PostToolUse
    if op == "edit":
        resp = ev.get("tool_response") if isinstance(ev.get("tool_response"), dict) else {}
        line["ok"] = not (failed or resp.get("error"))
        if not line["ok"]:  # refused or failed: kept, but no edit (nothing counts it as a change or an owner)
            line["op"] = "tried"
    elif op == "run":
        line["test"] = bool(TEST_CMD.search(str(ti.get("command") or "")))  # by what runs, never by its description
    if line.get("test"):  # did the tests pass? read from their own summary, no model
        passed = test_result(ev.get("error") if failed else ev.get("tool_response"))  # a failing test run exits 1: a failure event
        if passed is not None:
            line["passed"] = passed
        if passed is False:
            names = failing(ev.get("error") if failed else ev.get("tool_response"))
            if names:
                line["failing"] = names
    return root, line


def failing(resp):
    """The failing tests a run names: pytest "FAILED tests/x.py::test_a", TAP (node --test) "not ok 3 - name"."""
    if isinstance(resp, dict):
        resp = " ".join(str(resp.get(k) or "") for k in ("stdout", "stderr", "output", "error"))
    text = str(resp or "")
    out = re.findall(r"^FAILED (\S+::\S+)", text, re.M) + re.findall(r"^\s*not ok \d+ - (.+?)\s*$", text, re.M)
    return list(dict.fromkeys(out))[:30]


TEST_CMD = re.compile(r"(?i)\b(pytest|unittest|nose2|tox|py\.test|jest|vitest|mocha)\b|\bnode\s+--test\b|\b(npm|pnpm|yarn|cargo|go|dotnet|mvn|gradle)\s+test\b|\bpython\S*\s+(?:-\S+\s+)*\S*test_\w*\.py\b")  # "python tests/test_x.py" runs it; "cat tests/test_x.py" does not


def test_result(resp):
    """True when a test command's output says its tests passed, False when it says some failed, None when it says
    neither (pytest "3 passed" / "1 failed"; unittest "OK" / "FAILED (failures=1)")."""
    if isinstance(resp, dict):
        resp = " ".join(str(resp.get(k) or "") for k in ("stdout", "stderr", "output", "error"))
    text = str(resp or "")
    # pytest, unittest, jest, vitest, cargo ("0 failed" is no failure), mocha ("1 failing"), node --test ("# fail 1"), go
    if re.search(r"\b[1-9]\d* (failed|failing|errors?)\b|^FAILED\b|^# fail [1-9]|^FAIL\b|^not ok\b", text, re.M):
        return False
    if re.search(r"\b\d+ (passed|passing)\b|^OK\b|^# pass [1-9]|^ok\s", text, re.M):
        return True
    return None


def append(root, line):
    path = os.path.join(root, ACTS)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    gi = os.path.join(os.path.dirname(path), ".gitignore")
    if not os.path.exists(gi):
        with open(gi, "w", newline="\n") as f:
            f.write("*\n")
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    if os.path.getsize(path) > TRIM_AT:
        with open(path, encoding="utf-8") as f:
            rows = f.readlines()
        fold(root, rows[:-KEEP])
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            f.writelines(rows[-KEEP:])
        os.replace(path + ".tmp", path)


HISTORY = os.path.join(".modfence", "history.json")


def fold(root, rows):
    """Lines trimmed from acts.jsonl are not lost: their counts per file go into history.json, so the project's map
    keeps its whole history at a size that does not grow with time."""
    hist = history(root)
    for row in rows:
        try:
            a = json.loads(row)
        except ValueError:
            continue
        for p in ([a["path"]] if a.get("path") else []) + list(a.get("files") or []):
            op = a.get("op") if a.get("op") in ("read", "search", "edit") else "read"
            h = hist.setdefault(p, {"read": 0, "search": 0, "edit": 0, "first": a.get("at"), "last": a.get("at")})
            h[op] += 1
            h["last"] = a.get("at") or h["last"]
    os.makedirs(os.path.join(root, ".modfence"), exist_ok=True)
    with open(os.path.join(root, HISTORY), "w", encoding="utf-8", newline="\n") as f:
        json.dump(hist, f)


def history(root):
    """{path: {read, search, edit, first, last}} folded from older tool calls."""
    try:
        with open(os.path.join(root, HISTORY), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def acts(root, since=0.0):
    """The recorded tool calls, oldest first, from epoch `since` on."""
    out = []
    try:
        with open(os.path.join(root, ACTS), encoding="utf-8") as f:
            for row in f:
                try:
                    a = json.loads(row)
                    a["t"] = datetime.fromisoformat(a["at"]).timestamp()
                except (ValueError, KeyError, TypeError):
                    continue
                if a["t"] >= since:
                    out.append(a)
    except OSError:
        pass
    return out


def hook(raw):
    try:
        ev = json.loads(raw or "{}")
        root, line = record(ev)
        if root:
            append(root, line)
    except Exception:  # noqa: BLE001 - a diary line is never worth an error in the agent's session
        pass
    return 0
