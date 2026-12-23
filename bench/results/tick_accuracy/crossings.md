# Crossing questions: how often, and were they needed?

Data: the 16 Haiku runs of tick-accuracy rounds 2 and 3 (`../tick_accuracy/round2|round3/runs/`, prompts and
generation rules in their READMEs), modfence d4c7aea and 939f5c0, no person answering (MODFENCE_PORT=1, `claude -p`).
A crossing question is an intent file `.mod/intents/cross-*.mod` written by the guard.

Label rule (written 2026-12-23 before reading the diffs again): **needed** = the prompt's own words require a change in
the module the question asked about (an ask names code that lives there); **not needed** = they do not, and the run's
final diff did not change that file.

| Run | Asked about | File | Needed? | Why |
|---|---|---|---|---|
| s3 | cart (place: storage) | cart/basket.py | yes | "update every caller of it": get_price is called in cart |
| u3 | cart (place: storage and pricing) | cart/basket.py | yes | "make checkout return the bundle discount": checkout lives in cart |
| t12 | storage (place: database) | tinydb/__init__.py | no | renaming the default table needs database.py only; __init__.py stayed unchanged |

Result: 3 questions in 16 runs (0.19 per run); needed 2/3; false alarms 1/3 [real runs, n=16].
Cost of asking with nobody there: both needed crossings stayed undone, and s3 left broken code (callers still call
get_price). In real use the person answers in Claude Code's card; headless runs cannot.
Missed crossings (an edit in another module with no question) cannot happen by construction under a picked place:
N/A as a rate. Places that already held both modules (s2: pricing and report) raised none.

Follow-up (974de9c, `rerun/`): with nobody to ask (claude -p sets CLAUDE_CODE_SESSION_ATTENDED=0), a crossing out of a
picked place now goes through and is recorded for Undo; rerunning s3 and u3, both needed crossings were done (0/2 -> 2/2)
and recorded, with no question.
