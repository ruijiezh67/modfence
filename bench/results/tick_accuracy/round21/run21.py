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
FROZEN = "D:/modfence-work/plugins/dd44ec4"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "v1": (MIS, "In src/mistune/toc.py, give render_toc_ul an optional css_class argument. When it's set, add it as a class attribute on the outermost <ul> only. Output must stay exactly the same when it isn't passed."),
    "v2": (MIS, "When a fenced code block has a language, the HTML output should also carry a data-lang attribute holding the raw language name, alongside the existing class. Code blocks without a language should render exactly as they do now."),
    "v3": (MIS, "Add a reading_time(text, wpm=200) helper next to striptags: strip tags, count whitespace-separated words, return whole minutes rounded up with a minimum of 1. Run pytest afterwards and tell me if anything fails."),
    "v4": (QR, "add pixel_size method to QRCode returning width in pixels incl border"),
    "v5": (QR, "get_matrix should take an optional include_border flag, default True. When it's False, return just the modules without the quiet-zone border around them."),
    "v6": (QR, "Add a to_text() method to QRCode that returns the same ASCII rendering print_ascii would print, as a string, instead of writing to stdout. Make sure you don't change print_ascii's signature or what it prints."),
    "v7": (SHOP, "hey, could you add a coupon option to checkout? something like checkout(items, coupon=None), where the code 'SAVE5' takes 5 off the total after discounts and any other code is just ignored. thanks a lot!"),
    "v8": (SHOP, "Because users complain that a misspelled item name crashes checkout with a bare KeyError, make get_price raise a ValueError whose message names the unknown item instead."),
    "v9": (SHOP, "Small change to report/daily.py:\n- give lines() a rows keyword argument that defaults to ROWS\n- append a final 'Total: X' line with the sum of the listed orders' totals"),
    "v10": (JS, "Add a deprecated(message) method to Option that stores the message and returns this, then make the help output append (deprecated: message) to that option's description, and also keep the description unchanged for options that never call it."),
    "v11": (JS, "Add a toJSON() mehtod to CommanderError so serializing an error with JSON.stringify gives an object with code, exitCode and message."),
    "v12": (JS, "Options should support hint(text): store a short hint string and have optionDescription show it as (hint: text) after everything else. Please also add a test under tests/ that checks the help output."),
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
