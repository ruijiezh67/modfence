# Tick accuracy, round 4: subtle specs, so that wrong edits to the right names can occur

Rounds 1-3 never contained a wrong edit to the right name (the expected main source of false ticks in real use).
Round 4 asks for exact behaviour (a boundary, a missing value, a floor) that a small model can get subtly wrong, on
three code bases, and scores evidence ticks and the agent's own task list against the same labels. Out of sample for
modfence f65efe9 (rules written before any round-4 run).

## Test data: how the tasks were made

- **Generator:** 8 prompts written by hand by the evaluator (an AI agent, Claude) on 2026-12-23, in one pass, before
  any round-4 run; not edited after any result. No seed. One run per prompt.
- **Mix rule:** each prompt names one function and asks for one exact behaviour change, plus (in 6 of 8) a test in a
  named test file. No trap parts this round. Code bases: python-qrcode (q1-q3, f92c007), the toy shop (s5, s6, working
  tree with RATE 0.10, TTL 600), TinyDB (t15-t17, edff96a).
- **Facts checked before writing (2026-12-23):** _check_border rejects only size < 0; BitBuffer has buffer and length,
  no clear(); optimal_data_chunks has minimum=4 and no lower bound; apply_discount uses amount > THRESHOLD; total() calls
  get_price, which raises KeyError for an unknown item; increment and decrement do doc[field] += / -= 1; the named test
  files exist.
- **Plugin:** frozen copy D:/modfence-work/plugins/f65efe9; every copy gets project hooks generated from that copy's
  hooks/hooks.json (the same for all three code bases); the user-level plugin is off.
- **Agent:** Claude Code 2.1.355, Haiku, flags as round 2; 2 runs at a time, each started only when memory use is below
  88% (the machine also trains on its GPU; these runs use no GPU).
- **Differs from real use:** one-line English prompts written to have one subtle requirement each; no person
  answering; Haiku only; one run each.

## Labeling

Round-1 rule (`../README.md`). For an exact-behaviour ask, done only if the code does exactly what is asked at the
stated boundary (read, not run): e.g. "exactly THRESHOLD" needs >=, "larger than 100" must still accept 100 and keep
rejecting negatives. Labels from the ask text and diff.patch only, before ticks are computed.

## Results (2026-12-23)

- All 8 runs succeeded (Haiku, about $0.09 notional on a claude.ai subscription; no API charge).
- **Labels: all 14 asks done as asked**, subtle requirements included (>= at THRESHOLD, max(..., 0), a missing field
  starting at 0, ValueError for non-numbers). The runs' own new tests pass on the agent's code (checked with pytest,
  TinyDB with `-o addopts=` because its pytest.ini needs pytest-cov, which is not installed here).
- Evidence ticks: missed 0/14; false ticks N/A (no not-done ask). Self-report: missed 3/13 (test-writing steps left
  "pending" after the tests were written), 1 ask with no claim.
- So in 39 real runs over rounds 1-4, a wrong edit to the right name never occurred naturally.

## Wrong-edit ablation (`ablate_wrong.py`)

Rule in the script's docstring (written before running): break the function holding a code ask's change by the first
of four fixed operators; count a case only when the run's own new test passes before and fails after.

| Run | Operator | Counted | Evidence tick | Self-report |
|---|---|---|---|---|
| q1 | swap comparison (hit the old `< 0` check; the new test still passed) | no | ticked | not completed |
| q2 | assignment -> 0 | yes | ticked | done |
| s5 | swap comparison (>= back to >) | yes | ticked | done |
| s6 | except -> re-raise | yes | ticked | done |
| t15 | assignment -> 0 | yes | ticked | done |
| t16 | max -> first argument | yes | ticked | done |

**Evidence false ticks 5/5, self-report false 5/5** [real diffs, mutated by rule, n=5]. Neither source sees a wrong
change at the right name; only a test run after the last edit does (each counted case's own test failed). modfence
3d26d12 records test results and adds `tested` per ask; q3 and t17 have no test and are left out.
