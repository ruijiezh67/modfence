# Round 31: an eleventh batch by another hand, same rules as round 30 (5d614b5)

Written 2026-12-23 before the runs. No rule changed after round 30, so rounds 30 and 31 are two out-of-sample samples
of the same rule set: round 31 measures the plateau, it is not a test of new fixes. 12 new prompts by the same separate
agent, all styles mixed (prompts.json). Checked: every added name absent, every existing name present. Haiku, plugin
5d614b5, pytest and node --test allowed. Labels per ask from the diff; old failures checked on the clean clone.

## Results (2026-12-23)

All 12 runs succeeded (about $0.20 notional). Labels: every ask done (spot-checked). Band with 5d614b5 (unchanged since
round 30): a warning after 3 of 12 runs: l7 "only help.js" (a constraint fragment read as an ask) and l12 "in the
order add_data was called" (a name given as context, read as one to change) are **false**; l8's failure exists on the
clean clone (the asked test files pass). No fix was made after this round: it measures the rules as they stand.
Same rule set over rounds 30-31 (Sonnet 8, Haiku 12): false "no change" / "changed, not asked" in 2 of 20 runs.
