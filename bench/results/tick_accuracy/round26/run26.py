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
FROZEN = "D:/modfence-work/plugins/fe85956"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "r1": (QR, "add matrix_as_ints() to QRCode, 0/1 instead of bools"),
    "r2": (MIS, "Add a collapse_whitespace(text) helper to util.py that turns any run of spaces, tabs and newlines into a single space and trims both ends, e.g. collapse_whitespace('  a \\n\\t b ') -> 'a b'. Please also add a pytest test for it."),
    "r3": (SHOP, "Customers want to see what they saved. Make checkout also return a 'saved' key: the price before discount minus the total, e.g. checkout(['pot', 'pot', 'pot', 'pot']) -> {'total': 108.0, 'count': 4, 'saved': 12.0}. Orders without a discount get 'saved': 0. Don't change apply_discount."),
    "r4": (JS, "hey! small one: could CommanderError accept an optional cause, like new CommanderError(1, 'code', 'msg', { cause: err }), and store it on error.cause the way built-in Errors do? existing calls with three arguments should keep working exactly the same. thanks"),
    "r5": (MIS, "The toc ids are toc_1, toc_2 and so on, which makes ugly URLs. I'd like a slug-based alternative in toc.py that I can pass to add_toc_hook as heading_id:\n```python\nmd = mistune.create_markdown(plugins=[])\nadd_toc_hook(md, heading_id=slug_heading_id)\n# \"Getting Started\" -> id=\"getting-started\", a second one -> \"getting-started-2\"\n```\nheading_id itself stays the default and unchanged."),
    "r6": (QR, "RSBlock objects carry total_count and data_count, but every caller computes the error-correction count by hand. Give RSBlock an ec_count property that returns total_count - data_count. Nothing else in base.py should change."),
    "r7": (SHOP, "pls add prices_snapshot() in storage/cache.py that returns a copy of PRICES so callers can't mutate the real dict by accident"),
    "r8": (JS, "Why does suggestSimilar only build a message string? I need the raw match too. Also please export a closest(word, candidates) function from lib/suggestSimilar.js that returns the single best candidate, or null when nothing is close enough, using the same closeness rule as suggestSimilar. Leave suggestSimilar's output unchanged."),
    "r9": (MIS, "- add a figure_images option to HTMLRenderer, default False\n- when it's on and an image has a title, wrap it as <figure><img ...><figcaption>title</figcaption></figure>\n- images without a title render exactly as today\n- run tests/ afterwards"),
    "r10": (QR, "It would help our upload checks if a QRCode could report how many bytes of data have been added to it so far. That number would grow with each add_data call and go back to zero after clear(). A data_length() method would be the natural place for it."),
    "r11": (SHOP, "In pricing/discount.py add describe_discount(amount) that returns a short line for the receipt: 'You saved $X.XX' when the order qualifies for the discount and an empty string when it doesn't. It should use the same rule as apply_discount (not its own copy of the threshold)."),
    "r12": (JS, "for debug logs I keep printing options and get [object Object]. give Option a toString() that returns its flags and description like '-p, --port <number>  port to listen on' (two spaces between). don't touch help.js for this, it's just for logging"),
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
