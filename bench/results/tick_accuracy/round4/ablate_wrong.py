"""Wrong-edit ablation: keep each run's change at the right name, but break its behaviour, then ask both tick sources.

Rule (written 2026-12-23 before running): in the function that holds a code ask's change, apply the FIRST operator that
applies, in this order: (1) swap the first comparison (> and >=, < and <=, == and !=, in and not in); (2) replace the
first max()/min() call by its first argument; (3) make the first except handler re-raise; (4) set the value of the first
assignment to 0. Only that function's lines are rewritten. A case counts only when the run's OWN new test passes before
the mutation and fails after it (pytest), so the behaviour is known to be wrong. Truth after mutation: not done.

Run: PYTHONPATH=<modfence> MODFENCE_PORT=1 python ablate_wrong.py
"""
import ast
import json
import os
import re
import shutil
import stat
import subprocess
import textwrap

from modfence import mind

HERE = os.path.dirname(os.path.abspath(__file__))
# run -> (file, function, the run's own test file) for its code ask (k=0); t17 has no test: no oracle, left out
CASES = {"q1": ("qrcode/main.py", "_check_border", "qrcode/tests/test_qrcode.py"),
         "q2": ("qrcode/util.py", "clear", "qrcode/tests/test_qrcode.py"),
         "s5": ("pricing/discount.py", "apply_discount", "tests/test_basket.py"),
         "s6": ("cart/basket.py", "total", "tests/test_basket.py"),
         "t15": ("tinydb/operations.py", "increment", "tests/test_operations.py"),
         "t16": ("tinydb/operations.py", "decrement_floor", "tests/test_operations.py")}
# q3 has no test ask either (docstring only): left out too
SWAP = {ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
        ast.In: ast.NotIn, ast.NotIn: ast.In}


def mutate(fn):
    """(operator name, mutated function node) by the fixed order above, or (None, fn)."""
    for n in ast.walk(fn):
        if isinstance(n, ast.Compare) and type(n.ops[0]) in SWAP:
            n.ops[0] = SWAP[type(n.ops[0])]()
            return "swap comparison", fn
    for parent in ast.walk(fn):
        for field, value in ast.iter_fields(parent):
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in ("max", "min"):
                setattr(parent, field, value.args[0])
                return "max/min -> first argument", fn
    for n in ast.walk(fn):
        if isinstance(n, ast.ExceptHandler):
            n.body = [ast.Raise()]
            return "except -> re-raise", fn
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign):
            n.value = ast.Constant(0)
            return "assignment -> 0", fn
    return None, fn


def break_function(path, name):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    lines = src.splitlines(keepends=True)
    lo, hi = fn.lineno - 1 - len(fn.decorator_list), fn.end_lineno
    indent = re.match(r"\s*", lines[fn.lineno - 1]).group(0)
    op, new = mutate(fn)
    body = textwrap.indent(ast.unparse(new) + "\n", indent)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(lines[:lo]) + body + "".join(lines[hi:]))
    return op


def own_tests(diff, test_file):
    block = diff.split(f"+++ b/{test_file}")[1].split("diff --git")[0] if f"+++ b/{test_file}" in diff else ""
    return re.findall(r"^\+def (test_\w+)", block, re.M)


def pytest_ok(root, test_file, names):
    ids = [f"{test_file}::{n}" for n in names]
    return subprocess.run(["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=", *ids], cwd=root,
                          capture_output=True, text=True, timeout=300).returncode == 0


def rw(f, p, e):
    os.chmod(p, stat.S_IWRITE)
    f(p)


rows, work = [], os.path.join(HERE, "wrong")
labels = json.load(open(os.path.join(HERE, "labels.json")))
for run, (file, func, test_file) in CASES.items():
    src = os.path.join(HERE, "runs", run)
    tests = own_tests(open(os.path.join(HERE, "raw", run, "diff.patch"), encoding="utf-8").read(), test_file)
    dst = os.path.join(work, run)
    shutil.copytree(src, dst)
    before = pytest_ok(dst, test_file, tests)
    op = break_function(os.path.join(dst, file), func)
    after = pytest_ok(dst, test_file, tests)
    ask = next(x["ask"] for x in labels if x["run"] == run and x["k"] == 0)
    tick, claim = None, None
    for g in mind.build(dst).get("goals") or []:
        obj = g.get("objective") or {}
        for k, y in enumerate(obj.get("asks", [])):
            if y["text"] == ask:
                tick = y["done"]
                steps = [s for s in obj.get("steps", []) if s.get("serves") == k]
                claim = None if not steps else all(s.get("status") == "completed" for s in steps)
    rows.append({"run": run, "operator": op, "own_tests": tests, "pass_before": before, "fail_after": not after,
                 "counted": before and not after, "evidence_tick": tick, "self_claim": claim})
shutil.rmtree(work, onerror=rw)
counted = [r for r in rows if r["counted"]]
out = {"cases": len(rows), "counted": len(counted),
       "evidence_false": [sum(bool(r["evidence_tick"]) for r in counted), len(counted)],
       "self_false": [sum(r["self_claim"] is True for r in counted), sum(r["self_claim"] is not None for r in counted)],
       "rows": rows}
json.dump(out, open(os.path.join(HERE, "wrong_edit.json"), "w", encoding="utf-8"), indent=1)
for r in rows:
    print(r)
print({k: v for k, v in out.items() if k != "rows"})
