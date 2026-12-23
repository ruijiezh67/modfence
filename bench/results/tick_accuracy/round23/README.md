# Round 23: a third batch of prompts by another hand, out of sample for 66977f9

Written 2026-12-23 before the runs. Same author and brief as rounds 21-22, 12 new tasks written "as busy developers
do": examples of input and output, an existing test that must keep passing, "similar to how X does it", a user story,
a markdown code block with the desired call, "and update the README/docs", a context-first request with a check
command (prompts.json). Checked: every added name absent, every existing name present (add_data currently returns
nothing). Haiku, plugin 66977f9 (the rules after rounds 21-22), pytest and node --test allowed. Labels per ask from the
diff; old failures checked on the clean clone. Score: band warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.21 notional). Labels: every ask done (spot-checked in each diff; u3 also wrote
docs/cli.rst, u11 the README). Band with the frozen 66977f9, **out of sample**: a warning after 7 of 12 runs (rounds
21 and 22: 9 and 10):

| Kind | Runs | Cause |
|---|---|---|
| "no change", false | u1, u4, u6, u8, u9 | an example line (escape_md('a*b_c') -> ...), "so I can write qr.add_data('a')...make_image()", "must still raise ... has to keep passing", "same ROWS cap as lines()", "(total() can stay as is)" |
| "no change", false | u5 | the lines of a markdown code block |
| "changed, not asked: QRCode.clear()" | u5 | clear() now also resets the new mask record summary() reads: a supporting change, counted as false |
| "tests failed", true but old | u5 | 3 failures in test_module.py and test_release.py, failing on the clean clone too |

After c35b63f (in sample): u5's clear() and its old failures remain; rounds 2-22 give the same band as before.
Trend of the first out-of-sample test on prompts by another hand: false alarms in 6, 8, then 6 of 12 runs (u5
counted once), the causes moving from how requests split to finer reading (examples, references, constraints).
