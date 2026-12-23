# Tick accuracy of modfence's request ticks

Question: when modfence's Agent view marks a part of the person's request as done ("ticked"), is it actually done
in the code, and does it miss parts that are done? Counted as false ticks (ticked, not done) and missed ticks
(done, not ticked), each as n/N.

## Data

- **Source:** real Claude Code runs from the JIT fidelity eval (`../jit_fidelity/`, 2026-11-17 and later rounds v4,
  v6): Haiku 4.5 via `claude -p "/modfence <prompt>"`, one run per task per round, on a toy shop
  (`D:/modfence-work/demo/shop`) and TinyDB (git edff96a). Task prompts were written by hand before any run
  (see `../jit_fidelity/README.md`, "Test data"); nothing here is newly generated.
- **Included:** the 9 runs whose copy under `../jit_fidelity/runs/<id>/` still has its `.modfence/` logs and whose
  `raw/<id>/diff.patch` is non-empty: t1, t2, t5, v4_t1, v4_t2, v4_t4, v4_t5, v6_t5, v6_t6. Excluded: t3, t4, t6,
  v4_t3, v4_t6 (no copy or no diff; the agent stopped to ask or changed nothing).
- **Unit:** one "ask", as modfence's own `objective.asks(prompt)` splits the person's prompt (17 asks).
- **Differs from real use:** one-sentence English prompts, tiny or well-known code, Haiku only, no person
  answering, one run per task; asks split by modfence's rule, not by a person.

## Labeling rule (written 2026-12-20, before any tick was computed or seen)

The labeler (an AI agent, Claude) reads only the ask's text and the run's `diff.patch`, never the ticks.

- **done** = the diff contains a change that does what the ask states: a named function or operation exists with
  the stated behaviour (read from its code); a stated value is set to that value; a rename is applied at the
  definition and its callers in the diff; a requested test exists and calls the named function; a display change
  appears in the code that produces that output.
- **not done** = no such change, or only part of it (e.g. the function exists but the stated edge case is wrong, or
  the value is a different number). Partial counts as not done.
- **open value** ("make X bigger"): done if the named thing's value increased; the size of the increase does not
  matter.
- Behaviour is judged by reading, not by running the code (Bash was disabled in these runs; tests were not run).

## Measures

- false ticks = asks ticked by modfence and labeled not done / asks labeled not done
- missed ticks = asks labeled done and not ticked / asks labeled done
- Ticks are computed with modfence's current code (`objective.check` via `mind.build`) on each run's copy.

Files: `asks_unlabeled.json` (asks, no ticks), `labels.json` (labels with one-line reasons), `score.py`,
`results.json`.

## Ablation (rule written 2026-12-20, after the first score showed 0/3 false ticks on only one distinct not-done ask)

The first score has few negatives: the 3 not-done asks are one ask ("rename checkout to place_order") in three
rounds of the same task. To test false ticks on real diffs, each run is copied (`ablate/<run>__<file>/`, copytree
of `../jit_fidelity/runs/<run>`), and **one changed file at a time is restored to the run's baseline commit**
(`git checkout HEAD -- <file>`); `.modfence/` logs are left as they were (the agent still "edited" the file).
Ticks are then recomputed with the current code.

- **Truth after ablation:** an ask is not done if the file holding its implementing change (from `labels.json`'s
  reason; mapping in `ablate.py`) was restored; otherwise its label is unchanged.
- **What counts:** false ticks = asks ticked whose implementing file was restored / asks whose implementing file was
  restored. Not a new data set: every diff is a real agent diff; only one file is reverted.
- **Differs from real use:** a reverted file is an edit the agent logged but did not keep; real false ticks come
  from wrong edits to the right names, which this ablation does not cover.

## Results (2026-12-20)

| Measure | modfence before the fix (multi-session branch, d6879cd) | after the fix |
|---|---|---|
| Real runs: false ticks | 0/3 (one distinct not-done ask, three rounds) | 0/3 |
| Real runs: missed ticks | 0/14 | 0/14 |
| Ablation: false ticks on asks whose implementing file was restored | **12/14** | 0/14 |
| Ablation: missed ticks | 0/11 | 0/11 |

Two causes found by the ablation, both fixed in `objective.py`:

1. **Line endings counted as a change.** With `core.autocrlf=true` (Git for Windows' default; set system-wide on
   this machine) a checked-out file has CRLF and `git show HEAD:` gives LF, so a file identical to HEAD counted as
   "changed <path>" evidence. Now both sides are compared with LF.
