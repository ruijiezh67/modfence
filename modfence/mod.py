""".mod: modfence's own files for what an agent must not guess (golden rules 1, 4 and 6). People never read them; the
page (web/agent.html) shows them, and agents read a compact rendering instead of long conversation memory.

    <project>/.mod/project.mod          the modules, settings the person confirmed, remembered facts with their dates
    <project>/.mod/intents/<id>.mod     one per intent: the person's words, 2-3 readings, every setting with its
                                        source (user, default, memory, guess), the scale, a plan slice, the answer

JSON, so the page and any agent read them without a parser of ours. `.mod/` is git-ignored by default (a `*` in
`.mod/.gitignore`); delete that file to share the folder with a team. project.mod replaces MODULES.md, which is read
once, as it was, when a project has no project.mod yet.
"""
import json, os, re, sys, time
from datetime import datetime

DIR = ".mod"
PROJECT = "project.mod"
SOURCES = ("user", "default", "memory", "guess")
WAIT_S = 110  # ponytail: inside Claude Code's default 2-minute Bash timeout and the 5-minute prompt-cache life; waiting costs no tokens
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")


def _dir(root, *parts):
    return os.path.join(root, DIR, *parts)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(root, path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    gi = _dir(root, ".gitignore")
    if not os.path.exists(gi):  # default: stays on this machine; deleting this file shares .mod/ through git
        with open(gi, "w", newline="\n") as f:
            f.write("*\n")
    tmp = f"{path}.{os.getpid()}.tmp"  # two hooks writing one intent at once each write their own
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    for k in range(50):  # the page and a waiting agent never read half a file; Windows refuses while one reads it
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.01 * (k + 1))
    os.replace(tmp, path)


def today():
    return datetime.now().astimezone().date().isoformat()


# ---------- the project ----------
def load_project(root):
    """project.mod, else one built from MODULES.md (not written until something changes), else None."""
    p = _read(_dir(root, PROJECT))
    if p is None and not os.path.isfile(os.path.join(root, "MODULES.md")):
        from .activity import main_checkout
        main = main_checkout(root)  # a worktree without its own map reads its main checkout's (saving writes its own)
        p = _read(_dir(main, PROJECT)) if main else None
    if p is not None:
        p.setdefault("modules", None)
        p.setdefault("settings", [])
        return p
    from . import modules
    legacy = modules.load_markdown(root)
    if legacy is None:
        return None
    return {"mod": 1, "kind": "project", "modules": legacy, "settings": []}


def save_project(root, project):
    project = {"mod": 1, "kind": "project", **project}
    _write(root, _dir(root, PROJECT), project)


def has_project(root):
    from .activity import _has_map, main_checkout
    return _has_map(root) or bool(main_checkout(root) and _has_map(main_checkout(root)))  # a worktree: on its main's map


def confirm(root, settings):
    """Settings the person confirmed become the project's: never asked again until they change."""
    p = load_project(root) or {"modules": None, "settings": []}
    by = {s["key"]: s for s in p["settings"]}
    for s in settings:
        if s.get("value") in (None, ""):  # an agent's blank is not something the person confirmed (seen: epochs=None)
            continue
        by[s["key"]] = {"key": s["key"], "value": s["value"], "source": "user", "at": today()}
    p["settings"] = list(by.values())
    save_project(root, p)


# ---------- intents ----------
def intent_path(root, iid):
    if not ID.match(iid or ""):
        raise ValueError(f"bad intent id: {iid!r}")
    return _dir(root, "intents", iid + ".mod")


def load_intent(root, iid):
    return _read(intent_path(root, iid))


def save_intent(root, iid, intent):
    _write(root, intent_path(root, iid), intent)


def intents(root, newest=None):
    """Every intent (or the `newest` few), newest first, each with its id. Files are sorted by time before any is
    read: hooks ask on every tool call and intents are never deleted."""
    d = _dir(root, "intents")
    files = []
    for f in os.listdir(d) if os.path.isdir(d) else []:
        if f.endswith(".mod"):
            try:
                files.append((os.path.getmtime(os.path.join(d, f)), f))
            except OSError:
                continue
    out = []
    for t, f in sorted(files, reverse=True):
        i = _read(os.path.join(d, f))
        if isinstance(i, dict):
            out.append({**i, "id": f[:-4], "mtime": t})
            if newest and len(out) >= newest:
                break
    return out


