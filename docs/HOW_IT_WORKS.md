# How modfence works

Everything below runs on your machine. Only the steps marked "model call" talk to a model, and they go through your own Claude Code CLI.

## Inside Claude Code: the mod (no page)

The plugin ships classic hooks (`hooks/hooks.json`: guard, nudge, act, jit, receipt) and a Claude Code mod
(`hooks/register.tsx`, named under `modules` in the same file), a thin TypeScript layer that calls the Python core
(`plugin/cli.py`) with the hook variables (`$.process.hookEnv()`). Everything a person sees and answers is in Claude Code:

- **Band.** After each prompt and each turn the mod reads this conversation's place from `.modfence/fence.json` and the
  files another conversation also changed, and after a turn what its change shows that the person should look at
  (`cli.py band --session <id>`: asks no change shows, functions changed that the request neither names nor places,
  tests removed when the request says nothing of tests, tests failed or run before the last edit), and draws one line
  above the prompt, plus a warning line only when there is something to look at.
- **Crossing question.** On an edit tool call the mod asks the core `cli.py question` (the event as JSON on stdin). When
  the edit is the first in a module outside a picked place, the core writes the intent (as the page did) and returns the
  question; the mod holds the call and asks in Claude Code's own `AskUserQuestion` card (time there does not count
  against the hook limit), writes the answer with `cli.py mod answer <id> <n> | --text <words>`, and lets the call go on
  to the classic guard, which acts on the answer. "Tell me why first" records nothing, so the next try asks again; a
  card dismissed unanswered is asked again too. If the mod fails, the classic guard decides alone.
- **Undo.** `/modfence-undo <module>` runs `cli.py undo --module <name>` with no Claude turn.
- **Nobody to ask.** Claude Code sets `CLAUDE_CODE_SESSION_ATTENDED=0` in `claude -p`, CI and background runs. Then a
  crossing out of a picked place goes through and is recorded for Undo, the mod asks nothing, and a task's words bring
  no rules for asking (nobody could answer them).
- **Questions about values.** When a task's words leave a value open, the agent writes an intent and runs
  `modfence mod wait`; with no page open, the wait tells it to ask in its own question tool (AskUserQuestion in Claude
  Code) and write the answer back with `mod answer --q`.
- **First map.** A first `/modfence` in a git repository with no `.mod` starts `cli.py modules --propose` in the
  background: about 7 modules from one small model call (`MODFENCE_MODEL`, default haiku; `CLAUDE_BIN`), else the
  grouping by folders; it saves `.mod/project.mod` and follows from the next message.
- **Evidence and tests.** The act hook runs on `PostToolUse` and `PostToolUseFailure` (a failing test run exits 1 and
  arrives there). A run is a test run by its command (pytest, unittest, tox, `npm test`...), and its pass or fail is read
  from the command's own summary; a refused or failed edit is recorded as `tried`, never as a change. A request part is
  done when changed code at the names it gives (or, naming none, at the place it says) shows it, and `tested` only when
  tests passed after the last edit. "Changed" is measured from the task's own start: before a task's first edit of a
  file, the edit hook keeps the file as it is (`.modfence/base/<conversation>`, cleared at the next task), so earlier
  uncommitted tasks are not counted; a file no edit tool touched is compared with HEAD.

The local page described below (`modfence`, port 8765) is optional: the map, a live view and the older Intents page,
for people who want one.

## The map

| Level | What you see | How it is built |
|---|---|---|
| **1 Modules** | About 7 boxes to start: the jobs the system does (observer, inference, memory, repair ...). Saved as `MODULES.md`, they become the modules your team and every agent share; you split, merge and add them as the project needs. | Code cuts *blocks* that must stay together: folder and file-name groups, with copies of the same code joined (`roles.blocks`). One model call sorts whole blocks into modules and names them (`roles.functions`); it cannot split a block. Once `MODULES.md` exists, the map reads it instead. |
| **2 Roles of a module** | The module as a frame around its roles; the other modules sit outside it, the ones it uses above, the ones using it below. | Inside each module, blocks are merged by what changed together in git, what imports what, and shared folders (`roles.suggest_areas`), at most 6 roles. One small model call only names them. A role named like its module reads as "<name> core". |
| **3 Parts of a role** | At most 8 parts: files grouped by the word their names share, else by folder. | Deterministic (`roles.role_parts`). |

