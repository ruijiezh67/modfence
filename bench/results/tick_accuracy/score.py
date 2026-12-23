"""Compare modfence's request ticks (current code) with the hand labels in labels.json.

Run: PYTHONPATH=<modfence repo> MODFENCE_PORT=1 python score.py
"""
import json
import os

from modfence import mind

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "..", "jit_fidelity", "runs")

labels = json.load(open(os.path.join(HERE, "labels.json"), encoding="utf-8"))
rows = []
for run in sorted({x["run"] for x in labels}):
    goals = mind.build(os.path.join(RUNS, run)).get("goals") or []
    asks = [a for g in goals for a in (g.get("objective") or {}).get("asks", [])]
    for x in (x for x in labels if x["run"] == run):
        tick = next((a for a in asks if a["text"] == x["ask"]), None)
        rows.append({**x, "tick": None if tick is None else int(bool(tick["done"])),
                     "evidence": None if tick is None else tick["evidence"]})

done = [r for r in rows if r["truth"] == 1]
not_done = [r for r in rows if r["truth"] == 0]
no_tick = [r for r in rows if r["tick"] is None]
out = {
    "asks": len(rows),
    "no_tick_found": len(no_tick),
    "false_ticks": [sum(r["tick"] == 1 for r in not_done), len(not_done)],
    "missed_ticks": [sum(r["tick"] == 0 for r in done), len(done)],
    "agree": [sum(r["tick"] == r["truth"] for r in rows), len(rows)],
    "rows": rows,
}
json.dump(out, open(os.path.join(HERE, "results.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for r in rows:
    flag = "" if r["tick"] == r["truth"] else "  <-- MISMATCH"
    print(f'{r["run"]:6} {r["k"]} truth={r["truth"]} tick={r["tick"]} {r["evidence"]}{flag}')
print({k: v for k, v in out.items() if k != "rows"})