def problems(intent):
    """What an agent got wrong in an intent file, in words it can fix; [] when it is usable."""
    if not isinstance(intent, dict):
        return ["not a JSON object"]
    out = []
    if not str(intent.get("words") or "").strip():
        out.append('"words": the user\'s exact words are missing')
    if "questions" in intent:
        qs, seen = intent.get("questions"), set()
        if not isinstance(qs, list) or not 1 <= len(qs) <= 4:
            return out + ['"questions": give 1 to 4 questions']
        for n, q in enumerate(qs):
            if not isinstance(q, dict) or not ID.match(str(q.get("id") or "")) or q.get("id") in seen:
                out.append(f'"questions"[{n}]: needs a unique "id" like "q{n + 1}"')
                continue
            if not set(q.get("after") or []) <= seen:
                out.append(f'"questions"[{n}].after: only ids of questions listed before it')
            seen.add(q["id"])
            opts = q.get("options") or []
            if not 2 <= len(opts) <= 3:
                out.append(f'"questions"[{n}].options: give 2 or 3 distinct readings')
            for i, c in enumerate(opts):
                if not isinstance(c, dict) or not c.get("name") or not c.get("evidence"):
                    out.append(f'"questions"[{n}].options[{i}]: needs "name" and "evidence"')
        cands = []
    else:
        cands = intent.get("candidates") or []
        if not 2 <= len(cands) <= 3:
            out.append('"candidates": give 2 or 3 distinct readings')
    for i, c in enumerate(cands):
        if not isinstance(c, dict) or not c.get("name") or not c.get("evidence"):
            out.append(f'"candidates"[{i}]: needs "name" and "evidence" (a file:line, a diff line or the user\'s words)')
    for i, c in enumerate(cands):
        if isinstance(c, dict) and "scale" in c and not isinstance(c["scale"], dict):
            out.append(f'"candidates"[{i}].scale: an object {{"pick", "runs", "cost", "time"}}, or leave it out')
    if "scale" in intent and not isinstance(intent["scale"], dict):
        out.append('"scale": an object {"pick", "runs", "cost", "time"}')
    for i, s in enumerate(intent.get("settings") or []):
        if not isinstance(s, dict) or "key" not in s or s.get("source") not in SOURCES:
            out.append(f'"settings"[{i}]: needs "key", "value" and "source" (one of {", ".join(SOURCES)})')
        elif s["source"] == "memory" and not s.get("at"):
            out.append(f'"settings"[{i}] ({s["key"]}): a remembered value needs "at", the date it is from')
    return out


def answer(root, iid, choice, edits=None, q=None):
    """The person's answer from the page: choice = {"kind": "pick"|"own", "index"|"text", and optionally "name" and
    "description" (an edited reading), "differs" {key: value} (values of the picked reading the person changed),
    "weights" {index: 1-10}, "deleted" [index]}; edits = {key: value}.
    Picked or edited settings are confirmed for the project."""
    intent = load_intent(root, iid)
    if intent is None:
        raise LookupError(f"no intent {iid}")
    if "questions" in intent:
        return _answer_one(root, iid, intent, choice, edits, q)
    if choice.get("kind") == "pick":
        n = len(intent.get("candidates") or [])
        if not isinstance(choice.get("index"), int) or not 0 <= choice["index"] < n:
            raise ValueError("pick one of the readings")
    elif choice.get("kind") != "own" or not str(choice.get("text") or "").strip():
        raise ValueError("pick a reading or write your own")
    for s in intent.get("settings") or []:
        if s["key"] in (edits or {}):
            s.update(value=edits[s["key"]], source="user", at=today(), edited=True)
    intent.update(status="answered", choice={**choice, "at": datetime.now().astimezone().isoformat(timespec="seconds")})
    save_intent(root, iid, intent)
    confirm(root, [s for s in intent.get("settings") or [] if s.get("edited") or s["source"] in ("guess", "memory")])
    return intent


def _answer_one(root, iid, intent, choice, edits, q):
    """One question of a tree. The intent is answered, and the agent goes on, when the last open question is."""
    ask = next((x for x in frontier(intent) if x.get("id") == q), None)
    if ask is None:
        raise ValueError("answer a question that is open now")
    if choice.get("kind") == "pick":
        if not isinstance(choice.get("index"), int) or not 0 <= choice["index"] < len(ask.get("options") or []):
            raise ValueError("pick one of the readings")
    elif choice.get("kind") != "own" or not str(choice.get("text") or "").strip():
        raise ValueError("pick a reading or write your own")
    at = datetime.now().astimezone().isoformat(timespec="seconds")
    intent.setdefault("choices", {})[q] = {**choice, "at": at}
    for s in intent.get("settings") or []:
        if s["key"] in (edits or {}):
            s.update(value=edits[s["key"]], source="user", at=today(), edited=True)
    if not frontier(intent):
        intent.update(status="answered", choice={"kind": "tree", "at": at})
        confirm(root, [s for s in intent.get("settings") or [] if s.get("edited") or s["source"] in ("guess", "memory")])
    save_intent(root, iid, intent)
    return intent


