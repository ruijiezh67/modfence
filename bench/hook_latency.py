"""Wall time of modfence's synchronous hooks, as Claude Code starts them (python -S plugin/cli.py <hook>, JSON on stdin).

  python bench/hook_latency.py PLUGIN_DIR FOLLOWED_PROJECT UNFOLLOWED_DIR

FOLLOWED_PROJECT is a git clone where /modfence was said (it has .modfence/on and .mod/project.mod); the Edit goes to
src/mistune/renderers/html.py, so a mistune clone fits as is. Each call gets a fresh session id, so no call is
skipped as a duplicate. Prints the median and 90th percentile of 15 calls (8 for the prompt hook)."""
import json, os, statistics, subprocess, sys, time, uuid

plugin, proj, empty = sys.argv[1:4]


def run(cmd, ev, n=15):
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        subprocess.run([sys.executable, "-S", f"{plugin}/plugin/cli.py", *cmd], capture_output=True,
                       input=json.dumps(dict(ev, session_id=str(uuid.uuid4()))).encode(),
                       env=dict(os.environ, CLAUDE_PLUGIN_ROOT=plugin))
        ts.append((time.perf_counter() - t) * 1000)
    return f"median {statistics.median(ts):.0f} ms, p90 {sorted(ts)[int(len(ts) * .9)]:.0f} ms"


read = {"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": "src/mistune/core.py"}}
edit = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "tool_input": {
    "file_path": f"{proj}/src/mistune/renderers/html.py", "old_string": "a", "new_string": "b"}}
prompt = {"hook_event_name": "UserPromptSubmit", "prompt": "Make HTMLRenderer.link add rel nofollow to every link"}
t = time.perf_counter()
for _ in range(15):
    subprocess.run([sys.executable, "-S", "-c", "pass"])
print(f"python -S alone: {(time.perf_counter() - t) / 15 * 1000:.0f} ms")
print("before a tool call, not followed:", run(["nudge"], dict(read, cwd=empty)))
print("before a tool call, followed:", run(["nudge"], dict(read, cwd=proj)))
print("before an edit, followed (plus the line above):", run(["guard"], dict(edit, cwd=proj)))
print("on a prompt, followed:", run(["jit", "--hook"], dict(prompt, cwd=proj), n=8))
