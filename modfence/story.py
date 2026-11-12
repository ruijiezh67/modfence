"""What the agent did in a project, as one story the Agent page tells in the agent's voice.

The hooks append to <project>/.modfence/log.jsonl: a session starting, the person's task, the fence picked for it, the
agent's last words when it stops, and an edit the person undid. A soft fence's crossings are in crossed.jsonl (written
by scope_guard, which also runs on its own) and the questions are the .mod intents. events() merges the three, oldest
first. Stdlib only: every hook imports this.
"""
import json, os, time
from datetime import datetime

LOG = os.path.join(".modfence", "log.jsonl")
CROSSED = os.path.join(".modfence", "crossed.jsonl")
NOTICES = os.path.join(".modfence", "notices.jsonl")  # for the agent: what the person did on the page, said once
ORDER = ("start", "task", "fence", "ask", "answer", "cross", "stop")
KEEP = 400  # ponytail: the page shows the last 400 events; the file is trimmed past 2x that


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _append(root, rel, obj):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    gi = os.path.join(os.path.dirname(path), ".gitignore")
    if not os.path.exists(gi):  # modfence's state stays out of git
        with open(gi, "w", newline="\n") as f:
            f.write("*\n")
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _lines(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8") as f:
            out = []
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:  # a line cut by a crash: skip it, keep the rest
                    pass
            return out
    except OSError:
        return []


def add(root, kind, session=None, **fields):
    """One event in the story. Never raises: a hook must not fail on its diary."""
    try:
        _append(root, LOG, {"at": now(), "kind": kind, "session": session or "", **fields})
        rows = _lines(root, LOG)
        if len(rows) > 2 * KEEP:
            tmp = os.path.join(root, LOG + ".tmp")
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows[-KEEP:])
            os.replace(tmp, os.path.join(root, LOG))
    except OSError:
        pass


def notify(root, text):
    """A sentence for the agent, handed over once by the next hook that can speak to it."""
    try:
        _append(root, NOTICES, {"at": now(), "text": text})
    except OSError:
        pass


def take_notices(root):
    """The notices not yet handed over, as one text, and forget them; None when there are none."""
    path = os.path.join(root, NOTICES)
    rows = _lines(root, NOTICES)
    if not rows:
        return None
    try:
        os.remove(path)
    except OSError:
        return None  # another hook took them first
    return "\n".join("modfence: " + r["text"] for r in rows if r.get("text"))


def _epoch(iso):
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except ValueError:
        return 0.0


def events(root):
    """The story, oldest first: [{"at": epoch seconds, "kind": ..., ...}]. Kinds: start, task, fence, ask (the intent),
    answer, cross (n: its line in crossed.jsonl, undone), stop (words: the agent's last message)."""
    out = []
    for r in _lines(root, LOG):
        if r.get("kind") != "undo":
            out.append({**r, "at": _epoch(r.get("at"))})
    undone = {r.get("n") for r in _lines(root, LOG) if r.get("kind") == "undo"}
    for n, c in enumerate(_lines(root, CROSSED)):
        out.append({"at": _epoch(c.get("at")), "kind": "cross", "n": n, "path": c.get("path"), "undone": n in undone,
                    "can_undo": "existed" in c and n not in undone})
    d = os.path.join(root, ".mod", "intents")
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not f.endswith(".mod"):
            continue
        p = os.path.join(d, f)
        try:
            with open(p, encoding="utf-8") as fh:
                i = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(i, dict):
            continue
        c = i.get("choice") if isinstance(i.get("choice"), dict) else None
        asked = _epoch(i.get("asked_at") or i.get("waiting_at")) or (_epoch(c["at"]) - 1 if c and c.get("at") else os.path.getmtime(p))
        out.append({"at": asked, "kind": "ask", "id": f[:-4], "intent": i})
        if i.get("status") == "answered" and c:
            out.append({"at": _epoch(c.get("at")) or os.path.getmtime(p), "kind": "answer", "id": f[:-4], "choice": c,
                        "text": answer_text(i)})
    # the three sources keep time to the second: within one second, the order things happen in
    out.sort(key=lambda e: (int(e["at"]), ORDER.index(e["kind"]) if e["kind"] in ORDER else len(ORDER), e["at"]))
    return out[-KEEP:]