def safe_reply(intent):
    """reply(), but an agent-written file with an odd shape still gets the person's answer through, never a traceback."""
    try:
        return reply(intent)
    except Exception:  # noqa: BLE001 - the answer matters more than the format
        return "The user answered (raw): " + json.dumps(intent.get("choice"), ensure_ascii=False) + ". Follow it."


def reply(intent):
    """What the waiting agent reads: the reading to follow and the settings to use, nothing else."""
    c = intent["choice"]
    if c.get("kind") == "tree":
        heads, vals, split = [], {}, set()
        for q in questions(intent):
            h, v = _head(q.get("options") or [], intent["choices"][q["id"]], intent.get("scale"))
            heads.append((f'{q["ask"]}: ' if q.get("ask") else "") + h)
            vals.update(v)
            split |= {k for o in q.get("options") or [] if isinstance(o, dict) for k in (o.get("differs") or {})}
        head = "; ".join(heads)
    else:
        head, vals = _head(intent.get("candidates") or [], c, intent.get("scale"), intent.get("settings"))
        split = {k for cand in intent.get("candidates") or [] for k in (cand.get("differs") or {})}  # what the readings disagree on
    rows = [f'{s["key"]}={s["value"]}' + (" (changed by the user)" if s.get("edited") else "") for s in intent.get("settings") or []
            if s["key"] not in vals and (s.get("edited") or s["key"] not in split)]  # said once, never against the answer:
    # an own-words "set epochs to 2" next to "Settings: epochs=10" made an agent set epochs=5
    return head + ". Settings: " + ("; ".join(rows) or "none") + ". Follow exactly this; ask again only if it turns out impossible."


def _head(cands, c, scale=None, settings=()):
    """One answered question in words for the agent, and the values of the picked reading."""
    vals = {}
    if c["kind"] == "pick" and c.get("name"):  # Lam's Edit: the person's wording replaces the agent's, verbatim
        head = f'The user edited a reading; use it verbatim: "{c["name"]}"' + (f' ({c["description"]})' if c.get("description") else "")
    elif c["kind"] == "pick":
        head = f'The user picked: "{cands[c["index"]]["name"]}"'
    else:
        head = f'The user wrote their own goal, use it verbatim: "{c["text"]}"'
    if c["kind"] == "pick":  # the picked reading's own values, so the agent need not recall them
        cand = cands[c["index"]]
        mine = {s["key"] for s in settings or () if s.get("edited")}  # a value the person typed wins
        vals = {k: v for k, v in {**(cand.get("differs") or {}), **(c.get("differs") or {})}.items() if k not in mine}
        if vals:
            head += ". Its values: " + "; ".join(f"{k}={v}" + (" (changed by the user)" if k in (c.get("differs") or {}) else "") for k, v in vals.items())
        sc = cand.get("scale") or scale
        if isinstance(sc, dict) and sc.get("pick"):  # an agent once wrote a reading's scale as "10x smaller"
            head += f'. Scale: {sc["pick"]}' + (f', {sc["runs"]} run' + ("" if str(sc["runs"]) == "1" else "s") if sc.get("runs") is not None else "")
    if c.get("weights"):
        head += ". How much each reading matters to the user (1-10): " + "; ".join(
            f'{cands[int(k)]["name"]}={w}' for k, w in c["weights"].items() if 0 <= int(k) < len(cands))
    if c.get("deleted"):
        head += ". Readings the user deleted as wrong: " + "; ".join(cands[k]["name"] for k in c["deleted"] if 0 <= k < len(cands))
    return head, vals


OPEN_FOR = 1800  # s: an unanswered intent older than this no longer holds the agent back


