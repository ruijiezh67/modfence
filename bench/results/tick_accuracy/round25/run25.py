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
FROZEN = "D:/modfence-work/plugins/5fd1471"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "s1": (SHOP, "add cheapest(items) fn to basket.py"),
    "s2": (JS, "Some of our options take API tokens with a default read from config, and right now the help prints the real default value for everyone to see (yes, in CI logs too). Could Option get a secret() method, chainable, so that optionDescription shows (default: ****) instead of the actual value? Options that never call secret() should look exactly like before."),
    "s3": (MIS, "hey, could you add a code_line_numbers option to HTMLRenderer? when it's on, block_code should wrap each line of the code in <span class=\"line\">...</span> so we can number them with CSS. off by default please, thanks!"),
    "s4": (QR, "box sizes over 100 px have produced giant images by accident twice this week. make _check_box_size raise ValueError for anything above 100 too, keep the existing check for values below 1, and run the qrcode tests after"),
    "s5": (SHOP, "get_price should take an optional default, e.g. get_price('mug', default=0) -> 0, while get_price('mug') without a default still fails like it does now."),
    "s6": (JS, "Add trim() to Argument. It should be chainable. When it's set, strip leading and trailing whitespace from the value before any argParser runs, so ' prod ' becomes 'prod'. Leave option.js alone."),
    "s7": (QR, "printing a QRCode in the REPL just shows <qrcode.main.QRCode object at 0x...> which tells me nothing - pls add a __repr__ w/ version, error correction, box_size and border, e.g. QRCode(version=1, error_correction=M, box_size=10, border=4), version can be None if not built yet"),
    "s8": (MIS, "1. Add a render_many(texts) method to Markdown that renders a list of strings and returns a list of results.\n2. Each text gets its own fresh state, so references from one document don't leak into the next.\n3. Add a test for the leaking case."),
    "s9": (SHOP, "As the store owner I want a quick daily summary: a summary(orders) function in report/daily.py returning {'orders': n, 'revenue': sum of totals, 'average': revenue / n}. With no orders, average should be 0 rather than crashing. Don't touch lines()."),
    "s10": (QR, "to_hex() on BitBuffer returning its bytes as a hex string?"),
    "s11": (JS, "we prefix internal/debug subcommands with an underscore (e.g. _dump-cache) and they clutter the help. Help.visibleCommands should skip any command whose name starts with '_' - they must still run normally, it's only the listing. also don't change subcommandTerm."),
    "s12": (MIS, "Why is there no way to give inline code its own CSS class? Also please add a codespan_class parameter to HTMLRenderer, default None, and when it's set, codespan should output <code class=\"...\"> with it. Same output as today when it's None."),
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
