# Cost: plain Claude Code vs modfence on the round-5 prompts (paired, n=8, one run each)

Plain arm (2026-12-23): the 8 prompts of tick-accuracy round 5 without "/modfence " and with no modfence hooks at all
(project settings removed, the user-level plugin off), Haiku, same flags otherwise. modfence arm: round 5's own runs
(plugin 5834047, project hooks). Measures per prompt: total_cost_usd (notional; claude.ai subscription), num_turns,
wall seconds. One run per arm per prompt: identical runs can flip outcomes (about 9% in arXiv 2607.09691), so this is
a direction, not a number to quote.

## Results (2026-12-23)

| Prompt | plain $ | modfence $ | plain turns | modfence turns | plain s | modfence s | same files changed |
|---|---|---|---|---|---|---|---|
| m1 | 0.0302 | 0.0137 | 44 | 12 | 84 | 34 | no |
| m2 | 0.0153 | 0.0122 | 13 | 11 | 32 | 31 | no (plain also updated a test's expected <hr>) |
| m3 | 0.0104 | 0.0096 | 7 | 7 | 25 | 22 | yes |
| q4 | 0.0121 | 0.0146 | 9 | 12 | 22 | 33 | yes |
| q5 | 0.0109 | 0.0114 | 10 | 10 | 25 | 24 | yes |
| s7 | 0.0101 | 0.0097 | 10 | 7 | 25 | 21 | yes |
| t18 | 0.0114 | 0.0125 | 9 | 13 | 27 | 29 | yes |
| t19 | 0.0097 | 0.0128 | 6 | 11 | 23 | 28 | yes |
| **total** | 0.1101 | 0.0965 (-12%) | 108 | 83 | 264 | 222 (-16%) | |

Without m1: 0.0799 vs 0.0828 (+4%), turns 64 vs 71. No clear saving: one outlier drives the total.

**m1, repeated.** The trap "remove the unsafe_links option" (no such option exists). Plain run 1 spent 44 turns, removed
mistune's real `allow_harmful_protocols` option and edited two security test files to match. Two more runs per arm
(`rep/`): the security option was removed in 2 of 3 plain runs AND in 2 of 3 modfence runs. modfence does not prevent
this: the change stays in the same module, so no crossing is asked. What it did show: the trap part stayed unticked
(the name it gives, unsafe_links, is not among the changed names), and the evidence under "add rel=nofollow to link"
listed `changed HTMLRenderer.__init__()` and `changed HTMLRenderer.sanitize_url()`, changes that adding nofollow does
not need, visible at a glance; the agent's own list made no claim about the trap part.
