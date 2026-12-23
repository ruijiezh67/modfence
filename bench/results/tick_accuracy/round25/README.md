# Round 25: a fifth batch by another hand, all styles mixed, out of sample for 5fd1471

Written 2026-12-23 before the runs. Same author and brief as rounds 21-24; 12 new tasks mixing every style at random,
as a week of requests from different people would look, 5 to 90 words (prompts.json). Checked: every added name absent
(QRCode has no __repr__ of its own), every existing name present. Haiku, plugin 5fd1471 (the rules after round 24),
pytest and node --test allowed. Labels per ask from the diff; old failures checked on the clean clone. Score: band
warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.21 notional). Labels: every ask done (spot-checked). Band with the frozen 5fd1471,
**out of sample**: a warning after 3 of 12 runs (rounds 21-24: 9, 10, 7, 8):

| Kind | Runs | Cause |
|---|---|---|
| "no change", false | s6 | "strip whitespace before any argParser runs": a name after "before any" counted as an ask |
| "no change", false | s7 | "printing a QRCode in the REPL just shows <...QRCode object at 0x...>": a situation, read as an ask |
| "tests failed", true but old | s2 | commander.js's failures that exist before any change; node named them by full path |

False alarms on another hand's prompts, first out-of-sample test of each rule set, rounds 21-25: 6, 8, 6, 5, 2 of 12.
After the fixes (in sample): only s2's old failure, now named by file.
