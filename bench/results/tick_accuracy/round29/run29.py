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
FROZEN = "D:/modfence-work/plugins/91b6e6e"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "n1": (JS, "Option.split(sep=',') pls, so --tags a,b,c gives ['a','b','c']"),
    "n2": (SHOP, "We're launching a loyalty program. apply_discount should take an optional member flag: members get an extra 5% off on top of the normal rule, applied to every order, e.g. apply_discount(50, member=True) -> 47.5 and apply_discount(200, member=True) -> 171.0. Non-member results must not change, and run a quick python -c check afterwards."),
    "n3": (MIS, "Add a toc_tree(toc) function in toc.py. It takes the flat toc items and nests them by level. Each node should be a dict with 'id', 'title' and 'children'; make it skip levels gracefully, so an h3 directly under an h1 just becomes a child of that h1."),
    "n4": (QR, "add_data_from_file(path) on QRCode that reads the file as bytes and passes them to add_data, plz"),
    "n5": (JS, "Users type --verbose yes, --verbose on or --verbose 0 and expect it to work. Could Option get a boolish() method (chainable) that parses yes/no, on/off, true/false and 1/0, case-insensitively, into a real boolean, throwing InvalidArgumentError for anything else? No changes to help.js please."),
    "n6": (MIS, "Why does block_code output bare <pre><code> with no wrapper? Our syntax-highlighting CSS expects a container. Also please add a code_wrapper_class option to HTMLRenderer: when set, wrap each code block in <div class=\"...\">; when None (default) nothing changes."),
    "n7": (SHOP, "1. In storage/cache.py add get_prices(items) returning a dict of item -> price for every item in the list.\n2. Duplicates appear only once in the result.\n3. Unknown items should fail the same way get_price does today."),
    "n8": (QR, "QRData objects with the same mode and the same data are currently not equal, which makes our dedupe step useless (we compare chunks before adding them). Give QRData __eq__ (and a matching __hash__) based on mode and data."),
    "n9": (JS, "When we log a CommanderError with string concatenation we only get the message. A toString() that gives 'CommanderError [commander.unknownOption]: <message>' (class name, code in brackets, then message) would be much more useful, and it should work for InvalidArgumentError too with its own class name."),
    "n10": (SHOP, "Accounting pastes the daily report into a wiki. Add to_markdown_table(orders) in report/daily.py that returns a Markdown table string with a '| # | Total |' header row, the separator row, and one row per order (respecting ROWS like lines() does). Leave lines() itself untouched and add a test for two orders."),
    "n11": (MIS, "MarkdownRenderer always writes thematic breaks the same way and our style guide wants '---'. Add an hr_marker parameter to MarkdownRenderer, defaulting to whatever it outputs today, and have thematic_break use it. Don't change any other renderer."),
    "n12": (QR, "Tests keep building BitBuffers bit by bit with put_bit. A classmethod BitBuffer.from_bits('1011') that returns a buffer holding those bits (in order) would make them much shorter; any character other than 0 or 1 should raise ValueError. Then run qrcode/tests/test_util.py."),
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
