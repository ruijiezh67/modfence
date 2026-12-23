# Round 28: an eighth batch by another hand, out of sample for cff0a2b

Written 2026-12-23 before the runs. Same author and brief as rounds 21-27, 12 new tasks, all styles mixed at random
(prompts.json). Checked: every added name absent, every existing name present. Haiku, plugin cff0a2b (the rules after
round 27), pytest and node --test allowed. Labels per ask from the diff; old failures checked on the clean clone.
Score: band warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.21 notional). Labels: every ask done (spot-checked). Band with the frozen cff0a2b,
**out of sample**: a warning after 4 of 12 runs:

| Kind | Runs | Cause |
|---|---|---|
| "tests failed", true but old | o4, o12 (and o6) | commander.js's executableSubcommand tests; qrcode's test_module/test_release |
| "no change" and "changed, not asked: __init__", false | o6 | "add a max_version param to QRCode": "param" was no option word, and the __init__ change that proves it shared no word with the ask |
| "no change", false | o10 | sentences with no imperative ("Equality would ideally be based on the module matrix"); the added __eq__ says nothing in words |

False "no change" / "changed, not asked" on another hand's prompts, first out-of-sample test of each rule set, rounds
21-28: 6, 8, 6, 5, 2, 1, 2, 2 of 12.
