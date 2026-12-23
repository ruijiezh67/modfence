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
FROZEN = "D:/modfence-work/plugins/5d614b5"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "l1": (SHOP, "add has_price(item) -> bool in storage/cache.py"),
    "l2": (JS, "We pass structured config on the command line like --filter '{\"env\":\"prod\"}'. Could Option get a json() method, chainable, that parses the value with JSON.parse and throws InvalidArgumentError (with the parse error's message) when it's not valid JSON? Nothing else in option.js should change."),
    "l3": (MIS, "Our accessibility checker flags every image with an empty alt. When an image has no alt text, HTMLRenderer should fall back to the file name without extension, e.g. ![](img/team-photo.png) -> alt=\"team-photo\". Images that already have alt text stay as they are. Please add a test too."),
    "l4": (QR, "add version_for_size(size) to util.py: modules per side -> version, e.g. 21 -> 1, 25 -> 2, 177 -> 40. anything that isn't a valid size raises ValueError"),
    "l5": (SHOP, "Finance wants the average price per item for each basket. Add average_item_price(items) in cart/basket.py; it uses the raw prices (before discount), returns 0 for an empty list, and should not change total() or checkout()."),
    "l6": (MIS, "When headings carry an id (for example after add_toc_hook runs), RSTRenderer.heading should emit an RST label line like '.. _the-id:' followed by a blank line before the heading itself, so other documents can link to it. Headings without an id render as today. Don't touch the HTML renderer."),
    "l7": (JS, "help output looks ragged when some options have a short flag and some don't. pls make optionTerm pad long-only options w/ 4 spaces so their --long flags line up under the ones that have '-x, '. only help.js"),
    "l8": (QR, "rs_blocks gets called with the same (version, error_correction) pair over and over when generating many codes. Cache its results with functools.lru_cache (or an equivalent dict), making sure callers still get the same values and can't corrupt the cache by mutating what's returned. Then run the qrcode tests."),
    "l9": (SHOP, "Can lines() take an optional date and, when given, start with a header line 'Sales for 2026-01-05' before the numbered rows? Without a date the output stays exactly as it is now. (Date is just a string, no parsing needed.)"),
    "l10": (JS, "Add date() to Option. It should be chainable. Make it parse the value as an ISO date (YYYY-MM-DD) into a Date object, and have it throw InvalidArgumentError for anything else, including impossible dates like 2026-02-30."),
    "l11": (MIS, "I'm building a link checker on top of mistune and need all link targets from a document. Add extract_links(text) to __init__.py that parses the markdown to tokens (no HTML rendering) and returns every link and image URL in document order. Leave markdown() and create_markdown() as they are."),
    "l12": (QR, "1. Add get_data() to QRCode returning all the data added so far as one bytes object, in the order add_data was called.\n2. Strings get encoded as UTF-8.\n3. Return b'' after clear()."),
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
