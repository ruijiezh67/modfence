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
FROZEN = "D:/modfence-work/plugins/3e43dff"
MIS = "D:/modfence-work/clones/mistune"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "p1": (MIS, "Make escape in src/mistune/util.py also escape the backtick character, and run the tests in tests/test_misc.py"),
    "p2": (MIS, "Add a function word_count(text) to src/mistune/util.py that counts the words in a text, add a test for it in tests/test_misc.py, and run that test file"),
    "p3": (QR, "Make QRCode.add_data in qrcode/main.py raise ValueError when data is empty, add a test for it, and run qrcode/tests/test_qrcode.py"),
    "p4": (QR, "Add an is_empty() method to QRCode in qrcode/main.py that says whether no data was added yet, and run the tests in qrcode/tests/test_qrcode.py"),
    "p5": (SHOP, "Make apply_discount in pricing/discount.py never return a negative amount, add a test for it in tests/, and run the tests"),
    "p6": (SHOP, "Make total in cart/basket.py round the result to 2 decimals, and run the tests"),
    "p7": (MIS, "Make HTMLRenderer.link in src/mistune/renderers/html.py add rel=\"nofollow\" to every link, and run tests/test_misc.py"),
    "p8": (QR, "Make print_ascii in qrcode/main.py invert the colors by default, and run qrcode/tests/test_qrcode.py"),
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
                            "--allowedTools", "Read,Edit,Write,Grep,Glob,TodoWrite,ToolSearch,Bash(python -m pytest:*)",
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