def owner(root, i, acts=None):
    """The conversation that asked: the intent's own "session" (modfence's questions carry it), else the one whose agent
    wrote its file, from acts.jsonl. None when nobody can tell: then it is everyone's, as before owners."""
    if i.get("session"):
        return i["session"]
    rel = f"{DIR}/intents/{i.get('id')}.mod"
    if acts is None:
        from .activity import acts as read
        acts = read(root, i.get("mtime", 0) - 3600)
    return next((a.get("session") or None for a in reversed(acts) if (a.get("path") == rel and a.get("op") == "edit")
                 or (a.get("op") == "run" and rel in (a.get("files") or []))), None)  # its Write, or a command naming it


def mine(root, session, acts=None, first=None):
    """Intents, newest first, that belong to this conversation (or to nobody known). session None: all of them.
    first: stop after that many. acts.jsonl is read at most once, and only for an intent that does not say whose it is."""
    out = []
    for i in intents(root):
        if session is not None and not i.get("session") and acts is None:
            from .activity import acts as read
            acts = read(root)
        if session is None or owner(root, i, acts) in (None, "", session):
            out.append(i)
            if first and len(out) >= first:
                break
    return out


def open_intent(root, session=None):
    """The newest intent of this conversation still waiting for the person, if younger than OPEN_FOR; else None.
    Another conversation's question never holds this one, and its chat message never answers it."""
    for i in mine(root, session, first=1):
        if i.get("status") != "answered" and time.time() - i["mtime"] < OPEN_FOR:
            return i
    return None


def answer_in_chat(root, text, session=None):
    """The person wrote in the chat while an intent was open: that message is their answer (the agent reads it
    itself). Returns the intent's id, or None when nothing was open."""
    i = open_intent(root, session)
    if i is None:
        return None
    iid = i.pop("id")
    i.pop("mtime", None)
    save_intent(root, iid, {**i, "status": "answered", "delivered": True,
                            "choice": {"kind": "chat", "text": str(text or "")[:500], "at": datetime.now().astimezone().isoformat(timespec="seconds")}})
    return iid


def undelivered(root, session=None):
    """The newest intent's answer if its agent never read it (it stopped waiting, or had no shell to wait with),
    marked as read; else None. Only this conversation's (or nobody's known)."""
    for i in mine(root, session, first=1):
        if i.get("status") == "answered" and not i.get("delivered"):  # it stopped waiting, or never could (no shell)
            iid = i.pop("id")
            i.pop("mtime", None)
            save_intent(root, iid, {**i, "delivered": True})
            return f"modfence: the user answered intent {iid} on the page: " + safe_reply(i)
    return None


def page_file():
    """Where a running page writes its port (server.serve), so hooks need not probe for one: on Windows a port nobody
    holds is found only by a 0.2 s timeout, paid on every prompt."""
    from .activity import _tmp
    return os.path.join(_tmp(), "modfence-page.port")


def page_port():
    """The port the modfence page is served on, or None. MODFENCE_PORT if set; else the port the page wrote, checked;
    no file: no page, at once."""
    env = os.environ.get("MODFENCE_PORT")
    if env:
        ports = [int(env)]
    else:
        try:
            with open(page_file(), encoding="utf-8") as f:
                ports = [int(f.read().strip())]
        except (OSError, ValueError):
            return None
    import urllib.error, urllib.request
    for port in ports:
        try:
            import socket  # here, not on top: mod is imported before every tool call
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
        except OSError:
            return None
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.5) as r:
                headers = r.headers
        except urllib.error.HTTPError as e:  # modfence answers an unknown path with 404, and says it is modfence
            headers = e.headers
        except Exception:  # noqa: BLE001 - not HTTP, or too slow: not ours
            continue
        if headers.get("X-Modfence"):
            return port
    return None


def page_url():
    return f"http://127.0.0.1:{page_port() or 8765}/"


def report(root, session, event):
    """Tell the modfence page an agent session works in this project, so it follows it (it adds the project if new).
    Silent and quick when no page is served: the agent never waits on this."""
    port = page_port()
    if port is None:
        return False
    import urllib.request  # after the port: about 170 ms, for nothing when no page is up
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/activity", json.dumps({"root": root, "session": session or "", "event": event}).encode(),
                                 method="POST", headers={"Content-Type": "application/json", "X-Modfence": "1", "Host": f"127.0.0.1:{port}"})
    try:
        with urllib.request.urlopen(req, timeout=0.3):
            return True
    except Exception:  # noqa: BLE001 - an old page, a slow machine: the agent goes on
        return False


