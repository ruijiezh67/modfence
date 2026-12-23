"""Canary: does modfence still work inside the Claude Code installed today?

Claude Code changes every week, and the unit tests cannot see it: a new tag before the person's words, a renamed hook
field or a changed event order breaks modfence silently. This runs one real, tiny task (Haiku, about $0.01) on a copy
of the demo shop with this checkout's hooks, then checks each link of the chain from the files modfence wrote.

    python bench/canary.py --claude <path to claude> [--project examples/... or a demo folder] [--keep]

Exit 0 when every check passes. Run it after each Claude Code update.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK = "Add a function clear(items) to cart/basket.py that returns an empty list"
SHOP = {  # the toy shop, written here so the canary needs nothing else
    "cart/__init__.py": "", "pricing/__init__.py": "",
    "cart/basket.py": 'from pricing.discount import apply_discount\n\n\ndef total(items):\n    return apply_discount(len(items))\n',
    "pricing/discount.py": "RATE = 0.10\n\n\ndef apply_discount(amount):\n    return amount * (1 - RATE)\n",
    ".mod/project.mod": json.dumps({"mod": 1, "kind": "project", "modules": [
        {"name": "cart", "purpose": "What a customer is about to buy.", "paths": ["cart"]},
        {"name": "pricing", "purpose": "Discount rules.", "paths": ["pricing"]}]}),
}


def hooks():
    """This checkout's plugin hooks as project settings (exec form, like the plugin's own hooks.json)."""
    with open(os.path.join(HERE, "hooks", "hooks.json"), encoding="utf-8") as f:
        text = f.read().replace("${CLAUDE_PLUGIN_ROOT}", HERE.replace("\\", "/"))
    return json.loads(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--claude", required=True)
    ap.add_argument("--keep", action="store_true", help="keep the copy for a look")
    ap.add_argument("--as-plugin", action="store_true",
                    help="load this checkout as the plugin (classic hooks and the mod), as an installed modfence runs")
    a = ap.parse_args()
    d = tempfile.mkdtemp(prefix="modfence-canary-")
    for rel, text in SHOP.items():
        os.makedirs(os.path.dirname(os.path.join(d, rel)) or d, exist_ok=True)
        with open(os.path.join(d, rel), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    if not a.as_plugin:  # the classic hooks as project settings; --as-plugin loads the whole plugin instead
        os.makedirs(os.path.join(d, ".claude"), exist_ok=True)
        with open(os.path.join(d, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump(hooks(), f)
    debug = os.path.join(d, "debug.txt")
    git = lambda *x: subprocess.run(["git", "-C", d, "-c", "user.name=canary", "-c", "user.email=c@c", *x], capture_output=True)
    git("init", "-q"), git("add", "-A"), git("commit", "-qm", "base")
    version = subprocess.run([a.claude, "--version"], capture_output=True, text=True).stdout.strip()
    env = {**os.environ, "MODFENCE_PORT": "1"}
    p = subprocess.run([a.claude, "-p", "/modfence " + TASK, "--model", "haiku", "--output-format", "json",
                        "--allowedTools", "Read,Edit,Write,Grep,Glob,TodoWrite,ToolSearch", "--disallowedTools", "Bash,PowerShell",
                        "--permission-mode", "acceptEdits", "--max-turns", "15",
                        "--settings", json.dumps({"enabledPlugins": {"modfence@modfence": False}}),
                        *(["--plugin-dir", HERE, "--debug-file", debug] if a.as_plugin else [])],
                       cwd=d, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300)
    try:
        cost = json.loads(p.stdout).get("total_cost_usd")
    except ValueError:
        cost = None
    import time
    time.sleep(8)  # the recording hooks run in the background after the process exits
    sys.path.insert(0, HERE)
    from modfence import mind
    read = lambda name: [json.loads(l) for l in open(os.path.join(d, ".modfence", name), encoding="utf-8")] \
        if os.path.exists(os.path.join(d, ".modfence", name)) else []
    log, acts = read("log.jsonl"), read("acts.jsonl")
    goals = mind.build(d).get("goals") or []
    asks = [x for g in goals for x in (g.get("objective") or {}).get("asks", [])]
    checks = {
        "agent finished": p.returncode == 0,
        "task recorded and followed (UserPromptSubmit)": any(e.get("kind") == "task" and e.get("on") for e in log),
        "place picked: cart": any(e.get("kind") == "fence" and "cart" in (e.get("modules") or []) for e in log),
        "edit recorded (PostToolUse)": any(x.get("op") == "edit" and "basket" in str(x.get("path")) for x in acts),
        "stop recorded (Stop)": any(e.get("kind") == "stop" for e in log),
        "the ask is ticked by evidence": bool(asks) and all(x["done"] for x in asks),
    }
    sid = next((e.get("session") for e in log if e.get("kind") == "task"), None)
    band = subprocess.run([sys.executable, "-S", os.path.join(HERE, "plugin", "cli.py"), "band", "--session", str(sid), d],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        band = json.loads(band.stdout)
    except ValueError:
        band = None
    checks["the band has nothing to warn about"] = isinstance(band, dict) and band.get("warn") == "" and band.get("overlap") == []
    if a.as_plugin:  # the mod loaded, and none of its hooks failed
        text = open(debug, encoding="utf-8", errors="replace").read() if os.path.exists(debug) else ""
        bad = [l for l in text.splitlines() if "modfence" in l and any(w in l for w in ("skipped", "did not load", "failed", "refused"))]
        checks["mod loaded, no hook skipped or failed"] = ("register.tsx" in text or "modfence" in text) and not bad
        for line in bad[:5]:
            print("  debug: " + line[:200])
    for k, ok in checks.items():
        print(("PASS " if ok else "FAIL ") + k)
    print(f"claude {version or 'N/A'}; cost ${cost if cost is not None else 'N/A'}; copy {d}")
    if not a.keep:  # git's object files are read-only on Windows: clear the flag, then delete
        shutil.rmtree(d, onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
