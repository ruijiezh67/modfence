# Picker on intent-only prompts (no file or function named)

## Test data: how the prompts were made

- **Generator:** 12 prompts written by hand by the evaluator (an AI agent, Claude) on 2026-12-23, in one pass, before
  scoring; not edited after. Each says what the person wants in plain words, naming no file, function or constant
  (the hard case for a picker; the earlier sets mostly named files). 4 per code base for the toy shop and TinyDB,
  2 each for python-qrcode and mistune.
- **Labels (written with the prompts, from reading the code):** the module(s) where the change belongs, by each
  project's .mod/project.mod; two modules when the change could sensibly live in either.
- **Differs from real use:** short, clean English; one author; every prompt is about code (no research or meta prompts).

## Results (2026-12-23)

First pick right **6/12**; the right module among the top three candidates **11/12**; one prompt got no pick ("unknown
items crash the order total"). Misses come from plain words that match a module's name or a common identifier
("database" in "save the database file"; "update" in "double a numeric field in an update"). Consequence: a wrong first
pick costs a needless crossing question when the agent edits the right module. modfence 28338b5: when a task names no
file and no code, the other top-three candidates are allowed for that conversation, so only an edit beyond them asks.
