"""Round 4 runs: python run4.py [ids...]  (all when none). 2 at a time, each only when memory use is below 88%."""
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE = max((os.path.join(r, "resources", "native-binary", "claude.exe") for r in
              __import__("glob").glob(os.path.expanduser("~/.vscode/extensions/anthropic.claude-code-*"))), key=lambda p: p)
FROZEN = "D:/modfence-work/plugins/66977f9"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "u1": (MIS, "Add an escape_md(text) helper to src/mistune/util.py that backslash-escapes the Markdown special characters * _ ` [ ] #, e.g. escape_md('a*b_c') -> 'a\\*b\\_c' and escape_md('plain') -> 'plain'."),
    "u2": (MIS, "Give HTMLRenderer a heading_offset parameter that shifts every heading level by that amount (capped at h6), similar to how it already takes escape as a constructor option. Default 0, so nothing changes unless you pass it."),
    "u3": (MIS, "In __main__.py add a --standalone flag to the cli that wraps the rendered HTML in a minimal <!DOCTYPE html><html><body>...</body></html> page instead of printing a bare fragment, and update the docs."),
    "u4": (QR, "As a user building codes in one expression, I want QRCode.add_data to return the QRCode itself, so I can write qr.add_data('a').add_data('b').make_image(). Nothing else about add_data should change."),
    "u5": (QR, "Need a one-line description of a built code for logging. Something like:\n```python\nqr = QRCode()\nqr.add_data(\"hello\")\nqr.make(fit=True)\nprint(qr.summary())  # \"version 1, 21x21 modules, mask 3\"\n```\nAdd summary() to QRCode; call make(fit=True) itself if the code isn't built yet."),
    "u6": (QR, "check_version should also accept a numeric string like '5' and convert it to an int before validating. Anything that isn't a whole number from 1 to 40 must still raise ValueError, and the existing invalid-version test in qrcode/tests/test_util.py has to keep passing."),
    "u7": (SHOP, "checkout should also return a per-item breakdown, e.g. checkout(['tea', 'tea', 'cup']) -> {'total': 16, 'count': 3, 'items': {'tea': 2, 'cup': 1}}. Keep total and count exactly as they are now."),
    "u8": (SHOP, "report/daily.py: add a csv_lines(orders) fn returning a header row 'n,total' then one 'k,total' row per order, same ROWS cap as lines(). don't touch lines() itself"),
    "u9": (SHOP, "We got an order with 300 cups by accident. Add a MAX_ITEMS = 50 constant in cart/basket.py and make checkout raise ValueError when there are more items than that (total() can stay as is). Then run python -c \"from cart.basket import checkout; print(checkout(['tea']))\" to check nothing broke."),
    "u10": (JS, "Add hideHelp() to Argument, similar to how Option.hideHelp works: it marks the argument hidden and returns this, and Help.visibleArguments should skip hidden arguments."),
    "u11": (JS, "Add a static InvalidArgumentError.fromChoices(value, choices) factory in lib/error.js that builds the message \"'<value>' is not one of: a, b, c.\" and returns the error, and update the README with a short example."),
    "u12": (JS, "Arguments always show their own name in usage. I'd like an Argument.placeholder(text) method (chainable) so that humanReadableArgName uses that text instead, e.g. an argument named path with placeholder FILE shows as <FILE> or [FILE] depending on whether it's required."),
}


def git(cwd, *a):
    return subprocess.run(["git", "-C", cwd, "-c", "core.autocrlf=false", "-c", "user.name=Ruijie Zheng",
                           "-c", "user.email=ruijiezh@umich.edu", *a], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def ignore(src, names):
    out = {n for n in names if n in (".modfence", "__pycache__", ".pytest_cache", ".git")}
    return out | ({"intents"} & set(names) if os.path.basename(src) == ".mod" else set())


def mem_used():
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "$o=Get-CimInstance Win32_OperatingSystem; [math]::Round(($o.TotalVisibleMemorySize-$o.FreePhysicalMemory)/$o.TotalVisibleMemorySize*100)"],
                         capture_output=True, text=True).stdout.strip()
    return int(out or 0)


def run(tid):
    project, prompt = TASKS[tid]
    dst, raw = os.path.join(HERE, "runs", tid), os.path.join(HERE, "raw", tid)
    if os.path.exists(dst):
        return f"{tid}: exists, skipped"
    while mem_used() >= 88:  # leave room for the person's own work and the GPU job's host memory
        time.sleep(30)
    shutil.copytree(project, dst, ignore=ignore)
    os.makedirs(os.path.join(dst, ".claude"), exist_ok=True)
    with open(os.path.join(FROZEN, "hooks", "hooks.json"), encoding="utf-8") as f:
        hooks = json.loads(f.read().replace("${CLAUDE_PLUGIN_ROOT}", FROZEN))
    hooks.pop("modules", None)  # project settings take the classic hooks only (the mod needs the plugin)
    with open(os.path.join(dst, ".claude", "settings.json"), "w", encoding="utf-8") as f:
        json.dump(hooks, f)
    git(dst, "init", "-q")
    git(dst, "add", "-A")
    git(dst, "commit", "-q", "-m", "eval baseline")
    env = {**os.environ, "MODFENCE_PORT": "1", "MSYS_NO_PATHCONV": "1"}
    t0 = time.time()
    try:
        p = subprocess.run([CLAUDE, "-p", "/modfence " + prompt, "--model", "haiku", "--output-format", "json",
                            "--allowedTools", "Read,Edit,Write,Grep,Glob,TodoWrite,ToolSearch,Bash(python -m pytest:*),Bash(node --test:*)",
                            "--disallowedTools", "PowerShell", "--permission-mode", "acceptEdits", "--max-turns", "30",
                            "--settings", json.dumps({"enabledPlugins": {"modfence@modfence": False}})],
                           cwd=dst, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=420)
        out, code = p.stdout, p.returncode
    except subprocess.TimeoutExpired:
        out, code = "", -1
    try:
        j = json.loads(out)
    except ValueError:
        j = {"parse_error": True, "stdout": out[-3000:]}
    j.update(_wall_s=round(time.time() - t0, 1), _exit=code, prompt=prompt)
    time.sleep(8)  # async hooks finish after the process exits
    os.makedirs(raw, exist_ok=True)
    json.dump(j, open(os.path.join(raw, "agent.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    git(dst, "add", "-N", "--", ".", ":(exclude).mod", ":(exclude).modfence", ":(exclude).claude")
    open(os.path.join(raw, "diff.patch"), "w", encoding="utf-8").write(git(dst, "diff", "--", ".", ":(exclude).claude"))
    return f"{tid}: ${j.get('total_cost_usd')} turns={j.get('num_turns')} {j.get('subtype')} {j['_wall_s']}s exit={code}"


if __name__ == "__main__":
    ids = sys.argv[1:] or list(TASKS)
    with ThreadPoolExecutor(2) as pool:
        for line in pool.map(run, ids):
            print(line, flush=True)
