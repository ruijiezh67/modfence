"""modfence's local web server: the graph API, module-scoped runs with live events, and the static UI.

Binds to 127.0.0.1 only. Requests must carry a localhost Host header, and state-changing requests must come
from the page itself (X-Modfence header), so another website cannot drive your Claude Code through it.
"""
import atexit, json, os, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import analyze, brief, docs, handoff, mind, mod, modules, purpose, receipt, roles, runner, scope_guard, skills, story

ACTIVE_FOR = 1800  # s: a session that reported within this is shown as active
WORK_EVERY, WORK_IDLE = 3, 30  # s between looks at git for the map: while an agent works there, and while none does

WEB = os.environ.get("MODFENCE_WEB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")  # a pinned copy while pages are being reworked
# two pages: the agent (what it does, what it asks) opens first; the map is the project. Old addresses still land.
PAGES = {"/": "agent.html", "": "agent.html", "/mod.html": "agent.html", "/map": "map.html", "/index.html": "map.html"}
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


class App:
    def __init__(self, projects, claude_bin=None):
        self.projects = [os.path.abspath(p) for p in projects]
        self.claude = claude_bin or runner.find_claude()
        self.jobs, self.active, self.lock = {}, {}, threading.Lock()
        self.hands = {}  # project root -> its open hand-off, found again after a reload
        self.sessions = {}  # project root -> the agent session working there now: {session, event, since, at}
        self.work = {}  # project root -> (time slot, files changed against HEAD), for the map's poll

    def add(self, path, fresh=True):
        """The index of a project folder, added if new (one server, one port, any number of projects). fresh=False:
        an agent session reported it, so its fence (set by that session's task) stays."""
        path = os.path.abspath(path)
        if path not in self.projects:
            if not os.path.isdir(path) or not analyze.walk(path):
                raise ValueError(f"no Python files in {path}")
            if fresh:
                scope_guard.disarm(path)  # as at start: no fence left over from a server that was killed
            self.projects.append(path)
            threading.Thread(target=analyze.analyze, args=(path,), daemon=True).start()
        return self.projects.index(path)

    def project(self, q):
        i = int((q.get("p") or ["0"])[0])
        if not 0 <= i < len(self.projects):
            raise LookupError("no such project")
        return self.projects[i]


