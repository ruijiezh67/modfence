"""Entry point for the Claude Code plugin's hooks and commands: runs modfence from the plugin's own folder, so the
plugin needs no pip install (golden rule 7).

The same hooks may also be set in a project's .claude/settings.json; Claude Code then runs both copies with the same
event. The first copy to claim the event runs it and the other exits silently, so each event is recorded once."""
import hashlib, io, os, random, sys, tempfile, time

HOOKS = ("guard", "nudge", "act", "ping", "--hook", "--stop", "session-hook")


def claimed_elsewhere(raw):
    d = os.path.join(tempfile.gettempdir(), "modfence-hooks")
    os.makedirs(d, exist_ok=True)
    key = hashlib.sha1((" ".join(sys.argv[1:]) + "\0" + raw).encode("utf-8", "replace")).hexdigest()
    try:
        os.close(os.open(os.path.join(d, key), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        return True
    if random.random() < 0.02:  # ponytail: an occasional sweep keeps the folder small
        for f in os.listdir(d):
            try:
                if time.time() - os.path.getmtime(os.path.join(d, f)) > 600:
                    os.remove(os.path.join(d, f))
            except OSError:
                pass
    return False


def followed(raw):
    """Is this session or its project followed (/modfence)? Checked without importing modfence: it runs on every tool call."""
    import json
    try:
        ev = json.loads(raw)
    except ValueError:
        return False
    sid = str(ev.get("session_id") or "")
    if sid and os.path.exists(os.path.join(tempfile.gettempdir(), "modfence-sessions", hashlib.sha1(sid.encode()).hexdigest() + ".on")):
        return True
    d = os.path.abspath(ev.get("cwd") or os.getcwd())
    while True:
        if os.path.exists(os.path.join(d, ".modfence", "on")):
            return True
        up = os.path.dirname(d)
        if up == d:
            return False
        d = up


if any(a in HOOKS for a in sys.argv[1:]) and not sys.stdin.isatty():
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")  # Claude Code sends UTF-8; Windows would read it as GBK
    if raw.strip():
        try:
            if claimed_elsewhere(raw):
                sys.exit(0)
        except OSError:
            pass
    if sys.argv[1:2] == ["nudge"] and not followed(raw):  # before every tool call: leave at once where nobody follows
        sys.exit(0)
    sys.stdin = io.StringIO(raw)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modfence.__main__ import main  # noqa: E402

sys.exit(main())
