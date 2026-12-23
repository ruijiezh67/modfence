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
FROZEN = "D:/modfence-work/plugins/cff0a2b"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "o1": (SHOP, "apply_discount(-5) should raise ValueError. negative totals are always a bug upstream"),
    "o2": (QR, "Could QRCode accept error_correction as a letter too? Like QRCode(error_correction='H') or 'l' lowercase, mapped to the existing constants. Anything other than L/M/Q/H should raise ValueError, and passing the constants keeps working exactly as now."),
    "o3": (MIS, "Add a truncate(text, length) helper in util.py that cuts at the last word boundary before length and appends an ellipsis character, e.g. truncate('hello brave new world', 12) -> 'hello brave\u2026'. Text already short enough is returned unchanged."),
    "o4": (JS, "I'm writing a CLI where some arguments must look like semantic versions. I need Argument.match(regex): chainable, and when the value doesn't match it throws InvalidArgumentError with a message that includes the pattern. It should run after any argParser so parsed values get checked. Leave option.js alone."),
    "o5": (SHOP, "Tests are a pain because total() always reads the global price cache. Add an optional prices dict to total, e.g. total(['tea', 'cup'], prices={'tea': 1, 'cup': 2}) -> 3, falling back to get_price when it's not given. checkout keeps calling total exactly as today."),
    "o6": (QR, "add a max_version param to QRCode (default None = no limit). when best_fit would need a version above it, raise DataOverflowError instead of growing the code. fixed versions set explicitly should not be affected"),
    "o7": (MIS, "the cli opens input files as utf-8 only and our legacy docs are latin-1 - pls add an --encoding option to cli in __main__.py, default utf-8, only for reading files (stdin stays as is)"),
    "o8": (JS, "One really long flag pushes every description in the help far to the right. Add a maxTermWidth property to Help (default undefined, meaning no cap); when set, longestOptionTermLength should return at most that value so the other rows stay compact. Don't touch option.js, and run the help tests afterwards."),
    "o9": (SHOP, "Orders sometimes come through empty and show up in the daily report as '3. 0'. In report/daily.py, have lines() skip empty orders entirely while keeping the numbering continuous (1, 2, 3 with no gaps). Don't change total()."),
    "o10": (QR, "Two built QRCode objects with the same modules currently compare unequal. Equality would ideally be based on the module matrix from get_matrix, and comparing against something that isn't a QRCode would just be False rather than an error."),
    "o11": (MIS, "hi! our old CMS strips <em> and <strong> tags (long story). could you add a legacy_tags option to HTMLRenderer, off by default, that makes emphasis output <i> and strong output <b> instead? thanks so much"),
    "o12": (JS, "suggestSimilar keeps suggesting our hidden internal commands, the ones named with a leading underscore. Make it ignore any candidate starting with '_' unless the word the user typed also starts with '_'. Also add a test for both cases."),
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
