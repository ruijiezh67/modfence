"""Round 13: 4 conversations x 3 tasks each (claude -p, then --resume), no commit between; band after every task."""
import json, os, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE = max((os.path.join(r, "resources", "native-binary", "claude.exe") for r in
              __import__("glob").glob(os.path.expanduser("~/.vscode/extensions/anthropic.claude-code-*"))), key=lambda p: p)
FROZEN = "D:/modfence-work/plugins/97d53e6"
C = "D:/modfence-work/clones/"
SESSIONS = {
    "m1": (C + "tinydb", ["Add a method Table.pluck(field) in tinydb/table.py that returns the value of field for every document",
                          "Make Table.pluck skip documents that do not have the field",
                          "Add a test for Table.pluck in tests/test_tables.py"]),
    "m2": (C + "python-qrcode", ["Add an is_empty() method to QRCode in qrcode/main.py that says whether no data was added yet",
                                 "Make QRCode.add_data in qrcode/main.py raise ValueError when data is empty",
                                 "Make is_empty also return True right after clear() is called"]),
    "m3": (C + "mistune", ["Add a function word_count(text) to src/mistune/util.py that counts the words in a text",
                           "Make escape in src/mistune/util.py also escape the backtick character",
                           "Make word_count ignore words that are only punctuation"]),
    "m4": ("D:/modfence-work/demo/shop", ["Add a function item_count(items) to cart/basket.py that returns how many items there are",
                                          "Make apply_discount in pricing/discount.py never return a negative amount",
                                          "Make item_count in cart/basket.py count only items with a known price"]),
}


def mem_used():
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "$o=Get-CimInstance Win32_OperatingSystem; [int](100-$o.FreePhysicalMemory/$o.TotalVisibleMemorySize*100)"],
                         capture_output=True, text=True).stdout.strip()
    return int(out or 0)


def run(name):
    src, tasks = SESSIONS[name]
    dst = os.path.join(HERE, "runs", name)
    if os.path.exists(dst):
        return [f"{name}: exists, skipped"]
    while mem_used() >= 88:
        time.sleep(30)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", ".modfence", "__pycache__", ".claude"))
    os.makedirs(os.path.join(dst, ".claude"), exist_ok=True)
    hooks = json.loads(open(os.path.join(FROZEN, "hooks", "hooks.json"), encoding="utf-8").read().replace("${CLAUDE_PLUGIN_ROOT}", FROZEN))
    hooks.pop("modules", None)
    json.dump(hooks, open(os.path.join(dst, ".claude", "settings.json"), "w"))
    for a in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"]):
        subprocess.run(["git", *a], cwd=dst, capture_output=True)
    env = {**os.environ, "MODFENCE_PORT": "1", "MSYS_NO_PATHCONV": "1"}
    sid, out = None, []
    for n, task in enumerate(tasks):
        argv = [CLAUDE, "-p", ("/modfence " if n == 0 else "") + task, "--model", "haiku", "--output-format", "json",
                "--allowedTools", "Read,Edit,Write,Grep,Glob,TodoWrite", "--disallowedTools", "Bash,PowerShell",
                "--permission-mode", "acceptEdits", "--max-turns", "25",
                "--settings", json.dumps({"enabledPlugins": {"modfence@modfence": False}})] + (["--resume", sid] if sid else [])
        p = subprocess.run(argv, cwd=dst, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=420)
        try:
            j = json.loads(p.stdout)
        except ValueError:
            out.append(f"{name} t{n + 1}: no JSON"); break
        sid = j["session_id"]
        time.sleep(8)
        subprocess.run(["git", "diff"], cwd=dst, stdout=open(os.path.join(HERE, f"{name}_t{n + 1}.patch"), "w", encoding="utf-8"))
        band = subprocess.run([sys.executable, "-S", f"{FROZEN}/plugin/cli.py", "band", "--session", sid, dst], capture_output=True, text=True).stdout.strip()
        out.append(f"{name} t{n + 1}: ${j.get('total_cost_usd'):.3f} turns={j.get('num_turns')} band={band}")
    return out


with ThreadPoolExecutor(2) as pool:
    for lines in pool.map(run, SESSIONS):
        print("\n".join(lines), flush=True)
