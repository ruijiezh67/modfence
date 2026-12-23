"""Deterministic tests for modfence. No model and no network: Claude Code is replaced by tests/fake_claude.py.

Run from the modfence folder: python -m unittest discover -s tests -t .
"""
from collections import Counter
import ast, atexit, contextlib, http.client, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from modfence import analyze, brief, purpose, roles, runner, scope_guard, server, skills  # noqa: E402

FAKE = os.path.join(HERE, "fake_claude.py")
os.environ["MODFENCE_PORT"] = "9"  # the hooks under test must never report to a page the person has open
os.environ["CLAUDE_CODE_SESSION_ATTENDED"] = "1"  # behave as with a person present, whoever runs the tests (a -p session sets 0)
_dirs = []
# leave no test dirs behind; git's object files are read-only on Windows, so clear the flag before deleting
atexit.register(lambda: [shutil.rmtree(d, onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p))) for d in _dirs if os.path.exists(d)])


def project():
    """app/core (leaf), app/api imports core twice, app/cli imports api with a relative import, tests import api."""
    d = tempfile.mkdtemp(prefix="modfence-test-")
    _dirs.append(d)
    files = {
        "app/__init__.py": '"""The app."""\n',
        "app/core/__init__.py": '"""Core values."""\n',
        "app/core/values.py": '"""Values."""\nLIMIT = 3\n\ndef double(x):\n    return 2 * x\n',
        "app/api/__init__.py": "",
        "app/api/handlers.py": "from app.core.values import double\nimport app.core.values\n\ndef handle(x):\n    return double(x)\n",
        "app/cli/__init__.py": "",
        "app/cli/main.py": "from ..api.handlers import handle\n\nclass Cli:\n    pass\n",
        "app/broken/__init__.py": "",
        "app/broken/bad.py": "def oops(:\n",
        "tests/test_api.py": "from app.api.handlers import handle\n",
        "README.md": "not python\n",
    }
    for rel, text in files.items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        write(p, text)
    return d


def write(p, text, mode="w"):
    with open(p, mode, newline="\n") as f:
        f.write(text)


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def edge(g, a, b):
    return next((e for e in g["edges"] if e["source"] == a and e["target"] == b), None)


class AnalyzeTest(unittest.TestCase):
    def test_modules_edges_and_receipts(self):
        g = analyze.analyze(project())
        ids = [m["id"] for m in g["modules"]]
        self.assertEqual(ids, ["app", "app/api", "app/broken", "app/cli", "app/core", "tests"])
        e = edge(g, "app/api", "app/core")
        self.assertEqual([(r["file"], r["line"]) for r in e["receipts"]], [("app/api/handlers.py", 1), ("app/api/handlers.py", 2)])
        self.assertEqual(e["receipts"][0]["code"], "from app.core.values import double")
        self.assertIsNotNone(edge(g, "app/cli", "app/api"), "relative import resolved")
        self.assertIsNone(edge(g, "app/core", "app/api"))
        self.assertEqual(next(m for m in g["modules"] if m["id"] == "tests")["kind"], "tests")

    def test_public_names_doc_and_syntax_errors(self):
        g = analyze.analyze(project())
        core = next(m for m in g["modules"] if m["id"] == "app/core")
        self.assertEqual(core["doc"], "Core values.")
        self.assertEqual({n["name"] for n in core["names"]}, {"LIMIT", "double"})
        self.assertIn("SyntaxError", g["files"]["app/broken/bad.py"]["error"])

    def test_ripple_is_transitive(self):
        g = analyze.analyze(project())
        self.assertEqual(analyze.dependents(g, ["app/core"]), ["app/api", "app/cli", "tests"])
        self.assertEqual(analyze.dependents(g, ["app/cli"]), [])

    def test_snapshot_diff(self):
        d = project()
        before = analyze.snapshot(d)
        write(os.path.join(d, "app/core/values.py"), "X = 1\n", "a")
        write(os.path.join(d, "app/core/new.py"), "")
        os.remove(os.path.join(d, "README.md"))
        self.assertEqual(analyze.diff(before, analyze.snapshot(d)), (["app/core/new.py"], ["app/core/values.py"], ["README.md"]))

    def test_cached_parse_sees_edits(self):
        d = project()
        self.assertIsNone(edge(analyze.analyze(d), "app/core", "app/cli"))
        write(os.path.join(d, "app/core/values.py"), "from app.cli.main import Cli\n", "a")
        self.assertIsNotNone(edge(analyze.analyze(d), "app/core", "app/cli"), "a changed file is parsed again")
        before = analyze.snapshot(d)
        self.assertIn("app/core/values.py", analyze.snapshot_bytes(d))
        self.assertEqual(analyze.snapshot(d), before, "a warm snapshot matches")


class BlocksTest(unittest.TestCase):
    def test_a_gallery_is_one_block_and_a_flat_catch_all_is_cut_by_imports(self):
        d = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(d)
        files = {"examples/a/a.py": "", "examples/a/tests/test_a.py": "", "examples/b/b.py": "", "examples/b/tests/test_b.py": ""}
        # a flat package of 8 files whose names share no word: two import communities
        files.update({f"pkg/{n}.py": f"from pkg import {m}\n" for n, m in
                      [("alpha", "beta"), ("beta", "gamma"), ("gamma", "alpha"), ("delta", "alpha"),
                       ("north", "south"), ("south", "east"), ("east", "north"), ("west", "north")]})
        for rel, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            write(os.path.join(d, rel), text)
        g = analyze.analyze(d)
        blk = roles.blocks(g, roles.code_files(g))
        self.assertEqual({blk["examples/a/a.py"], blk["examples/b/b.py"]}, {"examples"}, "standalone example projects are one block")
        self.assertEqual(blk["pkg/alpha.py"], blk["pkg/beta.py"])
        self.assertEqual(blk["pkg/north.py"], blk["pkg/south.py"])
        self.assertNotEqual(blk["pkg/alpha.py"], blk["pkg/north.py"], "a flat catch-all is cut where its imports part")


class LearnedRootsTest(unittest.TestCase):
    def test_a_folder_the_project_puts_on_sys_path_is_learned(self):
        d = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(d)
        for sub in ("srv/core", "srv/api", "lab"):
            os.makedirs(os.path.join(d, sub))
        write(os.path.join(d, "srv/core/values.py"), "X = 1\n")
        for i in range(3):  # srv/ is an import root for its own code: `core.values` from srv/api/ resolves through it
            write(os.path.join(d, f"srv/api/h{i}.py"), "from core.values import X\n")
        write(os.path.join(d, "lab/run.py"), "import sys\nsys.path.insert(0, 'srv')\nfrom core.values import X\n")
        g = analyze.analyze(d)
        self.assertEqual(g["roots"], ["srv/"])
        self.assertIn(("lab", "srv/core"), {(e["source"], e["target"]) for e in g["edges"]},
                      "a program that runs with srv/ on sys.path is linked to what it imports")


class FlatProjectTest(unittest.TestCase):
    """Training repos often keep model.py, train.py at the root: each root .py file is its own module."""

    def test_root_files_are_modules_and_fenceable(self):
        d = tempfile.mkdtemp()
        try:
            for name, src in {"model.py": "class GPT: pass\n", "train.py": "from model import GPT\n",
                              "README.md": "x\n"}.items():
                with open(os.path.join(d, name), "w") as f:
                    f.write(src)
            g = analyze.analyze(d)
            self.assertEqual(sorted(m["id"] for m in g["modules"]), ["model.py", "train.py"])
            self.assertEqual([(e["source"], e["target"]) for e in g["edges"]], [("train.py", "model.py")])
            self.assertTrue(scope_guard.allowed("train.py", d, ["train.py"]))
            self.assertFalse(scope_guard.allowed("model.py", d, ["train.py"]))
            self.assertFalse(scope_guard.allowed("README.md", d, ["train.py"]))
        finally:
            shutil.rmtree(d)


class RolesTest(unittest.TestCase):
    def test_a_role_opens_as_a_few_named_parts(self):
        from modfence import roles
        small = ["a/x.py", "a/y.py"]
        self.assertEqual(roles.role_parts(small), {"a/x.py": "x.py", "a/y.py": "y.py"})
        files = [f"ev/{w}_{i}.py" for w in ("round", "study", "watch") for i in range(4)] + [f"ev/misc{i}.py" for i in range(30)]
        parts = roles.role_parts(files)
        self.assertLessEqual(len(set(parts.values())), roles.PART_MAX)
        self.assertEqual({parts[f"ev/round_{i}.py"] for i in range(4)}, {"round"})  # the word as written, not a stem
        self.assertEqual(parts["ev/misc0.py"], "ev/")
        self.assertEqual(parts, roles.role_parts(list(reversed(files))))  # deterministic
        clash = [f"evaluation/x{i}.py" for i in range(9)] + ["backend/evaluation_judge.py", "w/backend/evaluation_judge.py"]
        self.assertEqual(roles.role_parts(clash)["backend/evaluation_judge.py"], "judge", "no part named like a folder")

    def test_entry_points_doors_and_shared_config_are_not_features(self):
        from modfence import roles
        d = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(d)
        for rel, text in {"settings.py": "X = 1\n", "memory.py": "import settings\n", "recorder.py": "import settings\n",
                          "pipeline.py": "import settings, memory\n",
                          "routers/memory_routes.py": "import memory, recorder\n",
                          "app.py": "from routers import memory_routes\n", "main.py": "import app\n"}.items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            write(os.path.join(d, rel), text)
        g = analyze.analyze(d)
        role_of = {"settings.py": "core", "memory.py": "mem", "recorder.py": "rec", "pipeline.py": "pipe",
                   "routers/memory_routes.py": "core", "app.py": "core", "main.py": "core"}
        kind, door_of = roles.kinds(g, role_of)
        self.assertEqual(kind, {"main.py": "entry", "settings.py": "shared", "routers/memory_routes.py": "door"})
        self.assertEqual(door_of, {"routers/memory_routes.py": "mem", "main.py": "core"}, "a door serves the file named like it; an entry, what it imports")
        self.assertEqual(roles.kinds(g, role_of), (kind, door_of))  # deterministic

    def test_areas_hold_every_role_once_in_at_most_seven(self):
        from collections import Counter
        from modfence import roles
        role_of = {f"{r}/f{i}.py": r for r in "abcdefghij" for i in range(3)}
        imports = Counter({frozenset(p): 9 for p in (("a", "b"), ("c", "d"), ("e", "f"), ("g", "h"))})
        groups = roles.suggest_areas(role_of, imports)
        self.assertLessEqual(len(groups), roles.AREA_MAX)
        self.assertEqual(sorted(r for g in groups for r in g), list("abcdefghij"))
        self.assertEqual(groups, roles.suggest_areas(dict(reversed(list(role_of.items()))), imports))  # deterministic
        sizes = [sum(1 for r in role_of.values() if r in g) for g in groups]
        self.assertLessEqual(max(sizes), roles.AREA_CAP * len(role_of) + 3, "no blob")
        together = roles.suggest_areas(role_of, Counter(), [{"a/f0.py", "j/f0.py"}] * 5)
        self.assertTrue(any({"a", "j"} <= set(g) for g in together), "roles that change together share an area")

    def test_runtime_links_find_http_calls_runs_and_copies(self):
        from modfence import roles
        d = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(d)
        body = "".join(f"def step_{i}(x):\n    return x + {i}\n" for i in range(8))
        files = {
            "server/routes.py": "from fastapi import APIRouter\nr = APIRouter(prefix='/v1')\n@r.get('/items/{item_id}')\ndef get(item_id): pass\n",
            "app/client.py": "import urllib.request\ndef fetch(i):\n    return urllib.request.urlopen(f'http://127.0.0.1/v1/items/{i}')\n",
            "tools/run.py": "import subprocess\nsubprocess.run(['python', 'server/routes.py'])\n",
            "server/steps.py": body, "mirror/steps.py": body + "def extra():\n    return 0\n",
            "mirror/routes.py": "from fastapi import APIRouter\nr = APIRouter(prefix='/v1')\n@r.get('/items/{item_id}')\ndef get(item_id): pass\n",
            "mirror/call.py": "URL = '/v1/items/7'\n",
        }
        for rel, text in files.items():
            os.makedirs(os.path.join(d, os.path.dirname(rel)), exist_ok=True)
            write(os.path.join(d, rel), text)
        links = {(l["file"], l["target_file"], l["kind"]) for l in roles.runtime_links(analyze.analyze(d))}
        self.assertIn(("app/client.py", "server/routes.py", "http"), links)  # an f-string path matches a {param} route
        self.assertIn(("tools/run.py", "server/routes.py", "runs"), links)
        self.assertTrue({("mirror/steps.py", "server/steps.py", "copy"), ("server/steps.py", "mirror/steps.py", "copy")} & links)
        self.assertIn(("mirror/call.py", "mirror/routes.py", "http"), links, "a copy calls its own copy's route")
        self.assertNotIn(("mirror/call.py", "server/routes.py", "http"), links)

    def test_blocks_keep_copies_together(self):
        from modfence import roles
        d = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(d)
        body = "".join(f"def watch_{i}(x):\n    return x * {i}\n" for i in range(10))
        for rel, text in {"core/observers/screen.py": body, "win/observers/screen.py": body,
                          "core/memory/store.py": "X = 1\n", "win/ui/page.py": "Y = 2\n"}.items():
            os.makedirs(os.path.join(d, os.path.dirname(rel)), exist_ok=True)
            write(os.path.join(d, rel), text)
        b = roles.blocks(analyze.analyze(d))
        self.assertEqual(b["core/observers/screen.py"], b["win/observers/screen.py"], "a copy is the same job")
        self.assertNotEqual(b["core/memory/store.py"], b["win/ui/page.py"])
        fn, purposes, cost, how = roles.functions(analyze.analyze(d), b, None)  # no model: the deterministic fallback
        self.assertEqual(set(fn), set(b.values()))
        self.assertIsNone(cost)

    def test_project_docs_land_on_the_roles_they_name(self):
        from modfence import docs
        d = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(d)
        for rel, text in {"core/engine.py": "X = 1\n", "ui/window.py": "Y = 2\n", "core/ENGINE.md": "# Engine\nSee engine.py.\n",
                          "README.md": "# App\nRuns ui/window.py.\n"}.items():
            os.makedirs(os.path.join(d, os.path.dirname(rel) or "."), exist_ok=True)
            write(os.path.join(d, rel), text)
        role_of = {"core/engine.py": "r1", "ui/window.py": "r2"}
        v = {x["path"]: x for x in docs.view(d, role_of)["docs"]}
        self.assertEqual(v["core/ENGINE.md"]["boxes"], ["role:r1"], "named by file name and in its folder")
        self.assertEqual(v["README.md"]["boxes"], ["role:r2"], "named by path")
        self.assertIsNone(v["README.md"]["stale"], "no git: stale is N/A, not 0")
        docs.choose(d, "README.md", "role:r2", False)
        docs.choose(d, "README.md", "link:role:r1|role:r2", True)
        v = docs.view(d, role_of)
        self.assertEqual({x["path"]: x["boxes"] for x in v["docs"]}["README.md"], ["link:role:r1|role:r2"])
        self.assertEqual({p for p, *_ in docs.for_fence(d, role_of, ["core/engine.py"])}, {"core/ENGINE.md", "README.md"},
                         "a fence gets its box's docs and the docs on its links")
        docs.add_lesson(d, "core/ENGINE.md", "the cache is per process")
        docs.add_lesson(d, "core/ENGINE.md", "restart after config changes")
        body = open(os.path.join(d, "core/ENGINE.md"), encoding="utf-8").read()
        self.assertEqual(body.count("## Gotchas"), 1)
        self.assertLess(body.index("per process"), body.index("restart after"))
        with self.assertRaises(ValueError):
            docs.safe_doc(d, "../outside.md")

    def test_roles_from_history_keep_what_changes_together(self):
        from modfence import roles
        d = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(d)
        files = [f"{w}/m{i}.py" for w in ("ui", "db", "net", "log") for i in range(3)]
        for f in files:
            os.makedirs(os.path.join(d, os.path.dirname(f)), exist_ok=True)
            write(os.path.join(d, f), "X = 1\n")
        g = analyze.analyze(d)
        together = [{"ui/m0.py", "db/m0.py"}] * 6
        r = roles.by_history(g, most=3, cap=0.6, changes=together)
        self.assertEqual(r["ui/m0.py"], r["db/m0.py"], "folders that change together form one role")
        self.assertLessEqual(len(set(r.values())), 3)
        self.assertEqual(r, roles.by_history(g, most=3, cap=0.6, changes=together))  # deterministic
        self.assertLessEqual(max(list(r.values()).count(v) for v in set(r.values())), 0.6 * len(files) + 3)

    def test_imports_resolve_from_a_subfolder_root(self):
        d = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(d)
        for rel, text in {"backend/kernel/__init__.py": "", "backend/kernel/store.py": "X = 1\n",
                          "backend/observers/screen.py": "from kernel.store import X\n"}.items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            write(os.path.join(d, rel), text)
        self.assertIsNotNone(edge(analyze.analyze(d), "backend/observers", "backend/kernel"),
                             "code run from backend/ imports kernel.store as backend/kernel/store.py")

    def test_words_louvain_and_groupings_are_deterministic(self):
        self.assertEqual({roles.tokens(p)[-1] for p in ("a/segmenter.py", "b/segmentation.py", "c/segment_runner.py")} - {"runn"}, {"segment"})
        w = {(i, j): 1 for g in (range(5), range(5, 10)) for i in g for j in g if i < j}
        w[(4, 5)] = 1
        self.assertEqual(sorted(Counter(roles.louvain(list(range(10)), w).values()).values()), [5, 5])
        g = analyze.analyze(project())
        for name, fn in roles.METHODS.items():
            first = fn(g)
            self.assertEqual(first, fn(g), name)
            self.assertEqual(set(first), set(roles.code_files(g)), name)

    def test_roles_can_be_renamed_and_corrected_without_losing_anything(self):
        d = project()
        g = analyze.analyze(d)
        files = roles.code_files(g)
        roles.save_store(d, roles.to_store({f: "app core" if "/core/" in f else "the_rest:of/it" for f in files}, {}, "test"))
        v = roles.view(d, g)
        self.assertEqual(sorted(r["name"] for r in v["roles"]), ["app core", "the rest of"], "names are tidied to 3 words")
        core = next(r for r in v["roles"] if r["name"] == "app core")
        roles.rename(d, core["id"], "  values   store ")
        for bad in ("", "the rest of", "a b c d", "x" * 25, "a/b"):
            with self.assertRaises(ValueError, msg=bad):
                roles.rename(d, core["id"], bad)
        v = roles.view(d, g)
        renamed = next(r for r in v["roles"] if r["id"] == core["id"])
        self.assertEqual((renamed["name"], renamed["files"]), ("values store", core["files"]), "a rename keeps the files")
        other = next(r for r in v["roles"] if r["id"] != core["id"])
        roles.move(d, "app/cli/main.py", core["id"])
        write(os.path.join(d, "app/core/extra.py"), "def f():\n    return 1\n")
        v = roles.view(d, analyze.analyze(d))
        self.assertIn("app/cli/main.py", next(r for r in v["roles"] if r["id"] == core["id"])["files"])
        self.assertNotIn("app/cli/main.py", next(r for r in v["roles"] if r["id"] == other["id"])["files"])
        self.assertEqual(v["unassigned"], ["app/core/extra.py"], "new files wait to be placed")

    def test_a_function_fence_allows_its_file(self):
        d = project()
        job = runner.Job(d, ["app/core/values.py::double"], "x", analyze.analyze(d), FAKE)
        self.assertEqual((job.editable, job.fn_fence), (["app/core/values.py"], {"app/core/values.py": {"double"}}))
        self.assertIn("function `double` in `app/core/values.py`", job.system_note())


class PurposeTest(unittest.TestCase):
    def test_docstrings_first_then_cached_summaries_until_the_file_changes(self):
        d = project()
        write(os.path.join(d, "app/core/values.py"), '"""Values."""\nLIMIT = 3\n\ndef double(x):\n    """Twice x."""\n    return 2 * x\n\ndef half(x):\n    return x / 2\n')
        g = analyze.analyze(d)
        v = purpose.module_view(d, g, "app/core")
        self.assertEqual([(f["name"], f["source"], f["purpose"]) for f in v["functions"]],
                         [("LIMIT", None, ""), ("double", "doc", "Twice x."), ("half", None, "")])
        self.assertEqual(v["functions"][1]["used_by"], ["app/api"], "from app.core.values import double")
        self.assertEqual(v["undescribed"], 2)
        self.assertFalse(os.path.exists(os.path.join(d, ".modfence")), "viewing does not write")
        self.assertEqual(purpose.describe(d, g, "app/core", FAKE), 0.001)
        v = purpose.module_view(d, g, "app/core")
        self.assertEqual((v["functions"][2]["source"], v["functions"][2]["purpose"]), ("ai", "Does half."))
        self.assertIsNone(purpose.describe(d, g, "app/core", FAKE), "cached: no second call")
        write(os.path.join(d, "app/core/values.py"), "\n", "a")
        self.assertIsNone(purpose.module_view(d, g, "app/core")["functions"][2]["source"], "file changed: summary is stale")


