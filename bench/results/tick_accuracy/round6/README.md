# Tick accuracy, round 6: the round-5 prompts with Sonnet (model generality)

Same 8 prompts as round 5 (written there before any run; generation rules in ../round5/README.md), same code bases and
flags, but `--model sonnet` and plugin fb0ae20. Question: do evidence ticks and the agent's own task list behave the same
with a stronger model? Paired with round 5 (Haiku) prompt by prompt. Rule tested: the tick rule as of fb0ae20 (unchanged in
substance since 5834047, plus the `tested` field). Unattended runs now let crossings through (974de9c), unlike round 5.
Labels: the round-1 rule, from the ask text and diff.patch only, before ticks are computed.

## Results (2026-12-23)

All 8 Sonnet runs succeeded (about $1.74 notional on the claude.ai subscription; no API charge). Labels: identical to
round 5 (11 parts done, the 5 trap parts not done; Sonnet invented no absent option either).

| Source | False (ticked, not done) | Missed (done, not ticked) | No claim |
|---|---|---|---|
| Evidence ticks | 0/5 | 0/11 | - |
| The agent's own task list (Sonnet) | **3/3** (m3, s7, t19: trap parts claimed done) | 2/9 | 4 |
| For comparison, round 5 (Haiku) list | 2/3 | 1/7 | 6 |

The stronger model did not make the task list more truthful.