**Lines** between boxes, each with its evidence on hover:

| Line | Meaning | Source |
|---|---|---|
| solid | imports, thicker for more import lines, faint when weak | `ast` imports, with file:line receipts (`analyze.py`) |
| dashed | an HTTP call or a started file | a URL path matched to a route decorator, or a file named by path (`roles.runtime_links`) |
| dash-dot | copied code | the same file name in another top folder sharing half its lines |
| dotted | changed together in git | only for a box with no other link, with the commit count |

Boxes with no link at all are not vertices: they sit as chips under the map. Entry points (`main`, `*_main`), HTTP route files and shared config (`settings`, `config` used by 2+ roles) are not boxes either; the side bar lists them under the role that starts, serves or reads them, and they are read-only by default.

Layout: boxes read top to bottom like a tree, from what others use (cores) to what uses them (front ends, scripts), in at most 4 rows; inside a row a stress layout (Gansner, Koren and North 2004) keeps linked boxes near each other.

## A task, fenced just in time

You give Claude Code a task as usual. The plugin's `UserPromptSubmit` hook (`jit.py`) reads it at that moment and scores every function of every module in `.mod/project.mod`: 3 per task word in its name or its file's name, 1 per word in its body; a module scores its best three plus 4 per task word in its own name and purpose (word stems drop a plural s). The best module is fenced (and the second when it scores at least 3/4 as well), through `.modfence/fence.json`, which the plugin's `PreToolUse` hook enforces on edit tools only. The agent gets one short paragraph: the modules it may edit and the three likely places (file:line, function); you get one line: the modules, the functions behind the guess and the other candidates. Nothing happens without `MODULES.md`, on a fence you set yourself (`modfence fence`, kept), or on a follow-up whose words point nowhere (the task's fence stays).

