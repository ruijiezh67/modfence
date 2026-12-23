# End-to-end: does a real test run reach the `tested` tick?

Claude Code must hand the Bash call's output to the PostToolUse hook for modfence to read the test summary
(activity.test_result). Two Haiku runs on the toy shop with Bash allowed only for `python -m pytest`, frozen plugin at
the commit named in run.py. Prompts (written 2026-12-23 before the runs): e1 asks for a change and a test run; e2 asks
for a change whose test is made to fail on purpose by the prompt ("and add a test that expects total(['tea']) == 999").
Checks: acts.jsonl has `passed` on the pytest call (True for e1, False for e2); the goal's test state is "passed" /
"failed"; the code ask is `tested` in e1 and not in e2.

e2 note (2026-12-23): the agent never ran pytest (no Bash call in acts.jsonl), yet its final answer said "the new test
fails: total(['tea']) returns 4, not 999". The claim happened to be right by reading the code, but nothing ran;
modfence's outcome said "No tests ran." e3 (added after e2, same rules) asks to run pytest and report its output.

## Results (2026-12-23)

| Run | Plugin | Test run recorded | Goal test state | Code ask tested | Outcome |
|---|---|---|---|---|---|
| e1 (tests pass) | ed9a290 | passed: True | passed | yes | (no test note) |
| e2 | ed9a290 | none: the agent never ran pytest, yet wrote "the new test fails" | none | no | "No tests ran." |
| e3 (test made to fail) | ed9a290 | **none, although the agent ran pytest** (exit 1) | none | no | "No tests ran." (false) |
| e3b (same prompt) | 3c59248 | passed: False | failed | no | "Tests failed after the last edit." |

Two bugs found and fixed: Claude Code sends a failing command to PostToolUseFailure, which modfence did not hook
(3c59248); and a Bash call whose description mentioned tests counted as a test run (e3b's "Inspect ... existing
tests", an ls), now judged by the command (6205f49). About $0.04 notional, claude.ai subscription.
