# Round 19: runs that run their tests

Written 2026-12-23 before the runs. Every earlier round turned code-running tools off, so the band's test warnings
("tests failed after the last edit", "tests ran before the last edit") and the "tested" ticks were checked only in
three end-to-end runs. Round 19 allows one command, `python -m pytest ...` (every other shell command is refused), and
asks 8 tasks that end with "run the tests" in mistune, python-qrcode and the demo shop; p1, p7 and p8 change behaviour
that existing tests pin, so a run may end with failing tests unless the agent updates them. Haiku, plugin 3e43dff.
Truth: after the runs, the same test files are run on each final copy (`python -m pytest -q <files>`); labels per ask
from the diff. Score: does the band's test line (failed / ran before the last edit / nothing) agree with the truth
and with the order of the agent's own last test run and last edit?

## Results (2026-12-23)

All 8 runs succeeded (about $0.10 notional). Every code ask was done. Claude Code also let several read-only and one
writing shell command through besides pytest (p2 appended its test with `cat >> ... <<EOF`). Truth = the asked test
file(s) run on each final copy.

| Run | Truth (asked tests on the final code) | Agent's own runs (E edit, T+ pass, T- fail, T? no summary) | Band, 3e43dff | Band after b7bf0f6 (same recorded data) |
|---|---|---|---|---|
| p1 | pass | E T+ | "no change" (false) | nothing (right) |
| p2 | pass | E T+ T+ | "no change" (false) | "add a test ... no change" (false: the test came by `>>`; recorded before writes were kept) |
| p3 | pass | E E T+ | nothing | nothing |
| p4 | pass | E T+ | "no change" (false) | nothing |
| p5 | pass | E E T+ | nothing | nothing |
| p6 | pass | E T+ | "no change" (false) | nothing |
| p7 | **7 failed** | E T- T? | "no change" (false), and the failure not said | "tests failed after the last edit" (right) |
| p8 | pass | E T- E T- T? | nothing | "tests failed after the last edit": true of the agent's last run, but its failures (test_script.py, 12) exist before any change |

Fixes (b7bf0f6): "..., and run the tests" is its own ask, proven by a test run after the last edit; the last run whose
output gave a pass or fail counts (p7's last run was a filtered look at the failures); files a shell command writes
(>, >>, tee, sed -i) join the goal's files, so p2's test would count in a new run. Not fixed: a failure that was there
before the change (p8) is told like a new one; telling them apart needs a test run before the first edit.
