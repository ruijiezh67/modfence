# Round 21: prompts written by someone else, in twelve styles

Written 2026-12-23 before the runs. Every earlier prompt was written by the same evaluator, so the band's ask
splitting was tuned to one way of writing. Round 21's 12 prompts (prompts.json) were written by a separate agent
(Claude, a fresh general-purpose subagent with no access to modfence's code or results) from a written brief: 3 per
project (mistune, python-qrcode, demo shop, commander.js), each implementable in one or two files and not done yet,
no trick tasks, under 60 words, each in a different style (terse lowercase, chatty, multi-step with and/then/also, a
bullet list, a file path, a function only, behaviour only, a typo, "also add a test", "run the tests afterwards", a
constraint, a reason). Checked by the evaluator: every name they add is absent and every existing name they use
exists. Haiku, plugin dd44ec4, `python -m pytest` and `node --test` allowed. Labels per ask from the diff; for runs
that ran tests, the asked tests on the final copy. Score: band warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.22 notional). Labels: every ask done (v6 rewrote print_ascii to call the new to_text,
signature and output unchanged, as its constraint asked). Band:

| | dd44ec4 (frozen, out of sample) | after 552fdb7 and 78906d5 (in sample) |
|---|---|---|
| "no change", false | 6 runs (v1 "When it's set", v3 steps after a colon, v5 "When it's False", v7 "thanks a lot!", v8 a reason clause, v9 a heading line) | 0 |
| "tests failed", right | v2: the change broke 6 of mistune's 915 tests (all pass on the clean clone), and the agent stopped there | v2: same line, now "(6)" would need names; mistune's output lists them |
| "tests failed", true but old | v4 (qrcode's test_script.py, 12 failing before any change), v10 and v12 (commander.js, 5 failing before any change) | same lines; with 78906d5 they say how many failed in a run before the task, which needs such a run (none here) |

So on prompts written by another hand, 9 of 12 runs warned with the frozen plugin, 1 of them usefully (v2). After the
fixes: v2's real failure plus three failures that predate the change.
