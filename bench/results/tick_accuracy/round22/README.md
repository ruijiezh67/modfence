# Round 22: more prompts by another hand, out of sample for the round 21 rules

Written 2026-12-23 before the runs. Same author and brief as round 21 (a separate Claude agent with no access to
modfence's code or results), 12 new tasks in twelve other styles: a numbered list, sentences with no imperative verb,
a pasted traceback, a question mixed with a request, what not to touch, pronouns across sentences, a parenthetical
aside, a docstring request, "run only this test file", a hurried note with abbreviations, two unrelated requests in
one message, and a request that starts with context (prompts.json). Checked: every added name absent, every existing
name present. Haiku, plugin d098718 (the round 21 splitting rules and failure counts), pytest and node --test allowed.
Labels per ask from the diff; for runs whose last tests failed, the same tests on the clean clone. Score: band
warnings, each right or false.

## Results (2026-12-23)

All 12 runs succeeded (about $0.18 notional). Labels: every ask done (spot-checked in each diff: dark_ratio builds the
matrix first and rounds to 3 places, get_price strips and lowercases, both of w11's unrelated parts, w10 changed only
lib/argument.js). Band with the frozen d098718, **out of sample**: a warning after 10 of 12 runs:

| Kind | Runs | Cause |
|---|---|---|
| "changed, not asked: HTMLRenderer.__init__()", false | w1, w2 | adding an option or flag to a class needs its __init__ |
| "no change", false | w3, w4, w6, w7, w10, w12 | a name given as a place (next to render_toc_ul, call make(), marked with makeOptionMandatory); a pasted KeyError line; "show me the result"; "don't touch ... leave the tests alone"; an if-sentence naming nothing |
| "tests failed", true but old | w5, w11, w12 | qrcode's test folder has a collection error on the clean clone; commander.js has 5 failing tests before any change |

After 66977f9 (in sample): only the three old-failure lines remain; rounds 2-21 give the same band as before,
including round 14's overreach warnings. Two rounds of prompts by another hand: the first out-of-sample test of each
rule set (rounds 21 and 22) found false alarms in 6 and 8 of 12 runs; the next round is still the real test.
