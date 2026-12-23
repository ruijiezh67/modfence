# Round 20: runs that run their tests, out of sample for b7bf0f6

Written 2026-12-23 before the runs. Same setup as round 19 (pytest allowed, Haiku), 8 new tasks that end with "run
the tests" in mistune, python-qrcode and the demo shop; r2, r7 and r8 change behaviour existing tests may pin. Plugin
b7bf0f6 ("run the tests" is its own ask, the last run with a pass or fail counts, files written by >, >>, tee or sed -i
count). Truth: the asked test files run on each final copy, and for any failure, the same files on the clean clone
(to tell new failures from old ones). Score: the band's lines against the truth.

## Results (2026-12-23)

All 8 runs succeeded (about $0.10 notional). Every ask was done and every final copy passes its asked tests (r8 failed
once mid-run and was fixed). Band with b7bf0f6, out of sample: a warning after 2 of 8 runs, both **false**, both from
splitting the request: r1 "..., and run that file" (no word "test" in it) and r2 "..., then run tests/test_misc.py"
(", then" was no separator, so the whole ask counted as a test ask). Fixed after this round: ", then" / " then "
separate asks, and an ask that starts with "run" counts as running the tests when the request mentions tests;
0 warnings on this round afterwards (in sample), labelled rounds unchanged.
