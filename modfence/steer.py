"""What the person does on the map while the agent works, handed to the agent before its next step.

On the page the person can: say a sentence about a module, open a module ("you may change it too", no question) or
close one ("do not change it", blocked for every conversation in the project), send the agent to a module (drag), give
a new direction, rewrite its steps, or pause it. Each becomes one short notice the `nudge` hook (PreToolUse, every
tool) hands over before the agent's next tool call; a pause holds the agent there and it waits in the background, like
for any question, until the person says how to go on. Nothing reaches the agent unless the person acted (rule 8).
Stdlib only: the hook runs before every tool call.
"""
import json, os, re, time

from . import activity, mod, story

STEER = os.path.join(".modfence", "steer.json")
KINDS = ("note", "allow", "block", "unblock", "goto", "direction", "steps", "pause")
WAITING = re.compile(r"\smod (wait|why)\s")  # the agent waiting for the person: never held by a pause


def load(root):
    try:
        with open(os.path.join(root, STEER), encoding="utf-8") as f:
            s = json.load(f)
        return {"allowed": list(s.get("allowed") or []), "blocked": list(s.get("blocked") or [])}
    except (OSError, ValueError):
        return {"allowed": [], "blocked": []}


def closed(root):
    """Modules closed on the map: this checkout's, and for a git worktree its main checkout's too."""
    main = activity.main_checkout(root)
    return set(load(root)["blocked"]) | (set(load(main)["blocked"]) if main else set())


def _save(root, s):
    os.makedirs(os.path.join(root, ".modfence"), exist_ok=True)
    with open(os.path.join(root, STEER), "w", encoding="utf-8", newline="\n") as f:
        json.dump(s, f, indent=2)


def apply(root, kind, module=None, text="", steps=None, session=None):
    """The person's act from the page; returns the sentence the agent will get (None for a pause, which is a question)."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    text, module = str(text or "").strip()[:500], str(module or "").strip()
    if kind in ("note", "allow", "block", "unblock", "goto") and not module:
        raise ValueError("which module?")
    s = load(root)
    if kind in ("allow", "goto"):
        s["allowed"] = sorted(set(s["allowed"]) | {module})
        s["blocked"] = [m for m in s["blocked"] if m != module]
    elif kind == "block":
        s["blocked"] = sorted(set(s["blocked"]) | {module})
        s["allowed"] = [m for m in s["allowed"] if m != module]
    elif kind == "unblock":
        s["blocked"] = [m for m in s["blocked"] if m != module]
    _save(root, s)
    if kind == "pause":
        iid = time.strftime("pause-%Y%m%d-%H%M%S")
        mod.save_intent(root, iid, {"words": "pause", "by": "modfence", "kind": "pause", "settings": [], "questions": [
            {"id": "q1", "ask": "I paused. How should I go on?", "options": [
                {"name": "Go on as planned", "evidence": "the person's pause"},
                {"name": "Stop here", "evidence": "the person's pause"}]}], **({"session": session} if session else {})})
        story.add(root, "steer", session, act=kind)  # the conversation the person paused; the others go on
        return None
    if kind == "steps":
        steps = [str(x).strip()[:160] for x in steps or [] if str(x).strip()][:12]
        if not steps:
            raise ValueError("no steps")
    say = {"note": f"the user says about {module}: {text}",
           "allow": f"the user lets you change {module} too, without asking.",
           "block": f"the user does not want {module} changed. Leave it as it is.",
           "unblock": f"the user lets you change {module} again (ask first, as before).",
           "goto": f"the user wants you to work in {module} next." + (f" {text}" if text else ""),
           "direction": f"the user changes the direction of this task: {text}. Follow this from now on.",
           "steps": "the user rewrote your steps. Replace your task list with exactly these and follow them in order: "
                    + " ".join(f"{i + 1}. {x}" for i, x in enumerate(steps or []))}[kind]
    if kind in ("note", "direction") and not text:
        raise ValueError("say something")
    story.notify(root, say, session)  # to the conversation whose goal the person acted on
    story.add(root, "steer", None, act=kind, module=module or None, text=text or None, steps=steps if kind == "steps" else None)
    return say


def _pause(root, session=None):
    """The open pause of this conversation. Every tool call asks, so only pauses are looked at: they say whose they are
    (no read of acts.jsonl on this path)."""
    for i in mod.intents(root, 5):
        if (i.get("kind") == "pause" and i.get("status") != "answered" and time.time() - i["mtime"] < mod.OPEN_FOR
                and (session is None or i.get("session") in (None, "", session))):
            return i["id"]
    return None


def nudge(raw):
    """PreToolUse, every tool: hand over what the person did on the page, or hold the agent while it is paused."""
    try:
        ev = json.loads(raw or "{}")
    except ValueError:
        return 0
    sid = ev.get("session_id")
    root = activity.project_of(ev.get("cwd") or os.getcwd()) or activity.attached(sid)
    if not root or not (activity.active(sid) or activity.project_on(root)):
        return 0
    ti = ev.get("tool_input") if isinstance(ev.get("tool_input"), dict) else {}
    waiting = WAITING.search(" " + str(ti.get("command") or "") + " ") or ".mod/intents/" in str(ti.get("file_path") or "").replace(os.sep, "/")
    iid = None if waiting else _pause(root, sid)
    if iid and ev.get("agent_id"):  # a subagent cannot wait in the background for the person: its caller does
        why = ("modfence: the user paused this conversation. Do not wait and do not try another way: end now and tell the "
               "agent that started you, in one line, that the user paused and the question is on the modfence page.")
    elif iid:
        why = (f"modfence: the user paused you. Run `{mod.wait_cmd(root)} {iid}` as a background command (Bash with "
               "run_in_background), say in one line that you paused, and end your turn; when the user says how to go on, "
               "you are told.")
    if iid:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": why}}))
        return 0
    told = None if ev.get("agent_id") else story.take_notices(root, sid)  # a subagent shares the session; the note is its parent's
    if told:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": told}}))
    return 0
