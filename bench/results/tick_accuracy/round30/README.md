# Round 30: prompts by another hand, run by Sonnet, out of sample for 5d614b5

Written 2026-12-23 before the runs. Rounds 21-29 were all Haiku. Round 30 runs 8 new prompts by the same separate
agent (2 per project, all styles mixed; prompts.json) with **Sonnet**, which tends to do more around a change (helpers,
docs, typings), to see whether the reading rules hold for another agent's behaviour. Plugin 5d614b5, pytest and node
--test allowed. Labels per ask from the diff; old failures checked on the clean clone. Score: band warnings, each
right or false.

## Results (2026-12-23)

All 8 runs succeeded (about $1.94 notional, Sonnet). Labels: every ask done (spot-checked; Sonnet also wrote docs and
typings in m3 and m7). Band with the frozen 5d614b5, **out of sample**: a warning after 1 of 8 runs, m8 "tests failed
(15 in test_module.py, test_release.py, ...)", failures that exist on the clean clone. **No false "no change" or
"changed, not asked".**
