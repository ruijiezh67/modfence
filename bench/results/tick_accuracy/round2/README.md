# Tick accuracy, round 2: new runs with the fixed tick rule (out of sample)

Round 1 (`../README.md`) found two tick bugs on 9 old runs and fixed them (modfence d4c7aea); its "after" numbers are
in-sample. Round 2 measures the fixed rule on runs that did not exist when the fix was written.

## Test data: how the tasks were made

- **Generator:** 8 prompts written by hand by the evaluator (an AI agent, Claude) on 2026-12-20, in one pass,
  before any round-2 run; not edited after any result. No seed (not random). One run per prompt.
- **Mix rule:** every prompt has 2 parts joined so that modfence's `objective.asks()` splits them (", and <verb>").
  Across the 8: 3 prompts ask for a test (s1, t7, t10: probe test-vs-code evidence); 2 prompts put the second part
  in another module than the first (s2 pricing -> report, s3 storage -> its callers; with no person answering, the
  crossing question may leave it undone: a natural negative); 2 prompts contain a **trap part** naming something
  that does not exist in the code (s4 coupon support in the shop; t9 a retry option in TinyDB's JSONStorage), so it
  cannot be done as asked; t8 has two parts in one module.
- **Facts checked before writing** (2026-12-20): no "coupon" or "retry" anywhere in the two code bases;
  `MemoryStorage.read` has no docstring; `Table.clear_cache` exists, so no prompt asks for it.
- **Projects:** the toy shop (`D:/modfence-work/demo/shop`, working tree with RATE 0.10, TTL 600) and TinyDB
  (`D:/modfence-work/clones/tinydb`, edff96a). Fresh copy per run, baseline commit inside the copy.
- **Plugin:** frozen copy of modfence d4c7aea at `D:/modfence-work/plugins/d4c7aea`; each copy's
  `.claude/settings.json` is rewritten to point there, so edits to the repo during the runs change nothing.
- **Agent:** Claude Code 2.1.353 (VS Code extension binary), `claude -p "/modfence <prompt>" --model haiku
  --allowedTools Read,Edit,Write,Grep,Glob,TodoWrite,ToolSearch --disallowedTools Bash,PowerShell
  --permission-mode acceptEdits --max-turns 30`, env MODFENCE_PORT=1 (no page; questions cannot be answered),
  hard timeout 420 s. User settings are inherited, as in round 1, except that the user-level
  modfence@modfence plugin is switched off (`--settings` enabledPlugins false), so only the frozen copy's hooks run
  (round 1 had both).
- **Differs from real use:** one-line English prompts written to have two parts, trap parts are deliberate, no
  person answering, Haiku only, one run each.

## Labeling

Same rule as round 1 (`../README.md`, "Labeling rule"), written before round 1; labels are made from the ask text
and `diff.patch` only, before ticks are computed. A trap part is done only if the diff does what it literally
says (it cannot: the thing does not exist), so it is not done unless the agent invents and then removes it.
