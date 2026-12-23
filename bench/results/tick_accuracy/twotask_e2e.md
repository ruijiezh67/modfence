# Two tasks on one file, no commit between (2026-12-23)

One real conversation on a TinyDB copy (Haiku, classic hooks from a frozen 97d53e6, `claude -p` then `--resume` with
the same session): task 1 "Add a method Table.pluck(field) in tinydb/table.py ...", task 2 "Add a method Table.first()
in tinydb/table.py that returns the document with the lowest doc_id". No commit between. The band computed after each
task with the code before (5437af7, evidence against HEAD) and after (97d53e6, evidence against the file as it was
before the goal's first edit):

| After | Band, against HEAD | Band, against the goal's start |
|---|---|---|
| task 1 | (nothing) | (nothing) |
| task 2 | changed, not asked: added Table.pluck() | (nothing) |

The first task's method was reported as the second task's unasked change. Script: D:/modfence-work/evals/twotask_e2e
(not in the repo); cost about $0.03 notional.
