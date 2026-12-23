# Round 26: a sixth batch by another hand, out of sample for fe85956

Written 2026-12-23 before the runs. Same author and brief as rounds 21-25, 12 new tasks, all styles mixed at random,
5 to 90 words (prompts.json). Checked: every added name absent, every existing name present (RSBlock is a NamedTuple;
CommanderError keeps no cause). Haiku, plugin fe85956 (the rules after round 25), pytest and node --test allowed.
Labels per ask from the diff; old failures checked on the clean clone. Score: band warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.20 notional). Labels: every ask done (spot-checked). Band with the frozen fe85956,
**out of sample**: a warning after 4 of 12 runs; 3 are test failures that exist on the clean clones (qrcode's
test_module.py, test_release.py, test_script.py; commander.js's executableSubcommand tests), now named by file, and
1 is false: r5's ask "I'd like a slug-based alternative in toc.py ... as heading_id:" ended in a colon before a code
block and was dropped as a heading, the situation sentence before it ("The toc ids are toc_1, toc_2 ...") was read
as the ask, and the private _HeadingIdAllocator methods that serve the "-2" suffix were called unasked.
False alarms on another hand's prompts, first out-of-sample test of each rule set, rounds 21-26: 6, 8, 6, 5, 2, 1 of 12.
After the fix (in sample): only the three old failures.
