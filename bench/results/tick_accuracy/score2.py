"""Score round 2 with the modfence code on PYTHONPATH: python round2/../score2.py"""
import json, os
from modfence import mind
H = os.path.join(os.path.dirname(os.path.abspath(__file__)), "round2")
a = json.load(open(os.path.join(H, "labels.json")))
bad, n, nd, fd, md = [], 0, 0, 0, 0
for run in sorted({x["run"] for x in a}):
    asks = [y for g in mind.build(os.path.join(H, "runs", run)).get("goals") or [] for y in (g.get("objective") or {}).get("asks", [])]
    for x in (x for x in a if x["run"] == run):
        t = next(y for y in asks if y["text"] == x["ask"]); tick = int(t["done"])
        if x["truth"] == 0: nd += 1; fd += tick == 1
        else: n += 1; md += tick == 0
        if tick != x["truth"]: bad.append((run, x["k"], x["truth"], tick, t["evidence"]))
print({"false_ticks": [fd, nd], "missed_ticks": [md, n], "mismatches": bad})
