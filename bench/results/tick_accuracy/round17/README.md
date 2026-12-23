# Round 17: a JavaScript project, out of sample for the non-Python evidence rule

Written 2026-12-23 before the runs. Until 97f4a28 a change in a non-Python file had no evidence but its path, so an
ask naming a JavaScript function was never ticked and the band said "no change". Round 17 runs 8 everyday tasks in
commander.js (MIT, cloned with --depth 1 to D:/modfence-work/clones/commander; its code is never run, no npm install),
with a hand-written module map (command, option, argument, help, errors, typings, docs; by its lib/ files). Every name
a task adds was checked absent and every behaviour asked for checked not present yet. Haiku, plugin 97f4a28, no
code-running tools. Label per ask from the diff. Score: band warnings and whether each is right; asks not done that
the band misses. The repository's AI_POLICY.md is about pull requests; nothing is submitted anywhere.

## Results (2026-12-23)

All 8 runs succeeded (about $0.11 notional). Labels: all 9 asks done (j7 also added tests/help.optionCount.test.js;
j4 also updated two expectations in an existing test to the new behaviour). Band warnings:

| Plugin | Warnings | Right |
|---|---|---|
| 80ce367 (path only for non-Python files) | 6 of 8 runs ("no change") | 0 |
| 97f4a28 (names a change adds or removes) | 2 of 8 (j4 suggestSimilar, j6 CommanderError: the change is inside them, their names unchanged) | 0 |
| after this round (also the function, method or class around each changed line) | 0 of 8 | N/A |

The last row is in sample (the rule came from j4 and j6); round 18 tests it on new tasks.
