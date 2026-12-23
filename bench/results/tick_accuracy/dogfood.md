# Dogfood: modfence's questions and picks on the owner's real prompts

Question: on real use, how often does modfence (a) flag a prompt as leaving a value open (which injects the rules for
asking) when no value is open, and (b) pick a place (module) that is wrong?

## Data

- **Source:** `modfence/.modfence/log.jsonl` in the owner's modfence repo: every prompt in conversations modfence was
  following there, 2026-11-13 to 2026-12-20 (the log keeps the newest events only: 124 events, 57 prompts, 39
  followed). Real prompts by the owner, plus what Claude Code put in the chat (subagent reports, task
  notifications, IDE context tags, pastes). Nothing generated.
- **Recomputed** with modfence d4c7aea (frozen copy): `goals.is_goal`, `jit.vague`, `jit.candidates`/`choose` on
  the stored text. The log does not store what the code of the day decided, so these are today's rules on old
  prompts.
- The prompts themselves are private and are not in this repository; only the counts are.

## Labeling rule (written 2026-12-20 before labeling)

- **Value open** = the prompt asks for a change whose amount or setting the person would want exactly (a number, a
  run count, an experiment setting) and does not give it. A comparative about quality (how convenient, how much checking) is not a value.
- **Right place** = the code module(s) the work in that prompt belonged to; "none" when the prompt is not about
  changing one part of the code (research, summaries, reports). A pick when the truth is "none" is wrong; no pick
  when the truth is "none" is right.
- **Person's words hidden** = a prompt whose first characters are a tag Claude Code adds (IDE context) while the
  person's own words follow it.

## Results

| Measure | Count |
|---|---|
| Followed prompts that are the person's task (not system messages, pastes, follow-ups) | 5/39 |
| "Value open" flags that were false alarms | 2/2 (both comparatives about quality, not quantities) |
| Missed open values | 0/0 (no prompt left an exact value open) |
| Places right | 2/5 (both right ones are "no pick" on research prompts) |
| Picks made that were right | 0/3 (rows 1, 10: benchmarks+interface, work was the fence and its tests; row 38: review+benchmarks, no code module meant) |
| Person's words hidden behind an IDE tag | 2 prompts (rows 33, 37) |

Caveats: one person, one project whose work in this window was mostly research and evaluation, so few code tasks;
labels by one AI labeler; today's rules applied to old prompts.

## Recomputed with the current rules (2026-12-23, after cecf57a, 9263970, 4e96d04, 90b8eda)

The log now holds 54 followed prompts. With editor tags stripped, 11 are the person's tasks (was 5: the editor's
context had hidden some). "A value is left open" flags: 0 of 11 (all were comparatives about quality or no value at all);
the first 7 prompts were seen while the rules were revised (in-sample), the last 4 came after (out of sample, 0 flags).
One more case found: an answer to the agent's question card, delivered after a restart as "Answering your earlier
question ...", counted as a new task and re-picked the place; fixed in 90b8eda.
