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
FROZEN = "D:/modfence-work/plugins/d098718"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "w1": (MIS, "Add a nofollow option to HTMLRenderer (we render user comments with it, so spammy links are a real problem) that adds rel=\"nofollow\" to every link it outputs. Default it to off so existing output doesn't change."),
    "w2": (MIS, "Add a lazy_images flag to HTMLRenderer. It should default to False. When it's True, make it add loading=\"lazy\" to every <img> tag, and keep it from touching anything else in the output."),
    "w3": (MIS, "Write a render_toc_md(toc) function in toc.py, next to render_toc_ul, that turns the same toc items into a nested Markdown bullet list of links like [Title](#id). Give it a proper docstring explaining the input format and a short example of the output."),
    "w4": (QR, "1. Add a dark_ratio() method to QRCode that returns the fraction of dark modules, border excluded.\n2. If the matrix hasn't been built yet, call make(fit=True) first.\n3. Round the result to 3 decimal places."),
    "w5": (QR, "It would be handy for QRCode to have an is_empty property. It would be True when no data has been added yet and False after any add_data call. Calling clear() would make it True again."),
    "w6": (QR, "Add a module-level max_data_codewords(version, error_correction) function to qrcode/util.py that sums data_count over the blocks from rs_blocks. Then run only qrcode/tests/test_util.py and show me the result."),
    "w7": (SHOP, "Getting this from the order form:\n  File \"storage/cache.py\", line 9, in get_price\nKeyError: 'Tea '\nCustomers type item names with random capitals and trailing spaces. Fix it so get_price ignores case and surrounding whitespace."),
    "w8": (SHOP, "Why does an order of exactly 100 not get the discount in apply_discount? Also please give apply_discount an optional discount_rate argument that defaults to RATE, so callers can pass a different rate."),
    "w9": (SHOP, "pls add a set_price(item, price) fn in storage/cache.py w/ validation, price must be a positive number else raise ValueError. thx"),
    "w10": (JS, "Make Argument.choices() accept a Set as well as an array. Only change lib/argument.js: don't touch option.js or help.js, and leave the tests alone."),
    "w11": (JS, "Two unrelated things: add an isOptional() method on Argument that returns true when the argument isn't required. And separately, have CommanderError record a timestamp property (Date.now()) when it's constructed."),
    "w12": (JS, "I'm building a CLI for our deploy tooling and people keep missing mandatory flags. I need optionDescription in the help to append (required) for any option marked with makeOptionMandatory, without changing how other options are described."),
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