modfence speaks to the agent only for a task that starts with `/modfence` (the plugin's command) and whose words point at something in one of the person's projects (a place picked, a word found in the code, or a place the person set); otherwise the person is told in one line that it is not following, and the agent gets nothing. Every other session is recorded for the page and costs the agent no tokens; the session-start hook adds nothing. A session started outside a project attaches to the project its task names. The page lists only the projects it was started with. A place the task picked is shown, not enforced (golden rule 4): an edit outside it goes through at once. Before it does, the guard keeps the file as it was (`.modfence/undo/<n>.bak`) and records the crossing (`.modfence/crossed.jsonl`); the Agent page shows it with *Undo*, and the map and the receipt list it. *Undo* (`story.undo`) puts the file back, closes it to the agent (`locked` in the fence file: a hard deny, kept across tasks until the person names the file in a prompt or picks its box on the map) and leaves a notice the next hook hands to the agent, once. A fence the person set with `/modfence:fence` is hard: an edit outside it is blocked and waits for `modfence fence --allow`. When the agent stops, the receipt (`receipt.py`, the plugin's `Stop` hook, run in the background) says what changed and what may break; it is recorded for the page and never sends the agent back.

While the agent works, a `PostToolUse` hook (`activity.py`, run in the background, adding nothing to the agent's context) writes one line per tool call to `.modfence/acts.jsonl`: read, search, edit or run, the file, and the label the agent already gave it. `mind.py` turns those lines, the story and the project's modules into the Agent page's mind map by fixed rules (golden rule 8). The project is found from the file a tool touched, so a session started in another folder is seen too. The same hooks can also sit in a project's `.claude/settings.json`; the plugin's launcher (`plugin/cli.py`) runs each event once when both are set.

A task can also start on the map: pick boxes, write a sentence, *Copy for Claude Code*. `/api/dispatch` sets a soft fence on those boxes (`by: map`, pending for 10 minutes); the next prompt in that project takes it instead of a fence picked from its words.

The older hand-off (`runner.Handoff`: snapshot, a line to paste, *Review changes*, revert) and headless runs (`/api/ask`, `done_check.py`) remain in the server; the page no longer starts them.

## What the agent would otherwise guess: `.mod`

`mod.py` keeps two kinds of file under `.mod/` (git-ignored by default). `project.mod` holds the modules (it replaces `MODULES.md`) and the settings the person confirmed. An intent file holds one request the agent could not act on without guessing: the person's words, 2-3 readings (`name`, `description`, `weight` (the agent's, never shown), `evidence`, and `differs`: the settings where that reading differs), every setting with its `source` (user, default, memory with `at`, guess) and `from` (the words it came from), the `scale` (one run, a sample, everything; runs, cost, time) and a three-step plan slice. The format follows Michelle Lam's objective schema (Poppins, BSD-3-Clause) and adds the sources.

The SessionStart hook prints `mod.context()`: modules by name, confirmed settings, the last intent's answer and the protocol (about 430 tokens, once per session and after each compaction). The agent writes the intent and runs `modfence mod wait <id>`, which checks the file, marks it waiting and blocks up to 110 s. The Agent page (`web/agent.html`) shows the question as a message with its readings as options and posts `/api/mod/answer`; `mod.answer` records the choice, writes changed, guessed and remembered settings into the project as confirmed, and the wait returns one paragraph for the agent: the reading (or the person's wording of it), its values with the person's edits, its scale, deleted readings and the settings, each value said once. The page also sends where the picked reading stood on screen and the time to answer; the "Your agent" view counts them (how often the first one shown was picked), so rubber-stamping shows. That view is the agent's desk, not the project's: its current task, the modules it may edit, what it waits for, files it crossed its fence for, and the settings you confirmed. The modules themselves are edited on the map (*Edit modules*). The two pages share one Map / Intents switch, which keeps the project.

The Agent page is one conversation, told from what the hooks saw (`story.py`): the person's task and the fence picked for it (`UserPromptSubmit`), the questions and answers (the intent files), each crossing (`crossed.jsonl`) and the agent's last message of a turn (`Stop`, from `last_assistant_message`). The hooks append to `.modfence/log.jsonl`; `/api/story` merges the three, oldest first, with one word for what the agent is doing now (asking, asked, working, stopped). The page shows nothing else: no file lists, no settings.

The page follows the agent. The plugin's SessionStart and UserPromptSubmit hooks post `/api/activity` (project root, session id, event; 0.3 s timeout, silent when no page is served). The server adds a project it has not opened yet (keeping its fence) and records the session; the page moves to a project when a new session starts there (once), and names other projects with an agent at work. A session is active for 30 minutes after its last report.

When the wait runs out, the agent says in one line that the readings wait on the page and stops; the page counts the 110 s down and then says the agent stopped. An answer given after that is added to the person's next message by the `UserPromptSubmit` hook (`mod.undelivered`, once), so "continue" needs no second wait. If nothing serves the page, `mod wait` returns at once and the agent tells the person to start it or answer in the chat. An agent with no shell writes the intent and ends its turn.

While the newest intent is unanswered (and under 30 minutes old), the fence denies every edit except to `.mod/intents/`, so an agent that asked cannot guess anyway; the person's next chat message counts as the answer if they did not answer on the page.

## An agent you run yourself (Claude API, Agent SDK, any tool loop)

The same fence, with no plugin: call two functions where your loop already decides things. Checked with the Agent SDK
(0.2.180, Haiku, one task): the edit inside the task's module went through, the one outside was denied and logged as a
request, $0.007.

```python
import modfence
f = modfence.fence_for(task, project)          # fences the task's module; f["context"] goes to the model
why = modfence.check_edit(path, project)       # before writing a file: None, or the reason to send back instead
```

