# Round 13: the band across three tasks in one conversation

Written 2026-12-23 before the runs. Real use runs several tasks in one conversation without a commit between. Four
conversations (tinydb, python-qrcode, mistune, demo shop), three tasks each, the later ones often on the same file
and following up on the first ("make it skip ..."); `claude -p` for task 1 (with /modfence), `--resume` for tasks 2-3.
Haiku, classic hooks from a frozen 97d53e6 (evidence measured from each goal's start), no code-running tools. Every
added name checked absent first. After each task: the band, and `git diff` against the start (cumulative).
Label per task's asks from the diff of that task (patch t(n) minus t(n-1)). Score: warnings and whether each is right.

## Results (2026-12-23)

All 12 tasks ran (about $0.18 notional). Labels from each task's own change: 11 tasks done; m2 t3 ("make is_empty
also return True right after clear()") changed nothing, rightly: clear() already empties data_list. Band after every
task: **no warning in 12 of 12**, all right (nothing undone, nothing unasked, no test removed). The same sessions
with the code before 97d53e6 (evidence against HEAD), after the last task: m3 would say "changed, not asked: changed
escape()", which was task 2's asked change; the other three nothing.
