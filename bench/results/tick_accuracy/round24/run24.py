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
FROZEN = "D:/modfence-work/plugins/c35b63f"
MIS = "D:/modfence-work/clones/mistune"
JS = "D:/modfence-work/clones/commander"
QR, SHOP, TINY = "D:/modfence-work/clones/python-qrcode", "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb"
TASKS = {
    "t1": (MIS, "so our site is still served as plain HTML5 and the self-closing <br /> and <hr /> tags look weird to the team, can HTMLRenderer get an xhtml option (default True so nothing changes for anyone else) that when False makes linebreak and thematic_break emit <br> and <hr> instead, also images if they self-close, just the code please, not the README."),
    "t2": (MIS, "Need a plain-text version of rendered markdown for search indexing. Add a markdown_to_text(text) function in __init__.py that renders to HTML and then strips the tags, the way striptags already does for other stuff.\n\nOh and one more thing: do NOT change markdown() itself, other code depends on its exact behaviour, and collapse runs of blank lines in the result to a single newline."),
    "t3": (MIS, "headings already get ids when the toc hook is on (add_toc_hook) - what I want on top is a heading_permalinks flag on HTMLRenderer, off by default, that adds a small <a class=\"permalink\" href=\"#the-id\">\u00b6</a> at the end of any heading that has an id, also headings without an id should be left completely alone, also don't touch toc.py for this."),
    "t4": (QR, "I'm trying to debug why a code picks a certain mask and lost_point just gives me one number which isn't much help. Could you add a lost_point_breakdown(modules) in util.py that returns a dict with the four penalty levels (from _lost_point_level1 through _lost_point_level4) plus their total? Please leave lost_point itself exactly as it is, it's hot code."),
    "t5": (QR, "want a copy() on QRCode - returns a new independent QRCode with the same settings and the same data already added (after add_data is called on the copy it shouldn't affect the original and vice versa), if the original was already built the copy should carry the matrix too, use copy_2d_array for that rather than deepcopy."),
    "t6": (QR, "print_ascii always uses self.border, which is annoying in terminal output where I want a tighter margin. Add an optional border argument to print_ascii that overrides the border just for that one call (self.border must stay unchanged afterwards).\n\nAlso: don't touch print_tty, and None should mean 'use self.border' like today."),
    "t7": (SHOP, "total() only takes plain item names right now but the warehouse sends (name, qty) pairs, so make it accept either - 'tea' counts as one, ('cup', 3) counts as three cups - and mix them in the same list, the discount should still apply once to the whole sum not per line, also checkout's count should be the number of units not list entries."),
    "t8": (SHOP, "marketing wants a second discount tier: orders over 500 get 20% off instead of 10%. keep THRESHOLD and RATE as they are (other places import them), add the new numbers as constants next to them in pricing/discount.py, also apply_discount's behaviour for anything 500 or below must not change at all."),
    "t9": (SHOP, "The daily report prints raw floats like 108.00000000000001 (yes, really). In report/daily.py make lines() format each total as money, e.g. '1. $108.00'.\n\nOh and one more thing: don't change total() in cart/basket.py for this, the rounding is only for display, the stored numbers stay as they are."),
    "t10": (JS, "We have a --port option and keep writing the same argParser to check it's between 1 and 65535, so can Option get a range(min, max) method - chainable, parses the value as a number, throws InvalidArgumentError with a message like \"must be between 1 and 65535\" when it's outside or not a number, also it should still work with default()."),
    "t11": (JS, "subcommand descriptions in the help listing get really long for some of our commands, so in Help, have subcommandDescription cut anything over 60 characters and add '...' at the end - only in the subcommand list though, NOT in the command's own help, so commandDescription stays exactly the same, also leave the tests alone."),
    "t12": (JS, "choices() on Option is case sensitive, so --level INFO fails when the choices are ['info', 'warn']. Add a choicesIgnoreCase(values) next to it that accepts any casing and stores the canonical value from the list (INFO -> 'info').\n\nOne more thing - choices() itself keeps working exactly like now, this is opt-in, and the error for a bad value should list the choices the same way."),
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
