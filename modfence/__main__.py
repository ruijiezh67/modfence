"""modfence [PROJECT ...] [--port 8765] [--no-browser] [--test-cmd CMD]
modfence receipt [PROJECT] [--since REV] [--json]   what a change touched and may break (exit 1 on a break)
modfence receipt --fleet [PROJECT] [--base main]   one receipt per worktree, for many agents at once
modfence quiz [PROJECT] [--since REV]              five questions on the round: do you still know what it did?
modfence fence MODULE | --off                       fence every agent in this project to one module of .mod/project.mod
modfence mod wait ID                                wait for the person's answer to an intent on the page
modfence jit "TASK"                                 which module the plugin would fence for this task, and why

With no project given, opens the current directory if it holds Python files, else the bundled examples.
"""
import os, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["act"]:  # PostToolUse, in the background: one line per tool call for the mind map (golden rule 8)
        from . import activity
        return activity.hook(sys.stdin.read())
    if argv[:1] == ["nudge"]:  # PreToolUse, every tool: what the person did on the map, before the agent's next step
        from . import steer
        return steer.nudge(sys.stdin.read())
    if argv[:1] == ["ping"]:  # SessionStart/UserPromptSubmit, in the background: the page follows this session
        from . import mod
        return mod.ping(sys.stdin.read())
    if argv[:2] == ["receipt", "--stop"]:  # Stop, in the background: the agent's last words (story only, no analysis)
        from . import story
        return story.stopped(sys.stdin.read())
    if argv[:1] == ["receipt"]:  # what a change touched and broke, in the terminal (golden rule 5)
        from . import receipt
        return receipt.main(argv[1:])
    if argv[:1] == ["quiz"]:  # do you still know what the agent did? (golden rule 3)
        from . import quiz
        return quiz.main(argv[1:])
    if argv[:1] == ["fence"]:  # a fence from the terminal, for any agent in this project (golden rule 4)
        return fence(argv[1:])
    if argv[:1] == ["mod"]:  # the .mod files: list, wait for the person's answer on the page, the agent's context
        from . import mod
        return mod.main(argv[1:])
    if argv[:1] == ["jit"]:  # the task picks the fence: what it would pick, or (--hook) the UserPromptSubmit hook itself
        from . import jit
        return jit.main(argv[1:])
    if argv[:1] == ["question"]:  # the Claude Code mod asks the person itself: the crossing question this edit raises, as JSON
        import json
        from . import scope_guard
        print(json.dumps(scope_guard.question(json.load(sys.stdin))))
        return 0
    if argv[:2] == ["undo", "--module"] and len(argv) > 2:  # a module's edits outside the place, put back (the mod's /modfence undo)
        import json
        from . import story
        print(json.dumps(story.undo_module(os.path.abspath(argv[3] if len(argv) > 3 else "."), argv[2])))
        return 0
    if argv[:2] == ["overlap", "--session"] and len(argv) > 2:  # files this conversation and another live one both changed (the mod's band)
        import json
        from . import mind
        root = os.path.abspath(argv[3] if len(argv) > 3 else ".")
        print(json.dumps([o["path"] for o in mind.build(root).get("overlap") or [] if argv[2] in o["sessions"]]))
        return 0
    if argv[:2] == ["band", "--session"] and len(argv) > 2:  # the mod's band after a turn: overlap and what the change shows
        import json
        from . import goals, mind
        root = os.path.abspath(argv[3] if len(argv) > 3 else ".")
        print(json.dumps({"overlap": [o["path"] for o in mind.build(root).get("overlap") or [] if argv[2] in o["sessions"]],
                          "warn": goals.warnings(root, argv[2])}))
        return 0
    if argv[:2] == ["modules", "--propose"]:  # a first map with no page: about 7 modules from one small model call, else by folders
        return propose(os.path.abspath(argv[2] if len(argv) > 2 else "."))
    if argv[:1] == ["guard"]:  # the PreToolUse hook itself, as the plugin runs it
        from . import scope_guard
        sys.argv = sys.argv[:1]  # the hook reads the project from its working directory
        return scope_guard.main()
    import argparse, glob  # here, not at the top: the hooks above start on every edit and must start fast
    from .analyze import walk
    from .server import join_running, serve
    ap = argparse.ArgumentParser(prog="modfence", description="See your project as modules, and prompt Claude about one module at a time.")
    ap.add_argument("projects", nargs="*", help="project folders (default: the current directory, else the bundled examples)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--claude", help="path to the Claude Code CLI (default: CLAUDE_BIN, the VS Code bundle, or PATH)")
    ap.add_argument("--test-cmd", help="shell command for the project's tests (default: pytest if configured, else unittest)")
    a = ap.parse_args(argv)
    if a.test_cmd:
        os.environ["MODFENCE_TEST_CMD"] = a.test_cmd  # read by the Tests button and by the done check's hook
    projects = a.projects or ([os.getcwd()] if walk(os.getcwd()) else
                              sorted(p for p in glob.glob(os.path.join(HERE, "examples", "*")) if os.path.isdir(p)))
    if not projects:
        print("modfence: no Python files here; pass a project folder", file=sys.stderr)
        return 2
    from .mod import page_port
    running = (page_port() or a.port) if a.port == 8765 else a.port  # another program may hold 8765: the page moved on
    if join_running(running, projects, open_browser=not a.no_browser):  # one server, one port, many projects
        return 0
    serve(projects, port=a.port, claude_bin=a.claude, open_browser=not a.no_browser)
    return 0