def answer_text(i):
    """The person's answer in their own voice, short."""
    c = i.get("choice") or {}
    if c.get("kind") in ("own", "chat"):
        return str(c.get("text") or "")
    cands = i.get("candidates") or []
    k = c.get("index")
    name = c.get("name") or (cands[k].get("name") if isinstance(k, int) and 0 <= k < len(cands) and isinstance(cands[k], dict) else "")
    changed = {**(c.get("differs") or {})}
    for s in i.get("settings") or []:
        if isinstance(s, dict) and s.get("edited"):
            changed[s.get("key")] = s.get("value")
    return str(name or "") + ("" if not changed else " (" + ", ".join(f"{k}={v}" for k, v in changed.items()) + ")")


def undo(root, n):
    """Put back the file a crossing changed, as it was before the agent's first edit to it; from then on the fence holds
    that file hard, and the agent is told. Returns the path."""
    rows = _lines(root, CROSSED)
    if not isinstance(n, int) or not 0 <= n < len(rows) or "existed" not in rows[n]:
        raise ValueError("nothing to undo there")
    if any(r.get("kind") == "undo" and r.get("n") == n for r in _lines(root, LOG)):
        raise ValueError("already undone")
    c, rel = rows[n], rows[n]["path"]
    full = os.path.join(root, rel)
    if c["existed"]:
        with open(os.path.join(root, ".modfence", "undo", f"{n}.bak"), "rb") as f:
            data = f.read()
        with open(full, "wb") as f:
            f.write(data)
    elif os.path.exists(full):
        os.remove(full)
    add(root, "undo", n=n, path=rel)
    fence = os.path.join(root, ".modfence", "fence.json")
    try:
        with open(fence, encoding="utf-8") as f:
            fj = json.load(f)
        fj["locked"] = sorted(set(fj.get("locked", [])) | {rel})
        with open(fence, "w", encoding="utf-8", newline="\n") as f:
            json.dump(fj, f, indent=2)
    except (OSError, ValueError):
        pass
    notify(root, f"the user undid your edit to {rel} on the modfence page; the file is back as it was before you "
                 "changed it. Do not edit it again. If the task cannot be done without it, stop and tell the user why "
                 "in one line.")
    return rel


def snapshot(root, rel, n):
    """Before a crossing's edit: keep the file as it is, so the person can undo the crossing. {"existed": bool}."""
    full = os.path.join(root, rel)
    if not os.path.isfile(full):
        return {"existed": False}
    d = os.path.join(root, ".modfence", "undo")
    os.makedirs(d, exist_ok=True)
    with open(full, "rb") as src, open(os.path.join(d, f"{n}.bak"), "wb") as dst:
        dst.write(src.read())
    return {"existed": True}


WORKING_FOR = 900  # s: with no word from the hooks for this long, the agent is not shown as at work


def state(evs, active, now=None):
    """What the agent is doing, for the page's one line of status: "asking" (it waits for the person now), "asked"
    (it stopped waiting, the question is still open), "working", or "stopped"."""
    now = now or time.time()
    last = evs[-1] if evs else None
    ask = next((e for e in reversed(evs) if e["kind"] == "ask"), None)
    if ask and ask["intent"].get("status") != "answered" and now - ask["at"] < 1800:
        i = ask["intent"]
        left = (i.get("wait_s") or 0) - (now - _epoch(i.get("waiting_at"))) if i.get("status") == "waiting" else 0
        return "asking" if left > 0 else "asked"
    if last and last["kind"] != "stop" and active and now - last["at"] < WORKING_FOR:
        return "working"
    return "stopped"
