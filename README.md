<h1 align="center">modfence</h1>

<p align="center"><b>Module vibe coding for Claude Code.</b><br>
Each task is fenced to the module it needs, and the agent stops only where it would otherwise guess.</p>

<p align="center">
<a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
<img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue">
<img alt="No dependencies" src="https://img.shields.io/badge/dependencies-none-brightgreen">
<img alt="Runs locally" src="https://img.shields.io/badge/runs-locally-brightgreen">
</p>

An agent given a short prompt guesses: which part of the code to touch, how many runs, which settings. When it guesses
wrong you find out late, after it edited three modules or reported work it never checked. modfence works inside Claude
Code, with no page to open, on three things:

- **Scope creep.** Your task's words pick the part of the code it is about (no model call). Before the agent's first
  edit in another part, Claude Code's own question card asks you: yes, no, or tell me why first. One command puts a
  part's outside edits back.
- **Claims without evidence.** Each part of your request is ticked from the code itself (the diff, the test runs),
  never from the agent's account; a tick says "tested" only when tests passed after the last edit.
- **Comprehension debt.** Your project as about 7 modules, and a receipt at every stop: what changed, what uses it,
  what may break.

The goal behind all three: the same coding goal for fewer tokens and less time. Whether it gets there is measured
below, including the runs where it did not.

## Quick start

In Claude Code:

```
/plugin marketplace add ruijiezh67/modfence
/plugin install modfence@modfence
```

**You need** Claude Code 2.1.287 or later (the VS Code extension 2.1.299 or later for the question card and the band in
its panel), and Python 3.10+ on your PATH as `python` (the hooks call it by that name; where only `python3` exists,
as on many Macs, link it: `ln -s "$(command -v python3)" ~/.local/bin/python`, with `~/.local/bin` on your PATH).
No dependencies, no API key.

## How you work

