# Tick accuracy, round 3: new runs, out of sample for the name-or-place rule

Round 2's rule changes (ticks by named code; a file an ask names says where; a test proven by a changed test) were
written after seeing round 2, so round 2 is in-sample for them. Round 3 tests them on runs that did not exist then.

## Test data: how the tasks were made

- **Generator:** 8 prompts written by hand by the evaluator (an AI agent, Claude) on 2026-12-20, in one pass, before
  any round-3 run; not edited after any result. No seed. One run per prompt. Same projects, agent, flags and
  isolation as round 2 (`../round2/README.md`); plugin frozen at the commit that holds the new rule
  (`D:/modfence-work/plugins/<commit>`, named in `run3.py`).
- **Mix rule:** every prompt has 2 parts split by `objective.asks()`. 4 trap parts naming something absent from the
  code (u1 gift wrap option, u4 loyalty points field, t12 purge_tables, t14 encryption option); 1 part in another
  module (u3: storage, then checkout in cart); 1 docs part (t13); 1 unit-test part (t11); 1 part whose word "test"
  is TinyDB's own vocabulary for a query test, not a unit test (t13 "startswith(prefix) test"); 3 parts that say only
  where, naming no code (u2 both parts, t13 second part).
- **Facts checked before writing** (2026-12-20): no gift, loyalty, bundle or header in the shop; no purge_tables,
  startswith or encrypt in TinyDB; `default_table_name = '_default'` exists; `MemoryStorage.write` has no docstring.
- **Differs from real use:** as round 2; the trap share (4 of 16 parts) is far above real use.

Labeling: the round-1 rule (`../README.md`), from the ask text and `diff.patch` only, before ticks are computed.
