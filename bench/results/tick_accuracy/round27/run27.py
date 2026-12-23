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
FROZEN = "D:/modfence-work/plugins/e3edc1c"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "q1": (SHOP, "checkout([]) should raise ValueError, not return zero"),
    "q2": (JS, "We set env vars for almost every option and the names always follow the flag. Add autoEnv(prefix) to Option: chainable, it derives the env name from the long flag and calls env() with it, e.g. --dry-run with prefix 'APP' -> APP_DRY_RUN. Options with no long flag should throw a clear error."),
    "q3": (MIS, "HTML comments from the markdown source end up in our rendered pages (some contain editor notes nobody should see). Could HTMLRenderer take a drop_comments flag, off by default, that removes <!-- ... --> from both block and inline raw HTML? everything else in the raw HTML should pass through untouched."),
    "q4": (QR, "pls make add_data accept a list/tuple of strings too, each one added as its own chunk, same as calling add_data once per item. single strings/bytes work like now"),
    "q5": (SHOP, "TTL in storage/cache.py is defined but nothing uses it. Add is_fresh(timestamp, now) there that returns True when the entry is younger than TTL seconds, e.g. is_fresh(1000, 1500) -> True, is_fresh(1000, 1700) -> False. Don't change get_price."),
    "q6": (MIS, "Our docs live under /docs/ but the markdown uses relative links like guide.md. Add a base_url option to HTMLRenderer; when set, relative link and image URLs get resolved against it with urljoin, absolute URLs and #anchors stay as they are. Then run pytest."),
    "q7": (JS, "Add a static isCommanderError(err) helper to CommanderError. It returns true for CommanderError and its subclasses like InvalidArgumentError. Make it return false for plain Errors, null and undefined."),
    "q8": (QR, "1. Add a mode_name(mode) function to util.py that turns a mode constant into a readable name ('NUMBER', 'ALPHA_NUM', '8BIT', 'KANJI').\n2. Raise ValueError for anything else.\n3. Add a small test next to the other util tests."),
    "q9": (MIS, "render_toc_ul: could it take ordered=False, and emit <ol> instead of <ul> at every level when True? default output must not change."),
    "q10": (SHOP, "As a shop manager I want to see the biggest orders of the day first. Add top_orders(orders, n=3) in report/daily.py that returns the n largest order totals in descending order (fewer if there are fewer orders). Leave lines() and ROWS alone."),
    "q11": (QR, "For a sticker layout tool I need to know where the three big corner squares are. A finder_positions() method on a built QRCode would return the (row, col) of the top-left module of each finder pattern, border not included, building the code first with make(fit=True) if needed."),
    "q12": (JS, "when a custom argParser throws InvalidArgumentError we lose the offending input. give InvalidArgumentError an optional second constructor arg, value, stored on err.value - also keep it fully backwards compatible, one-arg calls behave exactly like today (just error.js, no other files)"),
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