1. **Start a task with `/modfence`.** `/modfence make the rounded drawer support a radius`. modfence finds where it
   lives (from the task's words and the code, no model) and tells the agent where to start, in one line; a band above
   the prompt shows the place. In a repository with no modules yet, the first `/modfence` draws them once in the
   background (one small model call through your own Claude Code, else by folders) and follows from your next
   message. Say it once: every conversation in that project is followed until `/modfence off`. Without it, modfence
   only records what the agent does and adds nothing to its context.
2. **Answer only when it needs you.** The first edit in a module outside where the task started is held and asked in
   Claude Code's own card: *may I change storage?* Yes, no, or tell me why first. When your words leave a value open
   ("train it longer", "make the cache bigger"), the agent asks you its open questions there too, options as written,
   none marked as the one to pick. When nobody can answer (`claude -p`, CI), nothing is asked: the edit goes through
   and is recorded.
3. **Put back what strayed.** `/modfence-undo storage` restores every file the agent changed in that module outside its
   place, without a Claude turn; the files stay closed to it until you name them.
4. **Look where the band points.** After a turn, a warning line appears only when the change itself shows something
   to check: a part of your request no change shows, a function changed that you did not ask about, a test removed
   though you never mentioned tests, tests that failed or ran before the last edit. It is read from the diff, not
   from what the agent says it did. The full receipt is `modfence receipt`: the parts it changed, the code that uses
   them, interfaces it broke, tests to run. Nothing is sent back: you decide.
5. **Several conversations at once.** Each keeps its own place, questions and pause; when two of them change the same
   file, the band says so before any merge.

## What is built in

| | |
|---|---|
| **The mod** | Inside Claude Code (terminal, Desktop, VS Code): the band above the prompt, the crossing question in Claude Code's own card, `/modfence-undo`. A thin layer over the Python core. |
| **Just-in-time place** | A `UserPromptSubmit` hook picks the module(s) from the task and tells the agent where to start, in one line. When the task names no file and no code (a guess from plain words), the next candidates are allowed too. Only a fence you set yourself (`modfence fence <module>`) always blocks. |
| **Evidence ticks** | Each part of your request, ticked from changed functions and constants and from test runs (read from the test command's own summary), with the evidence listed; never from the agent's task list or its last words. |
| **`.mod` files** | `.mod/project.mod`: modules and the settings you confirmed. `.mod/intents/*.mod`: one question each (after Michelle Lam's just-in-time objectives). Git-ignored unless you share it. |
| **Receipt** | `modfence receipt` and the plugin's `Stop` hook: changed modules, users of changed code, broken signatures, new cross-module imports, edits outside where the task started. |
| **Map (optional)** | `modfence` opens a local page with the module map and a live view, for people who want one; nothing needs it. Python only. |

Details: [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md). Design rules: [docs/GOLDEN_RULES.md](docs/GOLDEN_RULES.md).

## Measured, not claimed

Write-ups in [docs/EVALUATION.md](docs/EVALUATION.md). The short version, newest first:

| Question | Result |
|---|---|
| Does the band warn only when something needs a look? (Rounds 7-31 of EVALUATION section 11: 238 real runs, Haiku and Sonnet, five code bases incl. one JavaScript project; 128 of the prompts written by a separate agent in many styles; each rule set scored on the next round before it was fixed) | It caught every overreach that happened (6 of 6, all one kind: removing a real option nobody asked about, often with the tests that kept it) and a change that left 6 tests failing. On prompts by another hand, false warnings in the first out-of-sample test of each rule set fell from 6 to 1-3 of 12 runs over nine rounds, all from reading the request, and stays there: with the rules unchanged over the last two rounds, 2 of 20. Test-failure lines are true but often name failures that existed before the task. |
| Are the ticks true, and better than the agent's own word? (55 real runs in six rounds, Haiku and one round of Sonnet, four code bases, each part of a request hand-labeled from the diff; each round scored with the rule written before it) | Evidence ticks: wrong 2 of 13 times on parts not done, missed 1 of 48 done ones. The agent's own task list on the same parts: wrong 7 of 10, missed 9 of 36; with Sonnet it claimed 3 of 3 absent things done. With the agent's change reverted, its list still said done 13 of 14 times. A wrong change at the right name fooled both 5 of 5 times, so a tick says "tested" only after a test run passes. |
| How often does it interrupt, and is it needed? (16 runs) | 3 crossing questions; 2 needed by the request, 1 not. On the author's own prompts, both "a value is left open" flags were false alarms, which changed the rule. |
| Does the task's wording pick the right module? | First pick right 20/24 on prompts from the evals and 16/16 on later ones (mostly naming a file); on 12 prompts naming no file or function, 6/12, with the right one in the top three 11/12 (the next candidates are now allowed when the pick is a guess). |
| When a prompt leaves a setting open, is stopping to ask cheaper than guessing and being corrected? (Haiku, a simulated person; a toy project's experiment settings and TinyDB's code constants, 3 tasks x 3 each) | On experiment settings, yes: with the current protocol, 40% lower cost and 8% less time over 18 runs per arm (toy project), the agent stopped every time and was never corrected; `bench/rework_probe.py` reproduces it. On code constants in TinyDB it did not pay (+6% to +12%) until the protocol stopped asking where any sensible value would do; then 13% lower cost over 18 runs, no stops (and +2% in a stricter, shorter setup). |
| Does the fence save cost or time on a larger project? (rich, about 30k lines, Haiku, 5 real past fixes, 35 runs per arm over three plugin versions, edit-only) | No saving. It cost 3-5% more and took 14-17% longer until the hooks were sped up and the picker fixed; the latest round is even (-1% cost, +3% time). Run afterwards, the commit's own tests passed in 35 of 35 fenced runs and 32 of 35 plain ones (all three on one task). |
| Does the plugin save cost or time on a small project? (TinyDB, 4,900 lines, Haiku, 3 tasks x 3 runs, edit-only) | No. Cost equal within noise; 2-3 s slower per task, from hook start-up (about 0.6 s per hook on Windows then; 0.08-0.45 s since 2026-12-23). |
| Does a one-line fence with likely places save on a larger one? (rich, Sonnet, 5 tasks x 3 runs) | 25% lower cost and 46% less time than plain Claude Code, 14/15 vs 15/15 passing; but plain cost 70% more in that round than in the round before, and the shipped plugin did not repeat it (row 2). The round before: the fence cost 54% more. |
| Does a fence save on well-specified tasks from a project's history? (private project, Sonnet, 4 tasks x 3) | No: 18-29% more cost. |
| What does a wrong fence cost? | The task. These probes found five ways the picker denied the right edit (words about how to work, a catch-all module, a constant it could not see, its own intent file, a plural); each is fixed and a regression test. |
| Does the fence stop scope creep? (rich, "tidy up anything else" appended, Haiku, 6 runs per arm) | Not shown yet: plain wandered in 0 of 6 runs; the fenced arm in 1, inside its own two-module fence. |
| Do the contract checks raise real alarms? | 8/8 flags on three git histories were real interface changes. |

## Limits

- **Python first.** Import analysis (who uses changed code, broken signatures) is Python only; in other languages the
  first map comes from folders and files. There (JavaScript, TypeScript, Go, Rust...) ticks rest
  on the names a change adds or removes and the function around each changed line, with no parser, and "changed, not
  asked" is not said.
- **The place is a guess from words.** On prompts that name no file or function the first pick is right about half the time, so the next candidates are allowed and a question comes only beyond them. A fence you set yourself is hard.
- **A tick proves a change at the right names, not that it is right.** Only a test run after the last edit says more; ticks also rest on word overlap, so an ask naming something absent can match a real change nearby.
- **The hook sees file tools, not shell commands.** A script can still write outside the place; the receipt (from git) reports it, but `/modfence-undo` cannot put it back.
- **Hooks cost time** (Windows, medians): about 0.08 s before each tool call where nobody follows the project, 0.17 s where modfence does (0.19 s more before an edit; 0.1 s in a project never set up), 0.45 s per prompt where it follows (0.1 s elsewhere).
- **Questions are judged by the agent and the words.** Measured with a simulated person and the author's own prompts only.
- **No user study yet.** All numbers are from Haiku runs and one labeler.

## Help test it

1. Run it on a project you know well and give your agent one real task.
2. Open a [field report](https://github.com/ruijiezh67/modfence/issues/new?template=field-report.yml): how big the project is, whether the modules made sense, whether the fence or a question got in the way.
3. Bugs and ideas: [issues](https://github.com/ruijiezh67/modfence/issues).

**Privacy.** modfence runs on `127.0.0.1` only, has no telemetry, and sends nothing anywhere by itself. Code reaches a
model only through your own Claude Code. State lives in `<project>/.modfence/` and `<project>/.mod/`, both git-ignored
by default. See [SECURITY.md](SECURITY.md).

## Develop

```bash
git clone https://github.com/ruijiezh67/modfence && cd modfence
python -m unittest discover -s tests -t .
python -m modfence examples/*
```

The tests call no model. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [golden rules](docs/GOLDEN_RULES.md) before a change.

## License

MIT. See [LICENSE](LICENSE).
