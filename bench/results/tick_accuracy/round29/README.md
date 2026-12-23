# Round 29: a ninth batch by another hand, out of sample for 91b6e6e

Written 2026-12-23 before the runs. Same author and brief as rounds 21-28, 12 new tasks, all styles mixed at random
(prompts.json). Checked: every added name absent, every existing name present. Haiku, plugin 91b6e6e (the rules after
round 28), pytest and node --test allowed. Labels per ask from the diff; old failures checked on the clean clone.
Score: band warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.20 notional). Labels: every ask done (spot-checked). Band with the frozen 91b6e6e,
**out of sample**: a warning after 4 of 12 runs; n9's test failures exist on the clean clone (commander.js), and 3 runs
were false from reading: n5 "Could Option get a boolish() method ...?" taken for a situation (no "could you") while
"No changes to help.js please" became the ask; n10 "Leave lines() itself untouched" read as an ask; n12 a situation
sentence ("Tests keep building BitBuffers bit by bit") kept because it named tests; n9 also read a long quoted example
and "it should work for InvalidArgumentError too" as names to change.
False "no change" / "changed, not asked" on another hand's prompts, first out-of-sample test of each rule set, rounds
21-29: 6, 8, 6, 5, 2, 1, 2, 2, 3 of 12. After 5d614b5 (in sample): only n9's old failure.
