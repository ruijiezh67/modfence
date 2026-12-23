"""Evidence ticks vs the agent's own task list, on the same labeled asks (rounds 1-3 and the ablation).

Self-report rule (written 2026-12-23, before scoring): an ask is "claimed done" when at least one of the agent's
TodoWrite steps serves it (modfence's own step-to-ask mapping, `serves`) and every step serving it is "completed".
No step serving it: no claim (N/A, left out of that ask's self-report counts and counted apart).

Run: PYTHONPATH=<modfence repo> MODFENCE_PORT=1 python selfreport.py
"""
import json
import os
import shutil
import stat
import subprocess

from modfence import mind

H = os.path.dirname(os.path.abspath(__file__))
SETS = [("round1", os.path.join(H, "labels.json"), os.path.join(H, "..", "jit_fidelity", "runs")),
        ("round2", os.path.join(H, "round2", "labels.json"), os.path.join(H, "round2", "runs")),
        ("round3", os.path.join(H, "round3", "labels.json"), os.path.join(H, "round3", "runs"))]


def judge(root, labels):
    """[(truth, evidence tick, self-report tick or None)] for the labeled asks of one run copy."""
    goals = mind.build(root).get("goals") or []
    out = []
    for g in goals:
        obj = g.get("objective") or {}
        for k, a in enumerate(obj.get("asks", [])):
            x = next((x for x in labels if x["ask"] == a["text"]), None)
            if x is None:
                continue
            steps = [s for s in obj.get("steps", []) if s.get("serves") == k]
            claim = None if not steps else all(s.get("status") == "completed" for s in steps)
            out.append((x["truth"], bool(a["done"]), claim))
    return out


def count(rows):
    nd, d = [r for r in rows if r[0] == 0], [r for r in rows if r[0] == 1]
    sr_nd, sr_d = [r for r in nd if r[2] is not None], [r for r in d if r[2] is not None]
    return {"asks": len(rows),
            "evidence_false": [sum(r[1] for r in nd), len(nd)], "evidence_missed": [sum(not r[1] for r in d), len(d)],
            "self_false": [sum(r[2] for r in sr_nd), len(sr_nd)], "self_missed": [sum(not r[2] for r in sr_d), len(sr_d)],
            "self_no_claim": sum(r[2] is None for r in rows)}


def rw(f, p, e):
    os.chmod(p, stat.S_IWRITE)
    f(p)


out, allrows = {}, []
for name, lab, runs in SETS:
    labels = json.load(open(lab, encoding="utf-8"))
    rows = []
    for run in sorted({x["run"] for x in labels}):
        rows += judge(os.path.join(runs, run), [x for x in labels if x["run"] == run])
    out[name], allrows = count(rows), allrows + rows

# ablation (round 1 runs): restore the file holding each done ask's change; the task list is unchanged
import ablate as _a  # noqa: E402  (its IMPL map; importing runs it once and writes ablation.json: harmless, same data)
labels = json.load(open(os.path.join(H, "labels.json"), encoding="utf-8"))
abl = []
work = os.path.join(H, "ablate_sr")
for run in sorted({x["run"] for x in labels}):
    src = os.path.join(SETS[0][2], run)
    changed = subprocess.run(["git", "diff", "--name-only", "HEAD"], cwd=src, capture_output=True, text=True).stdout.split()
    for f in changed:
        dst = os.path.join(work, f"{run}__{f.replace('/', '_')}")
        shutil.copytree(src, dst)
        subprocess.run(["git", "checkout", "HEAD", "--", f], cwd=dst, check=True, capture_output=True)
        target = [x for x in labels if x["run"] == run and _a.IMPL.get((run, x["k"])) == f]
        abl += [(0, e, s) for (_, e, s) in judge(dst, target)]
shutil.rmtree(work, onerror=rw)
out["ablation_restored"] = count(abl)
out["all_rounds"] = count(allrows)
json.dump(out, open(os.path.join(H, "selfreport.json"), "w", encoding="utf-8"), indent=1)
for k, v in out.items():
    print(k, v)