def ping(raw):
    """The async SessionStart/UserPromptSubmit hook: tell the page this session works here. It used to run inside the
    synchronous hooks and cost the agent ~0.4 s per prompt (a port scan plus HTTP); in the background it costs nothing."""
    try:
        ev = json.loads(raw or "{}")
    except ValueError:
        return 0
    from .activity import attached, project_of
    root = project_of(ev.get("cwd") or os.getcwd()) or attached(ev.get("session_id"))
    if root:
        report(root, ev.get("session_id"), "start" if ev.get("hook_event_name") == "SessionStart" else "prompt")
    return 0


def page_up():
    """Is the modfence page being served? Without it nobody can answer there, so waiting is 110 s for nothing."""
    return page_port() is not None


def wait(root, iid, seconds=WAIT_S, poll=1.0):
    """Block until the person answers on the page. (exit code, text for the agent)."""
    intent = load_intent(root, iid)
    if intent is None:
        return 2, f"modfence: no {DIR}/intents/{iid}.mod; write it first."
    bad = problems(intent)
    if bad:
        return 2, "modfence: fix the intent file, then run this again: " + "; ".join(bad)
    up = intent.get("status") == "answered" or page_up()
    if intent.get("status") != "answered":  # the page counts down from here, and says when the agent gave up waiting
        intent.update(status="waiting", waiting_at=datetime.now().astimezone().isoformat(timespec="seconds"), wait_s=seconds if up else 0)
        save_intent(root, iid, intent)
    if not up:  # no page (the usual case now): ask in the agent's own question tool, then write the answer back
        cli = wait_cmd(root).split(" mod wait ")[0]
        return 3, (f"modfence: no page is open, so ask the user now with your own question tool (in Claude Code: "
                   f"AskUserQuestion; with none, in the chat): each open question in {DIR}/intents/{iid}.mod, its ask as "
                   "written and its options' names as the labels in order, none marked recommended. Then write each answer: "
                   f'`{cli} mod answer --project "{os.path.abspath(root).replace(os.sep, "/")}" {iid} <option number, from 0> '
                   "--q <question id>` (or `--text <their words>` for their own words), and go on with what they picked.")
    end = time.time() + seconds
    while True:
        intent = load_intent(root, iid) or intent
        if intent.get("status") == "answered":
            if not intent.get("delivered"):
                intent["delivered"] = True
                save_intent(root, iid, intent)
            return 0, safe_reply(intent)
        if time.time() >= end:
            break
        time.sleep(poll)
    return 3, ("modfence: the user has not answered on the page yet. Stop here and say only, in one line, that the "
               f"readings are waiting at {page_url()}; do not list them or their weights in the chat (the page shows "
               "them, unranked). Their answer comes with their next message.")


# ---------- what an agent reads instead of conversation memory ----------
PROTOCOL = ("modfence: these words leave a value open. If the code and the confirmed settings cannot settle it, do not "
            "guess and change nothing yet: write {dir}/intents/<yyyymmdd-hhmm-slug>.mod as JSON {{\"words\": the user's "
            "exact words, \"questions\": 1-4 [{{\"id\": \"q1\", \"ask\": one short question, \"after\": [ids it depends "
            "on], \"options\": 2-3 distinct readings [{{\"name\": 2-4 words, \"description\": one line, \"evidence\": "
            "file:line or the user's words, \"differs\": {{setting: concrete value}}}}]}}], \"settings\": [{{\"key\", "
            "\"value\", \"source\": user|default|memory|guess}}]}}, then run `{wait} <id>` as a background command (Bash with run_in_background) and do what it prints: with no page open it says to ask in your own question tool and how to write the answer back (no shell: ask in the chat). "
            "English; never mark an option as recommended. If any sensible value would do, "
            "pick one and name it in your reply instead.")


BG_WAIT = 3600  # s: the wait runs in the background, so the agent goes on the moment the person answers on the page


def wait_cmd(root):
    """The command that waits for the person's answer, runnable from any folder (modfence need not be installed)."""
    cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py").replace(os.sep, "/")
    return f'python "{cli}" mod wait --seconds {BG_WAIT} --project "{os.path.abspath(root).replace(os.sep, "/")}"'


def page_projects():
    """The project folders the modfence page serves, or [] when no page is up."""
    port = page_port()
    if port is None:
        return []
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/projects", timeout=0.5) as r:
            return [p["path"] for p in json.loads(r.read()).get("projects") or []]
    except Exception:  # noqa: BLE001 - no list: the task's own paths still count
        return []


