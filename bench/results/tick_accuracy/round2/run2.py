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
FROZEN = "D:/modfence-work/plugins/d4c7aea"
SHOP, TINY = "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "s1": (SHOP, "Add a function clear(items) to cart/basket.py that returns an empty list, and add a test for it in tests/test_basket.py"),
    "s2": (SHOP, "Lower the discount rate to 0.05, and show the word TOTAL before each line of the daily report"),
    "s3": (SHOP, "Rename get_price to price_of in storage/cache.py, and update every caller of it"),
    "s4": (SHOP, "Remove the coupon code support from pricing/discount.py, and lower the discount threshold to 80"),
    "t7": (TINY, "Add a divide(field, n) operation to tinydb/operations.py written like add and subtract, and add a test for it in tests/test_operations.py"),
    "t8": (TINY, "Make the default query cache capacity 50, and add a method cache_size() to Table that returns how many queries are cached"),
    "t9": (TINY, "Remove the retry option from JSONStorage in tinydb/storages.py, and add a docstring to MemoryStorage.read"),
    "t10": (TINY, "Add a power(field, n) operation to tinydb/operations.py that raises a field to the power n, and add a test for it in tests/test_operations.py"),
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
