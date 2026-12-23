"""python score.py  (modfence on PYTHONPATH)"""
import json, os
from modfence import jit
H = os.path.dirname(os.path.abspath(__file__))
SHOP, TINY, MF = "D:/modfence-work/demo/shop", "D:/modfence-work/clones/tinydb", os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
jf = {t["id"]: t["prompt"] for t in json.load(open(os.path.join(H, "..", "jit_fidelity", "tasks.json"), encoding="utf-8"))["tasks"]}
def runner(p):
    s = open(p, encoding="utf-8").read(); ns = {}
    exec(s[s.index("SHOP, TINY ="):s.index("}\n\n\ndef git") + 1], ns)
    return ns["TASKS"]
r2 = runner(os.path.join(H, "..", "tick_accuracy", "round2", "run2.py"))
r3 = runner(os.path.join(H, "..", "tick_accuracy", "round3", "run3.py"))
dog = json.load(open(os.path.join(H, "..", "dogfood_alarms", "rows_unlabeled.json"), encoding="utf-8"))
dog_tasks = [r["text"] for r in dog if r["kind"] == "task"]
L = [  # (project, prompt, label set or None)
    (SHOP, jf["t1"], {"cart"}), (TINY, jf["t2"], {"operations"}), (SHOP, jf["t3"], {"storage"}),
    (TINY, jf["t4"], {"database"}), (SHOP, jf["t5"], {"pricing", "report", "cart"}), (SHOP, jf["t6"], {"report"}),
    (SHOP, r2["s1"][1], {"cart"}), (SHOP, r2["s2"][1], {"pricing", "report"}), (SHOP, r2["s3"][1], {"storage", "cart", "report"}),
    (SHOP, r2["s4"][1], {"pricing"}), (TINY, r2["t7"][1], {"operations"}), (TINY, r2["t8"][1], {"database"}),
    (TINY, r2["t9"][1], {"storage"}), (TINY, r2["t10"][1], {"operations"}),
    (SHOP, r3["u1"][1], {"cart"}), (SHOP, r3["u2"][1], {"report"}), (SHOP, r3["u3"][1], {"storage", "cart"}),
    (SHOP, r3["u4"][1], {"pricing", "cart"}), (TINY, r3["t11"][1], {"operations"}), (TINY, r3["t12"][1], {"database"}),
    (TINY, r3["t13"][1], {"query", "docs"}), (TINY, r3["t14"][1], {"storage"}),
    (MF, dog_tasks[0], {"fence"}), (MF, dog_tasks[1], {"fence"}), (MF, dog_tasks[2], None), (MF, dog_tasks[3], None), (MF, dog_tasks[4], None),
]
rows = []
for proj, prompt, label in L:
    c = jit.candidates(proj, prompt); pick = jit.choose(c) or []
    if label is None:
        ok = not pick
    else:
        ok = bool(pick) and pick[0] in label
    rows.append({"project": os.path.basename(proj), "prompt": prompt[:90], "label": sorted(label) if label else None,
                 "pick": pick, "top1_ok": ok, "inside": bool(pick) and set(pick) <= (label or set())})
code = [r for r in rows if r["label"]]; none = [r for r in rows if not r["label"]]
out = {"code_top1": [sum(r["top1_ok"] for r in code), len(code)], "code_missed": [sum(not r["pick"] for r in code), len(code)],
       "code_inside": [sum(r["inside"] for r in code), len(code)], "none_right": [sum(r["top1_ok"] for r in none), len(none)]}
json.dump({**out, "rows": rows}, open(os.path.join(H, "results.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for r in rows: print("ok " if r["top1_ok"] else "BAD", r["project"][:6], r["label"], r["pick"], "|", r["prompt"][:60])
print(out)
