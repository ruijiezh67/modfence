"""Entry point for the Claude Code plugin's hooks and commands: runs modfence from the plugin's own folder, so the
plugin needs no pip install (golden rule 7).

The same hooks may also be set in a project's .claude/settings.json; Claude Code then runs both copies with the same
event. The first copy to claim the event runs it and the other exits silently, so each event is recorded once."""
import io, os, sys, time

try:
    from _sha1 import sha1  # hashlib loads OpenSSL (about 25 ms): too slow for a hook on every tool call
except ImportError:
    from hashlib import sha1

HOOKS = ("guard", "nudge", "act", "ping", "--hook", "--stop", "session-hook")


def tmp():
    """tempfile.gettempdir() without importing tempfile (about 100 ms with shutil, lzma and bz2): the same variables in
    the same order, falling back to tempfile when none names a folder."""
    for k in ("TMPDIR", "TEMP", "TMP"):
        v = os.environ.get(k)
        if v and os.path.isdir(v):
            return os.path.abspath(v)
    import tempfile
    return tempfile.gettempdir()


def claimed_elsewhere(raw):
    d = os.path.join(tmp(), "modfence-hooks")
    os.makedirs(d, exist_ok=True)
    key = sha1((" ".join(sys.argv[1:]) + "\0" + raw).encode("utf-8", "replace")).hexdigest()
    try:
        os.close(os.open(os.path.join(d, key), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        return True
    if os.urandom(1)[0] < 5:  # ponytail: an occasional sweep (about 1 in 50) keeps the folder small; time_ns() is a
        # multiple of 100 on Windows, so it cannot pick 1 in 50
        for f in os.listdir(d):
            try:
                if time.time() - os.path.getmtime(os.path.join(d, f)) > 600:
                    os.remove(os.path.join(d, f))
            except OSError:
                pass
    return False


def strings(raw, key):
    """Every JSON string value under this key, read without importing json (about 65 ms with re and enum). A match
    inside a nested object only adds a candidate, so the caller can only err towards the slow, exact path."""
    import _json
    k, i = '"%s"' % key, 0
    while (i := raw.find(k, i)) >= 0:
        j = i + len(k)
        while raw[j:j + 1] in (" ", "\t", "\r", "\n", ":"):
            j += 1
        if raw[j:j + 1] == '"':
            try:
                yield _json.scanstring(raw, j + 1)[0]
            except ValueError:
                pass
        i = j


def followed(raw):
    """Is this session or its project followed (/modfence)? Checked without importing modfence or json: it runs on every
    tool call."""
    sessions = os.path.join(tmp(), "modfence-sessions")
    for sid in strings(raw, "session_id"):
        if sid and os.path.exists(os.path.join(sessions, sha1(sid.encode()).hexdigest() + ".on")):
            return True
    for d in list(strings(raw, "cwd")) or [os.getcwd()]:
        d = os.path.abspath(d or os.getcwd())
        while True:
            if os.path.exists(os.path.join(d, ".modfence", "on")):
                return True
            up = os.path.dirname(d)
            if up == d:
                break
            d = up
    return False

def untouched(raw):
    """Before an edit: is no modfence state anywhere above the file or the session (no .modfence, .mod or MODULES.md,
    and no worktree whose main checkout might have them)? Then the guard has nothing to keep, ask or deny. Unreadable
    input is never untouched: the guard denies it."""
    if not raw.lstrip().startswith("{"):
        return False
    starts = [os.path.dirname(p) for k in ("file_path", "notebook_path") for p in strings(raw, k) if os.path.isabs(p)]
    for d in starts + (list(strings(raw, "cwd")) or [os.getcwd()]):
        d = os.path.abspath(d)
        while True:
            if any(os.path.exists(os.path.join(d, n)) for n in (".modfence", ".mod", "MODULES.md")) or os.path.isfile(os.path.join(d, ".git")):
                return False
            up = os.path.dirname(d)
            if up == d:
                break
            d = up
    return True


def quiet(raw):
    """A prompt or a stop where modfence has nothing to do: no /modfence and no path in the person's words, no modfence
    state above the session's folder, the session attached to no project and no page up (a page lists projects a
    task may name). Then the prompt and stop hooks leave before importing the core (about 0.25 s)."""
    words = " ".join(strings(raw, "prompt")).lower()
    if "modfence" in words or ":\\" in words or ":/" in words or " /" in " " + words:
        return False
    sid = next(strings(raw, "session_id"), "")
    if sid and os.path.exists(os.path.join(tmp(), "modfence-sessions", sha1(sid.encode()).hexdigest())):
        return False
    if os.path.exists(os.path.join(tmp(), "modfence-page.port")):
        return False
    return untouched(raw.replace('"file_path"', '"_file_path"').replace('"notebook_path"', '"_notebook_path"'))


if any(a in HOOKS for a in sys.argv[1:]) and not sys.stdin.isatty():
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")  # Claude Code sends UTF-8; Windows would read it as GBK
    if sys.argv[1:2] == ["nudge"] and not followed(raw):  # before every tool call: leave at once where nobody follows
        sys.exit(0)
    if sys.argv[1:2] == ["guard"] and untouched(raw):  # before every edit: leave at once where modfence never was
        sys.exit(0)
    if sys.argv[1:3] in (["jit", "--hook"], ["receipt", "--stop"]) and quiet(raw):  # every prompt and stop: likewise
        sys.exit(0)
    if raw.strip():
        try:
            if claimed_elsewhere(raw):
                sys.exit(0)
        except OSError:
            pass
    sys.stdin = io.StringIO(raw)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modfence.__main__ import main  # noqa: E402

sys.exit(main())