With the Agent SDK, return `f["context"]` as `additionalContext` from a `UserPromptSubmit` hook and `why` as a `deny`
from a `PreToolUse` hook on `Edit|Write|MultiEdit|NotebookEdit`. A chat window that runs no tools (claude.ai, a web
chat) has nothing to block: there the receipt, from git, is the check.

## Parts of the code

| Part | File | What it does |
|---|---|---|
| Graph | `analyze.py` | Parses every `.py` file with `ast`. An edge A → B exists when a file in A imports a file in B, with the file, line and imported name of each import. Functions are fingerprinted before and after a run to name what changed. No model draws the graph. |
| Roles and functions | `roles.py` | Blocks, functions, roles, parts, file kinds, runtime links, co-change. Measured in [EVALUATION.md](EVALUATION.md) sections 6 and 7. |
| Brief | `brief.py` | The AI-only document of a fence: what it uses and what others use from it, encoded for tokens (88/88 comprehension probe), plus the contract check. |
| Runs | `runner.py` | Starts `claude -p --output-format stream-json`, streams events, diffs the project after the run, stores each version's files before and after. `Handoff` does the same around an agent you run yourself. |
| Map as text | `handoff.py` | The project map for any agent, capped at about 1.5k tokens, no model call. |
| Modules file | `modules.py` | Reads and writes `MODULES.md`: owner of a path by the longest matching line, the map's areas compressed to folder lines, the map synced to the file. |
| Plugin | `.claude-plugin/`, `hooks/`, `commands/`, `skills/`, `plugin/cli.py` | The Claude Code plugin: the fence hook (`modfence guard`), the receipt as a Stop hook, one slash command, `/modfence` (`/modfence off` stops it). |
| Receipt | `receipt.py` | `modfence receipt`: the working tree against a git revision, as parts of the map changed, parts that use them, contract breaks, files outside the fence and tests to run; exit 1 on a break. |
| Fence | `scope_guard.py` | The hook. While the UI has a fence set it is also written to `.modfence/fence.json` and `.claude/settings.local.json`, so agents you start yourself are fenced too. |
| Story | `story.py` | What the hooks saw, as the Agent page's conversation: tasks, where the agent said it would work, questions and answers, edits outside that place (with the file as it was, for *Undo*), the agent's last words. |
| Done check | `done_check.py` | Test selection, the test gate, one send-back. |
| Project docs | `docs.py` | Places the project's markdown files on the roles they name; staleness; lessons. |
| Skills | `skills.py` | The project's libraries, matched to skills.sh skills; installs one into the project only. |
| Purposes | `purpose.py` | Docstring first line, else a one-line summary from a small model, cached by file hash. |
| Server | `server.py` | `http.server` on 127.0.0.1 only; requests need a localhost `Host`, writes an `X-Modfence` header. Plain HTML, CSS and JS in `web/`, no build step: `agent.html` (opens first), `map.html`, and `tokens.css`, the design language both share. |

**State** lives in `<project>/.modfence/` (git-ignored automatically): roles, sessions and run logs per fence, `runs/<id>/` with each version's files before and after, caches. The Agent page's story is there too: `log.jsonl` holds your prompts (up to 2,000 characters each) and the agent's last message of each turn (up to 4,000), cut back to the newest 400 events when it passes 800; `undo/` holds each file as it was before an edit outside the agent's place. Nothing leaves the machine.

## Settings

| Setting | Default |
|---|---|
| `--port` | 8765 |
| `--test-cmd` / `MODFENCE_TEST_CMD` | pytest if configured, else `unittest` on `tests/` or `test/`, using the project's `.venv` |
| `--claude` / `CLAUDE_BIN` | the Claude Code CLI on PATH or in the VS Code bundle |
| `MODFENCE_LANGUAGE` | the language of the agent's replies in modfence runs (your Claude Code setting otherwise) |