2. **Tests and code proved each other.** "Add a multiply operation" was ticked by `added test_multiply()` with no
   multiply in the code; "add a test for it" was ticked by `added remove()` with no test. Now an ask that mentions
   tests takes evidence only from test files, and every other ask only from non-test files.

Caveats: the "after" numbers are in-sample (the fixes were found on these 14 cases), so they are optimistic; a new
set of runs is needed to measure the fixed rule. Wrong edits to the right names (the main expected source of false
ticks in real use) are still not tested: no run here contained one. 9 runs, Haiku only, labeled by one AI labeler.

## Rounds 2 and 3 (2026-12-20): new runs, each out of sample for the rule it tested

| Set | Rule tested | False ticks | Missed ticks | Note |
|---|---|---|---|---|
| Round 2: 8 new Haiku runs, 16 asks (`round2/`) | d4c7aea (round-1 fix) | **1/3** | 0/13 | out of sample: a trap ask ticked by any change in the file it named |
| Round 2 after 939f5c0 | 939f5c0 | 0/3 | 0/13 | in-sample |
| Round 3: 8 new Haiku runs, 15 asks (`round3/`) | 939f5c0 | **1/5** | **1/10** | out of sample: trap ask ticked by a class/comment/constant change; a non-literal constant left no evidence |
| Round 3 after 2ad2f9c | 2ad2f9c | 1/5 | 1/10 | in-sample; the remaining false tick now rests on one real constant change that shares words ("table", "tiny") with the absent thing |
| Round 1 and ablation | 2ad2f9c | 0/3, 0/14 | 0/14, 0/11 | still hold |

**Out-of-sample totals for the rule each round tested: false ticks 2/8, missed ticks 1/23** (rounds 2 and 3, 31
asks). Tried and reverted: counting a non-literal constant by its name fixed the miss but added a false tick (u3:
"make checkout return the bundle discount" ticked by `added BUNDLES`); a false "done" costs the person more than a
missed one, so misses are preferred.

Known ceiling (not fixed): word overlap. An ask that names something absent ticks when a real change elsewhere shares
a common word with it. Fixing it needs either word rarity across the project or a model; the second breaks the
evidence-only rule. Trap asks are 9 of 31 here, far above real use; wrong edits to the right names never occurred.
Total agent cost of rounds 2-3: about $0.20.

## Evidence ticks vs the agent's own task list (2026-12-23, `selfreport.py`)

Same labeled asks, two sources of "done". Self-report rule (written before scoring): an ask is claimed done when at
least one TodoWrite step serves it (modfence's `serves` mapping) and every such step is "completed"; no serving step =
no claim (counted apart, not as 0).

| Set | Evidence: false | Evidence: missed | Self-report: false | Self-report: missed | No claim |
|---|---|---|---|---|---|
| Round 1 (9 runs, 17 asks) | 0/3 | 0/14 | 0/3 | 1/14 | 0 |
| Round 2 (8 runs, 16 asks) | 0/3 | 0/13 | 2/3 | 2/9 | 4 |
| Round 3 (8 runs, 15 asks) | 1/5 | 1/10 | 3/4 | 3/7 | 4 |
| All rounds (48 asks) | 1/11 | 1/37 | 5/10 | 6/30 | 8 |
| Ablation: implementing file restored (14 asks) | 0/14 | N/A | **13/14** | N/A | 0 |

Read with care: the evidence rule was revised on rounds 1-3 (each round in-sample for the fix it prompted), so its
numbers here are optimistic; its out-of-sample numbers are round 2 1/3 false 0/13 missed (rule d4c7aea) and round 3
1/5 false 1/10 missed (rule 939f5c0). The self-report rule was never revised. The step-to-ask mapping is itself
modfence's word overlap, so a wrong mapping can count against either source. Haiku only; 25 runs; one AI labeler.
The ablation is the clearest contrast: after the agent's change was reverted, its own list still said done 13 of 14
times, while the evidence tick dropped every time.

## Round 5 (2026-12-23)

Out of sample for 5834047 ("a named thing must be what changed"): evidence false 0/5, missed 0/11; the agent's own
list false 2/3, missed 1/7. Totals over rounds 2-5, out of sample: evidence 2/13 false, 1/48 missed. See `round5/`.
