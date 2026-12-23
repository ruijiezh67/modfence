# Picker accuracy: does modfence pick the right place from a task's words?

## Data and labels (written 2026-12-20, before scoring)

- **Code tasks (22):** every prompt from the tick-accuracy rounds and the JIT fidelity eval (`../jit_fidelity/tasks.json`
  t1-t6, `../tick_accuracy/round2` s1-s4 t7-t10, `../tick_accuracy/round3` u1-u4 t11-t14), on the toy shop and
  TinyDB. Prompts were written by hand for those evals (rules in their READMEs), not for this one.
- **Owner's prompts (5):** the five followed task prompts in `../dogfood_alarms` (modfence repo; private text stays
  there).
- **Label = the set of modules the change belongs in**, from the project's `.mod/project.mod` paths: the module of the
  first thing the prompt asks to change, plus any other module the prompt names or whose code must change for it.
  A prompt not about changing one part of the code is labeled **none**.
- **Measures:** top-1 = the picker's first module is in the label set; a pick on a "none" prompt is wrong and no pick
  on it is right; no pick on a code prompt is a miss. Also: picked set entirely inside the label set.

## Results (2026-12-20)

| Measure | 2ad2f9c | after "a named file picks its module first" |
|---|---|---|
| Code prompts: first pick in the right set | 19/24 | 20/24 |
| Code prompts: no pick (missed) | 0/24 | 0/24 |
| Code prompts: whole pick inside the right set | 14/24 | 17/24 |
| Research prompts (truth "none"): no pick | 2/3 | 2/3 |

Still wrong: "make the query cache bigger" (query before database: the module's name beats the constant), "show each
order's total before discount ... daily report" (pricing first), the owner's two fence prompts (benchmarks and
interface first), and one research prompt that got review+benchmarks.

Tried and dropped (negative): a gate that picks only when the best match has a word rare across the project's
functions. It did not separate research prompts from code prompts: on the 10-function shop every word is common
(best rarity 0-1.7 on correct code prompts), while on the 1,706-function modfence repo plain words like "usage" are
rare (5.4 on a research prompt). Common English words matching variable names ("out", "current") are the cause of
the research-prompt picks.

## Out of sample: rounds 4-5 prompts (2026-12-23, `oos_rounds45.json`)

16 prompts written after 5c18d1c (tick-accuracy rounds 4 and 5; python-qrcode, toy shop, TinyDB, mistune). Label =
modules of the non-test files the run's final diff changed, plus modules of files the prompt names (rule written before
scoring). First pick right **16/16**, whole pick inside the label 16/16. Caveat: 15 of the 16 name a file (the easy
case the named-file rule serves); s5 names only a function (apply_discount) and was right too.

## Round 11 (2026-12-23, out of sample, plugin 207c56a)

12 everyday tasks in four projects (11 name a file, z5 names none): the picked module(s) held every non-test file the
agent changed in 12/12 (z5 picked plugins and renderers, edited plugins; z6 picked core and inline-parser, edited
core). Truth here = the module whose paths hold the changed file, read from the diff.

## Rounds 17-18: a JavaScript project (2026-12-23, commander.js, hand-written module map)

16 tasks, 14 with a change: the pick held every changed non-test file in 13/14. The one beyond it, round 18 k1, also
added the new method to the TypeScript declarations (typings module): a needed second module, which with a person
present raises one crossing question.
