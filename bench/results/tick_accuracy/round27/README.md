# Round 27: a seventh batch by another hand, out of sample for e3edc1c

Written 2026-12-23 before the runs. Same author and brief as rounds 21-26, 12 new tasks, all styles mixed at random
(prompts.json). Checked: every added name absent, every existing name present. Haiku, plugin e3edc1c (the rules after
round 26), pytest and node --test allowed. Labels per ask from the diff; old failures checked on the clean clone.
Score: band warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.20 notional). Labels: every ask done (spot-checked). Band with the frozen e3edc1c,
**out of sample**: a warning after 7 of 12 runs:

| Kind | Runs | Cause |
|---|---|---|
| "tests failed", true but old | q2, q4, q7, q11 | failures on the clean clones (commander.js executableSubcommand; qrcode test_module/test_release) |
| "tests failed", misleading | q9 | the agent ran its own scratch check script through pytest, which failed to collect; the project's 915 tests pass |
| "no change", false | q6, q8 | "URLs" read as a code name; a quoted value ('ALPHA_NUM') read as a code name |

False "no change" / "changed, not asked" on another hand's prompts, first out-of-sample test of each rule set, rounds
21-27: 6, 8, 6, 5, 2, 1, 2 of 12. The test-failure line stays the weakest: across rounds 21-27 most of its warnings
were true of the agent's runs but named failures that were there before the task (or, once, in a scratch script).