def make_handler(app, port):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet
            pass

        # ----- helpers -----
        def send_json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Modfence", "1")  # hooks look for this: another program may hold the port first
            self.end_headers()
            self.wfile.write(body)

        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def guard(self, write=False):
            if self.headers.get("Host") not in allowed_hosts:
                self.send_json({"error": "bad host"}, 403)
                return False
            if write and self.headers.get("X-Modfence") != "1":
                self.send_json({"error": "missing X-Modfence header"}, 403)
                return False
            return True

        # ----- GET -----
        def do_GET(self):
            if not self.guard():
                return
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path == "/api/projects":  # a folder deleted since (a test's temp project) is not offered
                    return self.send_json({"projects": [{"i": i, "name": os.path.basename(p), "path": p}
                                                        for i, p in enumerate(app.projects) if os.path.isdir(p)],
                                           "claude": app.claude or None})
                if u.path == "/api/story":  # the Agent page: what the agent did here, in order, and who works where now
                    root, now = app.project(q), time.time()
                    mods = modules.load(root) or []
                    evs = story.events(root)
                    for e in evs:
                        if e["kind"] == "cross":
                            e["module"] = modules.owner(mods, e["path"] or "")
                    s = app.sessions.get(root) or {}
                    others = [{"i": app.projects.index(r), "name": os.path.basename(r), "state": story.state(story.events(r), True, now)}
                              for r, x in app.sessions.items() if r != root and r in app.projects and os.path.isdir(r) and now - x["at"] < ACTIVE_FOR]
                    return self.send_json({"name": os.path.basename(root), "events": evs, "others": others,
                                           "ready": mod.has_project(root),  # its parts are saved: the hooks act here
                                           "state": story.state(evs, bool(s) and now - s["at"] < ACTIVE_FOR, now),
                                           "active": bool(s) and now - s["at"] < ACTIVE_FOR, "since": s.get("since"), "seen": s.get("at")})
                if u.path == "/api/overview":  # every project: is an agent working, waiting or stopped there, on what
                    now, out = time.time(), []
                    for i, r in enumerate(app.projects):
                        if not os.path.isdir(r):
                            continue
                        evs, s = story.events(r), app.sessions.get(r) or {}
                        task = next((e for e in reversed(evs) if e["kind"] == "task"), None)
                        out.append({"i": i, "name": os.path.basename(r), "ready": mod.has_project(r),
                                    "state": story.state(evs, bool(s) and now - s["at"] < ACTIVE_FOR, now) if evs else "idle",
                                    "task": (task or {}).get("text", "")[:120], "last": evs[-1]["at"] if evs else None})
                    return self.send_json({"projects": out})
                if u.path == "/api/needs":  # who needs you now, across projects and conversations, by fixed rules
                    now, rows = time.time(), []
                    for i, r in enumerate(app.projects):
                        if os.path.isdir(r) and mod.has_project(r):
                            s = app.sessions.get(r) or {}
                            m = mind.build(r, now, bool(s) and now - s["at"] < ACTIVE_FOR)
                            rows += [{**x, "i": i, "name": os.path.basename(r)} for x in mind.needs(r, m, now) if x["session"]]
                    return self.send_json({"needs": mind.order(rows, now)})
                if u.path == "/api/mind":  # the Agent page's mind map of the current task, by fixed rules (golden rule 8)
                    root, now = app.project(q), time.time()
                    s = app.sessions.get(root) or {}
                    return self.send_json({"name": os.path.basename(root), "ready": mod.has_project(root),
                                           **mind.build(root, now, bool(s) and now - s["at"] < ACTIVE_FOR)})
                if u.path == "/api/work":  # the map: where the agent may edit, what it changed, where it crossed
                    root = app.project(q)
                    f = scope_guard._read_json(os.path.join(root, scope_guard.FENCE_FILE)) or {}
                    s = app.sessions.get(root)
                    live = bool(s) and time.time() - s["at"] < ACTIVE_FOR
                    key = time.time() // (WORK_EVERY if live else WORK_IDLE)  # nobody at work: git is asked rarely
                    if app.work.get(root, (None,))[0] != key:
                        try:
                            app.work[root] = (key, receipt.changed_paths(root))
                        except RuntimeError:  # not a git work tree
                            app.work[root] = (key, [])
                    changed = app.work[root][1]
                    mods = modules.load(root) or []
                    by = {m["name"]: m for m in mods}
                    may = [p for x in f.get("files", []) for p in (by.get(x[8:], {}).get("paths", []) if x.startswith("@module:") else [x])]
                    evs = [e for e in story.events(root) if e["kind"] == "cross"]
                    return self.send_json({"may": may, "label": f.get("label", ""), "by": f.get("by"), "task": f.get("task", ""),
                                           "pending": bool(f.get("pending")),  # given from the map, not yet pasted into Claude Code
                                           "changed": changed, "crossed": [{"path": e["path"], "undone": e["undone"]} for e in evs]})
                if u.path == "/api/activity":  # which projects an agent session works in now, newest first
                    now = time.time()
                    rows = [{"i": app.projects.index(r), "name": os.path.basename(r), **s, "active": now - s["at"] < ACTIVE_FOR}
                            for r, s in app.sessions.items() if r in app.projects]
                    return self.send_json({"sessions": sorted(rows, key=lambda x: -x["since"])})
                if u.path == "/api/graph":
                    root = app.project(q)
                    g = analyze.analyze(root)
                    # ponytail: module summaries are not keyed by content; they are refreshed when the module is described again
                    g["ai_purposes"] = {k: v.get("text", "") for k, v in purpose.load(root).get("modules", {}).items()}
                    return self.send_json(g)
                if u.path == "/api/roles":
                    root = app.project(q)
                    return self.send_json(roles.view(root, analyze.analyze(root)))
                if u.path == "/api/handoff":  # the map as text for any agent (golden rule 7)
                    root = app.project(q)
                    text = handoff.build(root, analyze.analyze(root))
                    return self.send_json({"text": text, "tokens": len(text) // 4})
                if u.path == "/api/hand/active":
                    job = app.hands.get(app.project(q))
                    return self.send_json(hand_info(job) if job and not job.done else {})
                if u.path == "/api/hand/status":  # what the user's agent changed so far
                    job = app.jobs.get((q.get("job") or [""])[0])
                    if not isinstance(job, runner.Handoff):
                        return self.send_json({"error": "no such hand-off"}, 404)
                    changed = job.changed()
                    split = set(job.graph.get("split", ()))
                    return self.send_json({"changed": changed, "done": job.done, "scope": job.scope,
                                           "asks": scope_guard.pending_asks(job.root, job.scope, job.answered),
                                           "owners": {p: modules.owner(modules.load(job.root), p) for p in scope_guard.pending_asks(job.root, job.scope, job.answered)},
                                           "modules": sorted({analyze.module_of(p, split) for p in changed if p.endswith(".py")})})
                if u.path == "/api/mod":  # the .mod page: the project (modules, confirmed settings) and the intents
                    root = app.project(q)
                    return self.send_json({"project": mod.load_project(root), "intents": mod.intents(root)[:40]})
                if u.path == "/api/fence":  # the fence agents in this project have now (set by the task, the map or the terminal)
                    root = app.project(q)
                    f = scope_guard._read_json(os.path.join(root, scope_guard.FENCE_FILE))
                    asks = scope_guard.pending_asks(root, f["files"], f.get("refused", ())) if f else []
                    mods = modules.load(root) or []
                    return self.send_json({"fence": f, "asks": asks, "owners": {a: modules.owner(mods, a) for a in asks},
                                           "crossed": sorted(set(scope_guard.crossed(root))) if f else []})
                if u.path == "/api/fleet":  # golden rule 5: every agent's worktree, reviewed by module on the map
                    root = app.project(q)
                    try:
                        if q.get("count"):
                            return self.send_json({"count": len(receipt.worktrees(root))})
                        return self.send_json({"agents": receipt.fleet_list(root)})
                    except RuntimeError:
                        return self.send_json({"count": 0, "agents": []})
                if u.path == "/api/brief":  # one box's brief: what it uses and what others use from it
                    root, scope = app.project(q), [s for s in (q.get("scope") or [""])[0].split("+") if s]
                    g = analyze.analyze(root)
                    text = "\n".join(x for x in (brief.LEGEND[brief.DEFAULT], brief.brief(g, scope)) if x)
                    return self.send_json({"text": text, "tokens": len(text) // 4})
                if u.path == "/api/docs":
                    root = app.project(q)
                    return self.send_json(docs.view(root, (roles.load_store(root) or {}).get("files", {})))
                if u.path == "/api/docs/read":
                    root, path = app.project(q), (q.get("path") or [""])[0]
                    with open(docs.safe_doc(root, path), encoding="utf-8", errors="replace") as f:
                        return self.send_json({"path": path, "text": f.read()})
                if u.path == "/api/skills":  # slow on a cold cache: one search per library
                    root = app.project(q)
                    return self.send_json(skills.view(root, analyze.analyze(root), bool((q.get("refresh") or [""])[0])))
                if u.path == "/api/versions":
                    return self.send_json({"versions": runner.versions(app.project(q))})
                if u.path == "/api/module":
                    root = app.project(q)
                    return self.send_json(purpose.module_view(root, analyze.analyze(root), (q.get("m") or [""])[0]))
                if u.path == "/api/file":
                    return self.file(app.project(q), (q.get("path") or [""])[0])
                if u.path == "/api/history":
                    scope = [s for s in (q.get("scope") or [""])[0].split("+") if s]
                    return self.send_json({"runs": runner.load_history(app.project(q), scope)})
                if u.path == "/api/diff":
                    return self.send_json({"diff": runner.run_diff(app.project(q), (q.get("run") or [""])[0],
                                                                   (q.get("path") or [""])[0])})
                if u.path == "/api/events":
                    return self.events((q.get("job") or [""])[0], int((q.get("from") or ["0"])[0]))
                return self.static(u.path)
            except LookupError as e:
                return self.send_json({"error": str(e)}, 404)
            except Exception as e:
                return self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)

        def static(self, path):
            rel = PAGES.get(path, path.lstrip("/"))
            full = os.path.realpath(os.path.join(WEB, rel))
            if os.path.commonpath([full, os.path.realpath(WEB)]) != os.path.realpath(WEB) or not os.path.isfile(full):
                return self.send_json({"error": "not found"}, 404)
            data = analyze.read_bytes(full)
            self.send_response(200)
            self.send_header("Content-Type", TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def file(self, root, rel):
            full = os.path.realpath(os.path.join(root, rel))
            if os.path.commonpath([full, os.path.realpath(root)]) != os.path.realpath(root) or not os.path.isfile(full):
                return self.send_json({"error": "not found"}, 404)
            return self.send_json({"path": rel, "text": analyze.read_text(full)})

        def events(self, job_id, start):
            job = app.jobs.get(job_id)
            if not job:
                return self.send_json({"error": "no such job"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                i = start
                while True:
                    evs, done = job.wait_events(i)
                    for ev in evs:
                        self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8"))
                    i += len(evs)
                    if not evs:
                        self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
                    if done and i >= len(job.events):
                        return
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return

        # ----- POST -----
        def do_POST(self):
            if not self.guard(write=True):
                return
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                b = self.body()
                if u.path == "/api/ask":
                    return self.ask(app.project(q), b)
                if u.path == "/api/cancel":
                    job = app.jobs.get(b.get("job"))
                    if job:
                        job.cancel()
                    return self.send_json({"ok": bool(job)})
                if u.path.startswith("/api/roles/"):
                    return self.roles(app.project(q), u.path.rsplit("/", 1)[1], b)
                if u.path == "/api/tests":
                    ok, summary, out = runner.run_tests(app.project(q))
                    return self.send_json({"ok": ok, "summary": summary, "output": out})
                if u.path == "/api/revert":
                    with app.lock:
                        running = app.active.get(app.project(q))
                        if running and not running.done:
                            return self.send_json({"error": "wait for the current run to finish"}, 409)
                    reverted, skipped = runner.revert_run(app.project(q), b.get("run") or "", b.get("paths") or None)
                    scope_guard.disarm(app.project(q))  # the run was discarded
                    return self.send_json({"reverted": reverted, "skipped": skipped})
                if u.path == "/api/steer":  # the person acts on the map while the agent works: told before its next step
                    from . import steer
                    try:
                        return self.send_json({"say": steer.apply(app.project(q), str(b.get("kind") or ""), b.get("module"),
                                                                   b.get("text") or "", b.get("steps"), b.get("session") or None)})
                    except ValueError as e:
                        return self.send_json({"error": str(e)}, 400)
                if u.path == "/api/undo":  # the person undoes an edit the agent made outside its fence
                    try:
                        root = app.project(q)
                        if isinstance(b.get("ns"), list):  # a module's edits outside the place, all at once
                            return self.send_json({"paths": [story.undo(root, n) for n in b["ns"]]})
                        return self.send_json({"path": story.undo(root, b.get("n"))})
                    except (ValueError, OSError) as e:
                        return self.send_json({"error": str(e)}, 400)
                if u.path == "/api/dispatch":  # a task given from the map: a soft fence on the boxes picked, and the words to paste
                    root = app.project(q)
                    files = sorted({x for x in b.get("files") or [] if isinstance(x, str) and x})
                    if not files:
                        return self.send_json({"error": "pick a box on the map first"}, 400)
                    label = str(b.get("label") or ", ".join(files))[:120]
                    old = scope_guard._read_json(os.path.join(root, scope_guard.FENCE_FILE)) or {}
                    locked = [p for p in old.get("locked", []) if not scope_guard.allowed(p, root, files)]  # picked here: open again
                    scope_guard.arm(root, files, False, label, hook=False, extra={"by": "map", "pending": True, "locked": locked})
                    return self.send_json({"line": str(b.get("task") or "").strip(), "label": label})
                if u.path == "/api/activity":  # a hook: an agent session started or is working in this project
                    root = os.path.abspath(str(b.get("root") or ""))
                    known = {os.path.normcase(p): p for p in app.projects}
                    if os.path.normcase(root) not in known:  # only the projects the person opened; other sessions stay off the page
                        return self.send_json({"ignored": True})
                    root = known[os.path.normcase(root)]
                    i = app.projects.index(root)
                    old, sid = app.sessions.get(root), str(b.get("session") or "")
                    now = time.time()
                    app.sessions[root] = {"session": sid, "event": str(b.get("event") or ""), "at": now,
                                          "since": old["since"] if old and old["session"] == sid else now}
                    return self.send_json({"i": i})
                if u.path == "/api/projects/add":  # another folder on the same server: the picker, or a second `modfence`
                    try:
                        return self.send_json({"i": app.add(str(b.get("path") or "").strip().strip('"'))})
                    except ValueError as e:
                        return self.send_json({"error": str(e)}, 400)
                if u.path == "/api/hand":  # the default: the user's own agent does the work, fenced
                    root, prompt = app.project(q), (b.get("prompt") or "").strip()  # the task is typed in the agent
                    scope = [s for s in b.get("scope") or [] if isinstance(s, str) and s]
                    if not scope:
                        return self.send_json({"error": "need a box"}, 400)
                    old = app.hands.get(root)
                    if old is not None and not old.done:  # one fence at a time: a second would orphan the first
                        return self.send_json({"error": f"Your agent is still fenced to {old.label}: review its changes first."}, 409)
                    job = runner.Handoff(root, scope, prompt, analyze.analyze(root), app.claude, seal=not b.get("unsealed")).start()
                    job.label = str(b.get("label") or ", ".join(job.scope))
                    app.jobs[job.id] = app.hands[root] = job  # one open hand-off per project, found again after a reload
                    scope_guard.arm(root, job.scope, job.sealed, job.label)
                    return self.send_json(hand_info(job))
                if u.path == "/api/hand/answer":  # golden rule 4: the user's agent hit the fence; the user decides
                    job, paths = app.jobs.get(b.get("job")), [p for p in b.get("paths") or [] if isinstance(p, str) and p]
                    if not isinstance(job, runner.Handoff) or job.done or not paths:
                        return self.send_json({"error": "no open hand-off or nothing answered"}, 404)
                    job.answered |= set(paths)
                    if b.get("ok"):
                        job.scope = sorted(set(job.scope) | set(paths))
                        job.editable = sorted(set(job.editable) | set(paths))
                        scope_guard.arm(job.root, job.scope, job.sealed, job.label)
                    return self.send_json({"scope": job.scope})
                if u.path == "/api/hand/finish":
                    job = app.jobs.get(b.get("job"))
                    if not isinstance(job, runner.Handoff):
                        return self.send_json({"error": "no such hand-off"}, 404)
                    job.finish()
                    scope_guard.disarm(job.root)
                    return self.send_json({"ok": True})
                if u.path == "/api/approve":  # golden rule 4: the user widened the fence; the same conversation goes on
                    old, paths = app.jobs.get(b.get("job")), [p for p in b.get("paths") or [] if isinstance(p, str) and p]
                    if not old or not paths:
                        return self.send_json({"error": "no such run or nothing approved"}, 404)
                    note = b.get("note") or ""
                    return self.ask(app.project(q), {
                        "prompt": f"The user approved edits to {', '.join(paths)}.{' ' + note if note else ''} Continue the task: {old.prompt}",
                        "scope": sorted(set(old.scope) | set(paths)), "phase": old.phase, "unsealed": not old.sealed,
                        "resume": runner.load_sessions(old.root).get(runner.scope_key(old.scope))})
                if u.path in ("/api/docs/save", "/api/docs/choose", "/api/docs/lesson"):  # the project's own files
                    root, path = app.project(q), str(b.get("path") or "")
                    full = docs.safe_doc(root, path)
                    if u.path == "/api/docs/save":
                        os.makedirs(os.path.dirname(full), exist_ok=True)
                        with open(full, "w", encoding="utf-8", newline="\n") as f:
                            f.write(str(b.get("text") or ""))
                    elif u.path == "/api/docs/choose":
                        docs.choose(root, path, str(b.get("box") or ""), bool(b.get("on")))
                    else:
                        docs.add_lesson(root, path, str(b.get("text") or ""))
                    return self.send_json({"ok": True})
                if u.path == "/api/mod/answer":  # the person's reading and setting changes; a waiting agent goes on
                    try:
                        mod.answer(app.project(q), str(b.get("id") or ""), b.get("choice") or {}, b.get("edits") or {}, b.get("q"))
                    except ValueError as e:
                        return self.send_json({"error": str(e)}, 400)
                    return self.send_json({"ok": True})
                if u.path == "/api/mod/project":  # modules and confirmed settings, edited on the page (no MODULES.md)
                    root = app.project(q)
                    p = mod.load_project(root) or {"modules": None, "settings": []}
                    if isinstance(b.get("modules"), list):
                        p["modules"] = [{"name": str(m.get("name") or "").strip(), "purpose": str(m.get("purpose") or "").strip(),
                                         "paths": [str(x).strip() for x in m.get("paths") or [] if str(x).strip()]}
                                        for m in b["modules"] if str(m.get("name") or "").strip()]
                    if isinstance(b.get("forget"), str):
                        p["settings"] = [s for s in p.get("settings") or [] if s.get("key") != b["forget"]]
                    mod.save_project(root, p)
                    return self.send_json({"ok": True, "project": mod.load_project(root)})
                if u.path == "/api/fence/set":  # the person switches the task's fence, allows a module it blocked, or refuses
                    root = app.project(q)
                    f = scope_guard._read_json(os.path.join(root, scope_guard.FENCE_FILE))
                    if f is None:
                        return self.send_json({"error": "no fence is set"}, 404)
                    scope = [x for x in b.get("scope") or f["files"] if isinstance(x, str) and x]
                    keep = {k: v for k, v in f.items() if k not in ("files", "sealed", "label", "made_settings")}  # the same task goes on
                    keep["refused"] = sorted(set(f.get("refused", [])) | {x for x in b.get("refuse") or [] if isinstance(x, str)})
                    names = [x[8:] for x in scope if x.startswith("@module:")]
                    label = (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)) or f.get("label", "")
                    scope_guard.arm(root, scope, bool(f.get("sealed")), label, hook=False, extra=keep)
                    return self.send_json({"ok": True, "scope": scope})
                if u.path == "/api/fence/clear":
                    with app.lock:
                        running = app.active.get(app.project(q))
                        if running and not running.done:  # stays set: changing settings now would show as a run change
                            return self.send_json({"error": "wait for the current run to finish"}, 409)
                        hand = app.hands.get(app.project(q))
                        if hand and not hand.done:  # your agent is still working: closing the panel must not lift its fence
                            return self.send_json({"error": "review the hand-off first"}, 409)
                    scope_guard.disarm(app.project(q))
                    return self.send_json({"ok": True})
                if u.path == "/api/describe":
                    root, m = app.project(q), b.get("module") or ""
                    graph = analyze.analyze(root)
                    try:
                        cost = purpose.describe(root, graph, m, app.claude)
                    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                        return self.send_json(dict(purpose.module_view(root, graph, m), error=str(e)))
                    return self.send_json(dict(purpose.module_view(root, graph, m), cost_usd=cost))
                if u.path == "/api/skills/install":  # into this project's .claude/skills only, on the user's click
                    root = app.project(q)
                    try:
                        written = skills.install(root, b.get("source"), b.get("skill"), bool(b.get("replace")))
                    except FileExistsError as e:
                        return self.send_json({"error": str(e)}, 409)
                    except ValueError as e:
                        return self.send_json({"error": str(e)}, 400)
                    except OSError as e:  # network
                        return self.send_json({"error": f"{type(e).__name__}: {e}"}, 502)
                    return self.send_json({"written": written, "installed": skills.installed(root)})
                if u.path == "/api/forget":
                    runner.forget(app.project(q), [s for s in b.get("scope") or [] if s])
                    return self.send_json({"ok": True})
                return self.send_json({"error": "not found"}, 404)
            except LookupError as e:
                return self.send_json({"error": str(e)}, 404)
            except Exception as e:
                return self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)

        def roles(self, root, action, b):
            graph = analyze.analyze(root)
            try:
                if action == "propose":
                    with app.lock:  # ponytail: one proposal at a time across projects
                        roles.propose_and_store(root, graph, app.claude)
                elif action == "rename":
                    roles.rename(root, b.get("id"), b.get("name"))
                elif action == "move":
                    if b.get("path") not in graph["files"]:
                        raise LookupError("no such file")
                    roles.move(root, b.get("path"), b.get("id"))
                elif action == "add":
                    roles.add_role(root, b.get("name"), b.get("purpose", ""))
                elif action == "confirm":
                    roles.confirm(root)
                elif action == "areas":
                    with app.lock:  # one model call at a time
                        roles.propose_and_store(root, graph, app.claude)  # functions and their roles, together
                elif action == "area_rename":
                    roles.rename_area(root, b.get("id"), b.get("name"))
                elif action == "area_move":
                    roles.move_role(root, b.get("role"), b.get("id"))
                elif action == "save_modules":  # golden rule 1: the map's modules become the project's MODULES.md
                    store = roles.load_store(root)
                    if not store or not store.get("areas"):  # a small project: its boxes are its modules
                        mods = modules.from_graph(graph)
                        if not mods:
                            raise LookupError("no modules on the map yet")
                        modules.save(root, mods)
                        return self.send_json(roles.view(root, graph))
                else:
                    raise LookupError("no such action")
                if action == "save_modules" or (action in ("area_rename", "area_move") and modules.load(root) is not None):
                    modules.save(root, modules.from_store(roles.load_store(root), roles.code_files(graph)))
            except ValueError as e:  # a name that cannot be used: say why, change nothing
                return self.send_json({"error": str(e)}, 400)
            return self.send_json(roles.view(root, graph))

        def ask(self, root, b):
            prompt = (b.get("prompt") or "").strip()
            scope = [s for s in b.get("scope") or [] if isinstance(s, str) and s]
            graph = analyze.analyze(root)
            # a scope entry is a module, a file (a role is fenced as its files) or "file::function"
            known = {m["id"] for m in graph["modules"]} | set(graph["files"])
            if not prompt or not scope or not {s.split("::")[0] for s in scope} <= known:
                return self.send_json({"error": "need a prompt and a scope of known modules"}, 400)
            with app.lock:
                running = app.active.get(root)
                if running and not running.done:
                    return self.send_json({"error": "a run is already in progress in this project", "job": running.id}, 409)
                job = runner.Job(root, scope, prompt, graph, app.claude, read_only=bool(b.get("read_only")), phase=b.get("phase"),
                                 seal=not b.get("unsealed"), resume=b.get("resume"))
                app.jobs[job.id] = job
                app.active[root] = job
            if not job.read_only or job.phase == "plan":  # Explain fences nothing
                try:  # also fence agents the user starts by hand, until the fence is cleared (before start: not a run change)
                    scope_guard.arm(root, job.scope, job.sealed, ", ".join(job.scope))
                except (OSError, ValueError) as e:
                    job.emit("status", text=f"The fence is not set for other agents: {e}")
            job.start()
            return self.send_json({"job": job.id})

    return H


def hand_info(job):
    text = job.prompt_text()
    path, line = job.agent_file()
    return {"job": job.id, "prompt": job.prompt, "scope": job.scope, "label": job.label, "text": text,
            "tokens": len(text) // 4, "at": job.started, "file": path, "line": line}


def in_vscode():
    return os.environ.get("TERM_PROGRAM") == "vscode"  # VS Code's terminal: its own browser opens the link


def join_running(port, projects, open_browser=True):
    """When a modfence already serves this port, hand it the projects and open the first one there: one server,
    one port. True if it did."""
    import urllib.request
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(base + "/api/projects", timeout=1) as r:
            if "projects" not in json.loads(r.read()):
                return False
    except (OSError, ValueError):
        return False
    first = None
    for p in projects:
        req = urllib.request.Request(base + "/api/projects/add", json.dumps({"path": p}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Modfence": "1"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                i = json.loads(r.read())["i"]
        except (OSError, ValueError, KeyError) as e:
            print(f"modfence: could not add {p}: {e}", file=sys.stderr)
            continue
        first = i if first is None else first
    url = f"{base}/#p={first or 0}"
    print(f"modfence: already running; added to it: {url}", flush=True)
    if open_browser and not in_vscode():
        import webbrowser
        webbrowser.open(url)
    return True


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second server bind a port the first still holds, and requests then land on
    # either: one modfence per port, so a stale one cannot answer for a new one.
    allow_reuse_address = os.name != "nt"

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return  # the browser closed a tab or an event stream: not an error worth a traceback
        super().handle_error(request, client_address)


def serve(projects, port=8765, claude_bin=None, open_browser=True):
    app = App(projects, claude_bin)
    # No fence outlives the server: cleared on exit, and on start too, for a server that was killed (a closed
    # terminal skips atexit) and would otherwise leave every agent in the project fenced with no UI to lift it.
    for p in app.projects:
        scope_guard.disarm(p)
    atexit.register(lambda: [scope_guard.disarm(p) for p in app.projects])
    httpd, wanted = None, port
    for port in range(wanted, wanted + 20):  # a port still held by another modfence: take the next one
        try:
            httpd = QuietServer(("127.0.0.1", port), make_handler(app, port))
            break
        except OSError:
            continue
    if httpd is None:
        raise SystemExit(f"modfence: ports {wanted} to {wanted + 19} are all in use; pass --port")
    url = f"http://127.0.0.1:{port}/"
    try:  # hooks read the port here instead of probing (mod.page_port); the newest page wins
        with open(mod.page_file(), "w", encoding="utf-8") as f:
            f.write(str(port))
    except OSError:
        pass

    def forget(mine=str(port)):
        try:
            with open(mod.page_file(), encoding="utf-8") as f:
                if f.read().strip() == mine:
                    os.remove(mod.page_file())
        except OSError:
            pass
    atexit.register(forget)
    print(f"modfence: {url}" + (f"  (port {wanted} is in use, maybe by another modfence)" if port != wanted else ""), flush=True)
    for i, p in enumerate(app.projects):
        print(f"  [{i}] {p}", flush=True)
    print(f"  claude: {app.claude or 'NOT FOUND (set CLAUDE_BIN)'}", flush=True)
    def warm():  # parse and hash every project once, so the first graph and the first run start fast
        for p in app.projects:
            try:
                roles.view(p, analyze.analyze(p))  # the slowest first load: every file's strings for runtime links
                analyze.snapshot(p)
            except Exception:  # a project that cannot be read shows its error when opened
                pass
    threading.Thread(target=warm, daemon=True).start()
    if open_browser and not in_vscode():
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    elif in_vscode():
        print("  Ctrl+click the link to open it, or Ctrl+Shift+P > Simple Browser: Show and paste it.", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return app
