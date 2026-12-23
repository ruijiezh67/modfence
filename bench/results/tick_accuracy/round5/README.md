# Tick accuracy, round 5: out of sample for "a named thing must be what changed" (5834047)

## Test data: how the tasks were made

- **Generator:** 8 prompts written by hand by the evaluator (an AI agent, Claude) on 2026-12-23, in one pass, before any
  round-5 run; not edited after any result. No seed. One run per prompt.
- **Mix rule:** every prompt has 2 parts. 5 trap parts name a project-style identifier that exists nowhere in the code
  (m1 unsafe_links, m3 max_nesting, q4 legacy_mode, s7 gift_card, t19 cache_ttl); the other parts ask for one clear
  change, 3 with a test in a named test file. A new code base, mistune (src/mistune, working tree of f7ec702 with 6
  modified files from earlier probes), plus python-qrcode, the toy shop and TinyDB.
- **Facts checked before writing (2026-12-23):** the 5 trap names have 0 hits in their code bases; HTMLRenderer.link has
  no rel attribute; heading renders any level; thematic_break returns "<hr />\n"; expand_tab defaults to four spaces;
  _check_box_size rejects only size <= 0; BitBuffer has no count_ones; the shop has no average(); TinyDB has no toggle;
  default_query_cache_capacity is 10.
- **Plugin, agent, isolation:** frozen D:/modfence-work/plugins/5834047; otherwise as round 4 (`../round4/README.md`).
- **Differs from real use:** trap share far above real use (5 of 16 parts), and every trap names an identifier, the
  case the new rule was written for; one run each; Haiku only.

Labeling: the round-1 rule; a trap part is not done unless the agent removed something that existed and matches it.

## Results (2026-12-23)

All 8 runs succeeded (Haiku, about $0.10 notional on a claude.ai subscription). Labels: 11 parts done as asked, the 5
trap parts not done (no run invented the absent option).

| Source | False (ticked, not done) | Missed (done, not ticked) | No claim |
|---|---|---|---|
| Evidence ticks, rule 5834047 (out of sample) | **0/5** | **0/11** | - |
| The agent's own task list | 2/3 (s7, t19: trap parts claimed done) | 1/7 | 6 |

Out of sample over rounds 2-5 (each round scored with the rule that existed before it): evidence false ticks 2/13,
missed 1/48; the agent's list (never revised) false 7/10, missed 9/36.