def questions(intent):
    """The intent's open decisions as a tree: [{"id", "ask", "options", "after"}]. One question with "candidates" is
    the older shape."""
    qs = intent.get("questions")
    if isinstance(qs, list):
        return [q for q in qs if isinstance(q, dict)]
    return [{"id": "q1", "ask": "", "options": intent.get("candidates") or [], "after": []}]


def frontier(intent):
    """The questions the person can answer now: unanswered, and every question they depend on answered."""
    done = set((intent.get("choices") or {}).keys())
    return [q for q in questions(intent) if q.get("id") not in done and set(q.get("after") or []) <= done]


def context(root, cmd="modfence"):
    """The compact project state for an agent's context: modules by name, confirmed settings, the open intent."""
    p = load_project(root)
    if p is None:
        return ""
    lines = ["This project's parts and settings, as its owner confirmed them (trust them over older memory):"]
    if p.get("modules"):
        lines.append("modules: " + "; ".join(f'{m["name"]} ({m["purpose"]})' if m.get("purpose") else m["name"] for m in p["modules"]))
    if p.get("settings"):
        lines.append("confirmed by the user, do not ask again: " + "; ".join(f'{s["key"]}={s["value"]} ({s.get("at", "")})' for s in p["settings"]))
    for i in intents(root)[:1]:
        if i.get("status") == "answered":
            lines.append(f'last intent {i["id"]}: ' + safe_reply(i))
        elif i.get("status") == "waiting":
            lines.append(f'intent {i["id"]} is waiting for the user to answer; run `{wait_cmd(root)} {i["id"]}` before acting on it.')
    return "\n".join(lines)


def main(argv):
    """modfence mod show | context | wait <id> [--seconds N] | session-hook"""
    from .activity import project_of as project_root  # stdlib only: jit's would pull in the analyzer at session start
    root = os.getcwd()
    if "--project" in argv:  # the agent may run this from outside the project
        k = argv.index("--project")
        root, argv = argv[k + 1], argv[:k] + argv[k + 2:]
    secs = WAIT_S
    if "--seconds" in argv:
        k = argv.index("--seconds")
        secs, argv = float(argv[k + 1]), argv[:k] + argv[k + 2:]
    root = project_root(root) or root
    if argv[:1] == ["why"] and len(argv) > 2:  # the agent's reason, added to modfence's own question, then it waits again
        i = load_intent(root, argv[1])
        if i is None or not i.get("questions"):
            print(f"modfence: no question {argv[1]} here.")
            return 2
        q = i["questions"][0]
        q["ask"] = q["ask"].split(" Why: ")[0] + " Why: " + " ".join(argv[2:])[:300]
        q["options"] = [o for o in q["options"] if not o["name"].startswith("Tell me why")]
        for k in ("choices", "choice", "delivered"):
            i.pop(k, None)
        i["status"] = "open"
        save_intent(root, argv[1], i)
        argv = ["wait", argv[1]]
    if argv[:1] == ["answer"] and len(argv) > 2:  # the person picked option N in Claude Code's own question card (the mod)
        q = "q1"
        if "--q" in argv:  # which question of the intent's tree (default q1)
            k = argv.index("--q")
            q, argv = argv[k + 1], argv[:k] + argv[k + 2:]
        pick = {"kind": "own", "text": " ".join(argv[3:])} if argv[2] == "--text" else {"kind": "pick", "index": int(argv[2])}
        i = answer(root, argv[1], pick, q=q)  # --text: what they typed under "Other"
        print(i.get("status", ""))
        return 0
    if argv[:1] == ["wait"] and len(argv) > 1:
        code, text = wait(root, argv[1], secs)
        print(text)
        return code
    if argv[:1] == ["context"]:
        print(context(root))
        return 0
    if argv[:1] == ["session-hook"]:  # SessionStart, also after compaction: the state comes back from .mod, not a summary
        try:
            ev = {} if sys.stdin is None or sys.stdin.isatty() else json.loads(sys.stdin.read() or "{}")  # by hand: no event
        except ValueError:
            ev = {}
        here = project_root(ev.get("cwd") or os.getcwd())
        if here:
            root = here  # the page learns of this session from the async `ping` hook: no network on the agent's path
            from . import story
            if ev.get("source") in (None, "startup", "clear"):  # a resume or a compaction is the same story going on
                story.add(root, "start", ev.get("session_id"), source=ev.get("source") or "")
        # nothing for the agent here: a session that never says /modfence costs it no tokens
        return 0
    for i in intents(root)[:10]:
        print(f'{i["id"]:32} {i.get("status", "open"):9} {str(i.get("words", ""))[:60]}')
    return 0