def propose(root):
    """Draw the project's first modules into .mod/project.mod and follow the project: what /modfence starts, in the
    background, in a repository with no modules yet. The model is a setting (MODFENCE_MODEL, default haiku) and the
    command line one (CLAUDE_BIN); with neither working, the grouping by folders and files stands alone."""
    from . import activity, analyze, modules, roles, runner
    flag = os.path.join(root, ".modfence", "proposing")
    try:
        graph = analyze.analyze(root)
        try:
            roles.propose_and_store(root, graph, runner.find_claude(), os.environ.get("MODFENCE_MODEL", "haiku"))
        except Exception:  # noqa: BLE001 - no model, no network, a bad answer: the folders still make a map
            pass
        store = roles.load_store(root)
        mods = modules.from_store(store, roles.code_files(graph)) if store and store.get("areas") else modules.from_graph(graph)
        mods = mods or modules.from_files(root)  # not Python: modules from the files, by folder
        if mods:
            modules.save(root, mods)
            activity.set_project(root, True)
        print(", ".join(m["name"] for m in mods or []) or "no modules found")
        return 0 if mods else 1
    finally:
        if os.path.exists(flag):
            os.remove(flag)


def fence(argv):
    """modfence fence MODULE [--sealed] | --allow MODULE_OR_PATH ... | --off | (nothing: what is fenced, what was blocked).
    Fence every agent in this project to one module of .mod/project.mod; --allow widens the fence the agent already works in
    (golden rule 4: the person who set the fence approves a crossing, from the terminal as well as from the map)."""
    import argparse
    from . import modules, scope_guard
    ap = argparse.ArgumentParser(prog="modfence fence", description="Fence agents in this project to one module of .mod/project.mod.")
    ap.add_argument("module", nargs="?")
    ap.add_argument("--allow", nargs="+", metavar="MODULE_OR_PATH", help="widen the current fence by a module or a file or folder")
    ap.add_argument("--off", action="store_true", help="lift the fence")
    ap.add_argument("--sealed", action="store_true", help="also hide other modules' code from the agent")
    ap.add_argument("--project", default=os.getcwd())
    a = ap.parse_args(argv)
    root = os.path.abspath(a.project)
    if a.off:
        scope_guard.disarm(root)
        print("modfence: fence off.")
        return 0
    mods = modules.load(root) or []
    names = {m["name"].lower(): m["name"] for m in mods}
    entry = lambda x: "@module:" + names[x.lower()] if x.lower() in names else x.replace("\\", "/").strip("/")
    current = scope_guard.load_fence(root)
    if a.allow:
        if current is None:
            print("modfence: no fence is set; set one with `modfence fence MODULE`.", file=sys.stderr)
            return 2
        f = scope_guard._read_json(os.path.join(root, scope_guard.FENCE_FILE)) or {}
        scope = sorted(set(current[1]) | {entry(x) for x in a.allow})
        scope_guard.arm(root, scope, bool(f.get("sealed")), f.get("label", ""))
        print("modfence: fence widened to " + ", ".join(s.replace("@module:", "") for s in scope) + ". Tell the agent: approved, continue.")
        return 0
    if not a.module:
        if current is None:
            print("modfence: no fence set." + (" Modules: " + ", ".join(names.values()) if names else ""))
            return 0
        print("modfence: fenced to " + ", ".join(s.replace("@module:", "") for s in current[1]) + ".")
        for path in scope_guard.pending_asks(root, current[1]):
            print(f"  blocked: {path}  (allow it: modfence fence --allow {path})")
        return 0
    if not mods:
        print(f"modfence: no {modules.FILE} in {root}. Open the map and save its modules first.", file=sys.stderr)
        return 2
    m = next((m for m in mods if m["name"].lower() == a.module.lower()), None)
    if m is None:
        print("modfence: name a module: " + ", ".join(names.values()), file=sys.stderr)
        return 2
    scope_guard.arm(root, ["@module:" + m["name"]], a.sealed, m["name"])
    print(f"modfence: fence on {m['name']} ({', '.join(m['paths'][:6])}{' ...' if len(m['paths']) > 6 else ''}); tests stay open. "
          f"Edits outside it are blocked for every agent in this project. `modfence fence --allow X` widens it, `--off` lifts it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
