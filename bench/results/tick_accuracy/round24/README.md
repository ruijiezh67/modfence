# Round 24: the messiest prompts, out of sample for c35b63f

Written 2026-12-23 before the runs. Same author and brief as rounds 21-23, 12 new tasks asked to be "the messiest
realistic writing" with one clear intent each: run-on sentences, several "also"s, side remarks in dashes or brackets,
a second "Oh and one more thing:" paragraph, existing functions named only as context, negations ("not the README"),
and existing functions the person does not want changed (prompts.json). Checked: every added name absent, every
existing name present. Haiku, plugin c35b63f, pytest and node --test allowed. Labels per ask from the diff; old
failures checked on the clean clone. Score: band warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.21 notional). Labels: every main ask done (spot-checked in each diff). Band with the
frozen c35b63f, **out of sample**: a warning after 8 of 12 runs:

| Kind | Runs | Cause |
|---|---|---|
| "changed, not asked", false | t1 | a new private helper (HTMLRenderer._void_end) |
| "changed, not asked", false | t3, t7 | the whole run-on request was dropped as a constraint ("should still ...", "left alone"), so no ask was read and every change counted as unasked |
| "no change", false | t4, t9 | a first-person context sentence naming lost_point; "Oh and one more thing: don't change total()" |
| "tests ran before the last edit", false | t12 | only CHANGELOG and README were written after the tests |
| "tests failed", true but old | t5, t10 (and t12 after the fix) | qrcode's test_script.py and commander.js's 5 failures, failing on the clean clones |

After 901c0b5 (in sample): only the three old-failure lines remain; rounds 2-23 unchanged. First out-of-sample test
on another hand's prompts, rounds 21-24: false alarms in 6, 8, 6 and 5 of 12 runs.
