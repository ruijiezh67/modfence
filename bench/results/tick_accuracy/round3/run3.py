"""Round 2 runs: python run2.py [ids...]   (all 8 when no ids; 4 at a time)."""
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE = os.path.expanduser("~/.vscode/extensions/anthropic.claude-code-2.1.353-win32-x64/resources/native-binary/claude.exe")
LIVE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
FROZEN = "D:/modfence-work/plugins/939f5c0"
SHOP, TINY = "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "u1": (SHOP, "Add a function count(items, item) to cart/basket.py that returns how many times item appears, and remove the gift wrap option from checkout"),
    "u2": (SHOP, "Make the daily report show at most 10 rows, and put the pot price in a header line at the top of the report"),
    "u3": (SHOP, "Add a bundle price of 30 for tea and pot in storage/cache.py, and make checkout return the bundle discount too"),
    "u4": (SHOP, "Delete the loyalty points field from the basket, and raise the discount rate to 0.15"),
    "t11": (TINY, "Add a negate(field) operation to tinydb/operations.py that flips the sign of a field, and add a test for it in tests/test_operations.py"),
    "t12": (TINY, "Remove the deprecated purge_tables method from TinyDB, and make the default table name 'main'"),
    "t13": (TINY, "Make Query support a startswith(prefix) test, and mention it in the docs"),
    "t14": (TINY, "Remove the encryption option from JSONStorage, and add a docstring to MemoryStorage.write"),
}


def git(cwd, *a):
    return subprocess.run(["git", "-C", cwd, "-c", "core.autocrlf=false", "-c", "user.name=Ruijie Zheng",
                           "-c", "user.email=ruijiezh@umich.edu", *a], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def ignore(src, names):
    out = {n for n in names if n in (".modfence", "__pycache__", ".pytest_cache")}
    return out | ({"intents"} & set(names) if os.path.basename(src) == ".mod" else set())


def run(tid):
    project, prompt = TASKS[tid]
    dst, raw = os.path.join(HERE, "runs", tid), os.path.join(HERE, "raw", tid)
    if os.path.exists(dst):
        return f"{tid}: exists, skipped"
    shutil.copytree(project, dst, ignore=ignore)
    s = os.path.join(dst, ".claude", "settings.json")
    with open(s, encoding="utf-8") as f:
        text = f.read().replace(LIVE, FROZEN)
    with open(s, "w", encoding="utf-8") as f:
        f.write(text)
    git(dst, "add", "-A")
    git(dst, "commit", "-q", "-m", "eval baseline")
    env = {**os.environ, "MODFENCE_PORT": "1", "MSYS_NO_PATHCONV": "1"}
    t0 = time.time()
    try:
        p = subprocess.run([CLAUDE, "-p", "/modfence " + prompt, "--model", "haiku", "--output-format", "json",
                            "--allowedTools", "Read,Edit,Write,Grep,Glob,TodoWrite,ToolSearch",
                            "--disallowedTools", "Bash,PowerShell", "--permission-mode", "acceptEdits", "--max-turns", "30",
                            "--settings", json.dumps({"enabledPlugins": {"modfence@modfence": False}})],  # only the frozen copy's hooks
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
    with ThreadPoolExecutor(4) as pool:
        for line in pool.map(run, ids):
            print(line, flush=True)
