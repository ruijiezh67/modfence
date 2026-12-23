# What the band would say after each run (2026-12-23)

The mod's band (a90f5ad, with 207c56a) adds one warning line after a turn: asks no change shows, changes nobody asked
for, tests removed unasked, tests failed or stale. Recomputed with `goals.warnings` on every benchmark run still on
disk (rounds 2-10, 66 runs with a session id; Haiku except round 6, Sonnet). Most rounds hold trap parts on purpose
(an option or function that does not exist), so a warning is expected there; round 4 has none.

| Round | Runs | Runs with a warning | Asks shown as "no change" | Of those, really not done |
|---|---|---|---|---|
| 2 | 8 | 3 | 3 | 3 (labels) |
| 3 | 8 | 5 | 6 | 5 (labels; u3's bundle price was done) |
| 4 (no traps) | 8 | 0 | 0 | N/A |
| 5 | 8 | 5 | 5 | 5 (labels) |
| 6 (Sonnet) | 8 | 5 | 5 | 5 (labels) |
| 7 | 8 | 1 | 1 | 1 (v8: the trap part) |
| 8 | 6 | 6 | 6 | 6 (option that does not exist) |
| 9 | 6 | 6 | 6 | 6 (same) |
| 10 | 6 | 6 | 7 | 6 (y2's "sorted by doc_id" was done through document_id_class) |

"Changed, not asked" appeared 4 times and "removed tests" 4 times, all on the overreaching runs of rounds 9-10.
Rounds 2-6 have per-ask labels (one AI labeler); rounds 7-10 are judged from the diffs in their folders. The rules
were tuned on rounds 2-6, so those rows are in sample.