class ScopeGuardTest(unittest.TestCase):
    def test_which_fence_and_which_place(self):
        # mutation testing 2026-11-29: these branches had no test
        d, other = project(), project()
        scope_guard.arm(d, ["@module:core"], True, "core", hook=False, extra={"by": "person", "sessions": {"S": {"files": ["@module:api"]}}})
        self.assertEqual(scope_guard.load_fence(d, "S"), (d, ["@module:core"], ["@module:core"]),
                         "a fence the person set is everyone's, and a sealed one is the third part")
        scope_guard.arm(d, ["@module:core"], False, "core", hook=False, extra={"by": "jit"})
        self.assertEqual(scope_guard.load_fence(d, "S"), (d, ["@module:core"], None), "no place of its own: the project's")
        with mock_env(MODFENCE_ROOT=other, MODFENCE_SCOPE="app/api", MODFENCE_FENCE="app/api", MODFENCE_SEAL="1"):
            self.assertEqual(scope_guard.load_fence(d, "S"), (other, ["app/api"], ["app/api"]), "a run's variables win")
        self.assertIsNone(scope_guard.load_fence(other), "no fence file, no fence")
        scope_guard.arm(other, ["@module:api"], False, "api", hook=False, extra={"by": "jit"})
        here = os.getcwd()
        try:
            os.chdir(d)  # a relative path is no place to look from: the session's folder is
            self.assertEqual(scope_guard.fence_root({"cwd": other, "tool_input": {"file_path": "app/core/values.py"}}), other)
        finally:
            os.chdir(here)
        plain = project()
        os.makedirs(os.path.join(plain, ".git"))  # a main checkout with no fence: the session's project's fence applies
        self.assertEqual(scope_guard.fence_root({"cwd": other, "tool_input": {"file_path": os.path.join(plain, "x.py")}}), other)

    def test_allowed(self):
        d = project()
        self.assertTrue(scope_guard.allowed("app/core/values.py", d, ["app/core"]))
        self.assertTrue(scope_guard.allowed(os.path.join(d, "app", "core", "new.py"), d, ["app/core"]))
        self.assertFalse(scope_guard.allowed("app/api/handlers.py", d, ["app/core"]))
        self.assertFalse(scope_guard.allowed("app/core/../api/handlers.py", d, ["app/core"]))
        self.assertFalse(scope_guard.allowed("../outside.py", d, ["app/core", "."]))
        self.assertFalse(scope_guard.allowed("app/corel/x.py", d, ["app/core"]), "prefix of a name is not inside")
        self.assertTrue(scope_guard.allowed("README.md", d, ["."]))
        self.assertFalse(scope_guard.allowed("app/core/values.py", d, ["."]), "root scope does not include subfolders")
        fence, errors = os.path.join(d, scope_guard.FENCE_FILE), []

        def rearm():
            for k in range(150):
                scope_guard._write_json(fence, {"files": ["app/core"] * (1 + k % 40), "by": "jit"})
        scope_guard._write_json(fence, {"files": ["app/core"], "by": "jit"})
        t = threading.Thread(target=rearm)
        t.start()
        while t.is_alive():
            try:
                scope_guard.load_fence(d)
            except Exception as e:  # noqa: BLE001 - any error here fails the guard closed
                errors.append(repr(e))
        t.join()
        self.assertEqual(errors[:1], [], "another conversation re-arming the fence never makes this one's guard fail")
        if os.name == "nt":  # another drive: outside the project, never an error that blocks every edit (2026-11-19)
            other = ("Z:" if os.path.splitdrive(d)[0].upper() != "Z:" else "Y:") + "/notes/x.py"
            self.assertFalse(scope_guard.allowed(other, d, ["."]))
            from modfence import activity
            self.assertIsNone(activity._relto(other, d))

    def hook(self, event, scope, raw=None):
        env = dict(os.environ, MODFENCE_ROOT=self.d, MODFENCE_SCOPE=os.pathsep.join(scope))
        p = subprocess.run([sys.executable, scope_guard.__file__], input=raw if raw is not None else json.dumps(event),
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 2 if p.stdout.strip() else 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def armed_hook(self, event):
        """Run the hook as an agent started by hand would: no MODFENCE_* variables, the root as its argument."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("MODFENCE_")}
        return subprocess.run([sys.executable, scope_guard.__file__, self.d], input=json.dumps(event),
                              capture_output=True, text=True, env=env)

    def test_arm_and_disarm_keep_the_users_settings(self):
        self.d = project()
        p = os.path.join(self.d, ".claude", "settings.local.json")
        mine = {"permissions": {"allow": ["Bash(ls:*)"]}, "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": "echo mine"}]}]}}
        os.makedirs(os.path.dirname(p))
        write(p, json.dumps(mine))
        for _ in range(2):  # idempotent
            scope_guard.arm(self.d, ["app/core", "app/core/values.py::double"], True, "core")
        s = load(p)
        self.assertEqual(s["permissions"], mine["permissions"])
        self.assertEqual([e["matcher"] for e in s["hooks"]["PreToolUse"]], ["Bash", "*"], "one modfence entry, after the user's")
        self.assertIn(f'"{self.d.replace(os.sep, "/")}"', s["hooks"]["PreToolUse"][1]["hooks"][0]["command"])
        f = load(os.path.join(self.d, ".modfence", "fence.json"))
        self.assertEqual((f["files"], f["sealed"], f["label"]), (["app/core", "app/core/values.py"], True, "core"))
        self.assertTrue(os.path.exists(os.path.join(self.d, ".modfence", ".gitignore")), "the fence file stays out of git")
        scope_guard.arm(self.d, ["app/core"], False, "core")
        self.assertEqual([e["matcher"] for e in load(p)["hooks"]["PreToolUse"]], ["Bash", scope_guard.EDIT_MATCHER],
                         "unsealed: the hook starts only on edits, and replaces the sealed entry")
        for _ in range(2):
            scope_guard.disarm(self.d)
        self.assertEqual(load(p), mine, "only modfence's hook is removed")
        self.assertFalse(os.path.exists(os.path.join(self.d, ".modfence", "fence.json")))
        fresh = project()
        scope_guard.arm(fresh, ["app/core"], False)
        scope_guard.disarm(fresh)
        self.assertFalse(os.path.exists(os.path.join(fresh, ".claude")), "a settings file modfence made is deleted")

    def test_armed_hook_reads_every_agents_payload_and_denies_outside(self):
        self.d = project()
        out = "app/api/handlers.py"
        self.assertEqual(self.armed_hook({"tool_name": "Edit", "tool_input": {"file_path": out}}).returncode, 0, "no fence: allow")
        scope_guard.arm(self.d, ["app/core"], False)
        patch = f"*** Begin Patch\n*** Update File: app/core/values.py\n@@\n-x\n+y\n*** Update File: {out}\n*** End Patch\n"
        shapes = {"claude": {"tool_name": "Write", "tool_input": {"file_path": os.path.join(self.d, out)}},
                  "cursor": {"tool_name": "Delete", "tool_input": {"file_path": out}},
                  "copilot": {"toolName": "edit", "toolArgs": json.dumps({"path": out})},
                  "codex": {"tool_name": "apply_patch", "tool_input": {"command": patch}},
                  "unknown mutating": {"tool_name": "mcp__fs__move_file", "tool_input": {"source": "app/core/values.py"}}}
        for name, ev in shapes.items():
            p = self.armed_hook(ev)
            self.assertEqual(p.returncode, 2, name)
            got = json.loads(p.stdout)
            self.assertEqual((got["hookSpecificOutput"]["permissionDecision"], got["permissionDecision"], got["decision"]),
                             ("deny", "deny", "block"), name)
            self.assertEqual(got["reason"], got["hookSpecificOutput"]["permissionDecisionReason"])
            self.assertIn("modfence", p.stderr, name)
        for ev in ({"toolName": "create", "toolArgs": json.dumps({"path": "app/core/new.py"})},
                   {"tool_name": "apply_patch", "tool_input": {"command": patch.replace(out, "app/core/new.py")}},
                   {"tool_name": "TodoWrite", "tool_input": {}}, {"tool_name": "Glob", "tool_input": {"pattern": "**"}}):
            p = self.armed_hook(ev)
            self.assertEqual((p.returncode, p.stdout), (0, ""), ev)
        scope_guard.disarm(self.d)
        self.assertEqual(self.armed_hook(shapes["codex"]).returncode, 0, "disarmed: allow")

    def test_apply_patch_paths(self):
        text = ("*** Begin Patch\n*** Add File: a/new.py\n+x\n*** Delete File: b/old.py\n*** Update File: c/m.py\n"
                "*** Move to: d/m.py\n@@\n-x\n+y\n*** End Patch")
        self.assertEqual(scope_guard.patch_paths(text), ["a/new.py", "b/old.py", "c/m.py", "d/m.py"])

    def test_hook_denies_outside_and_allows_inside_and_reads(self):
        self.d = project()
        out = self.hook({"tool_name": "Edit", "tool_input": {"file_path": os.path.join(self.d, "app/api/handlers.py")}}, ["app/core"])
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("outside the modules you may edit", out["permissionDecisionReason"])
        self.assertIsNone(self.hook({"tool_name": "Write", "tool_input": {"file_path": "app/core/new.py"}}, ["app/core"]))
        self.assertIsNone(self.hook({"tool_name": "Read", "tool_input": {"file_path": "app/api/handlers.py"}}, ["app/core"]))
        self.assertIsNone(self.hook({"tool_name": "Bash", "tool_input": {"command": "ls"}}, ["app/core"]))

    def test_sealed_run_hides_other_modules_but_gives_their_interface(self):
        self.d = project()
        seal = lambda ev: scope_guard.decide(ev, self.d, ["app/api"], fence=["app/api"])
        read = lambda p: seal({"tool_name": "Read", "tool_input": {"file_path": os.path.join(self.d, p)}})
        out = read("app/core/values.py")
        self.assertIn("modfence seal", out)
        self.assertIn("def double(x)", out, "the denial carries the interface instead of the code")
        self.assertNotIn("return 2 * x", out)
        for ok in ("app/api/handlers.py", "tests/test_api.py", "README.md"):
            self.assertIsNone(read(ok), ok)
        self.assertIsNotNone(seal({"tool_name": "Grep", "tool_input": {"pattern": "x"}}), "a search of the whole project")
        self.assertIsNone(seal({"tool_name": "Grep", "tool_input": {"pattern": "x", "path": "app/api"}}))
        bash = lambda c: seal({"tool_name": "Bash", "tool_input": {"command": c}})
        self.assertIsNone(bash("python -m pytest -q"))
        self.assertIsNone(bash(runner.show_command() + " app/core/values.py::double"))
        for bad in ("cat app/core/values.py", "python -m pytest; cat app/core/values.py", "python -c 'print(1)'"):
            self.assertIsNotNone(bash(bad), bad)
        self.assertIsNone(scope_guard.decide({"tool_name": "Read", "tool_input": {"file_path": "app/core/values.py"}}, self.d, ["app/api"]),
                          "unsealed runs read freely")
        shown = subprocess.run([sys.executable, runner.SHOW, "app/core/values.py::double"],
                               capture_output=True, text=True, env=dict(os.environ, MODFENCE_ROOT=self.d))
        self.assertEqual(shown.stdout.strip(), "def double(x)", shown.stderr)

    def test_brief_lists_what_the_fence_uses_and_must_keep(self):
        d = project()
        g = analyze.analyze(d)
        b = brief.brief(g, ["app/api"], "sig")
        self.assertIn("def double(x)", b)
        self.assertIn("handle(x)  <- app/cli, tests", b, "the contract: who relies on the fence")
        self.assertNotIn("return 2 * x", b)
        ids = brief.brief(g, ["app/api"])  # the default, chosen by bench/brief_probe.py
        self.assertIn("double(x)", ids)
        self.assertIn("KEEP handle(x) <M0,M2", ids)
        self.assertIn("M0=app/cli", ids)
        tiny = brief.render_sig(brief.facts(g, ["app/api"]), budget=10)
        self.assertIn("also: double", tiny, "past the budget, names only")
        job = runner.Job(d, ["app/api"], "x", g, FAKE, phase="build")
        self.assertIn("Read|Grep|Bash", load(job._settings_file())["hooks"]["PreToolUse"][0]["matcher"])
        self.assertIn("This run is sealed", job.system_note())
        explain = runner.Job(d, ["app/api"], "x", g, FAKE, read_only=True)
        self.assertFalse(explain.sealed, "Explain reads everything")
        self.assertFalse(runner.Job(d, ["app/api"], "x", g, FAKE, seal=False).sealed)

    def test_contract_breaks_only_for_names_other_modules_use(self):
        d = project()
        g = analyze.analyze(d)
        old = b'"""Values."""\nLIMIT = 3\n\ndef double(x):\n    return 2 * x\n\ndef _helper(a):\n    return a\n'
        case = lambda new: brief.contract_breaks(g, {"app/core/values.py": (old, new)})
        self.assertEqual(case(old.replace(b"return 2 * x", b"return x + x")), [], "a body change keeps the contract")
        self.assertEqual(case(old.replace(b"def _helper(a)", b"def _helper(a, b)")), [], "nobody else uses _helper")
        got = case(old.replace(b"def double(x)", b"def double(x, factor)"))
        self.assertEqual([(b["name"], b["change"]) for b in got], [("double", "new required parameter factor")])
        self.assertEqual(got[0]["users"], ["app/api/handlers.py:1"])
        self.assertEqual(case(old.replace(b"def double(x)", b"def double(x, factor=2)")), [], "an optional parameter is fine")
        self.assertEqual([b["change"] for b in case(old.replace(b"def double(x)", b"def twice(x)"))], ["removed"])
        self.assertEqual([b["change"] for b in case(old.replace(b"def double(x)", b"def double(y)"))], ["parameter x removed", "new required parameter y"])
        self.assertEqual(case(old.replace(b"def double(x):\n    return 2 * x", b"from app.core.other import double")), [], "re-exported")
        # false alarms a replay of requests' history found, now not raised:
        sig = lambda src: brief.signatures(src.encode())
        self.assertEqual(brief.breaks(sig("class D(MutableMapping): pass")["D"], sig("class D(MutableMapping[str, T]): pass")["D"]), [],
                         "a base made generic")
        self.assertEqual(brief.breaks(sig("class J(cookielib.CookieJar): pass")["J"], sig("class J(CookieJar): pass")["J"]), [])
        self.assertEqual(brief.breaks(sig("class S(List[T]): pass")["S"], sig("class S(list[T]): pass")["S"]), [], "typing alias (rich)")
        self.assertEqual(brief.breaks(sig("class J:\n    pass")["J"], sig("class J:\n    _policy: int")["J"]), [],
                         "annotations on a plain class are not constructor parameters")
        self.assertEqual(brief.breaks(sig("@dataclass\nclass P:\n    x: int")["P"], sig("@dataclass\nclass P:\n    x: int\n    y: int")["P"]),
                         ["new required parameter y"], "a dataclass field is")
        self.assertIn("chardet", sig("if TYPE_CHECKING:\n    import chardet\nelse:\n    chardet = None"), "names inside if blocks")
        write(os.path.join(d, "app/cli/extra.py"), "from app.core import values as v\n\ndef go():\n    return v.double(1) + v.LIMIT\n")
        g = analyze.analyze(d)
        got = brief.contract_breaks(g, {"app/core/values.py": (old, old.replace(b"def double(x)", b"def double(x, factor)"))})
        self.assertIn("app/cli/extra.py:4", got[0]["users"], "a use through a module alias (v.double) counts")

    def test_hook_fails_closed(self):
        self.d = project()
        self.assertEqual(self.hook(None, ["app/core"], raw="not json")["permissionDecision"], "deny")
        self.assertEqual(self.hook({"tool_name": "Edit", "tool_input": {}}, ["app/core"])["permissionDecision"], "deny")


def run_job(root, scope, prompt):
    job = runner.Job(root, scope, prompt, analyze.analyze(root), FAKE).start()
    deadline = time.time() + 30
    while not job.done and time.time() < deadline:
        time.sleep(0.05)
    assert job.done, "job did not finish"
    return job


class RunnerTest(unittest.TestCase):
    def test_context_note_names_neighbours_with_receipts(self):
        d = project()
        note = runner.context_note(analyze.analyze(d), ["app/core"], task="make double take a factor")
        self.assertIn("`app/core/`", note)
        self.assertIn("Used by: `app/api`", note)
        self.assertIn("app/core/values.py:4 double", note, "the function the task names is pointed at")
        self.assertLess(len(note) // 4, 400, "the note is read again on every turn: a few lines (golden rule 7)")
        self.assertIn(runner.LEAN_RULE, note, "edit runs carry the lean rule (golden rule 7)")
        self.assertNotIn(runner.LEAN_RULE, runner.context_note(analyze.analyze(d), ["app/core"], read_only=True))
        self.assertNotIn(runner.LEAN_RULE, runner.context_note(analyze.analyze(d), ["app/core"], lean=False))

    def test_a_blocked_edit_becomes_a_request_with_its_reason(self):
        d = project()
        g = analyze.analyze(d)
        job = runner.Job(d, ["app/core"], "x", g, None)
        other = "app/api/handlers.py"
        job.events = [{"kind": "tool", "id": "t1", "name": "Edit", "detail": os.path.join(d, other)},
                      {"kind": "tool_result", "id": "t1", "denied": True, "text": f"modfence scope: {other} is outside"},
                      {"kind": "text", "text": f"Done inside.\nNEED {other}: pass the new field through\n"}]
        self.assertEqual(job.requests(), [{"path": other, "why": "pass the new field through"}])
        self.assertIn("NEED <path>", scope_guard.decide({"tool_name": "Edit", "tool_input": {"file_path": os.path.join(d, other)}}, d, ["app/core"]))

    def test_run_streams_events_and_reports_changes(self):
        d = project()
        job = run_job(d, ["app/core"], "please edit app/core/values.py and edit app/api/handlers.py")
        kinds = [e["kind"] for e in job.events]
        for k in ("status", "text", "tool", "tool_result", "result", "changes", "done"):
            self.assertIn(k, kinds)
        self.assertEqual("".join(e["text"] for e in job.events if e["kind"] == "text"), "Looking at the module.")
        ch = next(e for e in job.events if e["kind"] == "changes")
        self.assertEqual(ch["modified"], ["app/api/handlers.py", "app/core/values.py"])
        self.assertEqual(ch["outside_scope"], ["app/api/handlers.py"], "a change the hook could not see is still reported")
        self.assertEqual(ch["modules"], ["app/api", "app/core"])
        self.assertIn("app/cli", ch["ripple"])
        argv = load(os.path.join(d, ".modfence", "fake_argv.json"))
        self.assertIn("--settings", argv["argv"])
        self.assertEqual(argv["scope"], "app/core")
        self.assertFalse([f for f in os.listdir(os.path.join(d, ".modfence")) if f.startswith("settings-")], "settings file removed")

    def test_sessions_resume_history_and_forget(self):
        d = project()
        run_job(d, ["app/core"], "first")
        self.assertEqual(runner.load_sessions(d)["app/core"], "fake-session-1")
        run_job(d, ["app/core"], "second")
        argv = load(os.path.join(d, ".modfence", "fake_argv.json"))["argv"]
        self.assertEqual(argv[argv.index("--resume") + 1], "fake-session-1")
        hist = runner.load_history(d, ["app/core"])
        self.assertEqual([h["prompt"] for h in hist], ["first", "second"])
        self.assertEqual(runner.load_history(d, ["app/api"]), [], "each scope has its own conversation")
        runner.forget(d, ["app/core"])
        self.assertNotIn("app/core", runner.load_sessions(d))
        self.assertEqual(runner.load_history(d, ["app/core"]), [])

    def test_run_is_stored_with_diff_and_can_be_reverted(self):
        d = project()
        original = analyze.read_text(os.path.join(d, "app/core/values.py"))
        job = run_job(d, ["app/core"], "edit app/core/values.py and edit app/core/new.py")
        ch = next(e for e in job.events if e["kind"] == "changes")
        files = {f["path"]: f for f in ch["files"]}
        self.assertEqual(files["app/core/values.py"]["status"], "modified")
        self.assertEqual((files["app/core/values.py"]["plus"], files["app/core/values.py"]["minus"]), (1, 0))
        self.assertEqual(files["app/core/new.py"]["status"], "added")
        self.assertIn("+# edited by fake claude", runner.run_diff(d, ch["run"], "app/core/values.py"))
        with self.assertRaises(LookupError):
            runner.run_diff(d, ch["run"], "README.md")
        reverted, skipped = runner.revert_run(d, ch["run"])
        self.assertEqual(sorted(reverted), ["app/core/new.py", "app/core/values.py"])
        self.assertEqual(analyze.read_text(os.path.join(d, "app/core/values.py")), original)
        self.assertFalse(os.path.exists(os.path.join(d, "app/core/new.py")))
        self.assertEqual(runner.revert_run(d, ch["run"])[0], [], "a second revert changes nothing")

    def test_revert_leaves_files_edited_after_the_run(self):
        d = project()
        job = run_job(d, ["app/core"], "edit app/core/values.py")
        run = next(e for e in job.events if e["kind"] == "changes")["run"]
        write(os.path.join(d, "app/core/values.py"), "Y = 2\n", "a")
        reverted, skipped = runner.revert_run(d, run)
        self.assertEqual(reverted, [])
        self.assertEqual(skipped[0]["path"], "app/core/values.py")
        with self.assertRaises(LookupError):
            runner.revert_run(d, "../../etc")

    def test_versions_keep_prompt_and_revert(self):
        d = project()
        run_job(d, ["app/cli"], "explain only")  # no files changed: not a version
        job = run_job(d, ["app/core"], "edit app/core/values.py")
        vs = runner.versions(d)
        self.assertEqual(len(vs), 1)
        self.assertEqual((vs[0]["prompt"], vs[0]["modules"]), ("edit app/core/values.py", ["app/core"]))
        self.assertIn("app/api", vs[0]["ripple"])
        runner.revert_run(d, vs[0]["run"])
        self.assertEqual(runner.versions(d)[0]["reverted"], ["app/core/values.py"])

    def test_test_command_picks_pytest_unittest_or_override(self):
        d = project()
        self.assertEqual(runner.test_command(d)[1:4], ["-m", "unittest", "discover"])
        write(os.path.join(d, "conftest.py"), "")
        self.assertEqual(runner.test_command(d)[1:3], ["-m", "pytest"])
        os.environ["MODFENCE_TEST_CMD"] = "make test"
        try:
            self.assertEqual(runner.test_command(d), "make test")
        finally:
            del os.environ["MODFENCE_TEST_CMD"]
        e = tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(e)
        self.assertIsNone(runner.test_command(e))
        self.assertIsNone(runner.run_tests(e)[0], "no tests: nothing to check, never a failure")

    def test_read_only_run_may_edit_nothing(self):
        d = project()
        job = runner.Job(d, ["app/core"], "edit app/core/values.py", analyze.analyze(d), FAKE, read_only=True).start()
        while not job.done:
            time.sleep(0.05)
        self.assertEqual(load(os.path.join(d, ".modfence", "fake_argv.json"))["scope"], "")
        argv = load(os.path.join(d, ".modfence", "fake_argv.json"))["argv"]
        self.assertIn("read-only session", argv[argv.index("--append-system-prompt") + 1])
        ch = next(e for e in job.events if e["kind"] == "changes")
        self.assertEqual(ch["outside_scope"], ["app/core/values.py"], "any edit in read-only mode is outside the scope")

    def test_changes_are_named_per_function(self):
        d = project()
        job = run_job(d, ["app/core"], "edit app/core/values.py and edit app/core/new.py")
        files = {f["path"]: f for f in next(e for e in job.events if e["kind"] == "changes")["files"]}
        self.assertEqual(files["app/core/values.py"]["funcs"], [{"name": "(module level)", "kind": "code", "status": "changed"}])
        self.assertEqual(files["app/core/new.py"]["funcs"], [], "a new file with only a comment has no functions")
        before = b"X = 1\n\ndef a():\n    return 1\n\nclass K:\n    def m(self):\n        return 1\n"
        after = b"X = 2\n\ndef a():\n    return 2\n\nclass K:\n    def m(self):\n        return 1\n\n    def n(self):\n        pass\n"
        self.assertEqual(analyze.function_changes(before, after), [
            {"name": "K.n", "kind": "method", "status": "added"}, {"name": "X", "kind": "const", "status": "changed"},
            {"name": "a", "kind": "def", "status": "changed"}])
        self.assertIsNone(analyze.function_changes(before, b"def (:"), "unparsable: no function list, not a wrong one")

    def test_plan_phase_reads_only_and_returns_a_plan(self):
        d = project()
        job = runner.Job(d, ["app/core"], "make double faster", analyze.analyze(d), FAKE, phase="plan").start()
        while not job.done:
            time.sleep(0.05)
        self.assertEqual(load(os.path.join(d, ".modfence", "fake_argv.json"))["scope"], "", "planning may edit nothing")
        plan = next(e for e in job.events if e["kind"] == "plan")["plan"]
        self.assertEqual(plan["questions"][0]["recommended"], 0)
        self.assertEqual(plan["plan"]["functions"][0]["name"], "double")
        self.assertFalse([e for e in job.events if e["kind"] == "text"], "the raw JSON is not streamed as text")
        self.assertEqual(runner.load_sessions(d)["app/core"], "fake-plan", "the build resumes the planning session")
        self.assertIsNone(runner.parse_plan("no json here"))

    def test_build_phase_adds_the_done_check_hook(self):
        d = project()
        job = runner.Job(d, ["app/core"], "x", analyze.analyze(d), FAKE, phase="build")
        hooks = load(job._settings_file())["hooks"]
        self.assertIn("done_check.py", hooks["Stop"][0]["hooks"][0]["command"])
        self.assertIn("Do not run the whole suite yourself", job.system_note(), "the agent is told the check runs the tests")
        self.assertNotIn("Stop", load(runner.Job(d, ["app/core"], "x", analyze.analyze(d), FAKE)._settings_file())["hooks"])

    def test_done_check_blocks_once_then_lets_the_agent_stop(self):
        d = project()
        write(os.path.join(d, "tests/__init__.py"), "")  # without it discover finds no test, which also reads as a failure
        write(os.path.join(d, "tests/test_fail.py"), "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.fail('no')\n")
        env = dict(os.environ, MODFENCE_ROOT=d, MODFENCE_RUN="r1")
        hook = os.path.join(os.path.dirname(HERE), "modfence", "done_check.py")
        first = subprocess.run([sys.executable, hook], input='{"stop_hook_active": false}', capture_output=True, text=True, env=env)
        self.assertEqual(json.loads(first.stdout)["decision"], "block")
        second = subprocess.run([sys.executable, hook], input='{"stop_hook_active": true}', capture_output=True, text=True, env=env)
        self.assertEqual(second.stdout.strip(), "", "a second stop is let through")
        rec = [json.loads(l) for l in analyze.read_text(os.path.join(d, ".modfence/runs/r1/checks.jsonl")).splitlines()]
        self.assertEqual([(r["ok"], r["blocked"]) for r in rec], [(False, 1), (False, 0)])
        self.assertIn("failures=1", rec[0]["summary"], "blocked by the failing test, not by finding no tests")

    def test_done_check_runs_the_tests_of_the_fence_and_its_users(self):
        d = project()
        ok = "import unittest\n{imp}\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"
        write(os.path.join(d, "tests/__init__.py"), "")  # unittest discover needs a package since Python 3.11
        write(os.path.join(d, "tests/test_api.py"), ok.format(imp="from app.api.handlers import handle"))
        write(os.path.join(d, "tests/test_cli.py"), ok.format(imp="from app.cli.main import Cli"))
        write(os.path.join(d, "tests/test_fail.py"), "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.fail('no')\n")
        g = analyze.analyze(d)
        self.assertEqual(runner.select_tests(g, ["app/core"]), {"files": ["tests/test_api.py", "tests/test_cli.py"],
                                                                 "fence": ["app/core"], "users": ["app/api", "app/cli"]})
        self.assertIsNone(runner.select_tests(g, ["app/broken"]), "no test imports it: the full suite runs")
        self.assertFalse(runner.run_tests(d)[0], "the full suite fails")
        self.assertTrue(runner.run_tests(d, files=["tests/test_api.py", "tests/test_cli.py"])[0])
        env = dict(os.environ, MODFENCE_ROOT=d, MODFENCE_RUN="r1", MODFENCE_SCOPE="app/core")
        hook = os.path.join(os.path.dirname(HERE), "modfence", "done_check.py")
        p = subprocess.run([sys.executable, hook], input="{}", capture_output=True, text=True, env=env)
        self.assertEqual(p.stdout.strip(), "", "the selected tests pass")
        rec = json.loads(analyze.read_text(os.path.join(d, ".modfence/runs/r1/checks.jsonl")))
        self.assertEqual((rec["ok"], rec["selected"]["files"], rec["selected"]["users"]),
                         (True, ["tests/test_api.py", "tests/test_cli.py"], ["app/api", "app/cli"]))

    def test_done_check_asks_once_for_a_test_of_new_branching_code(self):
        d = project()
        write(os.path.join(d, "tests/__init__.py"), "")
        write(os.path.join(d, "tests/test_api.py"), "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n")
        start = runner.fence_texts(d, ["app/core"])
        self.assertIn("tests/test_api.py", start, "tests are in the baseline even outside the fence")
        os.makedirs(os.path.join(d, ".modfence/runs/r2"))
        write(os.path.join(d, ".modfence/runs/r2/start.json"), json.dumps(start))
        write(os.path.join(d, "app/core/values.py"), "def clamp(x):\n    return x if x < LIMIT else LIMIT\n\ndef plain():\n    return 1\n", "a")
        now = runner.fence_texts(d, ["app/core"])
        self.assertEqual(runner.untested(start, now), ["app/core/values.py::clamp"], "plain() does not branch")
        env = dict(os.environ, MODFENCE_ROOT=d, MODFENCE_RUN="r2", MODFENCE_SCOPE="app/core")
        hook = os.path.join(os.path.dirname(HERE), "modfence", "done_check.py")
        first = subprocess.run([sys.executable, hook], input='{"stop_hook_active": false}', capture_output=True, text=True, env=env)
        self.assertIn("app/core/values.py::clamp", json.loads(first.stdout)["reason"])
        second = subprocess.run([sys.executable, hook], input='{"stop_hook_active": true}', capture_output=True, text=True, env=env)
        self.assertEqual(second.stdout.strip(), "", "a second stop is let through")
        rec = [json.loads(l) for l in analyze.read_text(os.path.join(d, ".modfence/runs/r2/checks.jsonl")).splitlines()]
        self.assertEqual([(r["ok"], r["blocked"], r["untested"]) for r in rec],
                         [(True, 1, ["app/core/values.py::clamp"]), (True, 0, ["app/core/values.py::clamp"])])
        write(os.path.join(d, "tests/test_api.py"), "# covers clamp\n", "a")
        self.assertEqual(runner.untested(start, runner.fence_texts(d, ["app/core"])), [], "a test changed: no gate")

    def test_a_run_drafts_its_commit_message(self):
        files = [{"path": "app/observer/cam.py", "status": "modified", "funcs": [
                     {"name": "frame_rate", "kind": "def", "status": "added"}, {"name": "capture", "kind": "def", "status": "changed"}]},
                 {"path": "app/ui/view.py", "status": "modified", "funcs": [{"name": "View.draw", "kind": "method", "status": "changed"}]},
                 {"path": "README.md", "status": "modified", "funcs": None}]
        self.assertEqual(runner.commit_message(files),
                         "observer: add frame_rate(); change capture()\n\n- app/ui/view.py: change View.draw()\n- README.md: modified")
        many = [{"path": "a/b.py", "status": "modified", "funcs": [{"name": f"function_{i}", "kind": "def", "status": "added"} for i in range(9)]}]
        subject = runner.commit_message(many)
        self.assertLessEqual(len(subject), 72)
        self.assertTrue(subject.startswith("a: add function_0(), ") and subject.endswith(" ..."))
        self.assertIsNone(runner.commit_message([]))
        d = project()
        job = run_job(d, ["app/core"], "edit app/core/values.py and edit README.md")
        ch = next(e for e in job.events if e["kind"] == "changes")
        self.assertEqual(ch["commit_message"], "core: update values.py\n\n- README.md: modified")
        self.assertEqual(runner.load_run(d, ch["run"])["commit_message"], ch["commit_message"])

    def test_reading_state_creates_nothing(self):
        d = project()
        self.assertEqual(runner.load_history(d, ["app/core"]), [])
        self.assertEqual(runner.load_sessions(d), {})
        self.assertFalse(os.path.exists(os.path.join(d, ".modfence")), "browsing a project must not write to it")

    def test_missing_cli_is_an_error_event(self):
        d = project()
        job = runner.Job(d, ["app/core"], "hi", analyze.analyze(d), os.path.join(d, "no-such-claude")).start()
        while not job.done:
            time.sleep(0.05)
        self.assertTrue(any(e["kind"] == "error" and "not found" in e["text"] for e in job.events))


class HandoffTest(unittest.TestCase):
    def test_the_map_as_text_for_agents_is_capped_and_deterministic(self):
        from modfence import handoff, roles
        d = project()
        g = analyze.analyze(d)
        self.assertIn("no module map yet", handoff.build(d, g), "no functions yet: a note, not an empty map")
        store = roles.to_store({f: ("core" if f.startswith("app/core") else "api") for f in roles.code_files(g)}, {"core": "Values."}, "test")
        store["areas"] = {"a1": {"name": "engine", "purpose": "Computes values.", "roles": ["r2"]},
                          "a2": {"name": "surface", "purpose": "Serves them.", "roles": ["r1"]}}
        roles.save_store(d, store)
        text = handoff.build(d, g)
        self.assertEqual(text, handoff.build(d, g))
        self.assertLessEqual(len(text), handoff.BUDGET)
        for want in ("## Functions", "- engine", "- surface", "roles: core", "surface -> engine: imports"):
            self.assertIn(want, text)


class ModulesTest(unittest.TestCase):
    def test_modules_md_round_trips_and_leads_the_map(self):
        from modfence import modules, roles
        d = project()
        g = analyze.analyze(d)
        code = roles.code_files(g)
        store = roles.to_store({f: ("core" if f.startswith("app/core") else "api") for f in code}, {}, "test")
        rid = {r["name"]: k for k, r in store["roles"].items()}
        store["areas"] = {"a1": {"name": "engine", "purpose": "Computes values.", "roles": [rid["core"]]},
                          "a2": {"name": "surface", "purpose": "Serves them.", "roles": [rid["api"]]}}
        roles.save_store(d, store)
        mods = modules.from_store(store, code)
        self.assertEqual(mods[0]["paths"], ["app/core/"], "a folder one module holds is one line")
        modules.save(d, mods)
        back = modules.load(d)
        self.assertEqual([(m["name"], m["purpose"], m["paths"]) for m in back], [(m["name"], m["purpose"], m["paths"]) for m in mods])
        for f in code:
            self.assertEqual(modules.owner(back, f), "engine" if f.startswith("app/core") else "surface")
        self.assertIsNone(modules.owner(back, "app/core/tests/test_values.py"), "tests belong to no module")
        self.assertTrue(modules.match(".claude-plugin/", ".claude-plugin/plugin.json"), "a dot folder keeps its dot")
        self.assertTrue(modules.match("./app/", "app/core/values.py"))
        self.assertEqual(modules.owner([{"name": "a", "paths": ["app/"]}, {"name": "b", "paths": ["app/core/values.py"]}],
                                       "app/core/values.py"), "b", "the longest line wins")
        self.assertTrue(os.path.isfile(os.path.join(d, ".mod", "project.mod")), ".mod/project.mod replaces MODULES.md")
        self.assertFalse(os.path.exists(os.path.join(d, modules.FILE)))
        back[1]["name"] = "front"  # renamed on the page
        modules.save(d, back)
        v = roles.view(d, g)
        self.assertTrue(v["modules_file"])
        self.assertEqual(sorted(a["name"] for a in v["areas"]), ["engine", "front"], "the map reads the project's .mod")
        names = {a["id"]: a["name"] for a in v["areas"]}
        self.assertEqual(names[v["file_area"]["app/core/values.py"]], "engine", "a box holds the files MODULES.md gives it")


class ModTest(unittest.TestCase):
    """.mod: the agent writes what it understood, waits for the person's answer on the page, never asks twice."""

    def test_an_intent_waits_for_the_answer_and_is_not_asked_again(self):
        from modfence import mod
        d = project()
        mod.save_intent(d, "r1", {"words": "rerun the bench", "candidates": [{"name": "one try"}]})
        code, text = mod.wait(d, "r1", seconds=0)
        self.assertEqual(code, 2)
        self.assertIn("2 or 3 distinct readings", text, "a bad file comes back with what to fix")
        self.assertTrue(any("scale" in p for p in mod.problems({"words": "w", "candidates": [{"name": "a", "evidence": "e", "scale": "10x smaller"}, {"name": "b", "evidence": "e"}]})),
                        "a scale that is not an object is sent back to fix (end to end it crashed the reply)")
        self.assertIn("Its values", mod.reply({"candidates": [{"name": "a", "differs": {"lr": 0.001}, "scale": "10x"}], "choice": {"kind": "pick", "index": 0}}))
        intent = {"words": "rerun the bench",
                  "candidates": [{"name": "one try", "evidence": "the user said 'rerun'", "differs": {"runs": "1"}},
                                 {"name": "full grid", "evidence": "results_rich2.jsonl", "differs": {"runs": "60"}}],
                  "settings": [{"key": "model", "value": "sonnet", "source": "default", "from": None},
                               {"key": "runs", "value": "3", "source": "memory", "at": "2026-11-10", "from": None}],
                  "scale": {"pick": "full", "runs": 60}}
        mod.save_intent(d, "r1", intent)
        self.assertEqual(mod.wait(d, "r1", seconds=0)[0], 3, "no answer yet: the agent stops instead of guessing")
        up, mod.page_up = mod.page_up, lambda: False
        try:
            t0 = time.time()
            code, text = mod.wait(d, "r1", seconds=30)
            self.assertEqual(code, 3)
            self.assertLess(time.time() - t0, 5, "no page served: no 110 s wait for nobody")
            self.assertIn("AskUserQuestion", text, "no page: ask in the agent's own question tool")
            self.assertIn("mod answer", text, "and write the answer back")
            self.assertNotIn("8765", text, "never sent to open a page")
        finally:
            mod.page_up = up
        self.assertEqual(mod.load_intent(d, "r1")["status"], "waiting")
        self.assertIn("waiting_at", mod.load_intent(d, "r1"), "the page counts down from when the agent started waiting")
        with self.assertRaises(ValueError):
            mod.answer(d, "r1", {"kind": "pick", "index": 5})
        mod.answer(d, "r1", {"kind": "pick", "index": 1}, {"runs": "2"})
        code, text = mod.wait(d, "r1", seconds=0)
        self.assertEqual(code, 0)
        self.assertIn('"full grid"', text)
        self.assertIn("runs=2 (changed by the user)", text)
        self.assertNotIn("runs=60", text, "the value the person typed wins over the reading's own")
        mod.save_intent(d, "r2", {**intent, "settings": [], "candidates": [{**c, "scale": {"pick": "one", "runs": 1}} if k == 0 else c for k, c in enumerate(intent["candidates"])]})
        mod.answer(d, "r2", {"kind": "pick", "index": 0, "differs": {"seed": "7"}, "weights": {"0": 9}})
        text = mod.wait(d, "r2", seconds=0)[1]
        self.assertIn("Its values: runs=1; seed=7 (changed by the user)", text, "the picked reading's values travel with it")
        self.assertIn("Scale: one, 1 run.", text, "a reading's own scale beats the intent's")
        self.assertIn("one try=9", text)
        self.assertEqual(text.count("runs="), 1, "a value is said once, not again under Settings")
        mod.save_intent(d, "r3", {**intent, "settings": [{"key": "runs", "value": "3", "source": "default", "from": None},
                                                         {"key": "model", "value": "sonnet", "source": "default", "from": None}]})
        mod.answer(d, "r3", {"kind": "own", "text": "just 2 runs"})
        text = mod.wait(d, "r3", seconds=0)[1]
        self.assertNotIn("runs=3", text, "own words are not contradicted by a value the readings disagreed on")
        self.assertIn("model=sonnet", text, "a value every reading shares still goes with them")
        settings = {s["key"]: s for s in mod.load_project(d)["settings"]}
        self.assertEqual((settings["runs"]["value"], settings["runs"]["source"]), ("2", "user"), "confirmed once, for good")
        self.assertNotIn("model", settings, "a default the person did not touch is not a confirmation")
        mod.confirm(d, [{"key": "blank", "value": None, "source": "guess"}])
        self.assertNotIn("blank", {s["key"] for s in mod.load_project(d)["settings"]}, "a blank is never confirmed")
        mod.save_intent(d, "r0", {**intent, "status": "answered", "waiting_at": "x", "choice": {"kind": "own", "text": "just one run"}})
        os.utime(mod.intent_path(d, "r0"), (time.time() + 60, time.time() + 60))  # the newest intent
        from modfence import jit
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            jit.hook(json.dumps({"cwd": d, "prompt": "continue"}))
        self.assertIn("just one run", buf.getvalue(), "an answer the agent missed comes with the next prompt")
        self.assertIsNone(mod.undelivered(d), "and only once")
        mod.save_intent(d, "r0", {**intent, "status": "answered", "choice": {"kind": "own", "text": "no shell here"}})
        os.utime(mod.intent_path(d, "r0"), (time.time() + 90, time.time() + 90))
        self.assertIn("no shell here", mod.undelivered(d), "an agent with no shell never waited: its answer still comes")
        os.remove(mod.intent_path(d, "r0"))
        ctx = mod.context(d)
        self.assertIn("runs=2", ctx)
        self.assertNotIn("mod wait", ctx, "the rules for stopping come only with a task that leaves a value open")
        self.assertLess(len(ctx) // 4, 150, "a session's start note stays small (golden rule 8)")
        self.assertTrue(os.path.isfile(os.path.join(d, ".mod", ".gitignore")), ".mod stays out of git unless the person shares it")


class JitTest(unittest.TestCase):
    """The task picks the fence (golden rules 4 and 6): no model, and a fence the person set is never replaced."""

    def setUp(self):
        from modfence import jit
        self.jit, self.d = jit, project()
        write(os.path.join(self.d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## api\n- app/api/\n\n## cli\n- app/cli/\n")
        write(os.path.join(self.d, "app/core/values.py"),
              '"""Values."""\nLIMIT = 3\n\ndef double_value(x):\n    """Double a value, capped at the limit."""\n    return min(2 * x, LIMIT)\n')
        self.fence = os.path.join(self.d, ".modfence", "fence.json")

    def hook(self, prompt):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.jit.hook(json.dumps({"cwd": os.path.join(self.d, "app"), "prompt": "/modfence " + prompt}))
        return buf.getvalue()

    def test_the_task_fences_its_module_and_says_why(self):
        out = json.loads(self.hook("double_value should respect the limit when doubling a value"))
        self.assertIn("core", out["systemMessage"])
        self.assertIn("app/core/values.py:4 double_value", out["hookSpecificOutput"]["additionalContext"])
        f = load(self.fence)
        self.assertEqual((f["files"], f["by"]), (["@module:core"], "jit"))
        self.assertFalse(os.path.exists(os.path.join(self.d, ".claude")), "the plugin's own hook enforces it: no settings written")
        self.assertIsNotNone(scope_guard.decide({"tool_name": "Edit", "tool_input": {"file_path": "app/api/handlers.py"}}, self.d, f["files"]))
        self.assertIsNone(scope_guard.decide({"tool_name": "Write", "tool_input": {"file_path": ".mod/intents/x.mod"}}, self.d, f["files"]),
                          "an intent can always be written: TinyDB K3, the fence blocked the question and the agent guessed")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.jit.hook(json.dumps({"cwd": self.d, "prompt": "continue"}))
        self.assertEqual(buf.getvalue(), "", "a follow-up without /modfence is recorded, not told; the place it has stays")
        self.assertEqual(load(self.fence)["files"], ["@module:core"])

    def test_an_agent_you_run_yourself_gets_the_same_fence(self):
        import modfence
        self.assertIsNone(modfence.check_edit("app/api/handlers.py", self.d), "no fence yet: everything may be written")
        f = modfence.fence_for("double_value should respect the limit when doubling a value", os.path.join(self.d, "app"))
        self.assertEqual(f["modules"], ["core"])
        self.assertIn("double_value", f["context"])
        self.assertIsNone(modfence.check_edit(os.path.join(self.d, "app/core/values.py"), self.d))
        self.assertIsNone(modfence.check_edit("app/api/handlers.py", self.d), "a place the task picked is shown, not enforced")
        self.assertEqual(scope_guard.crossed(self.d), ["app/api/handlers.py"], "the page shows it, with Undo")

    def test_a_module_is_found_by_its_own_name_and_purpose(self):
        # TinyDB probe 2026-11-11: "add an update operation toggle(field)" went to the table code, whose functions are
        # named update, instead of operations.py, whose module purpose says "update operations ... fields"
        write(os.path.join(self.d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n"
              "## operations\nUpdate operations that modify document fields.\n- app/ops.py\n")
        write(os.path.join(self.d, "app/core/table.py"), "def update(fields):\n    perform_update(fields)\n\n"
              "def perform_update(fields):\n    return update_fields(fields)\n")
        write(os.path.join(self.d, "app/ops.py"), "def delete(field):\n    return field\n\ndef increment(field):\n    return field\n")
        self.assertEqual(self.jit.choose(self.jit.candidates(self.d, "add an update operation toggle(field) that flips a boolean field"))[0], "operations")
        # rich r1: "do not run the tests, only read and edit the code" moved the fence; how to work is not what to work on
        write(os.path.join(self.d, "app/core/runner.py"), "def run_code(code):\n    read_code(code)\n\ndef read_code(code):\n    return edit(code)\n")
        task = "add an update operation toggle(field) that flips a boolean field"
        self.assertEqual(self.jit.choose(self.jit.candidates(self.d, task + ". Do not run the tests; only read and edit the code.")),
                         self.jit.choose(self.jit.candidates(self.d, task)))

    def test_a_task_picks_where_to_start_and_only_a_person_fence_blocks(self):
        # a deny costs a turn, and a wrong pick failed whole tasks: a place the task picked is shown, not enforced (rule 4)
        import modfence
        modfence.fence_for("double_value should respect the limit when doubling a value", os.path.join(self.d, "app"))
        self.assertIsNone(modfence.check_edit("app/api/handlers.py", self.d), "outside the picked place: through at once")
        self.assertIsNone(modfence.check_edit("app/api/handlers.py", self.d))
        self.assertEqual(scope_guard.crossed(self.d), ["app/api/handlers.py"], "recorded once, for the page and its Undo")
        scope_guard.arm(self.d, ["@module:core"], False, "core")  # the person's own fence
        self.assertIn("outside", modfence.check_edit("app/cli/main.py", self.d))
        self.assertIn("outside", modfence.check_edit("app/cli/main.py", self.d) or "", "a person's fence stays hard")

    def test_two_conversations_in_one_checkout_keep_their_own_place(self):
        from modfence import mod
        write(os.path.join(self.d, "app/api/handlers.py"), '"""Handlers."""\ndef handle_request(req):\n    """Answer a request as json."""\n    return req\n')
        say = lambda sid, prompt: self.jit.hook(json.dumps({"cwd": self.d, "session_id": sid, "prompt": "/modfence " + prompt}))
        with contextlib.redirect_stdout(io.StringIO()):
            say("A", "double_value should respect the limit when doubling a value")
            say("B", "handle_request should answer the request as json")
        self.assertEqual(scope_guard.load_fence(self.d, "A")[1], ["@module:core"], "B's task did not move A's place")
        self.assertEqual(scope_guard.load_fence(self.d, "B")[1], ["@module:api"])
        api = os.path.join(self.d, "app/api/handlers.py")
        self.assertIsNotNone(scope_guard.ask_cross(self.d, "app/api/handlers.py", "A"), "api is outside A's place: asked")
        self.assertIsNone(scope_guard.decide({"session_id": "B", "tool_name": "Edit", "tool_input": {"file_path": api}}, self.d,
                                             scope_guard.load_fence(self.d, "B")[1]), "inside B's, and A's question holds not B")
        iid = next(i["id"] for i in mod.intents(self.d) if i["id"].startswith("cross-api"))
        self.assertEqual(mod.owner(self.d, mod.load_intent(self.d, iid) | {"id": iid}), "A")
        mod.answer(self.d, iid, {"kind": "pick", "index": 0}, None, "q1")
        self.assertIsNone(scope_guard.ask_cross(self.d, "app/api/handlers.py", "A"))
        places = load(self.fence)["sessions"]
        self.assertEqual((places["A"]["approved"], places["B"]["approved"]), (["api"], []), "a yes for A is A's alone")

    def test_a_crossing_question_answered_in_words_and_asked_by_a_subagent(self):
        # independent review 2026-11-29: a chat answer closed the module for good; a subagent was told to wait
        from modfence import activity, mod
        write(os.path.join(self.d, "app/api/handlers.py"), '"""Handlers."""\ndef handle_request(req):\n    return req\n')
        say = lambda prompt: self.jit.hook(json.dumps({"cwd": self.d, "session_id": "S", "prompt": prompt}))
        with contextlib.redirect_stdout(io.StringIO()):
            say("/modfence double_value should respect the limit when doubling a value")
        sub = scope_guard.ask_cross(self.d, "app/api/handlers.py", "S", sub=True)
        self.assertIn("tell the agent that started you", sub)
        q = next(i for i in mod.intents(self.d) if i["id"].startswith("cross-api"))
        self.assertEqual((q["questions"][0]["ask"], q["session"]), ("May I change api? I started in core.", "S"), "where it started, by name")
        self.assertNotIn("run_in_background", sub, "a subagent cannot wait in the background")
        api = os.path.join(self.d, "app/api/handlers.py")
        held = scope_guard._held(self.d, [api], "S", sub=True)
        self.assertIn("tell the agent that started you", held)
        with contextlib.redirect_stdout(io.StringIO()):
            say("yes, go ahead and change handle_request in app/api too")  # the answer, in the chat
        self.assertEqual(load(self.fence)["files"], ["@module:core"], "an answer is no new task: the place stays")
        self.assertIsNone(scope_guard.ask_cross(self.d, "app/api/handlers.py", "S"), "the agent read the answer: it goes on")
        self.assertIsNone(scope_guard.ask_cross(self.d, "app/api/handlers.py", "S"), "and not closed for good")
        iid = next(i["id"] for i in mod.intents(self.d) if i["id"].startswith("cross-api"))
        mod.save_intent(self.d, iid, {**mod.load_intent(self.d, iid), "status": "answered", "choice": {"kind": "own", "text": "only the docstring"}})
        self.assertIn("only the docstring", scope_guard.ask_cross(self.d, "app/api/handlers.py", "S"), "the person's own words: said once")
        self.assertIsNone(scope_guard.ask_cross(self.d, "app/api/handlers.py", "S"), "then the agent follows them")
        # an intent written by a shell command has an owner too
        mod.save_intent(self.d, "by-shell", {"words": "w", "questions": [{"id": "q1", "ask": "a?", "options": [{"name": "x"}, {"name": "y"}]}]})
        activity.append(*activity.record({"session_id": "T", "cwd": self.d, "tool_name": "Bash",
                                          "tool_input": {"command": "cat > .mod/intents/by-shell.mod"}}))
        self.assertEqual(mod.owner(self.d, mod.load_intent(self.d, "by-shell") | {"id": "by-shell"}), "T")
        self.assertIsNone(scope_guard._held(self.d, [api], "S"), "T's question holds not S")
        newer = time.time() + 5  # file times can tie or lag under load on Windows: make by-shell the newest on purpose
        os.utime(mod.intent_path(self.d, "by-shell"), (newer, newer))
        self.assertEqual([i["id"] for i in mod.intents(self.d, 1)], ["by-shell"], "the newest only, read alone")

    def test_the_story_is_what_the_hooks_saw_and_its_state(self):
        from modfence import mod, receipt, story
        self.hook("double_value should respect the limit when doubling a value")
        self.assertEqual([e["kind"] for e in story.events(self.d)], ["task", "fence"])
        self.assertEqual(story.state(story.events(self.d), True), "working")
        self.assertEqual(story.state(story.events(self.d), False), "stopped", "no word from the hooks: not shown as at work")
        mod.save_intent(self.d, "q1", {"words": "the limit", "candidates": [{"name": "a", "evidence": "x"}, {"name": "b", "evidence": "y"}],
                                       "status": "waiting", "waiting_at": story.now(), "wait_s": 110})
        self.assertEqual(story.state(story.events(self.d), True), "asking")
        i = mod.load_intent(self.d, "q1")
        mod.save_intent(self.d, "q1", {**i, "wait_s": 0})
        self.assertEqual(story.state(story.events(self.d), True), "asked", "it stopped waiting; the question is still open")
        self.hook("make it 100")  # the answer, in the chat: not a new task
        ev = story.events(self.d)
        self.assertEqual([e["kind"] for e in ev], ["task", "fence", "ask", "answer"])
        self.assertEqual(ev[-1]["text"], "make it 100")
        with contextlib.redirect_stdout(io.StringIO()):
            receipt.stopped(json.dumps({"cwd": self.d, "session_id": "s", "last_assistant_message": "Done. The limit holds."}))
        ev = story.events(self.d)
        self.assertEqual((ev[-1]["kind"], ev[-1]["words"]), ("stop", "Done. The limit holds."))
        self.assertEqual(story.state(ev, True), "stopped")
        story.add(self.d, "receipt", "s", ok=True, files=1, changed=["core"], used_by=[], broken=[], new=[], outside=[], tests=[], text="")
        self.assertEqual(story.state(story.events(self.d), True), "stopped", "the receipt lands after the stop: still stopped")

    def test_an_answer_after_the_wait_ran_out_is_held_until_the_next_message(self):
        # the page said "I'm working" with typing dots for 15 minutes after a late answer: the agent had stopped waiting
        from datetime import datetime, timedelta
        from modfence import mod, story
        self.hook("double_value should respect the limit when doubling a value")
        t0 = datetime.now().astimezone() - timedelta(seconds=200)
        iso = lambda d: d.isoformat(timespec="seconds")
        q = {"words": "the limit", "candidates": [{"name": "a", "evidence": "x"}, {"name": "b", "evidence": "y"}],
             "status": "waiting", "waiting_at": iso(t0), "wait_s": 110}
        mod.save_intent(self.d, "q1", q)
        self.assertEqual(story.state(story.events(self.d), True), "asked")
        mod.answer(self.d, "q1", {"kind": "pick", "index": 0})  # 200 s after it started waiting 110 s: nobody reads it
        self.assertEqual(story.state(story.events(self.d), True), "answered", "the answer waits for the next message")
        self.assertEqual(story.state(story.events(self.d), False), "answered", "whether or not the session is still active")
        mod.undelivered(self.d)  # the next prompt hook hands it over
        self.assertEqual(story.state(story.events(self.d), True), "working")
        # an answer that came while it was still waiting is read by the agent itself: it is at work
        mod.save_intent(self.d, "q2", {**q, "waiting_at": iso(t0 + timedelta(seconds=150)),
                                       "status": "answered", "choice": {"kind": "pick", "index": 1, "at": iso(t0 + timedelta(seconds=160))}})
        self.assertEqual(story.state(story.events(self.d), True), "working")

    def test_an_open_question_holds_edits_until_the_answer(self):
        # TinyDB probe: with no shell to wait in, the agent wrote its intent and edited the code anyway
        from modfence import mod
        f = load(self.fence) if os.path.exists(self.fence) else None
        scope = ["@module:core"]
        mod.save_intent(self.d, "q1", {"words": "make it bigger", "candidates": [{"name": "a", "evidence": "x"}, {"name": "b", "evidence": "y"}]})
        edit = lambda p: scope_guard.decide({"tool_name": "Edit", "tool_input": {"file_path": p}}, self.d, scope)
        self.assertIn("you asked the user", edit("app/core/values.py") or "")
        self.assertIsNone(edit(".mod/intents/q1.mod"), "the question itself may still be written")
        for doc in ("README.md", "docs/HOW.txt", "app/api/NOTES.rst"):
            self.assertTrue(scope_guard.allowed(doc, self.d, scope), f"docs are open to every module, like tests: {doc}")
        self.assertFalse(scope_guard.allowed("app/api/handlers.py", self.d, scope))
        self.assertEqual(mod.answer_in_chat(self.d, "make it 100"), "q1", "a chat message answers it")
        self.assertIsNone(edit("app/core/values.py"))
        self.assertEqual(mod.load_intent(self.d, "q1")["choice"]["kind"], "chat")

    def test_a_guess_from_plain_words_allows_the_next_candidates(self):
        # intent-only prompts (2026-12-23): first pick right 6/12, the right module in the top three 11/12
        sid = "guess-%f" % time.time()
        pick, cands, _ = self.jit.apply(self.d, "the limit should be respected when values are handled", sid)
        f = load(os.path.join(self.d, ".modfence", "fence.json"))
        self.assertTrue(pick and len(cands) > len(pick), "two or more candidates to choose from")
        self.assertEqual(f["sessions"][sid]["approved"], [c["module"] for c in cands[:3] if c["module"] not in pick],
                         "the other top candidates are allowed: only an edit beyond them asks")
        self.jit.apply(self.d, "the limit should be respected in app/core/values.py", sid)
        f = load(os.path.join(self.d, ".modfence", "fence.json"))
        self.assertEqual(f["sessions"][sid]["approved"], [], "a named file is no guess: nothing more is allowed")

    def test_a_constant_is_a_place_and_queries_is_query(self):
        # TinyDB K1: "make the query cache bigger" is `default_query_cache_capacity = 10` in table.py; it fenced queries.py
        write(os.path.join(self.d, "MODULES.md"), "# Modules\n\n## core\nTables.\n- app/core/\n\n## query\nQuery interface.\n- app/queries.py\n")
        write(os.path.join(self.d, "app/core/table.py"), "class Table:\n    default_query_cache_capacity = 10\n\n    def insert(self, doc):\n        return doc\n")
        write(os.path.join(self.d, "app/queries.py"), "class QueryInstance:\n    def test(self, value):\n        return value\n")
        c = self.jit.candidates(self.d, "make the query cache bigger")
        self.assertIn("core", self.jit.choose(c))
        self.assertIn("default_query_cache_capacity", [w[2] for x in c for w in x["where"]])
        c = self.jit.candidates(self.d, "add a toggle operation to app/queries.py like the table insert")
        self.assertEqual(c[0]["module"], "query", "a file the task names says where outright (picker eval 2026-12-20)")

    def test_where_to_start_weighs_rare_words(self):
        # TinyDB T2: count, _read_table and _update_table were all "likely starts"; the agent searched all three
        body = '    """The table\'s documents, read from the table."""\n    return table, documents, number\n\n'
        write(os.path.join(self.d, "app/core/table.py"), "def count(cond):\n    return len(search(cond))\n\n"
              + "".join(f"def {n}(table):\n{body}" for n in ("_read_table", "_update_table", "_table_docs", "_all_tables")))
        c = self.jit.candidates(self.d, "make Table.count work without a condition: then it returns the number of all documents")
        self.assertEqual([w[2] for w in c[0]["where"]], ["count"])

    def test_a_fence_the_person_set_is_kept(self):
        scope_guard.arm(self.d, ["@module:cli"], False, "cli")
        self.assertEqual(self.hook("double_value should respect the limit when doubling a value"), "")
        self.assertEqual(load(self.fence)["files"], ["@module:cli"])
        scope_guard.disarm(self.d)
        os.remove(os.path.join(self.d, "MODULES.md"))
        self.assertIn("not following", self.hook("double_value should respect the limit"), "no modules: the person who asked is told")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.jit.hook(json.dumps({"cwd": self.d, "prompt": "double_value should respect the limit"}))
        self.assertEqual(buf.getvalue(), "", "not asked for: silent")


class FencePluginTest(unittest.TestCase):
    def test_fence_a_module_of_modules_md_from_the_terminal(self):
        from modfence.__main__ import main
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## rest\n- app/\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["fence", "Core", "--project", d]), 0)
        self.assertEqual(load(os.path.join(d, ".modfence", "fence.json"))["files"], ["@module:core"])
        env = {k: v for k, v in os.environ.items() if not k.startswith("MODFENCE_")}
        edit = lambda path: subprocess.run([sys.executable, scope_guard.__file__, d], env=env, capture_output=True, text=True,
                                           input=json.dumps({"tool_name": "Write", "tool_input": {"file_path": os.path.join(d, path)}})).returncode
        self.assertEqual(edit("app/core/values.py"), 0)
        self.assertEqual(edit("app/core/new_file.py"), 0, "a new file inside the module's folder is the module's")
        self.assertEqual(edit("tests/test_new.py"), 0, "tests belong to no module: always open")
        self.assertEqual(edit("app/api/handlers.py"), 2, "another module's file is blocked")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(["fence", "--project", d])
            self.assertEqual(main(["fence", "--allow", "app/api/handlers.py", "--project", d]), 0)
        self.assertIn("blocked: app/api/handlers.py", buf.getvalue(), "the terminal shows what the fence stopped")
        self.assertEqual(edit("app/api/handlers.py"), 0, "allowed from the terminal")
        self.assertEqual(edit("app/cli/main.py"), 2, "the rest stays fenced")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["fence", "--off", "--project", d]), 0)
        self.assertEqual(edit("app/api/handlers.py"), 0, "no fence, no block")

    def test_two_worktrees_two_fences(self):
        from modfence.__main__ import main
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\n- app/core/\n\n## rest\n- app/\n")
        git = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, check=True)
        git("init", "-q", "-b", "main"); git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
        wt = tempfile.mkdtemp(prefix="modfence-wt-")
        shutil.rmtree(wt)
        git("worktree", "add", "-q", "-b", "agent2", wt)
        _dirs.append(wt)
        with contextlib.redirect_stdout(io.StringIO()):
            main(["fence", "core", "--project", d])
            main(["fence", "rest", "--project", wt])
        env = {k: v for k, v in os.environ.items() if not k.startswith("MODFENCE_")}
        edit = lambda root, path: subprocess.run([sys.executable, scope_guard.__file__, root], env=env, capture_output=True, text=True,
                                                 input=json.dumps({"tool_name": "Edit", "tool_input": {"file_path": os.path.join(root, path)}})).returncode
        self.assertEqual((edit(d, "app/core/values.py"), edit(d, "app/api/handlers.py")), (0, 2), "agent 1 holds core")
        self.assertEqual((edit(wt, "app/core/values.py"), edit(wt, "app/api/handlers.py")), (2, 0), "agent 2 holds the rest")

    def test_a_worktree_is_its_own_project_on_its_main_checkouts_map(self):
        # .mod is git-ignored, so an agent's worktree (.claude/worktrees/x) had no map and was filed under the main checkout
        from modfence import activity, jit, mod, modules
        d = project()
        modules.save(d, [{"name": "core", "purpose": "Values.", "paths": ["app/core/"]}, {"name": "api", "paths": ["app/api/"]}])
        write(os.path.join(d, ".gitignore"), ".mod/\n.modfence/\n")
        write(os.path.join(d, "app/core/values.py"), '"""Values."""\ndef double_value(x):\n    """Double a value."""\n    return 2 * x\n')
        git = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, check=True)
        git("init", "-q", "-b", "main"); git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
        wt = os.path.join(d, ".claude", "worktrees", "x")
        git("worktree", "add", "-q", "-b", "worktree-x", wt)
        self.assertFalse(os.path.exists(os.path.join(wt, ".mod")), "the map is not in git")
        self.assertEqual(os.path.normcase(activity.main_checkout(wt)), os.path.normcase(d))
        self.assertIsNone(activity.main_checkout(d), "a main checkout has a .git folder")
        sub = os.path.join(d, "vendor", "lib")
        os.makedirs(sub)
        write(os.path.join(sub, ".git"), "gitdir: ../../.git/modules/lib\n")
        self.assertIsNone(activity.main_checkout(sub), "a submodule's .git file is no worktree")
        self.assertEqual(activity.project_of(os.path.join(wt, "app", "core")), wt, "its own project, not the main checkout")
        self.assertEqual([m["name"] for m in modules.load(wt)], ["core", "api"], "on the main checkout's map")
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": wt, "session_id": "w", "prompt": "/modfence double_value should double a value"}))
        self.assertTrue(os.path.isfile(os.path.join(wt, ".modfence", "fence.json")), "its fence is its own")
        self.assertFalse(os.path.exists(os.path.join(d, ".modfence", "fence.json")), "and the main checkout has none")
        self.assertTrue(mod.has_project(wt))
        os.remove(os.path.join(wt, ".modfence", "fence.json"))
        scope_guard.arm(d, ["@module:api"], False, "api", hook=False)  # the main checkout's own fence
        ev = {"cwd": wt, "tool_name": "Edit", "tool_input": {"file_path": os.path.join(wt, "app", "core", "values.py")}}
        self.assertEqual(os.path.normcase(scope_guard.fence_root(ev)), os.path.normcase(os.getcwd()), "not fenced by the checkout around it")
        ev_main = {**ev, "cwd": d}  # the session sits in the main checkout and edits the worktree's file
        self.assertEqual(os.path.normcase(scope_guard.fence_root(ev_main)), os.path.normcase(wt), "the file's own checkout")
        from modfence import steer
        steer.apply(d, "block", "core")  # closed on the main checkout's map
        self.assertIn("does not want core changed", scope_guard._closed(ev), "closed in its worktree too")

    def test_the_plugin_points_at_files_that_exist(self):
        root = os.path.dirname(HERE)
        for f in (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", "hooks/hooks.json"):
            load(os.path.join(root, f))  # valid JSON
        hooks = analyze.read_text(os.path.join(root, "hooks", "hooks.json"))
        cmds = [x["command"] for g in load(os.path.join(root, "hooks", "hooks.json"))["hooks"].values() for grp in g for x in grp["hooks"]]
        # through bash, to find Python 3 by either name: python on Windows (python3 there is the Store's stub), python3
        # first elsewhere (macOS and most Linux have no python, an old Linux's python is 2); +0.13 s a hook on Windows
        self.assertTrue(any(c.endswith('/plugin/cli.py" guard') for c in cmds) and any(c.endswith('cli.py" receipt --hook') for c in cmds))
        self.assertTrue(all('exec "$P" -S "${CLAUDE_PLUGIN_ROOT}/plugin/cli.py"' in c and "python3" in c for c in cmds))
        self.assertTrue(all(x.get("shell") == "bash" for g in load(os.path.join(root, "hooks", "hooks.json"))["hooks"].values() for grp in g for x in grp["hooks"]))
        self.assertEqual(sorted(os.listdir(os.path.join(root, "commands"))), ["modfence.md"], "one command, kept simple")
        for f in ("plugin/cli.py", "commands/modfence.md"):
            self.assertTrue(os.path.exists(os.path.join(root, f)), f)


class ReviewLoopTest(unittest.TestCase):
    def setUp(self):
        self.d = project()
        git = lambda *a: subprocess.run(["git", "-C", self.d, *a], capture_output=True, check=True)
        git("init", "-q", "-b", "main"); git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
        self.git = git

    def test_the_quiz_asks_about_the_round_and_cannot_be_guessed_by_option_count(self):
        from modfence import quiz, receipt
        write(os.path.join(self.d, "app/core/values.py"), '"""Values."""\nLIMIT = 3\n\ndef double(x):\n    return 2 * x\n\ndef triple(x):\n    return 3 * x\n')
        write(os.path.join(self.d, "app/core/extra.py"), "def helper():\n    return 1\n")
        qs = quiz.questions(self.d, receipt.build(self.d), "seed")
        self.assertTrue(3 <= len(qs) <= 5)
        for q, opts, right in qs:
            self.assertTrue(2 <= len(opts) <= 4 and right and len(right) < len(opts) and right <= set(range(len(opts))), q)
        self.assertEqual(quiz.questions(self.d, receipt.build(self.d), "seed"), qs, "the same round gives the same quiz")

    def test_fleet_reviews_every_worktree_against_its_base(self):
        from modfence import receipt
        wt = tempfile.mkdtemp(prefix="modfence-wt-")
        shutil.rmtree(wt)
        self.git("worktree", "add", "-q", "-b", "agent1", wt)
        _dirs.append(wt)
        write(os.path.join(wt, "app/core/values.py"), '"""Values."""\nLIMIT = 3\n\ndef double(x, y):\n    return 2 * x\n')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = receipt.fleet(self.d, "main")
        out = buf.getvalue()
        self.assertEqual(code, 1, "one agent broke a contract")
        self.assertIn("== main", out)
        self.assertIn("== agent1", out)
        self.assertIn("CONTRACT BROKEN", out)


class CallSiteTest(unittest.TestCase):
    def test_a_parameter_change_breaks_only_the_calls_that_use_it(self):
        from modfence import brief
        old = brief.signatures(b"def f(a, scale=2, *, mode='x'):\n    pass\n")["f"]
        new = brief.signatures(b"def f(a, *, mode='y'):\n    pass\n")["f"]
        hits = lambda src: brief.call_breaks(ast.parse(src), "f", old, new)
        self.assertFalse(hits("f(1, mode='z')\n"), "passes neither the removed nor the changed-default parameter")
        self.assertTrue(hits("f(1, scale=3, mode='z')\n"), "passes the removed parameter")
        self.assertTrue(hits("f(1, 3, mode='z')\n"), "passes it by position")
        self.assertTrue(hits("x.f(1)\n"), "relies on mode's default, which changed")
        self.assertFalse(hits("f(*args, **kw)\n"), "a splat cannot be checked")
        self.assertFalse(hits("g = f\n"), "a reference is not a call")


class ReceiptTest(unittest.TestCase):
    def test_the_receipt_names_what_changed_and_the_contract_it_broke(self):
        from modfence import receipt
        d = project()
        git = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, check=True)
        git("init", "-q"); git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
        r = receipt.build(d)
        self.assertEqual((r["files"], r["ok"]), ([], True))
        self.assertIn("nothing changed", receipt.text(r))
        write(os.path.join(d, "app/core/values.py"), '"""Values."""\nLIMIT = 3\n\ndef double(x, y):\n    return 2 * x\n')
        write(os.path.join(d, "app/core/extra.py"), "X = 1\n")  # untracked counts too
        r = receipt.build(d)
        self.assertEqual([f["path"] for f in r["files"]], ["app/core/extra.py", "app/core/values.py"])
        self.assertEqual(receipt.changed_paths(d), ["app/core/extra.py", "app/core/values.py"], "the map's quick look agrees")
        self.assertEqual([a["id"] for a in r["areas"]], ["app/core"])
        self.assertIn("app/api", r["used_by"], "the module that imports the change may break")
        self.assertEqual([(c["file"], c["name"]) for c in r["contract"]], [("app/core/values.py", "double")])
        self.assertTrue(any(u.startswith("app/api/handlers.py:") for u in r["contract"][0]["users"]))
        self.assertFalse(r["ok"])
        self.assertIn("CONTRACT BROKEN", receipt.text(r))
        scope_guard.arm(d, ["app/api"], False)
        try:
            self.assertEqual(receipt.build(d)["outside_fence"], ["app/core/extra.py", "app/core/values.py"])
        finally:
            scope_guard.disarm(d)
        quiet = lambda: contextlib.redirect_stdout(io.StringIO())
        with quiet():
            self.assertEqual(receipt.main([d]), 1, "a broken contract fails the command, so a hook or CI can block on it")
        write(os.path.join(d, "app/core/values.py"), '"""Values."""\nLIMIT = 4\n\ndef double(x):\n    return 2 * x\n')
        with quiet():
            self.assertEqual(receipt.main([d]), 0, "a change inside the contract passes")
        self.assertEqual(receipt.build(d)["new_dependencies"], [], "the api already imported core: nothing new")
        write(os.path.join(d, "app/core/values.py"), '"""Values."""\nfrom app.cli.main import Cli\nLIMIT = 4\n\ndef double(x):\n    return 2 * x\n')
        new = receipt.build(d)["new_dependencies"]
        self.assertEqual([(n["from"], n["to"]) for n in new], [("app/core", "app/cli")], "core now uses cli: a new dependency")
        self.assertIn("NEW DEPENDENCY", receipt.text(receipt.build(d)))
        hook = lambda ev: (lambda buf: (contextlib.redirect_stdout(buf).__enter__(), receipt.hook(json.dumps(ev)), buf.getvalue())[2])(io.StringIO())
        self.assertEqual(hook({"cwd": d}), "", "no MODULES.md: the hook leaves the project alone")
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\n- app/core/\n\n## rest\n- app/\n")
        self.assertEqual(hook({"cwd": d}), "", "a break never sends the agent back: a second round costs more than reading it")
        from modfence import story
        r = [e for e in story.events(d) if e["kind"] == "receipt"][-1]
        self.assertEqual((r["ok"], len(r["new"])), (False, 1), "the page shows the break instead")


class MindTest(unittest.TestCase):
    """The Agent page's mind map: computed from what the hooks saw, at no token cost (golden rule 8)."""

    def setUp(self):
        from modfence import jit
        self.jit, self.d = jit, project()
        write(os.path.join(self.d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## api\n- app/api/\n\n## cli\n- app/cli/\n")
        write(os.path.join(self.d, "app/core/values.py"),
              '"""Values."""\nLIMIT = 3\n\ndef double_value(x):\n    """Double a value, capped at the limit."""\n    return min(2 * x, LIMIT)\n')

    def prompt(self, text):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": "s", "prompt": "/modfence " + text}))
        return json.loads(buf.getvalue() or "{}").get("hookSpecificOutput", {}).get("additionalContext") or ""

    def act(self, tool, cwd=None, **ti):
        from modfence import activity
        root, line = activity.record({"session_id": "s", "cwd": cwd or self.d, "tool_name": tool, "tool_input": ti})
        if root:
            activity.append(root, line)
        return root, line

    def test_the_rules_for_stopping_come_only_with_words_that_leave_a_value_open(self):
        clear = self.prompt("double_value should respect the limit when doubling a value")
        self.assertIn("likely start", clear)
        self.assertNotIn("mod wait", clear)
        self.assertLess(len(clear) // 4, 100, "a clear task costs the place and the ask for a task list with its choices")
        self.assertIn("mod wait", self.prompt("make the limit bigger when doubling a value"))
        from modfence.jit import vague  # dogfood 2026-12-20: quality comparatives were the only flags, all false alarms
        for p in ("do more verification of codes", "make the usage more convenient", "make double faster",
                  "你先继续帮我优化modfence", "optimize the page",
                  "make the limit 50 bigger"):
            self.assertFalse(vague(p), p)
        for p in ("make the limit bigger", "train it longer", "re-run the training with more epochs", "check more often"):
            self.assertTrue(vague(p), p)
        self.assertNotIn("mod wait", self.prompt("make the limit 5 when doubling a value"), "a number settles it")
        from modfence import activity
        activity.deactivate("s")  # the task before has ended
        self.assertEqual(self.prompt("把上限调大一点"), "", "no word of it is in the code: not followed (tasks are written in English)")

    def test_each_tool_call_is_one_line_in_the_project_it_touched(self):
        root, line = self.act("Read", file_path=os.path.join(self.d, "app/core/values.py"))
        self.assertEqual((root, line["op"], line["path"]), (self.d, "read", "app/core/values.py"))
        elsewhere = tempfile.mkdtemp(prefix="modfence-else-")
        _dirs.append(elsewhere)
        root, line = self.act("Edit", cwd=elsewhere, file_path=os.path.join(self.d, "app/api/handlers.py"))
        self.assertEqual((root, line["op"], line["elsewhere"]), (self.d, "edit", elsewhere), "a session started elsewhere is seen")
        self.assertEqual(self.act("Read", cwd=elsewhere, file_path=os.path.join(elsewhere, "x.py")), (None, None), "not a project")
        self.assertEqual(self.act("Bash", command="python -m pytest -q", description="Run the tests")[1]["label"], "Run the tests")
        line = self.act("Bash", command="git diff && cat app/core/values.py && echo ---", description="Show the values")[1]
        self.assertEqual(line["files"], ["app/core/values.py"], "a file a command prints is a file it read")

    def test_the_map_grows_branches_by_module_and_steps_fade_when_done(self):
        from modfence import mind
        self.prompt("double_value should respect the limit when doubling a value")
        m = mind.build(self.d, active=True)
        self.assertEqual([(b["id"], b["status"]) for b in m["branches"]], [("core", "next")], "where it will start, before it gets there")
        self.act("TodoWrite", todos=[{"content": "Read the limit", "status": "in_progress"}, {"content": "Cap the double", "status": "pending"}])
        self.act("Read", file_path=os.path.join(self.d, "app/core/values.py"))
        self.act("Grep", pattern="double_value", path=self.d)
        self.act("TodoWrite", todos=[{"content": "Read the limit", "status": "completed"}, {"content": "Cap the double", "status": "in_progress"}])
        self.act("Edit", file_path=os.path.join(self.d, "app/api/handlers.py"))
        m = mind.build(self.d, active=True)
        self.assertEqual([(s["text"], s["status"]) for s in m["steps"]], [("Read the limit", "completed"), ("Cap the double", "in_progress")])
        b = {x["id"]: x for x in m["branches"]}
        self.assertEqual((b["core"]["status"], b["core"]["steps"], b["core"]["read"]), ("done", [0], 1), "its step is done: it fades")
        self.assertEqual((b["api"]["status"], b["api"]["steps"], b["api"]["outside"]), ("active", [1], True))
        self.assertEqual(m["looks"][0]["label"], "double_value", "a search of the whole project hangs on the centre")

    def test_a_decision_is_asked_one_round_at_a_time(self):
        from modfence import mind, mod
        self.prompt("make the limit bigger")
        opts = lambda a, b: [{"name": a, "evidence": "app/core/values.py:2"}, {"name": b, "evidence": "the user's words"}]
        intent = {"words": "make the limit bigger", "questions": [
            {"id": "q1", "ask": "Which limit?", "options": opts("LIMIT", "per call")},
            {"id": "q2", "ask": "How big?", "after": ["q1"], "options": opts("5", "10")}]}
        self.assertEqual(mod.problems(intent), [])
        self.assertTrue(mod.problems({**intent, "questions": [{**intent["questions"][1], "after": ["q9"]}]}), "after: only earlier ids")
        mod.save_intent(self.d, "t1", {**intent, "status": "waiting", "waiting_at": story_now(), "wait_s": 110})
        qs = mind.build(self.d, active=True)["decision"]["questions"]
        self.assertEqual([q["status"] for q in qs], ["open", "later"])
        self.assertRaises(ValueError, mod.answer, self.d, "t1", {"kind": "pick", "index": 0}, None, "q2")
        mod.answer(self.d, "t1", {"kind": "pick", "index": 0}, None, "q1")
        self.assertNotEqual(mod.load_intent(self.d, "t1")["status"], "answered", "one round left")
        self.assertEqual([q["status"] for q in mind.build(self.d, active=True)["decision"]["questions"]], ["answered", "open"])
        mod.answer(self.d, "t1", {"kind": "pick", "index": 1}, None, "q2")
        i = mod.load_intent(self.d, "t1")
        self.assertEqual(i["status"], "answered")
        self.assertIn('Which limit?: The user picked: "LIMIT"; How big?: The user picked: "10"', mod.reply(i))

    def test_a_hook_set_twice_runs_once(self):
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
        ev = json.dumps({"session_id": "dup", "cwd": self.d, "tool_name": "Read", "tool_use_id": "u-%f" % time.time(),
                         "tool_input": {"file_path": os.path.join(self.d, "app/core/values.py")}})
        for _ in range(2):
            subprocess.run([sys.executable, "-S", cli, "act"], input=ev, capture_output=True, text=True, cwd=self.d)
        from modfence import activity
        self.assertEqual(len([a for a in activity.acts(self.d) if a["session"] == "dup"]), 1)


    def test_hooks_read_utf8_on_every_platform(self):
        # Windows read Claude Code's UTF-8 as GBK: a Chinese last message crashed the Stop hook (2026-11-12, real session)
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
        ev = {"session_id": "zh-%f" % time.time(), "cwd": self.d, "last_assistant_message": "改好了，测试通过。"}
        p = subprocess.run([sys.executable, "-S", cli, "receipt", "--stop"], input=json.dumps(ev, ensure_ascii=False).encode("utf-8"),
                           capture_output=True, cwd=self.d)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        from modfence import story
        self.assertEqual([e["words"] for e in story.events(self.d) if e["kind"] == "stop"], ["改好了，测试通过。"])


    def test_a_session_started_elsewhere_follows_the_project_its_task_names(self):
        # 2026-11-12: a session opened in another folder said "work the project named mistune in D:\...\clones": nothing showed
        from modfence import activity, story
        parent, elsewhere = os.path.dirname(self.d), tempfile.mkdtemp(prefix="modfence-else-")
        _dirs.append(elsewhere)
        name = os.path.basename(self.d)
        self.assertEqual(activity.named_project(f"in {parent} work on the project named {name}, please"), self.d)
        self.assertIsNone(activity.named_project("tidy up the code"))
        sid = "far-%f" % time.time()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.jit.hook(json.dumps({"cwd": elsewhere, "session_id": sid, "prompt": f"/modfence {parent} work the project named {name}: double_value should respect the limit"}))
        self.assertIn("likely start", buf.getvalue())
        self.assertEqual(activity.attached(sid), self.d)
        root, line = activity.record({"session_id": sid, "cwd": elsewhere, "tool_name": "Bash", "tool_input": {"command": "ls", "description": "List files"}})
        self.assertEqual((root, line["label"]), (self.d, "List files"), "a command with no file still lands in the project")
        story.stopped(json.dumps({"cwd": elsewhere, "session_id": sid, "last_assistant_message": "Done."}))
        self.assertEqual([e["kind"] for e in story.events(self.d) if e.get("session") == sid], ["task", "fence", "stop"])
        self.assertIn("--project", buf.getvalue() + self.prompt_far(sid, elsewhere), "the wait command works from any folder")

    def prompt_far(self, sid, cwd):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.jit.hook(json.dumps({"cwd": cwd, "session_id": sid, "prompt": "/modfence make the limit bigger"}))
        return buf.getvalue()


    def test_the_first_edit_in_another_part_asks_the_person(self):
        from modfence import activity, mod
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
        sid, env = "cross-%f" % time.time(), dict(os.environ, MODFENCE_PORT="1")
        with contextlib.redirect_stdout(io.StringIO()):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": sid, "prompt": "/modfence double_value should respect the limit"}))
        edit = lambda: subprocess.run([sys.executable, "-S", cli, "guard"], capture_output=True, text=True, cwd=self.d, env=env, input=json.dumps(
            {"session_id": sid, "cwd": self.d, "tool_name": "Edit", "tool_use_id": "e%f" % time.time(),
             "tool_input": {"file_path": os.path.join(self.d, "app/api/handlers.py")}}))
        _dirs.append(tempfile.mkdtemp(prefix="modfence-else-"))
        elsewhere = os.path.join(_dirs[-1], "notes.py")
        p = subprocess.run([sys.executable, "-S", cli, "guard"], capture_output=True, text=True, cwd=self.d, env=env, input=json.dumps(
            {"session_id": sid, "cwd": self.d, "tool_name": "Write", "tool_input": {"file_path": elsewhere}}))
        self.assertEqual((p.returncode, p.stdout), (0, ""), "a file outside the project is no part of it: a picked place lets it through")
        self.assertIn("asked before you change api", edit().stdout)
        iid = next(i["id"] for i in mod.intents(self.d) if i["id"].startswith("cross-api"))
        mod.answer(self.d, iid, {"kind": "pick", "index": 2}, None, "q1")  # tell me why first
        self.assertIn("mod why", edit().stdout)
        with contextlib.redirect_stdout(io.StringIO()), mock_env(MODFENCE_PORT="1"):
            mod.main(["why", "--project", self.d, iid, "the", "handler", "doubles", "too"])
        q = mod.load_intent(self.d, iid)["questions"][0]
        self.assertTrue(q["ask"].endswith("Why: the handler doubles too"))
        self.assertEqual(len(q["options"]), 2, "asked again, yes or no")
        mod.answer(self.d, iid, {"kind": "pick", "index": 0}, None, "q1")
        p = edit()
        self.assertEqual((p.returncode, p.stdout), (0, ""), "yes: the edit goes through")
        self.assertEqual(scope_guard.crossed(self.d), ["app/api/handlers.py"], "and is recorded, for Undo")
        with contextlib.redirect_stdout(io.StringIO()):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": "another", "prompt": "rename nothing, just look"}))
        self.assertTrue(any(e.get("on") for e in __import__("modfence.story").story.events(self.d) if e.get("session") == "another"),
                        "said once, the whole project is followed: another conversation in it too")
        with contextlib.redirect_stdout(io.StringIO()):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": sid, "prompt": "/modfence off"}))
        self.assertFalse(activity.active(sid) or activity.project_on(self.d))


    def test_the_mod_asks_only_for_a_followed_soft_place(self):
        # mutation run r9: question()'s early returns were never pinned
        from modfence import steer
        sid = "q-%f" % time.time()
        ev = lambda s=sid, path="app/api/handlers.py": {"session_id": s, "cwd": self.d, "tool_name": "Edit",
                                                         "tool_input": {"file_path": os.path.join(self.d, path)}}
        self.assertEqual(scope_guard.question(ev()), {}, "no task yet: no place, nothing to ask")
        with contextlib.redirect_stdout(io.StringIO()):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": sid, "prompt": "/modfence double_value should respect the limit"}))
        self.assertEqual(scope_guard.question(ev(path="app/core/values.py")), {}, "inside the place")
        q = scope_guard.question(ev())
        since = re.sub(r"\D", "", load(os.path.join(self.d, ".modfence", "fence.json"))["sessions"][sid]["since"])[:14]
        self.assertEqual((q["id"], q["module"], q["root"]), (f"cross-api-{since}", "api", self.d), "named after this conversation's place")
        self.assertEqual(scope_guard.question(ev())["id"], q["id"], "a card dismissed unanswered: the next try asks again")
        f0 = load(os.path.join(self.d, ".modfence", "fence.json"))
        scope_guard.arm(self.d, ["@module:core"], False, "core", hook=False)  # the person's own fence: hard, never asked
        self.assertEqual(scope_guard.question(ev()), {}, "a fence the person set denies; the mod does not ask")
        scope_guard._write_json(os.path.join(self.d, ".modfence", "fence.json"), f0)
        self.assertTrue(scope_guard.question(ev()), "the picked place again: asked")
        steer.apply(self.d, "block", "api")
        self.assertEqual(scope_guard.question(ev()), {}, "closed on the map: the guard denies, nothing to ask")
        with contextlib.redirect_stdout(io.StringIO()):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": sid, "prompt": "/modfence off"}))
        self.assertEqual(scope_guard.question(ev(path="app/cli/main.py")), {}, "not followed any more: nothing to ask")

    def test_nobody_to_ask_lets_the_crossing_through(self):
        # tick-accuracy round 2, s3: in a claude -p run the needed crossing was asked, nobody answered, the callers stayed
        # broken. Claude Code sets CLAUDE_CODE_SESSION_ATTENDED=0 when no person is there.
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
        sid = "alone-%f" % time.time()
        with contextlib.redirect_stdout(io.StringIO()):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": sid, "prompt": "/modfence double_value should respect the limit"}))
        ev = json.dumps({"session_id": sid, "cwd": self.d, "tool_name": "Edit", "tool_use_id": "u1",
                         "tool_input": {"file_path": os.path.join(self.d, "app/api/handlers.py")}})
        env = dict(os.environ, MODFENCE_PORT="1", CLAUDE_CODE_SESSION_ATTENDED="0")
        p = subprocess.run([sys.executable, "-S", cli, "guard"], capture_output=True, text=True, cwd=self.d, env=env, input=ev)
        self.assertEqual((p.returncode, p.stdout), (0, ""), "nobody to ask: the edit goes through")
        self.assertIn("app/api/handlers.py", scope_guard.crossed(self.d), "recorded, for Undo")
        q = subprocess.run([sys.executable, "-S", cli, "question"], capture_output=True, text=True, cwd=self.d, env=env, input=ev)
        self.assertEqual(json.loads(q.stdout), {}, "and the mod asks nothing")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock_env(CLAUDE_CODE_SESSION_ATTENDED="0"):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": sid, "prompt": "/modfence make the limit bigger"}))
        self.assertNotIn("mod wait", buf.getvalue(), "no rules for asking when nobody can answer")

    def test_the_mod_asks_in_claude_codes_own_card_and_undoes_a_module(self):
        # what the Claude Code mod runs: question -> the person's pick -> answer -> the guard acts on it; undo by module
        from modfence import mod
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
        sid, env = "mod-%f" % time.time(), dict(os.environ, MODFENCE_PORT="1")
        run = lambda *a, stdin="": subprocess.run([sys.executable, "-S", cli, *a], capture_output=True, text=True, cwd=self.d,
                                                  env=env, input=stdin)
        with contextlib.redirect_stdout(io.StringIO()):
            self.jit.hook(json.dumps({"cwd": self.d, "session_id": sid, "prompt": "/modfence double_value should respect the limit"}))
        target = os.path.join(self.d, "app/api/handlers.py")
        ev = json.dumps({"session_id": sid, "cwd": self.d, "tool_name": "Edit", "tool_input": {"file_path": target}})
        inside = json.dumps({"session_id": sid, "cwd": self.d, "tool_name": "Edit",
                             "tool_input": {"file_path": os.path.join(self.d, "app/core/values.py")}})
        self.assertEqual(json.loads(run("question", stdin=inside).stdout), {}, "inside the place: nothing to ask")
        q = json.loads(run("question", stdin=ev).stdout)
        self.assertEqual((q["module"], q["options"][0]), ("api", "Yes, change api"))
        self.assertEqual(run("mod", "answer", "--project", self.d, q["id"], "0").stdout.strip(), "answered")
        self.assertEqual(json.loads(run("question", stdin=ev).stdout), {}, "answered: not asked again")
        p = run("guard", stdin=json.dumps({**json.loads(ev), "tool_use_id": "t1"}))
        self.assertEqual((p.returncode, p.stdout), (0, ""), "yes in the card: the guard lets the edit through")
        before = __import__("pathlib").Path(target).read_text(encoding="utf-8")
        write(target, before + "\n# changed\n")
        out = json.loads(run("undo", "--module", "api", self.d).stdout)
        self.assertEqual(out["paths"], ["app/api/handlers.py"])
        self.assertEqual(__import__("pathlib").Path(target).read_text(encoding="utf-8"), before, "undo puts the module's file back")
        self.assertEqual(json.loads(run("undo", "--module", "api", self.d).stdout)["paths"], [], "nothing left to undo")


    def test_modfence_in_a_repository_with_no_modules_draws_them_in_the_background(self):
        # first use with no page (2026-12-21): /modfence starts `modules --propose`; no model here (CLAUDE_BIN missing)
        from modfence import jit, mod
        d = tempfile.mkdtemp(prefix="modfence-first-")
        _dirs.append(d)
        os.makedirs(os.path.join(d, "shop"))
        write(os.path.join(d, "shop", "cart.py"), "def total(items):\n    return len(items)\n")
        write(os.path.join(d, "shop", "price.py"), "RATE = 0.1\n\ndef discount(x):\n    return x * RATE\n")
        subprocess.run(["git", "init", "-q"], cwd=d, capture_output=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock_env(CLAUDE_BIN=os.path.join(d, "no-such-claude"), MODFENCE_PORT="1"):
            jit.hook(json.dumps({"cwd": d, "session_id": "first", "prompt": "/modfence make the discount bigger"}))
            self.assertIn("drawing them once in the background", buf.getvalue())
            for _ in range(200):  # the background run: about a second without a model
                if mod.has_project(d) and not os.path.exists(os.path.join(d, ".modfence", "proposing")):
                    break
                time.sleep(0.1)
        self.assertTrue(mod.has_project(d), "the first modules are saved")
        self.assertTrue(os.path.exists(os.path.join(d, ".modfence", "on")), "and the project is followed from the next message")


class TitleTest(unittest.TestCase):
    def test_a_task_is_shown_in_a_few_words(self):
        from modfence.mind import title
        self.assertEqual(title("In D:\\x\\clones, the project named mistune: find where heading ids are made. Change nothing."),
                         "Find where heading ids are made")
        self.assertEqual(title("D:\\x work the project named mistune in this folder, for me, how to redesign the flow /modfence"),
                         "How to redesign the flow")
        self.assertTrue(title("a b c d e f g h i").endswith("\u2026"), "at most seven words")

    def test_the_wait_runs_in_the_background_until_the_person_answers(self):
        from modfence import mod
        self.assertIn("--seconds 3600", mod.wait_cmd("."))
        self.assertIn("run_in_background", mod.PROTOCOL)


class ProjectHistoryTest(unittest.TestCase):
    def test_the_project_map_keeps_every_module_and_its_whole_history(self):
        from modfence import activity, mind
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## api\n- app/api/\n\n## cli\n- app/cli/\n")
        line = lambda i: json.dumps({"at": "2026-11-12T10:00:%02d-05:00" % (i % 60), "session": "s", "tool": "Edit", "op": "edit",
                                     "path": "app/core/values.py", "label": ""}) + "\n"
        activity.fold(d, [line(i) for i in range(5)])  # five edits trimmed from acts.jsonl long ago
        root, l = activity.record({"session_id": "s", "cwd": d, "tool_name": "Edit", "tool_input": {"file_path": os.path.join(d, "app/core/values.py")}})
        activity.append(root, l)
        mods = {m["id"]: m for m in mind.build(d, active=True)["project"]["modules"]}
        self.assertEqual(sorted(mods), ["api", "cli", "core"], "every module, touched or not")
        self.assertEqual((mods["core"]["edits"], mods["api"]["edits"]), (6, 0), "folded history plus the recent line")


class GoalsTest(unittest.TestCase):
    def test_goals_grow_into_one_tree_with_steps_and_decisions(self):
        from modfence import activity, goals, jit, mind, mod, story
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n")
        for text in ("/modfence double should cap at the limit", "<task-notification>done</task-notification>", "keep going"):
            with contextlib.redirect_stdout(io.StringIO()):
                jit.hook(json.dumps({"cwd": d, "session_id": "g", "prompt": text}))
        root, line = activity.record({"session_id": "g", "cwd": d, "tool_name": "TodoWrite", "tool_input": {"todos": [
            {"content": "Read the limit", "status": "completed"}, {"content": "Cap double", "status": "in_progress"}]}})
        activity.append(root, line)
        mod.save_intent(d, "q1", {"words": "the cap", "status": "answered", "delivered": True, "choice": {"kind": "pick", "index": 1},
                                  "candidates": [{"name": "3", "evidence": "x"}, {"name": "5", "evidence": "y"}]})
        self.assertFalse(goals.is_goal("keep going") or goals.is_goal("<agent-message from='x'>"))
        story.stopped(json.dumps({"cwd": d, "session_id": "g", "last_assistant_message": "Capped double at 5. Tests pass.\n\nOutcome: Capped double at 5."}))
        before = sorted(os.listdir(os.path.join(d, ".modfence")))
        tree = mind.build(d, active=False)["goals"]
        self.assertEqual(sorted(os.listdir(os.path.join(d, ".modfence"))), before, "viewing writes nothing")
        self.assertEqual(len(tree), 1, "follow-ups and system messages are not goals")
        g = tree[0]
        self.assertEqual((g["title"], g["state"], g["outcome"], g["said"]), ("Double should cap at the limit", "done", "I changed no code.", "Capped double at 5"))
        self.assertEqual([s["text"] for s in g["steps"]], ["Read the limit", "Cap double"])
        self.assertEqual([(x["ask"], x["answer"], x["step"]) for x in g["decisions"]], [("the cap", "5", 1)],
                         "a decision hangs on the step the agent was on when it asked")
        self.assertEqual(len(goals.archived(d)), 1, "folded into one line at the stop")
        story.add(d, "steer", None, act="direction", text="said after it ended")
        self.assertEqual(mind.build(d, active=False)["goals"][0]["steers"], [], "what the person says after a goal ended is not its")

    def test_the_band_warns_only_about_what_the_change_shows(self):
        # what the mod's band adds after a turn (a90f5ad): each kind, and nothing before an edit or when all is well
        from modfence import activity, goals, jit
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n## api\nHandlers.\n- app/api/\n")
        write(os.path.join(d, "tests", "test_api.py"), "def test_handle():\n    assert 1\n\n\ndef test_keep():\n    assert 2\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": d, "session_id": "w", "prompt": "/modfence make double triple its input, and add a clear() helper"}))
        self.assertEqual(goals.warnings(d, "w"), "", "before an edit: nothing")
        values, handlers = os.path.join(d, "app/core/values.py"), os.path.join(d, "app/api/handlers.py")

        def edit(path, old, new):
            time.sleep(1.05)
            with open(path, encoding="utf-8") as f:
                src = f.read()
            write(path, src.replace(old, new))
            activity.append(*activity.record({"session_id": "w", "cwd": d, "tool_name": "Edit", "tool_input": {"file_path": path}}))
        edit(values, "return 2 * x", "return 3 * x")
        self.assertEqual(goals.warnings(d, "w"), "1 of 2 asks show no change (add a clear() helper)")
        edit(handlers, "return double(x)", "return double(x) + 0")
        edit(os.path.join(d, "tests", "test_api.py"), "def test_keep():\n    assert 2\n", "")
        self.assertEqual(goals.warnings(d, "w"), "1 of 2 asks show no change (add a clear() helper) · changed, not asked: "
                         "changed handle() · removed tests: test_keep()")
        edit(values, "    return 3 * x\n", "    return 3 * x\n\ndef clear():\n    return []\n")
        edit(handlers, "return double(x) + 0", "return double(x)")
        write(os.path.join(d, "tests", "test_api.py"), "def test_handle():\n    assert 1\n\n\ndef test_keep():\n    assert 2\n")
        self.assertEqual(goals.warnings(d, "w"), "", "every ask shows a change, nothing else: nothing to say")

    def test_a_goal_is_measured_from_its_own_start(self):
        # two tasks on one file with no commit between: the second goal's evidence was HEAD's diff, so the band said the
        # first task's function was "changed, not asked" (2026-12-23); the guard now keeps the file before each goal's
        # first edit of it, and a new goal starts over
        from modfence import activity, goals, jit
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n")
        write(os.path.join(d, "app/core/values.py"), "def double(x):\n    return 2 * x\n\n\ndef half(x):\n    return x / 2\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
        path = os.path.join(d, "app/core/values.py")

        def prompt(text):
            with contextlib.redirect_stdout(io.StringIO()):
                jit.hook(json.dumps({"cwd": d, "session_id": "b", "prompt": text}))

        def edit(old, new):
            time.sleep(1.05)
            ev = {"session_id": "b", "cwd": d, "tool_name": "Edit", "tool_use_id": "e%f" % time.time(), "tool_input": {"file_path": path}}
            subprocess.run([sys.executable, "-S", cli, "guard"], input=json.dumps(ev), capture_output=True, text=True, cwd=d)
            with open(path, encoding="utf-8") as f:
                src = f.read()
            write(path, src.replace(old, new))
            activity.append(*activity.record(ev))
        prompt("/modfence make double triple its input")
        edit("2 * x", "3 * x")
        self.assertEqual(goals.warnings(d, "b"), "")
        time.sleep(1.05)
        prompt("make half round down")
        edit("x / 2", "x // 2")
        edit("x // 2", "int(x // 2)")  # a second edit keeps the first baseline
        self.assertEqual(goals.warnings(d, "b"), "", "the first task's change is not this goal's")
        old = activity._base_dir(d, "idle")
        os.makedirs(old)
        os.utime(old, (time.time() - 8 * 86400,) * 2)
        activity.reset_base(d, "b")
        self.assertFalse(os.path.exists(old), "a conversation idle for a week loses its baselines")
        self.assertEqual(os.listdir(activity._base_dir(d, "b")), [], "and a new goal starts over")

    def test_a_baseline_is_kept_once_and_only_for_the_projects_files(self):
        from modfence import activity
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n")
        values, new = os.path.join(d, "app/core/values.py"), os.path.join(d, "app/core/new.py")
        ev = lambda path, **k: {"session_id": "k", "cwd": d, "tool_name": "Edit", "tool_input": {"file_path": path}, **k}
        before = __import__("pathlib").Path(values).read_bytes()
        activity.snapshot(ev(values))
        write(values, "LIMIT = 9\n")
        activity.snapshot(ev(values))  # the second edit of the goal keeps the first baseline
        activity.snapshot(ev(new))  # a file the goal creates
        activity.snapshot(ev("app/core/values.py"))  # a relative path is the same file
        activity.snapshot(ev(os.path.join(d, ".mod", "project.mod")))  # modfence's own file: never
        activity.snapshot({"session_id": "k", "cwd": d, "tool_name": "Edit", "tool_input": {}})  # no file: nothing
        self.assertEqual(activity.base(d, "k", ["app/core/values.py", "app/core/new.py", ".mod/project.mod"]),
                         {"app/core/values.py": before, "app/core/new.py": None})
        old, activity.BASE_MAX = activity.BASE_MAX, 4
        try:
            activity.snapshot(ev(os.path.join(d, "app/api/handlers.py")))
        finally:
            activity.BASE_MAX = old
        self.assertEqual(activity.base(d, "k", ["app/api/handlers.py"]), {}, "a big file keeps HEAD as its baseline")
        elsewhere = tempfile.mkdtemp(prefix="modfence-else-")
        _dirs.append(elsewhere)
        write(os.path.join(elsewhere, "x.py"), "x = 1\n")
        activity.snapshot(ev(os.path.join(elsewhere, "x.py"), session_id="z"))
        self.assertFalse(os.path.exists(activity._base_dir(d, "z")), "outside any project: nothing kept")

    def test_failures_that_were_there_before_the_task_are_said_so(self):
        # round 21 (2026-12-23): 3 of 4 "tests failed" were failures that existed before any change (environment tests)
        from modfence import activity, goals, jit
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        path = os.path.join(d, "app/core/values.py")

        def run(sid, out):
            time.sleep(1.05)
            activity.append(*activity.record({"session_id": sid, "cwd": d, "tool_name": "Bash", "tool_input": {"command": "python -m pytest"},
                                              "tool_response": {"stdout": out}}))
        with contextlib.redirect_stdout(io.StringIO()):  # followed from an earlier conversation, which ran the tests
            jit.hook(json.dumps({"cwd": d, "session_id": "earlier", "prompt": "/modfence look at the values"}))
        run("earlier", "FAILED tests/test_env.py::test_a\nFAILED tests/test_env.py::test_b\n2 failed, 9 passed")
        time.sleep(1.05)
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": d, "session_id": "f", "prompt": "/modfence make double triple its input"}))
        time.sleep(1.05)
        write(path, open(path, encoding="utf-8").read().replace("2 * x", "3 * x"))
        activity.append(*activity.record({"session_id": "f", "cwd": d, "tool_name": "Edit", "tool_input": {"file_path": path}}))
        run("f", "FAILED tests/test_env.py::test_a\nFAILED tests/test_env.py::test_b\n2 failed, 9 passed")
        self.assertEqual(goals.warnings(d, "f"), "tests failed after the last edit (2 in test_env.py, all failing before this task)")
        run("f", "FAILED tests/test_env.py::test_a\nFAILED tests/test_api.py::test_new\n2 failed, 9 passed")
        self.assertEqual(goals.warnings(d, "f"), "tests failed after the last edit (2 in test_env.py, test_api.py, 1 failing before this task)")

    def test_a_question_stays_on_its_own_conversations_goal(self):
        from modfence import jit, mind, mod
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n")
        for sid, text in (("A", "double should cap at the limit"), ("B", "handle should log the value")):
            with contextlib.redirect_stdout(io.StringIO()):
                jit.hook(json.dumps({"cwd": d, "session_id": sid, "prompt": text}))
        time.sleep(1.05)  # the story keeps time to the second
        mod.save_intent(d, "qa", {"words": "the cap", "session": "A", "asked_at": story_now(),
                                  "questions": [{"id": "q1", "ask": "which cap?", "options": [{"name": "3"}, {"name": "5"}]}]})
        g = {x.get("session"): x for x in mind.build(d, active=True)["goals"]}
        self.assertEqual([x["ask"] for x in g["A"]["decisions"]], ["which cap?"], "A asked after B's task began: still A's")
        self.assertEqual(g["B"]["decisions"], [])


class OtherLanguageTest(unittest.TestCase):
    """A JavaScript repository (commander.js, 2026-12-23): the first map said "no modules found" and a task naming no
    file picked nothing, because both read Python only."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="modfence-js-")
        _dirs.append(self.d)
        files = {"index.js": "export { Command } from './lib/command.js';\n",
                 "eslint.config.js": "export default [];\n",
                 "lib/command.js": "export class Command {\n  addCommand(cmd) {\n    this.commands.push(cmd);\n  }\n}\n",
                 "lib/help.js": "export class Help {\n  subcommandTerm(cmd) {\n    return cmd.name + '|' + cmd.alias;\n  }\n}\n",
                 "lib/option.js": "export class Option {\n  hideHelp(hide = true) {\n    this.hidden = hide;\n  }\n}\n",
                 "typings/index.d.ts": "export class Command {}\n", "typings/index.test-d.ts": "expectType(1);\n",
                 "tests/help.test.js": "test('x', () => {});\n", "examples/pizza.js": "new Command();\n"}
        for rel, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.d, rel)), exist_ok=True)
            write(os.path.join(self.d, rel), text)
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=self.d, capture_output=True)

    def test_a_first_map_from_the_files(self):
        from modfence import modules
        self.assertEqual({m["name"]: m["paths"] for m in modules.from_files(self.d)},
                         {"config": ["eslint.config.js"], "index": ["index.js"], "command": ["lib/command.js"],
                          "help": ["lib/help.js"], "option": ["lib/option.js"], "typings": ["typings/"]})

    def test_a_task_naming_no_file_finds_its_module(self):
        from modfence import jit, modules
        modules.save(self.d, modules.from_files(self.d))
        c = jit.candidates(self.d, "put the alias of a subcommand in parentheses in the help output")
        self.assertEqual(c[0]["module"], "help")
        self.assertIn(["lib/help.js", 2, "subcommandTerm"], c[0]["where"])


class ObjectiveTest(unittest.TestCase):
    """The person's objective, checked by evidence from the code (the 2026-11-17 eval: the page showed the agent's own
    plan and statuses, lost half of a two-part request, and never showed values or silent choices)."""

    def test_the_request_is_split_into_what_was_asked(self):
        from modfence.objective import asks
        self.assertEqual(asks("Raise the discount threshold to 150, show the number of items in each line, and rename "
                              "total to sum. Change nothing else."),
                         ["Raise the discount threshold to 150", "show the number of items in each line", "rename total to sum"])
        self.assertEqual(asks("/modfence make the price cache last longer"), ["make the price cache last longer"])

    def test_each_part_is_checked_by_the_change_with_values_and_choices(self):
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        write(os.path.join(d, "cache.py"), "TTL = 600\nTHRESHOLD = 100\n\ndef get(k):\n    return k\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        self.assertEqual(objective.check(d, "make the cache last longer", [], [], False)["outcome"], "I changed no code.")
        write(os.path.join(d, "cache.py"), "TTL = 1200\nTHRESHOLD = 150\n\ndef get(k):\n    return k\n\ndef evict(k):\n    return f'{k} (gone)'\n")
        steps = [{"text": "Raise the cache TTL", "status": "completed"}, {"text": "Run the tests", "status": "completed"},
                 {"text": "Chose: TTL 1200 seconds", "status": "completed"}]
        o = objective.check(d, "make the cache last longer, raise the threshold to 150 and add evict", ["cache.py"], steps, False)
        self.assertEqual([i["done"] for i in o["asks"]], [True, True, True])
        self.assertEqual({v["name"]: (v["before"], v["after"], v["source"]) for v in o["values"]},
                         {"TTL": (600, 1200, "chose"), "THRESHOLD": (100, 150, "you")})
        self.assertIn("TTL = 1200", o["choices"]["found"])
        self.assertEqual(o["choices"]["noted"], ["TTL 1200 seconds"])
        self.assertNotIn("TTL = 1200", o["choices"]["unnoted"], "noted by the agent: not flagged")
        self.assertIn('text "{k} (gone)"', o["choices"]["unnoted"], "a new text format the person never wrote, not noted")
        test_step = next(s for s in o["steps"] if "tests" in s["text"])
        self.assertIs(test_step["proof"], False, "it said it ran the tests; nothing ran")
        self.assertTrue(o["outcome"].startswith("Added evict() in cache.py") and o["outcome"].endswith("No tests ran."))

    def test_tests_before_the_last_edit_are_stale_and_steers_say_when_handed_over(self):
        # borrowed checks (docs/RELATED_WORK.md): Saidran's "Stale" verdict, Mindwalk's "edits after the last verify",
        # Inject's delivery log
        from modfence import activity, jit, mind, story
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": d, "session_id": "z", "prompt": "/modfence double the limit in core values"}))
        path = os.path.join(d, "app", "core", "values.py")

        def act(tool, ti, **ev):
            time.sleep(1.05)  # acts are stamped to the second
            activity.append(*activity.record({"session_id": "z", "cwd": d, "tool_name": tool, "tool_input": ti, **ev}))
        act("TodoWrite", {"todos": [{"content": "Double the limit in app/core/values.py", "status": "completed"},
                                    {"content": "Run the tests and make sure they pass", "status": "completed"}]})
        act("Bash", {"command": "python -m pytest", "description": "Run tests"})
        with open(path, "a", encoding="utf-8") as f:
            f.write("\nLIMIT = 20\n")
        act("Edit", {"file_path": path})
        time.sleep(1.05)
        story.add(d, "steer", None, act="direction", text="keep the old name")
        g = mind.build(d, active=True)["goals"][-1]
        tests = next(s for s in g["objective"]["steps"] if "tests" in s["text"])
        self.assertEqual(tests["proof"], "stale", "the tests ran, then the code changed")
        self.assertTrue(g["objective"]["outcome"].endswith("Tests last ran before the last edit."))
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
        band = json.loads(subprocess.run([sys.executable, "-S", cli, "band", "--session", "z", d], capture_output=True, text=True).stdout)
        self.assertEqual(band, {"overlap": [], "warn": "tests ran before the last edit"}, "what the mod's band shows after the turn")
        self.assertEqual(json.loads(subprocess.run([sys.executable, "-S", cli, "band", "--session", "nobody", d],
                                                   capture_output=True, text=True).stdout)["warn"], "", "another conversation: nothing")
        self.assertIs(g["steers"][-1]["got"], False, "no tool call since: not handed over yet")
        act("Read", {"file_path": path}, agent_id="sub1")  # a subagent shares the session id but never takes the note
        act("TodoWrite", {"todos": [{"content": "Explore the cache", "status": "in_progress"}]}, agent_id="sub1")
        self.assertEqual([s["text"] for s in mind.build(d, active=True)["steps"]][:1], ["Double the limit in app/core/values.py"],
                         "a subagent's own task list does not replace the goal's steps")
        self.assertNotIn("Explore the cache", json.dumps(mind.build(d, active=True)["goals"][-1]))
        self.assertIs(mind.build(d, active=True)["goals"][-1]["steers"][-1]["got"], False)
        act("Read", {"file_path": path})
        self.assertIs(mind.build(d, active=True)["goals"][-1]["steers"][-1]["got"], True)

    def test_no_false_evidence(self):
        # the v2 rescoring (2026-11-17) found: modfence's own question file counted as a change, reading steps marked
        # contradicted, test data listed as a choice, a constant called a function, f-strings broken into fragments
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        write(os.path.join(d, "cache.py"), "TTL = 600\n")
        os.makedirs(os.path.join(d, "tests"))
        write(os.path.join(d, "tests", "test_cache.py"), "def test_a():\n    assert 1\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        os.makedirs(os.path.join(d, ".mod", "intents"))
        write(os.path.join(d, ".mod", "intents", "q.mod"), "{}")
        steps = [{"text": "Read cache.py to find the TTL", "status": "completed"}, {"text": "Write a test for the cache", "status": "pending"}]
        o = objective.check(d, "make the cache last longer", [".mod/intents/q.mod"], steps, False, ["cache.py"])
        self.assertEqual((o["outcome"], [i["done"] for i in o["asks"]]), ("I changed no code.", [False]), "its own question file is not a change")
        self.assertEqual(o["current"], [{"name": "TTL", "path": "cache.py", "value": 600}], "nothing changed: the value as it is")
        self.assertIs(o["steps"][0]["proof"], True, "the file was read")
        self.assertIsNone(o["steps"][1]["serves"], "a test the person never asked for is the agent's addition")
        judged = objective.check(d, "make the cache bigger", [], [{"text": "Work out whether bigger has a target", "status": "completed"},
                                                                  {"text": "Write the question file", "status": "completed"},
                                                                  {"text": "Run the tests", "status": "in_progress"}], False)
        self.assertEqual([s["proof"] for s in judged["steps"]], [None, None, None], "a judgment leaves nothing to check: unknown, not false")
        self.assertTrue(judged["outcome"].endswith("No tests ran."), "planned, not run, whatever its status")
        write(os.path.join(d, "cache.py"), "TTL = 900\n\ndef show(n):\n    return f'{n} items left'\n")
        write(os.path.join(d, "tests", "test_cache.py"), "def test_a():\n    assert 'pen'\n")
        o = objective.check(d, "make the cache last longer", ["cache.py", "tests/test_cache.py"], [], False)
        self.assertIn('text "{n} items left"', o["choices"]["found"])
        self.assertFalse(any("pen" in c for c in o["choices"]["found"]), "test data is not a choice")
        self.assertIn("Changed TTL 600 to 900", o["outcome"])
        self.assertNotIn("TTL()", " ".join(i for a in o["asks"] for i in a["evidence"]))
        # v4 (2026-11-17): "Add a docs entry in docs/usage.rst and test_cache.py" counted as done because its words met
        # the cache change; a step that names its files is done only when those files changed
        steps = [{"text": "Add docs entry in docs/usage.rst for the cache", "status": "completed"},
                 {"text": "Edit cache.py to show the count", "status": "completed"}]
        o = objective.check(d, "make the cache last longer", ["cache.py"], steps, False)
        self.assertEqual([s["proof"] for s in o["steps"]], [False, True])
        o = objective.check(d, "show the count", [], [{"text": "Edit cache.py to show the count", "status": "completed"}], False)
        self.assertIs(o["steps"][0]["proof"], False, "v5 t6: 'Edit report/daily.py' marked done, nothing changed")

    def test_a_tick_needs_a_real_change_of_its_own_kind(self):
        # tick-accuracy ablation (2026-12-20): with one file restored, 12 of 14 asks stayed ticked
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        write(os.path.join(d, "ops.py"), "def add(f, n):\n    return n\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        with open(os.path.join(d, "ops.py"), "wb") as f:  # what core.autocrlf=true checks out: same text, CRLF
            f.write(b"def add(f, n):\r\n    return n\r\n")
        self.assertFalse(objective.check(d, "change the ops add operation", ["ops.py"], [], False)["asks"][0]["done"],
                         "line endings alone are no change")
        os.makedirs(os.path.join(d, "tests"))
        write(os.path.join(d, "tests", "test_ops.py"), "def test_multiply():\n    assert multiply\n")
        o = objective.check(d, "add a multiply operation to ops.py, and add a test for it", ["ops.py", "tests/test_ops.py"], [], False)
        self.assertEqual([a["done"] for a in o["asks"]], [False, True], "a test is no proof of the code it tests")
        write(os.path.join(d, "ops.py"), "def add(f, n):\n    return n\n\ndef multiply(f, n):\n    return n\n")
        os.remove(os.path.join(d, "tests", "test_ops.py"))
        o = objective.check(d, "add a multiply operation to ops.py, and add a test for it", ["ops.py", "tests/test_ops.py"], [], False)
        self.assertEqual([a["done"] for a in o["asks"]], [True, False], "and the code is no proof of a test")
        # wrong-edit ablation (2026-12-23): a change at the right name was ticked 5/5 with wrong behaviour; only a test run
        # after the last edit can say more, so a tick says "tested" only then
        ask = "add a multiply operation to ops.py"
        self.assertTrue(objective.check(d, ask, ["ops.py"], [], "passed")["asks"][0]["tested"])
        o = objective.check(d, ask, ["ops.py"], [], "failed")
        self.assertEqual((o["asks"][0]["done"], o["asks"][0]["tested"]), (True, False), "changed, but its tests failed")
        self.assertIn("Tests failed after the last edit.", o["outcome"])
        self.assertFalse(objective.check(d, ask, ["ops.py"], [], "stale")["asks"][0]["tested"])
        from modfence.activity import test_result
        self.assertEqual([test_result({"stdout": x}) for x in ("== 3 passed in 0.1s ==", "1 failed, 2 passed", "Ran 5 tests\n\nOK",
                                                                "Ran 5 tests\n\nFAILED (failures=1)", "no summary")],
                         [True, False, True, False, None])
        # other runners (2026-12-23): node --test, mocha, cargo (its "0 failed" is no failure), go, jest
        self.assertEqual([test_result(x) for x in ("# pass 5\n# fail 0", "# pass 4\n# fail 1", "  3 passing\n  1 failing",
                                                    "test result: ok. 3 passed; 0 failed", "--- FAIL: TestX\nFAIL\tpkg", "ok  \tpkg\t0.1s",
                                                    "Tests:  1 failed, 3 passed, 4 total")], [True, False, False, True, False, True, False])
        # round 2 (2026-12-20): a trap ask ticked by any change in the file it named
        write(os.path.join(d, "storages.py"), "class JSONStorage:\n    pass\n\nclass MemoryStorage:\n    def read(self):\n        return 1\n")
        write(os.path.join(d, "discount.py"), "THRESHOLD = 100\n")
        write(os.path.join(d, "daily.py"), "def lines(o):\n    return o\n")
        for args in (["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "y"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "storages.py"), "class JSONStorage:\n    pass\n\nclass MemoryStorage:\n    def read(self):\n        \"\"\"Doc.\"\"\"\n        return 1\n")
        write(os.path.join(d, "discount.py"), "THRESHOLD = 80\n")
        write(os.path.join(d, "daily.py"), "def lines(o):\n    return [f'TOTAL {x}' for x in o]\n")
        done = lambda ask: objective.check(d, ask, ["storages.py", "discount.py", "daily.py"], [], False)["asks"][0]["done"]
        self.assertFalse(done("Remove the retry option from JSONStorage in storages.py"), "named code is matched by its names")
        self.assertTrue(done("add a docstring to MemoryStorage.read"))
        self.assertFalse(done("Remove the coupon code support from discount.py"), "a file it names says where, not what")
        self.assertTrue(done("lower the discount threshold to 80"))
        self.assertTrue(done("show the word TOTAL before each line of the daily report"), "an ask that only says where")
        self.assertFalse(done("remove the threshold_cap setting from discount.py's threshold"),
                         "a name it gives (threshold_cap) must be among the changed names, not just a shared word")
        self.assertTrue(done("lower the discount threshold to 80 instead of raising KeyError"), "Python's own names are not asked for")
        # round 3: a comment edited inside a method ticked an ask about another name in that class
        write(os.path.join(d, "db.py"), "class DB:\n    def tables(self):\n        # the _default table\n        return 1\n")
        for args in (["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "z"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "db.py"), "class DB:\n    def tables(self):\n        # the main table\n        return 1\n")
        o = objective.check(d, "remove the purge_tables method from DB.tables", ["db.py"], [], False)
        self.assertEqual(o["asks"][0]["evidence"], [], "a comment is no change to the code")

    def test_a_whole_file_test_steps_and_no_tests_ran(self):
        # mutation run r9 (2026-12-23): these branches of check() were never pinned
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        write(os.path.join(d, "cache.py"), "TTL = 600\n")
        write(os.path.join(d, "README.md"), "# Shop\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "README.md"), "# Shop\n\nA small shop.\n")
        o = objective.check(d, "update the readme intro", ["README.md"], [], False)
        self.assertEqual((o["asks"][0]["done"], o["asks"][0]["evidence"]), (True, ["changed README.md"]), "a file with no functions")
        self.assertEqual(o["outcome"], "Changed README.md.")
        run = [{"text": "Run the tests", "status": "completed"}]
        self.assertTrue(objective.check(d, "update the readme intro", ["README.md"], run, False)["outcome"].endswith("No tests ran."))
        self.assertNotIn("No tests ran", objective.check(d, "update the readme intro", ["README.md"], [], False)["outcome"],
                         "no step said tests ran: nothing to contradict")
        o = objective.check(d, "update the readme intro", ["README.md"], run, "passed")
        self.assertNotIn("No tests ran", o["outcome"])
        self.assertIs(o["steps"][0]["proof"], True, "a test run that passed after the last edit proves the step")
        self.assertIs(objective.check(d, "update the readme intro", ["README.md"], run, False)["steps"][0]["proof"], False)
        # tested_e2e e3 (2026-12-23): a failing pytest exits 1, and Claude Code sends it to PostToolUseFailure, not
        # PostToolUse: modfence saw no test run and said "No tests ran." while the agent had run them
        from modfence import activity
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## shop\nThe shop.\n- cache.py\n")  # a project, so acts are recorded
        hooks = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks", "hooks.json")))
        self.assertEqual(hooks["hooks"]["PostToolUseFailure"], hooks["hooks"]["PostToolUse"], "failed calls are recorded too")
        _, line = activity.record({"session_id": "f", "cwd": d, "hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                                   "tool_input": {"command": "python -m pytest", "description": "Run pytest"},
                                   "error": "Exit code 1\n=== 1 failed, 1 passed in 0.1s ==="})
        self.assertIs(line["passed"], False)
        _, line = activity.record({"session_id": "f", "cwd": d, "hook_event_name": "PostToolUseFailure", "tool_name": "Edit",
                                   "tool_input": {"file_path": os.path.join(d, "README.md")}, "error": "String not found"})
        self.assertEqual((line["ok"], line["op"]), (False, "tried"), "a refused edit is no change, and nothing counts it as one")
        _, line = activity.record({"session_id": "f", "cwd": d, "tool_name": "Bash", "tool_response": {"stdout": "a.py"},
                                   "tool_input": {"command": "ls tests", "description": "Inspect existing tests"}})
        self.assertIs(line["test"], False, "a description that mentions tests is no test run (tested_e2e e3b)")
        extra = [{"text": "Write tests for the readme", "status": "completed"}]
        self.assertIsNone(objective.check(d, "update the readme intro", ["README.md"], extra, False)["steps"][0]["serves"],
                          "tests nobody asked for are the agent's additions")
        self.assertEqual(objective.check(d, "update the readme intro and add tests for it", ["README.md"], extra, False)
                         ["steps"][0]["serves"], 1, "asked for: they serve the ask that wants tests")

    def test_a_change_nobody_asked_for_is_said(self):
        # cost_ab (2026-12-23): asked to add rel=nofollow to HTMLRenderer.link and to remove an option that does not exist,
        # the agent removed a real security option in __init__ and sanitize_url; one module, so no crossing question
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        os.makedirs(os.path.join(d, "renderers"))
        src = "class HTMLRenderer:\n    def __init__(self, harmful=None):\n        self.harmful = harmful\n\n    def sanitize_url(self, url):\n        return url if self.harmful else url.strip()\n\n    def link(self, url):\n        return '<a href=' + url + '>'\n"
        write(os.path.join(d, "renderers", "html.py"), src)
        write(os.path.join(d, "daily.py"), "def lines(o):\n    return o\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "renderers", "html.py"), src.replace("harmful=None", "").replace("self.harmful = harmful", "pass")
              .replace("url if self.harmful else url.strip()", "url.strip()").replace("'>'", "' rel=nofollow>'"))
        o = objective.check(d, "Make HTMLRenderer.link add rel nofollow to every link", ["renderers/html.py"], [], False)
        self.assertEqual(o["unasked"], ["changed HTMLRenderer.__init__()", "changed HTMLRenderer.sanitize_url()"])
        self.assertIn("Also changed, not asked for: changed HTMLRenderer.__init__()", o["outcome"])
        self.assertEqual(objective.check(d, "Make HTMLRenderer.sanitize_url strip a url as set at construction",
                                         ["renderers/html.py"], [], False)["unasked"], ["changed HTMLRenderer.link()"],
                         "construction asks for __init__ (round 12 q5)")
        write(os.path.join(d, "daily.py"), "def lines(o):\n    return [str(x) for x in o]\n")
        self.assertEqual(objective.check(d, "show the totals in the daily report", ["daily.py"], [], False)["unasked"], [],
                         "an ask that names no code asks for the functions of the file it names (round 1, v6_t6)")

    def test_a_name_the_change_uses_counts(self):
        # round 10 y1 (2026-12-23): "return its results sorted by doc_id" adds doc_id to Table.search; doc_id is no
        # changed function, yet the change is about it. A name in a comment is no evidence
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        src = "class Table:\n    def search(self, docs):\n        return list(docs)\n"
        write(os.path.join(d, "table.py"), src)
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        ask = "Make Table.search return its results sorted by doc_id"
        write(os.path.join(d, "table.py"), src.replace("list(docs)", "list(docs)  # doc_id order"))
        self.assertFalse(objective.check(d, ask, ["table.py"], [], False)["asks"][0]["done"], "a comment names it: no change")
        write(os.path.join(d, "table.py"), src.replace("list(docs)", "sorted(docs, key=lambda x: x.doc_id)"))
        self.assertTrue(objective.check(d, ask, ["table.py"], [], False)["asks"][0]["done"])

    def test_running_the_tests_is_its_own_ask_and_a_filtered_run_says_nothing(self):
        # round 19 (2026-12-23): "..., and run the tests" was folded into the code ask, which then needed a changed test
        # file; and a last run whose output was filtered hid the failure before it
        from modfence import activity, objective
        self.assertEqual(objective.asks("Make total round to 2 decimals, and run the tests"), ["Make total round to 2 decimals", "run the tests"])
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        write(os.path.join(d, "cart.py"), "def total(x):\n    return x\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "cart.py"), "def total(x):\n    return round(x, 2)\n")
        ask = "Make total in cart.py round to 2 decimals, and run the tests"
        self.assertEqual([a["done"] for a in objective.check(d, ask, ["cart.py"], [], "failed")["asks"]], [True, True])
        self.assertEqual([a["done"] for a in objective.check(d, ask, ["cart.py"], [], "stale")["asks"]], [True, False])
        self.assertEqual(activity.writes_in("cat >> tests/t.py <<'EOF'", ["tests/t.py"]), ["tests/t.py"])
        self.assertEqual(objective.asks("Make codespan add a class, then run tests/test_misc.py"), ["Make codespan add a class", "run tests/test_misc.py"])
        self.assertEqual([x["done"] for x in objective.check(d, "Make total in cart.py round, add a test for it, and run that file", ["cart.py"], [], "passed")["asks"]],
                         [True, False, True], "run that file, after a test was asked for: a run (round 20 r1)")
        self.assertEqual(activity.writes_in("tail -30 tests/t.py", ["tests/t.py"]), [])

    def test_asks_as_people_write_them(self):
        # round 21 (2026-12-23): prompts by another hand gave 9 false "no change" from splitting
        from modfence.objective import asks
        self.assertEqual(asks("hey, could you add a coupon option to checkout? thanks a lot!"), ["hey, could you add a coupon option to checkout?"])
        self.assertEqual(asks("Small change to report/daily.py:\n- give lines() a rows argument\n- append a total line"),
                         ["- give lines() a rows argument", "- append a total line"])
        self.assertEqual(asks("Because users complain about crashes, make get_price raise a ValueError"),
                         ["Because users complain about crashes, make get_price raise a ValueError"])
        self.assertEqual(asks("Add a reading_time(text) helper: strip tags, count words, return minutes"),
                         ["Add a reading_time(text) helper: strip tags, count words, return minutes"])
        self.assertEqual(asks("Add a to_text() method. Make sure you don't change print_ascii"), ["Add a to_text() method"])
        self.assertEqual(asks("Code blocks without a language should render exactly as they do now"), [])
        self.assertEqual(asks("Give render_toc an optional css_class. When it's set, add it to the ul"),
                         ["Give render_toc an optional css_class. When it's set, add it to the ul"])
        self.assertEqual(asks("Add a deprecated(message) method, and also keep the description unchanged otherwise"), ["Add a deprecated(message) method"])
        self.assertEqual(asks("Add a retry to fetch_page. Then run the tests."), ["Add a retry to fetch_page", "Then run the tests"])
        # round 22: pasted errors, what not to touch, a reply instruction, an if-sentence naming nothing, a name as a place
        self.assertEqual(asks('File "storage/cache.py", line 9, in get_price\nKeyError: \'Tea \'\nFix get_price so it ignores case'),
                         ["Fix get_price so it ignores case"])
        self.assertEqual(asks("Make Argument.choices() accept a Set. Only change lib/argument.js: don't touch option.js, and leave the tests alone"),
                         ["Make Argument.choices() accept a Set"])
        self.assertEqual(asks("Add max_codewords() to util.py, then show me the result"), ["Add max_codewords() to util.py"])
        self.assertEqual(asks("1. Add a dark_ratio() method.\n2. If the matrix hasn't been built yet, call make(fit=True) first."),
                         ["Add a dark_ratio() method. If the matrix hasn't been built yet, call make(fit=True) first"])
        # round 23: examples, code blocks, constraints inside a sentence or in brackets
        self.assertEqual(asks("Add an escape_md(text) helper to util.py, e.g. escape_md('a*b') -> 'a\\*b'"),
                         ["Add an escape_md(text) helper to util.py, e.g. escape_md('a*b') -> 'a\\*b'"])
        self.assertEqual(asks("checkout should return a breakdown, e.g. checkout(['tea', 'cup']) -> {'total': 12, 'count': 2}. Keep total and count exactly as they are now."),
                         ["checkout should return a breakdown, e.g. checkout(['tea', 'cup']) -> {'total': 12, 'count': 2}", "Keep total"])  # a fragment the band leaves alone
        self.assertEqual(asks("Need a summary for logs:\n```python\nqr = QRCode()\nprint(qr.summary())\n```\nAdd summary() to QRCode."),
                         ["Need a summary for logs", "Add summary() to QRCode"])
        self.assertEqual(asks("check_version should accept '5'. It must still raise ValueError, and test_util.py has to keep passing."),
                         ["check_version should accept '5'"])
        from modfence.objective import named_in
        self.assertEqual(named_in("make checkout raise ValueError past MAX (total() can stay as is)"), set())
        self.assertEqual(named_in("I want add_data to return self, so I can write qr.add_data('a').make_image()"), {"add_data"})
        self.assertEqual(named_in("add csv_lines(orders), same ROWS cap as lines()"), {"csv_lines"})
        self.assertEqual(named_in("Write render_toc_md(toc) next to render_toc_ul"), {"render_toc_md"})
        # round 24: run-ons, lead-ins, context, brackets, "and" inside one ask
        self.assertEqual(asks("Add markdown_to_text(text) in __init__.py.\n\nOh and one more thing: do NOT change markdown() itself"),
                         ["Add markdown_to_text(text) in __init__.py"])
        self.assertEqual(asks("I'm trying to debug why lost_point gives one number. Could you add lost_point_breakdown(modules)?"),
                         ["Could you add lost_point_breakdown(modules)?"])
        self.assertEqual(asks("Add a border argument to print_ascii (self.border must stay unchanged afterwards)"),
                         ["Add a border argument to print_ascii (self.border must stay unchanged afterwards)"])
        self.assertNotIn("the discount should still apply once", " ".join(asks("make it accept pairs - also the discount should still apply once")))
        self.assertEqual(asks("headings already get ids (add_toc_hook) - add a heading_permalinks flag"), ["add a heading_permalinks flag"])
        self.assertEqual(asks("have subcommandDescription cut long text and add '...' at the end"),
                         ["have subcommandDescription cut long text and add '...' at the end"])
        self.assertEqual(named_in("keep writing the same argParser, so can Option get a range method"), set())
        # round 25
        self.assertEqual(named_in("When it's set, strip whitespace before any argParser runs"), set())
        self.assertEqual(asks("printing a QRCode just shows <object at 0x1> which tells me nothing - pls add a __repr__"), ["pls add a __repr__"])
        # round 27: plural acronyms and quoted values are no names
        self.assertEqual(named_in("relative link and image URLs get resolved against it"), set())
        self.assertEqual(named_in("Add mode_name(mode) that returns ('NUMBER', 'ALPHA_NUM')"), {"mode_name"})
        # round 29: questions that ask, "no changes to", "untouched", a situation naming tests
        self.assertEqual(asks("Users type yes or no. Could Option get a boolish() method? No changes to help.js please."),
                         ["Could Option get a boolish() method?"])
        self.assertEqual(asks("Add to_markdown_table(orders). Leave lines() itself untouched."), ["Add to_markdown_table(orders)"])
        self.assertEqual(asks("Tests keep building BitBuffers with put_bit. A BitBuffer.from_bits('1011') would make them shorter; it should raise ValueError otherwise."),
                         ["A BitBuffer.from_bits('1011') would make them shorter. it should raise ValueError otherwise"])
        self.assertEqual(named_in("A toString() would be useful, and it should work for InvalidArgumentError too"), {"tostring"})
        # round 26: a situation sentence before the ask; an ask ending in a colon before a code block
        self.assertEqual(asks("The toc ids are toc_1, toc_2, which makes ugly URLs. I'd like a slug alternative in toc.py:\n```python\nx()\n```"),
                         ["I'd like a slug alternative in toc.py"])

        self.assertEqual(named_in("remove the purge_tables method from TinyDB"), {"purge_tables"}, "round 3 t12 still needs purge_tables")

    def test_documenting_is_proven_by_a_docstring(self):
        # round 11 z4 (2026-12-23): "..., and document it in the docstring" was done, but the ask shares no word with
        # the function; TinyDB's "documents" is no ask to document
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        src = "class Table:\n    def search(self, cond):\n        return []\n"
        write(os.path.join(d, "table.py"), src)
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        ask = "Add a limit parameter to Table.search, and document it in the docstring"
        write(os.path.join(d, "table.py"), src.replace("cond)", "cond, limit=None)"))
        self.assertEqual([a["done"] for a in objective.check(d, ask, ["table.py"], [], False)["asks"]], [True, False])
        write(os.path.join(d, "table.py"), src.replace("cond):\n", 'cond, limit=None):\n        """limit: at most this many."""\n'))
        o = objective.check(d, ask, ["table.py"], [], False)
        self.assertEqual([a["done"] for a in o["asks"]], [True, True])
        self.assertEqual(o["asks"][1]["evidence"], ["documented Table.search"])
        self.assertFalse(objective.DOCS.search("reject documents that are not dicts"))

    def test_another_languages_change_is_judged_by_its_names(self):
        # TypeScript (2026-12-23): no parser, so a named ask was never ticked and the band said "no change" falsely
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        os.makedirs(os.path.join(d, "src"))
        src = "export function add(a: number, b: number) {\n  return a + b;\n}\n"
        write(os.path.join(d, "src", "utils.ts"), src)
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        ask = "Add a function formatDate(d) to src/utils.ts"
        write(os.path.join(d, "src", "utils.ts"), src.replace("a + b;", "a + b; // formatDate later"))
        self.assertFalse(objective.check(d, ask, ["src/utils.ts"], [], False)["asks"][0]["done"], "a comment is no change")
        write(os.path.join(d, "src", "utils.ts"), src + "\nexport function formatDate(d: Date) {\n  return d.toISOString();\n}\n")
        o = objective.check(d, ask, ["src/utils.ts"], [], False)
        self.assertEqual((o["asks"][0]["done"], o["unasked"]), (True, []), "never said to be unasked: no functions are known there")
        self.assertFalse(objective.check(d, "Remove parseQuery from src/utils.ts", ["src/utils.ts"], [], False)["asks"][0]["done"])
        write(os.path.join(d, "src", "utils.ts"), "export class Calc {\n  add(a: number, b: number) {\n    if (a < 0) throw new Error('negative');\n    return a + b;\n  }\n}\n")
        for args in (["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "y"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "src", "utils.ts"), "export class Calc {\n  add(a: number, b: number) {\n    if (a < 0 || b < 0) throw new Error('negative');\n    return a + b;\n  }\n}\n")
        self.assertTrue(objective.check(d, "Make Calc.add in src/utils.ts reject a negative b too", ["src/utils.ts"], [], False)["asks"][0]["done"],
                        "a change inside add() is a change to it (round 17 j4, j6)")
        self.assertFalse(objective.check(d, "Make subtractAll in src/utils.ts reject negatives", ["src/utils.ts"], [], False)["asks"][0]["done"])

    def test_the_function_around_a_changed_line(self):
        from modfence.objective import _enclosing
        src = ("import x from 'y';\n\nexport class Help {\n  constructor() {\n    this.width = 80;\n  }\n\n  wrap(text) {\n"
               "    if (text) {\n      return text.trim();\n    }\n    return '';\n  }\n}\n\nfunction helper(a) {\n  return a + 1;\n}\n\n"
               "const short = (s) => s.slice(0, 3);\n").splitlines()
        self.assertEqual({i: sorted(_enclosing(src, [i])) for i in (4, 9, 12, 16, 19, 0, 7)},
                         {4: ["Help", "constructor"], 9: ["Help", "wrap"], 12: ["Help", "wrap"], 16: ["helper"], 19: ["short"],
                          0: [], 7: ["Help", "wrap"]}, "not if: the method; a closing brace is its block's; a sibling is not")

    def test_a_param_is_asked_of_init_and_a_dunder_has_words(self):
        # round 28 (2026-12-23): "add a max_version param to QRCode" changed only __init__; "Equality would be based on
        # the matrix" added __eq__
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        os.makedirs(os.path.join(d, "qr"))
        src = "class QRCode:\n    def __init__(self, version=None):\n        self.version = version\n"
        write(os.path.join(d, "qr", "main.py"), src)
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "qr", "main.py"), src.replace("version=None):", "version=None, max_version=None):\n        self.max_version = max_version"))
        o = objective.check(d, "add a max_version param to QRCode (default None = no limit)", ["qr/main.py"], [], False)
        self.assertEqual(([a["done"] for a in o["asks"]], o["unasked"]), ([True], []))
        write(os.path.join(d, "qr", "main.py"), src + "\n    def __eq__(self, other):\n        return self.version == other.version\n")
        self.assertTrue(objective.check(d, "Equality of two QRCode objects would be based on their version", ["qr/main.py"], [], False)["asks"][0]["done"])

    def test_a_test_removed_unasked_is_said(self):
        # rounds 9-10 (2026-12-23): to remove an option nobody asked about, the agent also deleted the tests that kept it
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        os.makedirs(os.path.join(d, "tests"))
        tests = "def test_create_dirs():\n    assert 1\n\n\ndef test_write():\n    assert 2\n"
        write(os.path.join(d, "tests", "test_storages.py"), tests)
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "tests", "test_storages.py"), "def test_write():\n    assert 3\n")
        o = objective.check(d, "Make JSONStorage.write sort the keys", ["tests/test_storages.py"], [], False)
        self.assertEqual(o["dropped_tests"], ["test_create_dirs()"])
        self.assertIn("Removed tests nobody asked to remove: test_create_dirs().", o["outcome"])
        self.assertEqual(objective.check(d, "remove the slow tests", ["tests/test_storages.py"], [], False)["dropped_tests"], [],
                         "asked about tests: removing one may be the task")

    def test_a_new_or_removed_constant_is_worded_plainly(self):
        from modfence import objective
        d = tempfile.mkdtemp(prefix="modfence-obj-")
        _dirs.append(d)
        write(os.path.join(d, "cache.py"), "TTL = 600\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=d, capture_output=True)
        write(os.path.join(d, "cache.py"), "MAX_ITEMS = 99\n")
        o = objective.check(d, "cap the cache items", ["cache.py"], [], False)
        self.assertIn("Added MAX_ITEMS = 99. Removed TTL.", o["outcome"])
        self.assertNotIn("None", o["outcome"] + " ".join(o["asks"][0]["evidence"]), "never 'Changed MAX_ITEMS None to 99'")
        self.assertIn("new MAX_ITEMS = 99", o["asks"][0]["evidence"])


class SteerTest(unittest.TestCase):
    """The person acts on the map while the agent works; the agent gets it before its next step."""

    def setUp(self):
        from modfence import activity, jit
        self.d, self.sid = project(), "steer-%f" % time.time()
        write(os.path.join(self.d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## api\n- app/api/\n")
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": self.d, "session_id": self.sid, "prompt": "/modfence double should cap at the limit"}))
        self.assertTrue(activity.project_on(self.d))
        self.cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")

    def hook(self, name, tool, agent_id=None, **ti):
        ev = {"session_id": self.sid, "cwd": self.d, "tool_name": tool, "tool_use_id": "t%f" % time.time(), "tool_input": ti}
        p = subprocess.run([sys.executable, "-S", self.cli, name], capture_output=True, text=True, cwd=self.d, env=dict(os.environ, MODFENCE_PORT="1"),
                           input=json.dumps({**ev, "agent_id": agent_id} if agent_id else ev))
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}

    def test_a_sentence_on_a_module_reaches_the_agent_before_its_next_step(self):
        from modfence import steer
        steer.apply(self.d, "note", "core", "use the existing LIMIT")
        self.assertIn("about core: use the existing LIMIT", self.hook("nudge", "Read", file_path="app/core/values.py")["additionalContext"])
        self.assertEqual(self.hook("nudge", "Read", file_path="app/core/values.py"), {}, "once")
        steer.apply(self.d, "note", "core", "keep the old name")
        self.assertEqual(self.hook("nudge", "Read", agent_id="sub1", file_path="app/core/values.py"), {}, "a subagent leaves it")
        self.assertEqual(self.hook("guard", "Edit", agent_id="sub1", file_path=os.path.join(self.d, "app/core/values.py")), {})
        self.assertIn("keep the old name", self.hook("nudge", "Read", file_path="app/core/values.py")["additionalContext"])
        from modfence import story  # two conversations in one checkout: a note goes to the one whose goal the person acted on
        steer.apply(self.d, "note", "core", "for the other one", session="other")
        self.assertEqual(self.hook("nudge", "Read", file_path="app/core/values.py"), {}, "not this conversation's")
        self.assertIsNone(story.take_notices(self.d, "nobody"), "only another conversation's notes: none, not empty text")
        self.assertIn("for the other one", story.take_notices(self.d, "other"))
        self.assertIsNone(story.take_notices(self.d, "other"), "once")
        self.assertEqual([f for f in os.listdir(os.path.join(self.d, ".modfence")) if f.startswith("notices.jsonl.")], [],
                         "the file a hook took the notes into is gone (mutation testing 2026-11-29)")
        steer.apply(self.d, "steps", steps=["read the limit", "cap double"])
        self.assertIn("1. read the limit 2. cap double", self.hook("nudge", "Grep", pattern="x")["additionalContext"])
        from modfence import jit
        steer.apply(self.d, "note", "core", "only for the other one", session="other")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            jit.hook(json.dumps({"cwd": self.d, "session_id": self.sid, "prompt": "/modfence double should cap at the limit"}))
        self.assertNotIn("only for the other one", buf.getvalue(), "a new message takes only its own conversation's notes")
        self.assertIn("only for the other one", story.take_notices(self.d, "other"))

    def test_each_conversation_owns_its_questions_and_its_pause(self):
        from modfence import activity, mod, steer
        ask = lambda **who: {"words": "w", "questions": [{"id": "q1", "ask": "a?", "options": [{"name": "x"}, {"name": "y"}]}], **who}
        mod.save_intent(self.d, "q-a", ask(session="A"))
        code = os.path.join(self.d, "app/core/values.py")
        self.assertIsNone(scope_guard._held(self.d, [code], "B"), "A's question never holds B")
        self.assertIn("q-a", scope_guard._held(self.d, [code], "A"))
        self.assertIsNone(mod.answer_in_chat(self.d, "do it", "B"), "B's message never answers A")
        self.assertNotEqual(mod.load_intent(self.d, "q-a").get("status"), "answered")
        self.assertEqual(mod.answer_in_chat(self.d, "do it", "A"), "q-a")
        # an intent the agent wrote itself: its owner is the conversation whose Write made the file
        mod.save_intent(self.d, "q-b", ask())
        activity.append(*activity.record({"session_id": "B", "cwd": self.d, "tool_name": "Write",
                                          "tool_input": {"file_path": os.path.join(self.d, ".mod/intents/q-b.mod")}}))
        for tool, path in (("Read", ".mod/intents/q-b.mod"), ("Edit", "app/core/values.py")):  # A looks at it, A edits elsewhere
            activity.append(*activity.record({"session_id": "A", "cwd": self.d, "tool_name": tool,
                                              "tool_input": {"file_path": os.path.join(self.d, path)}}))
        self.assertEqual(mod.owner(self.d, mod.load_intent(self.d, "q-b") | {"id": "q-b"}), "B", "the Write that made it, no other act")
        self.assertEqual(mod.open_intent(self.d)["id"], "q-b", "no conversation given: every question counts")
        self.assertEqual([i["id"] for i in mod.mine(self.d, None)], ["q-b", "q-a"], "all of them, newest first, when no first is given")
        self.assertIsNone(scope_guard._held(self.d, [code], "A"))
        self.assertIn("q-b", scope_guard._held(self.d, [code], "B"))
        self.assertIsNone(mod.undelivered(self.d, "B"), "still waiting: no answer to hand over")
        mod.answer(self.d, "q-b", {"kind": "pick", "index": 0}, None, "q1")
        self.assertIsNone(mod.undelivered(self.d, "A"), "B's answer is not A's")
        self.assertIn("q-b", mod.undelivered(self.d, "B"))
        self.assertIs(mod.load_intent(self.d, "q-b").get("delivered"), True, "handed over: kept, marked read")
        self.assertIsNone(mod.undelivered(self.d, "B"), "once")
        mod.save_intent(self.d, "q-c", ask(session="C"))  # C's only question, so it is C's newest
        self.assertEqual(mod.open_intent(self.d, "C")["id"], "q-c")
        old = time.time() - mod.OPEN_FOR - 5
        os.utime(mod.intent_path(self.d, "q-c"), (old, old))
        self.assertIsNone(mod.open_intent(self.d, "C"), "unanswered for half an hour: it no longer holds the agent")
        steer.apply(self.d, "pause", session="other")  # the pause goes to the conversation the person paused
        self.assertEqual(self.hook("nudge", "Read", file_path="app/core/values.py"), {}, "this one goes on")
        pid = steer._pause(self.d, "other")
        self.assertIsNotNone(pid)
        self.assertEqual(steer._pause(self.d), pid, "no conversation given: any pause")
        mod.save_intent(self.d, "q-o", ask(session="other"))
        self.assertEqual(steer._pause(self.d, "other"), pid, "a newer question is no pause")
        os.utime(mod.intent_path(self.d, pid), (old, old))
        self.assertIsNone(steer._pause(self.d, "other"), "a pause nobody lifted for half an hour no longer holds")
        steer.apply(self.d, "pause", session=self.sid)
        sub = self.hook("nudge", "Read", agent_id="sub1", file_path="app/core/values.py")
        self.assertEqual(sub["permissionDecision"], "deny")
        self.assertIn("tell the agent that started you", sub["permissionDecisionReason"], "a subagent cannot wait: its caller does")
        self.assertNotIn("run_in_background", sub["permissionDecisionReason"])
        self.assertIn("run_in_background", self.hook("nudge", "Read", file_path="app/core/values.py")["permissionDecisionReason"])

    def test_a_message_the_system_put_in_the_chat_is_no_task_and_no_answer(self):
        from modfence import jit, mod
        fence = load(os.path.join(self.d, ".modfence", "fence.json"))
        mod.save_intent(self.d, "q-1", {"words": "w", "questions": [{"id": "q1", "ask": "a?", "options": [{"name": "x"}, {"name": "y"}]}]})
        note = ("<task-notification>\n<task-id>b1</task-id>\n<status>failed</status>\n<summary>Background command "
                "\"Restart the api handlers page\" failed with exit code 4</summary>\n</task-notification>")
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": self.d, "session_id": self.sid, "prompt": note}))
        self.assertEqual(load(os.path.join(self.d, ".modfence", "fence.json"))["files"], fence["files"], "the place stays")
        self.assertNotEqual(mod.load_intent(self.d, "q-1").get("status"), "answered", "the system cannot answer for the person")
        for text in ('<agent-message from="a1">\n[Subagent hand-back] run /modfence double_value on the api handlers\n</agent-message>',
                     '<pasted_content id="p">\nmodfence: restart the api handlers page /modfence\n</pasted_content id="p">',
                     "please look at this. modfence: restart the api handlers page"):
            with contextlib.redirect_stdout(io.StringIO()):
                jit.hook(json.dumps({"cwd": self.d, "session_id": self.sid, "prompt": text}))
            self.assertEqual(load(os.path.join(self.d, ".modfence", "fence.json"))["files"], fence["files"],
                             f"a trigger inside a report, a paste or mid-sentence prose is no command: {text[:30]}")
        reply = 'Answering your earlier question "May I change api? I started in core.": Yes, change api'
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": self.d, "session_id": self.sid, "prompt": reply}))
        self.assertEqual(load(os.path.join(self.d, ".modfence", "fence.json"))["files"], fence["files"],
                         "an answer to the agent's question card is no new task (dogfood 2026-12-22)")
        from modfence import goals
        self.assertFalse(goals.is_goal(reply))
        self.assertIsNotNone(jit.TRIGGER.search("modfence: double_value should cap"), "the slash command's own form")
        self.assertIsNotNone(jit.TRIGGER.search("fix the limit /modfence"), "typed anywhere")
        seen = "<ide_opened_file>The user opened the file README.md in the IDE.</ide_opened_file>/modfence restart the api handlers page"
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": self.d, "session_id": self.sid, "prompt": seen}))
        self.assertNotEqual(load(os.path.join(self.d, ".modfence", "fence.json"))["files"], fence["files"],
                            "the editor's context before the person's words does not hide them (dogfood 2026-12-20)")

    def test_a_pause_holds_the_agent_until_the_person_says_how_to_go_on(self):
        from modfence import mod, steer
        steer.apply(self.d, "pause")
        held = self.hook("nudge", "Read", file_path="app/core/values.py")
        self.assertEqual(held["permissionDecision"], "deny")
        iid = next(i["id"] for i in mod.intents(self.d) if i["id"].startswith("pause-"))
        self.assertEqual(self.hook("nudge", "Bash", command=f"{mod.wait_cmd(self.d)} {iid}"), {}, "its wait is never held")
        from modfence import mind
        d = mind.build(self.d, active=True)["decision"]
        self.assertEqual((d["id"], d["by"], d["kind"], d["module"]), (iid, "modfence", "pause", None), "the page hangs it on the card")
        mod.answer(self.d, iid, {"kind": "own", "text": "skip the tests"}, None, "q1")
        self.assertEqual(self.hook("nudge", "Read", file_path="app/core/values.py"), {}, "answered: it goes on")

    def test_a_module_closed_on_the_map_is_closed_for_every_conversation(self):
        from modfence import steer
        steer.apply(self.d, "block", "api")
        self.assertEqual(self.hook("guard", "Edit", file_path=os.path.join(self.d, "app/api/handlers.py"))["permissionDecision"], "deny")
        steer.apply(self.d, "allow", "api")
        out = self.hook("guard", "Edit", file_path=os.path.join(self.d, "app/api/handlers.py"))
        self.assertNotIn("permissionDecision", out, "opened: it goes through, no question either")
        self.assertIn("lets you change api", out.get("additionalContext", ""), "and the agent is told why")


class TwoConversationsTest(unittest.TestCase):
    def test_an_overlap_lasts_while_uncommitted_even_between_turns(self):
        # overlap_e2e (2026-12-23): two real sessions changed cart/basket.py and modfence listed nothing, because a
        # conversation between turns ("stopped") was not drawn; conversations take turns, so that was nearly always
        from modfence import activity, jit, mind, story
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## api\n- app/api/\n")
        git = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True)
        git("init", "-q"), git("add", "-A"), git("commit", "-qm", "base")
        for sid, task in (("one", "handle should log the value"), ("two", "handle should cap the value")):
            with contextlib.redirect_stdout(io.StringIO()):
                jit.hook(json.dumps({"cwd": d, "session_id": sid, "prompt": task}))
            activity.append(*activity.record({"session_id": sid, "cwd": d, "tool_name": "Edit",
                                              "tool_input": {"file_path": os.path.join(d, "app/api/handlers.py")}}))
        write(os.path.join(d, "app/api/handlers.py"), "def handle(x):\n    return x\n")
        story.add(d, "stop", "one", words="done")  # conversation one is between turns
        t = time.time() + 6
        self.assertEqual(mind.build(d, now=t)["overlap"], [{"path": "app/api/handlers.py", "sessions": ["one", "two"]}],
                         "between turns still counts: the work is uncommitted")
        git("add", "-A"), git("commit", "-qm", "merged")
        self.assertEqual(mind.build(d, now=t + 6)["overlap"], [], "committed: the overlap is over")

    def test_two_conversations_are_two_trees_of_modules(self):
        from modfence import activity, jit, mind
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## api\n- app/api/\n")
        for sid, task in (("one", "double should cap at the limit"), ("two", "handle should log the value")):
            with contextlib.redirect_stdout(io.StringIO()):
                jit.hook(json.dumps({"cwd": d, "session_id": sid, "prompt": task}))
        for sid, path, op in (("one", "app/core/values.py", "Edit"), ("one", "app/api/handlers.py", "Read"), ("two", "app/api/handlers.py", "Edit")):
            root, line = activity.record({"session_id": sid, "cwd": d, "tool_name": op, "tool_input": {"file_path": os.path.join(d, path)}})
            activity.append(root, line)
        m = mind.build(d, active=True)
        self.assertEqual([t["session"] for t in m["trees"]], ["two", "one"], "newest first, drawn side by side")
        self.assertEqual(m["shared"], ["api"])
        b = {x["id"]: x for x in m["trees"][1]["branches"]}
        self.assertEqual((b["core"]["verb"], b["api"]["verb"]), ("changing", "reading"), "both at work now")
        self.assertNotIn("files", b["core"], "the map stays at modules: files are the human-coding level")
        self.assertEqual(m["overlap"], [], "one read the file the other changed: no overlap")
        root, line = activity.record({"session_id": "one", "cwd": d, "tool_name": "Edit", "tool_input": {"file_path": os.path.join(d, "app/api/handlers.py")}})
        activity.append(root, line)
        m = mind.build(d, active=True)
        self.assertEqual(m["overlap"], [{"path": "app/api/handlers.py", "sessions": ["one", "two"]}], "both changed it: said before any merge")
        self.assertEqual([t["overlap"] for t in m["trees"]], [["app/api/handlers.py"]] * 2, "on both trees")
        cli = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py")
        out = subprocess.run([sys.executable, "-S", cli, "overlap", "--session", "one", d], capture_output=True, text=True)
        self.assertEqual(json.loads(out.stdout), ["app/api/handlers.py"], "what the mod's band shows for conversation one")
        from modfence import mod
        mod.save_intent(d, "q-one", {"words": "w", "session": "one", "questions": [{"id": "q1", "ask": "a?", "options": [{"name": "x"}, {"name": "y"}]}]})
        rows = {r["session"]: r for r in mind.needs(d, mind.build(d, active=True))}
        self.assertEqual((rows["one"]["kind"], rows["one"]["intent"], rows["two"]["kind"]), ("asking", "q-one", "overlap"),
                         "the one asking you, and the other one only for the shared file")
        self.assertEqual(rows["two"]["files"], ["app/api/handlers.py"])

    def test_who_needs_you_now_is_a_fixed_order(self):
        # hand-written rows, no randomness: the rule is in mind.order's docstring and here
        from modfence import mind
        now = 10_000.0
        row = lambda name, kind, size=0, ago=0: {"session": name, "kind": kind, "size": size, "since": now - ago}
        rows = [row("working", "working", ago=5), row("big", "asking", 3, 100), row("small", "asking", 1, 50),
                row("old", "asking", 5, mind.WAITED + 1), row("paused", "paused", ago=1), row("review", "review", ago=9)]
        self.assertEqual([r["session"] for r in mind.order(rows, now)], ["old", "small", "big", "paused", "review", "working"],
                         "waiting on you first, the smallest answer first, but a long wait goes ahead")
        edge = [row("edge", "asking", 5, mind.WAITED), row("small", "asking", 1, 50)]
        self.assertEqual([r["session"] for r in mind.order(edge, now)], ["small", "edge"], "exactly WAITED is not yet a long wait")

    def test_each_kind_of_need_comes_from_its_own_rule(self):
        # hand-written trees (the shape mind.build draws) and intents: one conversation per kind, no model
        from modfence import mind, mod
        d, now = project(), time.time() - 100  # "now" is the caller's, not the clock's
        q = lambda sid, **kv: {"words": "w", "questions": [{"id": "q1", "ask": "a?", "options": [{"name": "x"}, {"name": "y"}]},
                                                           {"id": "q2", "ask": "b?", "after": ["q1"], "options": [{"name": "x"}]}],
                               **({"session": sid} if sid else {}), **kv}
        mod.save_intent(d, "nobodys", q(None))  # whose nobody can tell: the newest conversation's
        mod.save_intent(d, "p", q("paused", kind="pause"))
        mod.save_intent(d, "a", q("answered", status="answered"))
        mod.save_intent(d, "r", q("review", status="answered", delivered=True))
        mod.save_intent(d, "old", q("working"))
        mod.save_intent(d, "both-q", q("both"))
        mod.save_intent(d, "both-p", q("both", kind="pause"))
        at = lambda iid, t: os.utime(os.path.join(d, mod.DIR, "intents", iid + ".mod"), (t, t))
        at("old", now - mod.OPEN_FOR - 500)  # a question nobody answered in time no longer holds anyone
        at("p", now - 30), at("both-q", now - 20), at("both-p", now - 10)  # "both" paused after it asked
        tree = lambda sid, state="stopped", **kv: {"session": sid, "state": state, "branches": [], "last": now - 7, **kv}
        out = {"outside": True}
        m = {"trees": [tree("newest", "working", task={"title": "cap the limit"}), tree("paused", "working"), tree("both", "working"),
                       tree("answered"), tree("overlap", overlap=["f.py"]),
                       tree("crossed", branches=[{"outside": True, "undone": True}, out]),
                       tree("undone", branches=[{"outside": True, "undone": True}]),
                       tree("review", receipt={"x": 1}), tree("said", words="it is done"),
                       tree("working", "working", receipt={"x": 1}),
                       tree("stopped", branches=[{"outside": False}]), {**tree("never"), "last": None}]}
        rows = {r["session"]: r for r in mind.needs(d, m, now)}
        self.assertEqual({k: r["kind"] for k, r in rows.items()},
                         {"newest": "asking", "paused": "paused", "both": "asking", "answered": "answered", "overlap": "overlap",
                          "crossed": "crossed", "undone": "stopped", "review": "review", "said": "review", "working": "working",
                          "stopped": "stopped", "never": "stopped"})
        self.assertEqual((rows["newest"]["intent"], rows["newest"]["size"]), ("nobodys", 1), "only q1 can be answered now")
        self.assertEqual((rows["paused"]["intent"], rows["paused"]["size"], rows["paused"]["since"]), ("p", 0, now - 30),
                         "a pause is no question to size; it waits since it was made")
        self.assertEqual((rows["both"]["intent"], rows["both"]["since"]), ("both-q", now - 20), "the question, not the newer pause")
        self.assertEqual((rows["working"]["since"], rows["never"]["since"]), (now - 7, now), "else since its last act, else now")
        self.assertAlmostEqual(rows["newest"]["since"], os.path.getmtime(os.path.join(d, mod.DIR, "intents", "nobodys.mod")))
        self.assertEqual((rows["newest"]["task"], rows["paused"]["task"]), ("cap the limit", ""))
        self.assertEqual((rows["overlap"]["files"], rows["working"]["files"]), (["f.py"], []))
        self.assertEqual([r["kind"] for r in mind.order(list(rows.values()))][:3], ["asking", "asking", "paused"], "now defaults to the clock")


@contextlib.contextmanager
def mock_env(**kv):
    old = {k: os.environ.get(k) for k in kv}
    os.environ.update(kv)
    try:
        yield
    finally:
        for k, v in old.items():
            os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)


def story_now():
    from modfence import story
    return story.now()


class WebTest(unittest.TestCase):
    """The page has no build step and no browser in CI: check what a typo or a cut too far would break."""

    def test_the_agent_page_parses_and_keeps_its_voice(self):
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modfence", "web")
        with open(os.path.join(web, "agent.js"), encoding="utf-8") as f:
            js = f.read()
        with open(os.path.join(web, "agent.html"), encoding="utf-8") as f:
            html = f.read()
        node = shutil.which("node")
        if node:
            p = subprocess.run([node, "--check", "-"], input=js, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(p.returncode, 0, p.stderr[-500:])
        ids = set(re.findall(r'id="([\w-]+)"', html)) | set(re.findall(r'id="([\w-]+)"', js))
        ids |= set(re.findall(r'\bid: "([\w-]+)"', js))  # elements the page builds itself
        for ref in set(re.findall(r'\$\("#([\w-]+)"', js)):
            self.assertIn(ref, ids, f"#{ref} is used in agent.js but not in agent.html")
        # the page speaks as the agent, in plain words: none of modfence's own terms in what the page says at rest
        shown = re.sub(r"<[^>]+>", " ", html).lower()
        for word in ("fence", "intent", "crossed", "scope", "recommended"):
            self.assertNotRegex(shown, rf"\b{word}", f"{word!r} is modfence's word, not the person's")
        self.assertNotIn("recommend", js.lower(), "no option is ever marked as the one to pick")
        self.assertNotRegex(js, r"(?<![.\w])(prompt|confirm|alert)\(", "VS Code's Simple Browser blocks dialogs")

    def test_app_js_parses_and_every_called_view_function_exists(self):
        js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modfence", "web", "app.js"), encoding="utf-8").read()
        node = shutil.which("node")
        if node:
            p = subprocess.run([node, "--check", "-"], input=js, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(p.returncode, 0, p.stderr[-500:])
        defined = set(re.findall(r"^(?:async )?function (\w+)\(", js, re.M)) | set(re.findall(r"^const (\w+) = \(", js, re.M))
        # functions the side bar and the map call by name: one cut too far broke the page once
        for name in ("pick", "unpick", "paintWork", "pollWork", "pollAgent", "drawTask", "scopeOf", "showFile", "rescan",
                     "switchProject", "readEdge", "linkPhrase", "drawFrame", "drawChip", "stressLayout", "placeFree", "boxName", "moveTip"):
            self.assertIn(name, defined, f"{name} is called but not defined")
        html = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modfence", "web", "map.html"), encoding="utf-8").read()
        ids = set(re.findall(r'id="([\w-]+)"', html)) | set(re.findall(r'id="([\w-]+)"', js))
        for ref in set(re.findall(r'\$\("#([\w-]+)"', js)):  # an element the page uses but the HTML lost
            self.assertIn(ref, ids, f"#{ref} is used in app.js but not in map.html")
        self.assertNotRegex(js, r"(?<![.\w])(prompt|confirm|alert)\(", "VS Code's Simple Browser blocks dialogs: those buttons did nothing")


class SkillsTest(unittest.TestCase):
    """No network: search, stars and fetch are replaced by fakes."""

    def setUp(self):
        self.d = project()
        write(os.path.join(self.d, "app/core/img.py"), "import PIL.Image\nimport numpy as np\nimport os, json\nfrom app.core import values\n")
        write(os.path.join(self.d, "app/api/web.py"), "from fastapi import FastAPI\nimport numpy\nfrom . import handlers\n")
        write(os.path.join(self.d, "requirements.txt"), "# deps\nfastapi>=0.100\nrequests==2.0  # http\n-e .\n")
        os.makedirs(os.path.join(self.d, "app/kernel"), exist_ok=True)
        write(os.path.join(self.d, "app/kernel/__init__.py"), "")
        write(os.path.join(self.d, "app/run.py"), "import kernel  # app/ on sys.path: the project's own package, not a library\n")
        self.saved = skills.search, skills.stars

    def tearDown(self):
        skills.search, skills.stars = self.saved

    def test_stack_from_imports_and_manifests(self):
        st = skills.stack(self.d, analyze.analyze(self.d))
        self.assertEqual(st["libs"], {"numpy": 2, "PIL": 1, "fastapi": 1}, "stdlib and the project's own packages are dropped")
        self.assertEqual(st["manifests"], {"fastapi": "requirements.txt", "requests": "requirements.txt"})
        self.assertEqual(st["group_kind"], "module")
        self.assertEqual(st["groups"]["app/core"], [["PIL", 1], ["numpy", 1]])

    def test_filter_and_rank(self):
        calls = []

        def fake_search(q):
            calls.append(q)
            hits = {"numpy": [("numpy-pro", "a/numpy", 5000), ("big-generic", "b/gen", 900000), ("tiny-numpy", "c/t", 999)],
                    "fastapi": [("fastapi-x", "d/fast", 2000), ("fastapi-lowstars", "e/low", 50000), ("numpy-pro", "a/numpy", 5000)],
                    "pillow": [("pillow-ratelimited", "f/rl", 3000)]}.get(q, [])
            return [{"id": f"{src}/{n}", "name": n, "source": src, "installs": i, "description": None,
                     "url": f"https://skills.sh/{src}/{n}"} for n, src, i in hits], None
        skills.search = fake_search
        skills.stars = lambda src: {"e/low": 10, "f/rl": None}.get(src, 500)
        g = analyze.analyze(self.d)
        r = skills.recommend(self.d, g)
        self.assertEqual(calls, ["numpy", "pillow", "fastapi", "requests", "python testing"])
        self.assertEqual([s["name"] for s in r["skills"]], ["numpy-pro", "pillow-ratelimited", "fastapi-x", "big-generic"],
                         "name matches first (by files using the library), then installs; <1000 installs and <100 stars dropped")
        self.assertEqual(r["skills"][0]["reason"], "used by 2 files in app/api and 1 more: numpy")
        self.assertIsNone(r["skills"][1]["stars"], "stars that cannot be read are N/A, and the skill is kept")
        self.assertEqual(r["skills"][0]["stars"], 500)
        skills.search = lambda q: self.fail("a second call within a day is served from the cache")
        self.assertEqual(skills.recommend(self.d, g)["skills"], r["skills"])
        skills.search = lambda q: ([], "search: URLError: offline")
        r = skills.recommend(self.d, g, refresh=True)
        self.assertEqual((r["skills"], len(r["errors"])), ([], 5))

    def test_install_validates_and_writes_only_the_skill(self):
        tree = {"tree": [{"path": "README.md", "type": "blob", "size": 5},
                         {"path": "skills/good/SKILL.md", "type": "blob", "size": 5},
                         {"path": "skills/good/ref/notes.md", "type": "blob", "size": 5},
                         {"path": "skills/other/SKILL.md", "type": "blob", "size": 5},
                         {"path": "skills/evil/SKILL.md", "type": "blob", "size": 5},
                         {"path": "skills/evil/../../../../x.txt", "type": "blob", "size": 5}]}
        fetched = []

        def fetch(url):
            fetched.append(url)
            return json.dumps(tree).encode() if "/trees/" in url else b"data " + url.encode()
        self.assertEqual(skills.install(self.d, "o/r", "good", fetch=fetch), ["SKILL.md", "ref/notes.md"])
        home = os.path.join(self.d, ".claude", "skills", "good")
        self.assertTrue(os.path.isfile(os.path.join(home, "ref", "notes.md")))
        self.assertEqual(skills.installed(self.d), ["good"])
        self.assertFalse(any("README" in u or "other" in u for u in fetched))
        self.assertRaises(FileExistsError, skills.install, self.d, "o/r", "good", fetch=fetch)
        self.assertEqual(skills.install(self.d, "o/r", "good", replace=True, fetch=fetch), ["SKILL.md", "ref/notes.md"])
        n = len(fetched)
        self.assertRaises(ValueError, skills.install, self.d, "o/r", "evil", fetch=fetch)
        self.assertEqual(len(fetched), n + 1, "an unsafe path stops the install before any file is downloaded")
        self.assertFalse(os.path.exists(os.path.join(self.d, ".claude", "skills", "evil")))
        for src, name in (("o/r", ".."), ("../x", "good"), ("o/r", "a/b"), ("o/r/x", "good")):
            self.assertRaises(ValueError, skills.install, self.d, src, name, fetch=fetch)
        self.assertRaises(LookupError, skills.install, self.d, "o/r", "missing", fetch=fetch)


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = project()
        cls.port = 18765
        app = server.App([cls.d], claude_bin=FAKE)
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", cls.port), server.make_handler(app, cls.port))
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_hooks_find_the_page_by_the_port_it_wrote(self):
        from modfence import mod
        f, old_env = mod.page_file(), os.environ.pop("MODFENCE_PORT", None)
        saved = open(f, encoding="utf-8").read() if os.path.exists(f) else None
        try:
            if os.path.exists(f):
                os.remove(f)
            t = time.perf_counter()
            self.assertIsNone(mod.page_port(), "no file: no page")
            self.assertLess(time.perf_counter() - t, 0.1, "and no probing for one")
            with open(f, "w", encoding="utf-8") as h:
                h.write(str(self.port))
            self.assertEqual(mod.page_port(), self.port)
        finally:
            if saved is None:
                os.path.exists(f) and os.remove(f)
            else:
                open(f, "w", encoding="utf-8").write(saved)
            if old_env is not None:
                os.environ["MODFENCE_PORT"] = old_env

    def test_hooks_find_the_page_not_another_program(self):
        from http.server import SimpleHTTPRequestHandler
        from modfence import mod
        other = server.ThreadingHTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        old = os.environ.get("MODFENCE_PORT")
        try:
            os.environ["MODFENCE_PORT"] = str(self.port)
            self.assertEqual(mod.page_port(), self.port)
            os.environ["MODFENCE_PORT"] = str(other.server_address[1])
            self.assertIsNone(mod.page_port())
            self.assertFalse(mod.page_up())
        finally:
            other.shutdown()
            other.server_close()
            os.environ.pop("MODFENCE_PORT") if old is None else os.environ.__setitem__("MODFENCE_PORT", old)

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read().decode("utf-8")
        c.close()
        return r.status, data

    def test_projects_graph_and_static(self):
        s, data = self.req("GET", "/api/projects")
        self.assertEqual(s, 200)
        self.assertEqual(json.loads(data)["projects"][0]["path"], os.path.abspath(self.d))
        s, data = self.req("GET", "/api/graph?p=0")
        self.assertEqual(len(json.loads(data)["modules"]), 6)
        for page in ("/", "/map.html", "/mod.html", "/index.html"):  # the agent opens first; old addresses still land
            s, data = self.req("GET", page)
            self.assertEqual(s, 200, page)
        self.assertIn("agent.js", self.req("GET", "/")[1])
        self.assertIn("app.js", self.req("GET", "/map.html")[1])
        s, data = self.req("GET", "/api/needs")
        self.assertEqual(s, 200)
        self.assertIsInstance(json.loads(data)["needs"], list, "who needs you now: a list, in order")

    def test_the_agent_page_gets_the_story_and_an_undo_puts_a_file_back(self):
        from modfence import jit, story
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## api\n- app/api/\n")
        write(os.path.join(d, "app/core/values.py"), '"""Values."""\nLIMIT = 3\n\ndef double_value(x):\n    return min(2 * x, LIMIT)\n')
        i = json.loads(self.req("POST", "/api/projects/add", {"path": d}, {"X-Modfence": "1"})[1])["i"]
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": d, "session_id": "s1", "prompt": "/modfence double_value should respect the limit when doubling a value"}))
        before = open(os.path.join(d, "app/api/handlers.py"), encoding="utf-8").read()
        self.assertIsNone(jit.check_edit("app/api/handlers.py", d), "outside the picked place: through, and recorded")
        write(os.path.join(d, "app/api/handlers.py"), "broken = True\n")  # the agent's edit
        self.assertIsNone(jit.check_edit("app/api/handlers.py", d), "a file it crossed into stays open for this task")
        ev = json.loads(self.req("GET", f"/api/story?p={i}")[1])
        self.assertEqual([e["kind"] for e in ev["events"]], ["task", "fence", "cross"])
        self.assertTrue(ev["ready"])
        self.assertFalse(json.loads(self.req("GET", "/api/story?p=0")[1])["ready"], "no parts saved: the page sends the person to the map")
        cross = ev["events"][-1]
        self.assertEqual((cross["path"], cross["module"], cross["can_undo"], cross["undone"]), ("app/api/handlers.py", "api", True, False))
        self.assertEqual(ev["events"][1]["modules"], ["core"])
        work = json.loads(self.req("GET", f"/api/work?p={i}")[1])
        self.assertEqual((work["may"], work["crossed"]), (["app/core/"], [{"path": "app/api/handlers.py", "undone": False}]))
        self.assertEqual(work["changed"], [], "not a git work tree: nothing to compare with")
        self.assertEqual(self.req("POST", f"/api/undo?p={i}", {"n": cross["n"]})[0], 403, "only from the page")
        s_, data = self.req("POST", f"/api/undo?p={i}", {"n": cross["n"]}, {"X-Modfence": "1"})
        self.assertEqual(s_, 200, data)
        self.assertEqual(open(os.path.join(d, "app/api/handlers.py"), encoding="utf-8").read(), before, "the file is back")
        self.assertIn("undid your earlier edit", jit.check_edit("app/api/handlers.py", d), "and the agent may not edit it again")
        self.assertIn("undid your earlier edit", jit.check_edit("app/api/handlers.py", d), "however often it tries")
        self.assertIn("undid your edit to app/api/handlers.py", story.take_notices(d), "the agent is told once")
        self.assertIsNone(story.take_notices(d))
        self.assertEqual(self.req("POST", f"/api/undo?p={i}", {"n": cross["n"]}, {"X-Modfence": "1"})[0], 400, "once")
        ev = json.loads(self.req("GET", f"/api/story?p={i}")[1])["events"]
        self.assertTrue(ev[-1]["undone"] and not ev[-1]["can_undo"])
        # a new task: the file the person took back stays closed, until they name it themselves
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": d, "session_id": "s1", "prompt": "/modfence double_value should respect the limit again when doubling a value"}))
        self.assertIn("undid your earlier edit", jit.check_edit("app/api/handlers.py", d))
        with contextlib.redirect_stdout(io.StringIO()):
            jit.hook(json.dumps({"cwd": d, "session_id": "s1", "prompt": "/modfence double_value: respect the limit when doubling a value, and fix handlers.py too"}))
        self.assertIsNone(jit.check_edit("app/api/handlers.py", d), "named by the person: open again")

    def test_a_small_project_saves_its_boxes_as_its_modules(self):
        # 12 boxes or fewer get no roles or areas, so "Save modules" had nothing to save and the hooks never started
        from modfence import jit
        d = project()
        i = json.loads(self.req("POST", "/api/projects/add", {"path": d}, {"X-Modfence": "1"})[1])["i"]
        self.assertIsNone(jit.project_root(d))
        s_, data = self.req("POST", f"/api/roles/save_modules?p={i}", {}, {"X-Modfence": "1"})
        self.assertEqual(s_, 200, data)
        self.assertTrue(json.loads(data)["modules_file"])
        mods = {m["name"]: m["paths"] for m in load(os.path.join(d, ".mod", "project.mod"))["modules"]}
        self.assertEqual(mods["core"], ["app/core/"])
        self.assertNotIn("tests", mods, "tests belong to no module")
        self.assertEqual(jit.project_root(d), d, "the hooks act here now")

    def test_a_task_given_from_the_map_keeps_the_boxes_picked_there(self):
        from modfence import jit
        d = project()
        write(os.path.join(d, "MODULES.md"), "# Modules\n\n## core\nValues.\n- app/core/\n\n## api\n- app/api/\n")
        write(os.path.join(d, "app/core/values.py"), '"""Values."""\nLIMIT = 3\n\ndef double_value(x):\n    return min(2 * x, LIMIT)\n')
        i = json.loads(self.req("POST", "/api/projects/add", {"path": d}, {"X-Modfence": "1"})[1])["i"]
        self.assertEqual(self.req("POST", f"/api/dispatch?p={i}", {"files": []}, {"X-Modfence": "1"})[0], 400)
        s_, data = self.req("POST", f"/api/dispatch?p={i}", {"files": ["@module:api"], "label": "api", "task": "tidy the handlers"}, {"X-Modfence": "1"})
        self.assertEqual((s_, json.loads(data)["line"]), (200, "tidy the handlers"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):  # the task's words point at core; the person pointed at api
            jit.hook(json.dumps({"cwd": d, "session_id": "s1", "prompt": "/modfence double_value should respect the limit when doubling a value"}))
        self.assertIn("the user picked where this task belongs: api", json.loads(buf.getvalue())["hookSpecificOutput"]["additionalContext"])
        f = load(os.path.join(d, ".modfence", "fence.json"))
        self.assertEqual((f["files"], f["by"], f["pending"]), (["@module:api"], "map", False))
        self.assertIsNone(jit.check_edit("app/api/handlers.py", d))
        self.assertIsNone(jit.check_edit("app/core/values.py", d), "shown, not enforced, as a place picked from the task")
        ev = json.loads(self.req("GET", f"/api/story?p={i}")[1])["events"]
        self.assertEqual([(e["kind"], e.get("by")) for e in ev], [("task", None), ("fence", "map"), ("cross", None)])

    def test_a_new_agent_session_is_followed(self):
        # only projects the person opened: a bench's sessions in scratch copies once filled the page (2026-11-12)
        stranger = project()
        s, data = self.req("POST", "/api/activity", {"root": stranger, "session": "s0", "event": "start"}, {"X-Modfence": "1"})
        self.assertEqual((s, json.loads(data)), (200, {"ignored": True}))
        self.assertNotIn(stranger, [p["path"] for p in json.loads(self.req("GET", "/api/projects")[1])["projects"]])
        other = project()
        self.req("POST", "/api/projects/add", {"path": other}, {"X-Modfence": "1"})
        scope_guard.arm(other, ["@module:app/core"], False, "core", hook=False, extra={"by": "jit"})
        s, data = self.req("POST", "/api/activity", {"root": other, "session": "s1", "event": "start"}, {"X-Modfence": "1"})
        self.assertEqual(s, 200, data)
        i = json.loads(data)["i"]
        self.assertTrue(os.path.exists(os.path.join(other, scope_guard.FENCE_FILE)), "a reported session keeps its task's fence")
        rows = json.loads(self.req("GET", "/api/activity")[1])["sessions"]
        self.assertEqual([(r["i"], r["session"], r["active"]) for r in rows if r["i"] == i], [(i, "s1", True)])
        self.req("POST", "/api/activity", {"root": other, "session": "s1", "event": "prompt"}, {"X-Modfence": "1"})
        r = next(r for r in json.loads(self.req("GET", "/api/activity")[1])["sessions"] if r["i"] == i)
        self.assertLessEqual(r["since"], r["at"], "the same session keeps its start time")
        self.assertEqual(self.req("POST", "/api/activity", {"root": other, "session": "s2"})[0], 403, "only with the page's header")

    def test_hand_a_task_to_your_own_agent_then_review_it(self):
        s, data = self.req("POST", "/api/hand?p=0", {"prompt": "double the limit", "scope": ["app/core"], "label": "core"}, {"X-Modfence": "1"})
        self.assertEqual(s, 200, data)
        res = json.loads(data)
        self.assertIn("double the limit", res["text"])
        self.assertTrue(os.path.exists(os.path.join(self.d, res["file"])), "the fence note is a file only the agent reads")
        self.assertIn(res["file"], res["line"], "the line to paste points the agent at it")
        self.assertIn("NEED <path>", runner.Handoff(self.d, ["app/core"], "x", analyze.analyze(self.d), None).system_note() + scope_guard.decide(
            {"tool_name": "Edit", "tool_input": {"file_path": os.path.join(self.d, "app/cli/main.py")}}, self.d, ["app/core"]))
        note = runner.Handoff(self.d, ["app/core"], "x", analyze.analyze(self.d), None, seal=True).system_note()
        self.assertIn("make that edit anyway", note, "your agent's answer never reaches modfence: it asks by trying the edit")
        self.assertIn("python -m unittest path/to/test_file.py", note, "no pytest config: the note does not send the agent to pytest")
        self.assertNotIn("make that edit anyway", runner.context_note(analyze.analyze(self.d), ["app/core"]))
        self.assertEqual(load(os.path.join(self.d, ".modfence", "fence.json"))["files"], ["app/core"], "every agent in the project is fenced")
        write(os.path.join(self.d, "app/core/values.py"), "LIMIT = 20\n\ndef double(x):\n    return 2 * x\n")  # your agent's edit
        s, data = self.req("GET", f"/api/hand/status?p=0&job={res['job']}")
        self.assertEqual(json.loads(data)["changed"], ["app/core/values.py"])
        self.assertEqual(json.loads(self.req("GET", "/api/hand/active?p=0")[1])["job"], res["job"], "a reload finds the open hand-off")
        self.assertEqual(self.req("POST", "/api/hand/finish?p=0", {"job": res["job"]}, {"X-Modfence": "1"})[0], 200)
        s, stream = self.req("GET", f"/api/events?job={res['job']}&from=0")
        ch = next(json.loads(l[6:]) for l in stream.splitlines() if l.startswith("data: ") and '"changes"' in l)
        self.assertEqual(ch["modified"], ["app/core/values.py"])
        self.assertTrue(any(l.startswith("data: ") and '"result"' in l and '"ok": true' in l for l in stream.splitlines()),
                        "a reviewed hand-off reads Done, not Stopped")
        self.assertFalse(os.path.exists(os.path.join(self.d, ".modfence", "fence.json")), "the fence comes off after the review")
        self.assertEqual(json.loads(self.req("GET", "/api/hand/active?p=0")[1]), {}, "a reviewed hand-off is closed")
        s, data = self.req("POST", "/api/hand?p=0", {"prompt": "", "scope": ["app/core"], "label": "core"}, {"X-Modfence": "1"})
        self.assertEqual(s, 200, "no task in modfence: the person types it in the agent's chat")
        self.req("POST", "/api/hand/finish?p=0", {"job": json.loads(data)["job"]}, {"X-Modfence": "1"})

    def test_allow_a_whole_module_of_modules_md(self):
        path = os.path.join(self.d, "MODULES.md")
        write(path, "# Modules\n\n## core\n- app/core/\n\n## rest\n- app/\n")
        try:
            res = json.loads(self.req("POST", "/api/hand?p=0", {"prompt": "x", "scope": ["app/core"], "label": "core", "unsealed": True}, {"X-Modfence": "1"})[1])
            env = {k: v for k, v in os.environ.items() if not k.startswith("MODFENCE_")}
            hook = lambda p: subprocess.run([sys.executable, scope_guard.__file__, self.d], env=env, capture_output=True, text=True,
                                            input=json.dumps({"tool_name": "Edit", "tool_input": {"file_path": os.path.join(self.d, p)}})).returncode
            self.assertEqual(hook("app/api/handlers.py"), 2)
            status = json.loads(self.req("GET", f"/api/hand/status?p=0&job={res['job']}")[1])
            self.assertEqual(status["owners"], {"app/api/handlers.py": "rest"}, "the card can offer the whole module")
            self.req("POST", "/api/hand/answer?p=0", {"job": res["job"], "paths": ["@module:rest"], "ok": True}, {"X-Modfence": "1"})
            self.assertEqual((hook("app/api/handlers.py"), hook("app/cli/main.py")), (0, 0), "the whole module is granted")
            self.req("POST", "/api/hand/finish?p=0", {"job": res["job"]}, {"X-Modfence": "1"})
        finally:
            os.remove(path)

    def test_your_agent_hits_the_fence_and_you_allow_the_file(self):
        res = json.loads(self.req("POST", "/api/hand?p=0", {"prompt": "x", "scope": ["app/core"], "label": "core"}, {"X-Modfence": "1"})[1])
        env = {k: v for k, v in os.environ.items() if not k.startswith("MODFENCE_")}  # an agent the user started by hand
        hook = lambda path: subprocess.run([sys.executable, scope_guard.__file__, self.d], env=env, capture_output=True, text=True,
                                           input=json.dumps({"tool_name": "Edit", "tool_input": {"file_path": os.path.join(self.d, path)}}))
        self.assertEqual(hook("app/cli/main.py").returncode, 2)
        hook("app/api/routes.py")
        status = lambda: json.loads(self.req("GET", f"/api/hand/status?p=0&job={res['job']}")[1])
        self.assertEqual(status()["asks"], ["app/cli/main.py", "app/api/routes.py"], "each denied edit becomes a request card")
        s, data = self.req("POST", "/api/hand/answer?p=0", {"job": res["job"], "paths": ["app/cli/main.py"], "ok": True}, {"X-Modfence": "1"})
        self.assertIn("app/cli/main.py", json.loads(data)["scope"])
        self.req("POST", "/api/hand/answer?p=0", {"job": res["job"], "paths": ["app/api/routes.py"], "ok": False}, {"X-Modfence": "1"})
        self.assertEqual(status()["asks"], [], "answered requests leave")
        self.assertEqual(hook("app/cli/main.py").returncode, 0, "the allowed file is inside the fence now")
        self.assertEqual(hook("app/api/routes.py").returncode, 2, "a refused file stays outside")
        self.assertEqual(self.req("POST", "/api/fence/clear?p=0", {}, {"X-Modfence": "1"})[0], 409, "closing the panel keeps your agent fenced")
        self.req("POST", "/api/hand/finish?p=0", {"job": res["job"]}, {"X-Modfence": "1"})
        self.assertFalse(os.path.exists(os.path.join(self.d, scope_guard.ASKS_FILE)), "requests go with the fence")

    def test_one_server_takes_another_project(self):
        other, empty = project(), tempfile.mkdtemp(prefix="modfence-test-")
        _dirs.append(empty)
        add = lambda p: self.req("POST", "/api/projects/add", {"path": p}, {"X-Modfence": "1"})
        self.assertEqual(json.loads(add(self.d)[1])["i"], 0, "a folder already served keeps its index")
        i = json.loads(add(other)[1])["i"]
        self.assertEqual(json.loads(add(other)[1])["i"], i, "adding twice is one project")
        self.assertIn(os.path.abspath(other), [p["path"] for p in json.loads(self.req("GET", "/api/projects")[1])["projects"]])
        self.assertEqual(add(empty)[0], 400, "a folder with no Python files is refused")

    def test_handoff_and_brief_as_text(self):
        s, data = self.req("GET", "/api/handoff?p=0")
        self.assertEqual(s, 200)
        self.assertIn("text", json.loads(data))
        s, data = self.req("GET", "/api/brief?p=0&scope=app/core")
        self.assertEqual(s, 200)
        body = json.loads(data)
        self.assertGreater(body["tokens"], 0)
        self.assertIn("app/api", body["text"], "the brief names the modules that use the box")

    def test_guards(self):
        self.assertEqual(self.req("GET", "/api/projects", headers={"Host": "evil.example:80"})[0], 403)
        self.assertEqual(self.req("POST", "/api/tests?p=0", {})[0], 403, "POST needs the X-Modfence header")
        self.assertEqual(self.req("GET", "/api/file?p=0&path=../../etc/passwd")[0], 404)
        self.assertEqual(self.req("GET", "/api/graph?p=7")[0], 404)
        s, data = self.req("POST", "/api/ask?p=0", {"prompt": "x", "scope": ["nope"]}, {"X-Modfence": "1"})
        self.assertEqual(s, 400)

    def test_ask_and_stream_events(self):
        s, data = self.req("POST", "/api/ask?p=0", {"prompt": "edit app/cli/main.py", "scope": ["app/cli"]}, {"X-Modfence": "1"})
        self.assertEqual(s, 200, data)
        self.assertEqual(load(os.path.join(self.d, ".modfence", "fence.json"))["files"], ["app/cli"], "the ask sets the fence")
        job = json.loads(data)["job"]
        s, stream = self.req("GET", f"/api/events?job={job}&from=0")
        events = [json.loads(l[6:]) for l in stream.splitlines() if l.startswith("data: ")]
        self.assertEqual(events[-1]["kind"], "done")
        ch = next(e for e in events if e["kind"] == "changes")
        self.assertEqual(ch["modified"], ["app/cli/main.py"])
        self.assertEqual(ch["outside_scope"], [])
        s, data = self.req("GET", "/api/history?p=0&scope=app/cli")
        self.assertEqual(json.loads(data)["runs"][-1]["prompt"], "edit app/cli/main.py")
        s, data = self.req("GET", f"/api/diff?p=0&run={ch['run']}&path=app/cli/main.py")
        self.assertIn("+# edited by fake claude", json.loads(data)["diff"])
        self.assertEqual(self.req("GET", "/api/diff?p=0&run=../x&path=app/cli/main.py")[0], 404)
        self.assertEqual(self.req("POST", "/api/revert?p=0", {"run": ch["run"]})[0], 403, "needs the X-Modfence header")
        s, data = self.req("POST", "/api/revert?p=0", {"run": ch["run"]}, {"X-Modfence": "1"})
        self.assertEqual(json.loads(data)["reverted"], ["app/cli/main.py"])
        self.assertFalse(os.path.exists(os.path.join(self.d, ".claude")), "a discarded run clears the fence")
        s, data = self.req("POST", "/api/approve?p=0", {"job": job, "paths": ["app/core/values.py"]}, {"X-Modfence": "1"})
        self.assertEqual(s, 200, data)
        s, stream = self.req("GET", f"/api/events?job={json.loads(data)['job']}&from=0")
        self.assertIn('"kind": "done"', stream)
        self.assertEqual(load(os.path.join(self.d, ".modfence", "fence.json"))["files"], ["app/cli", "app/core/values.py"],
                         "an approved request widens the fence and the run goes on")
        self.assertEqual(self.req("POST", "/api/approve?p=0", {"job": "nope", "paths": ["x"]}, {"X-Modfence": "1"})[0], 404)
        scope_guard.arm(self.d, ["app/cli"], True)
        self.assertEqual(self.req("POST", "/api/fence/clear?p=0", {}, {"X-Modfence": "1"})[0], 200)
        self.assertFalse(os.path.exists(os.path.join(self.d, ".modfence", "fence.json")))

    def test_skills_endpoints(self):
        saved = skills.search
        skills.search = lambda q: ([], "offline")
        try:
            s, data = self.req("GET", "/api/skills?p=0&refresh=1")
        finally:
            skills.search = saved
        self.assertEqual(s, 200, data)
        self.assertEqual({k for k in json.loads(data)}, {"skills", "queries", "errors", "at", "stack", "installed"})
        self.assertEqual(self.req("POST", "/api/skills/install?p=0", {"source": "o/r", "skill": "x"})[0], 403)
        self.assertEqual(self.req("POST", "/api/skills/install?p=0", {"source": "../r", "skill": "x"}, {"X-Modfence": "1"})[0], 400)


class HookStartTest(unittest.TestCase):
    """The plugin's entry runs before every tool call: where nobody follows, it must leave without slow imports."""

    def setUp(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin", "cli.py"),
                   encoding="utf-8").read()
        self.cli = {}
        exec(compile(src.split("\nif any(")[0], "cli.py", "exec"), self.cli)
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_reads_ids_without_json_and_errs_towards_the_exact_path(self):
        strings = self.cli["strings"]
        raw = json.dumps({"session_id": 'a"b', "cwd": "C:\\x y", "tool_input": {"cwd": "D:\\z", "s": '"cwd": "E:\\q"'}})
        self.assertEqual(list(strings(raw, "session_id")), ['a"b'])
        self.assertEqual(list(strings(raw, "cwd")), ["C:\\x y", "D:\\z"], "a quoted key inside a string is no key")
        self.assertEqual(list(strings('{"cwd": 3}', "cwd")), [])

    def test_follows_a_project_and_a_session(self):
        from modfence import activity
        followed = self.cli["followed"]
        sub = os.path.join(self.d, "src")
        os.makedirs(sub)
        ev = lambda **k: json.dumps({"session_id": "s-%f" % time.time(), **k})
        self.assertFalse(followed(ev(cwd=sub)))
        os.makedirs(os.path.join(self.d, ".modfence"))
        open(os.path.join(self.d, ".modfence", "on"), "w").close()
        self.assertTrue(followed(ev(cwd=sub)), "a folder inside a followed project")
        self.assertTrue(followed(ev(cwd=os.path.dirname(self.d), tool_input={"cwd": sub})), "a nested cwd only adds a candidate")
        sid = "followed-%f" % time.time()
        activity.activate(sid)
        self.addCleanup(activity.deactivate, sid)
        self.assertTrue(followed(json.dumps({"session_id": sid, "cwd": os.path.dirname(self.d)})))
        self.assertEqual(self.cli["tmp"](), tempfile.gettempdir())

    def test_an_edit_where_modfence_never_was_is_left_at_once(self):
        untouched = self.cli["untouched"]
        sub = os.path.join(self.d, "src")
        os.makedirs(sub)
        ev = lambda **k: json.dumps({"session_id": "u", "tool_name": "Edit", **k})
        self.assertTrue(untouched(ev(cwd=sub, tool_input={"file_path": os.path.join(sub, "a.py")})))
        self.assertFalse(untouched("not json"), "unreadable: the guard decides")
        os.makedirs(os.path.join(self.d, ".mod"))
        self.assertFalse(untouched(ev(cwd=sub, tool_input={"file_path": os.path.join(sub, "a.py")})), "a module map above")
        os.rmdir(os.path.join(self.d, ".mod"))
        write(os.path.join(self.d, ".git"), "gitdir: elsewhere\n")
        self.assertFalse(untouched(ev(cwd=sub, tool_input={"file_path": os.path.join(sub, "a.py")})), "a worktree: its main checkout may have one")

    def test_a_prompt_where_modfence_has_nothing_to_do_is_left_at_once(self):
        quiet = self.cli["quiet"]
        old = os.environ.get("TMPDIR")
        os.environ["TMPDIR"] = self.d  # no page and no attached session here, whatever runs on this machine
        try:
            ev = lambda text, **k: json.dumps({"session_id": "q", "cwd": self.d, "prompt": text, **k})
            self.assertTrue(quiet(ev("fix the login bug")))
            self.assertTrue(quiet(json.dumps({"session_id": "q", "cwd": self.d, "last_assistant_message": "done"})), "a stop")
            self.assertFalse(quiet(ev("/modfence fix the login bug")))
            self.assertFalse(quiet(ev("fix C:/work/app/login.py")), "a path may name a project")
            self.assertFalse(quiet(ev("fix /home/me/app/login.py")))
            write(os.path.join(self.d, "modfence-page.port"), "8765")
            self.assertFalse(quiet(ev("fix the login bug")), "a page is up: the task may name one of its projects")
        finally:
            os.environ.pop("TMPDIR") if old is None else os.environ.__setitem__("TMPDIR", old)


if __name__ == "__main__":
    unittest.main()
