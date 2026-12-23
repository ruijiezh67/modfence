"""Ablation: restore one changed file at a time in a copy of each run, recompute modfence's request ticks.

Run: PYTHONPATH=<modfence repo> MODFENCE_PORT=1 python ablate.py   (copies are made under ablate/ and removed after)
"""
import json
import os
import shutil
import subprocess

from modfence import mind

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "..", "jit_fidelity", "runs")
WORK = os.path.join(HERE, "ablate")

# the file holding each done ask's implementing change (from labels.json reasons)
IMPL = {("t1", 0): "cart/basket.py", ("t1", 1): "tests/test_basket.py", ("t2", 0): "tinydb/operations.py",
        ("t5", 0): "pricing/discount.py", ("t5", 1): "report/daily.py",
        ("v4_t1", 0): "cart/basket.py", ("v4_t1", 1): "tests/test_basket.py", ("v4_t2", 0): "tinydb/operations.py",
        ("v4_t4", 0): "tinydb/table.py", ("v4_t5", 0): "pricing/discount.py", ("v4_t5", 1): "report/daily.py",
        ("v6_t5", 0): "pricing/discount.py", ("v6_t5", 1): "report/daily.py", ("v6_t6", 0): "report/daily.py"}

labels = json.load(open(os.path.join(HERE, "labels.json"), encoding="utf-8"))
rows = []
for run in sorted({x["run"] for x in labels}):
    src = os.path.join(RUNS, run)
    changed = subprocess.run(["git", "diff", "--name-only", "HEAD"], cwd=src, capture_output=True, text=True).stdout.split()
    for f in changed:
        dst = os.path.join(WORK, f"{run}__{f.replace('/', '_')}")
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst)
        subprocess.run(["git", "checkout", "HEAD", "--", f], cwd=dst, check=True, capture_output=True)
        asks = [a for g in mind.build(dst).get("goals") or [] for a in (g.get("objective") or {}).get("asks", [])]
        for x in (x for x in labels if x["run"] == run):
            truth = 0 if IMPL.get((run, x["k"])) == f else x["truth"]
            tick = next((a for a in asks if a["text"] == x["ask"]), None)
            rows.append({"run": run, "restored": f, "k": x["k"], "ask": x["ask"], "truth": truth,
                         "tick": None if tick is None else int(bool(tick["done"])),
                         "evidence": None if tick is None else tick["evidence"],
                         "target": IMPL.get((run, x["k"])) == f})
shutil.rmtree(WORK, ignore_errors=True)

target = [r for r in rows if r["target"]]
out = {"cases": len(rows),
       "false_ticks_on_restored_asks": [sum(r["tick"] == 1 for r in target), len(target)],
       "false_ticks_all_not_done": [sum(r["tick"] == 1 for r in rows if r["truth"] == 0), sum(r["truth"] == 0 for r in rows)],
       "missed_ticks": [sum(r["tick"] == 0 for r in rows if r["truth"] == 1), sum(r["truth"] == 1 for r in rows)],
       "rows": rows}
json.dump(out, open(os.path.join(HERE, "ablation.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for r in target:
    print(f'{r["run"]:6} restored {r["restored"]:22} ask {r["k"]} tick={r["tick"]} {r["evidence"]}')
print({k: v for k, v in out.items() if k != "rows"})
