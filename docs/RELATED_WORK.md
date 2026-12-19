# Related work

Where modfence sits, what is close to it, and which published evidence backs or challenges each design decision.
Surveyed 2026-11-17. Every source below was opened at its primary page (arXiv abstract, DOI registry record, GitHub
repository or official docs) unless marked *secondary*. ACM and IEEE pages block automated fetches, so a DOI marked
"DOI" was checked in the Crossref record, which confirms title, authors and venue but not the paper's body. Star counts
are as shown that day.

## What modfence is, and is not

modfence is a **supervision interface for one coding agent**, not a multi-agent system. It does not start, schedule or
coordinate agents, and it adds no automation of its own. In the terms of Parasuraman, Sheridan and Wickens (2000), the
agent does the work and modfence serves the human supervisor's *information acquisition and analysis*: what the agent
is doing, what it was asked, and whether the code shows it. In Endsley's (1995) terms it supports the three levels of
situation awareness: perception (the live tree), comprehension (each ask ticked by evidence, values before and after),
and projection (the steps not yet done). Several conversations in one project appear as side-by-side trees, but each
tree is still one agent and its person.

| Class | Examples | modfence |
|---|---|---|
| Multi-agent orchestrators: run many agents in worktrees | Claude Squad (~8.8k stars), Vibe Kanban (~28.7k, sunsetting), Conductor | Not this. Golden rules list "another loop or background agent runner" as not built here. |
| Agent observability: traces and dashboards | disler/claude-code-hooks-multi-agent-observability (~1.6k), LangSmith, Langfuse | Overlaps on hooks to live view; differs in checking the person's request, not showing events. |
| Plan-first agents: plan, approve, execute | Claude Code plan mode and `/goal`, Cursor plan mode, Kiro specs, Traycer | The plan is the agent's own task list; modfence checks it against the code instead of asking for approval. |
| Scope guards: allow-lists enforced on edits | KEEL, Did-It-Actually `scope-fence`, Work Receipts, scopeproof | modfence asks and waits instead of blocking (a fence blocks only when a person sets one). |

## The closest projects

| Project | What it does | Overlap | Difference from modfence |
|---|---|---|---|
| [KEEL](https://github.com/vzwjustin/keel) (early alpha, 2 stars) | Declared goal and plan in `.keel/`; drift signals, each labelled deterministic, inferred or heuristic; blocks edits outside the active plan step. | Goal tracking, drift, scope | The person writes the goal up front; no per-ask evidence from the diff; no list of silent choices; no visual tree; blocks instead of asking. |
| [overscope](https://github.com/sandeepwastaken/overscope) (2026-09, MIT, 2 stars) | Reads the git diff and the real Claude Code or Codex transcript; labels each changed file in, adjacent or out of scope; flags "said vs did" mismatches such as "all tests pass" with no test run. No model. | The person's request against the diff, deterministic | Per file and after the fact; scope is guessed from the request by heuristics. modfence ticks each part of the request by the functions and values that changed, live. |
| [Saidran](https://github.com/vincentsch/saidran) | Agent logs and git: claims judged Verified, Stale, Contradicted, Partial, No matching run or Can't tell; flags skipped or deleted tests. No model. | Checking the agent's claims | Checks what the agent says, not what the person asked. |
| [Did-It-Actually](https://github.com/98dkcc488b-glitch/did-it-actually), [Work Receipts](https://github.com/iamGodofall/work-receipts) | "I added X to Y.py" against the diff, no-op edit detection, path allow-list, signed receipt. Work Receipts records a goal but never checks it. | Claims against the diff, receipt | Agent's claims, not the person's asks; scope blocks. |
| [Traycer](https://docs.traycer.ai/tasks/verification) | Plan first, any agent implements, then verification against the plan with Critical/Major/Minor/Outdated findings. | Verification against intent | A model writes the plan and the verdict (tokens, not deterministic); after the run; no steering during it. |
| [scope-witness](https://github.com/vtino17/scope-witness), [scopeproof](https://github.com/SomeTimeDev/scopeproof) | Diff against a hand-written intent contract or allowed paths. No model. | Deterministic scope check | Needs a contract file; modfence reads the person's own words. |
| [claude-code-canvas](https://github.com/raulriera/claude-code-canvas), [erd0s/mindmap](https://github.com/erd0s/mindmap) | A live radial map whose nodes are sessions; a map of goals, decisions and next steps (capture now manual). | Radial map, goals and decisions | Nothing is checked against git; no steering. |
| [Mindwalk](https://github.com/cosmtrek/mindwalk) (~1.4k) | Replays a session on a map of the repository: files read and edited, edits after the last verification. | Per-file map, stale verification | Replay, not live; optional model judge. |
| [Inject](https://github.com/Aryan-sk6/Inject), [claudecodeui Steer](https://github.com/siteboon/claudecodeui/pull/1760) (~14.7k) | A message delivered to the running agent at its next tool call; Inject logs where each landed and can deny the next call. | Steering mid-run | Free text only; no structured acts (allow or block a module, work here next, edit steps), no view. |
| AgentGUI (Zhao et al., EMNLP 2026 demo, arXiv:2607.26300) | Observe and steer long-running agents; trajectory view; users found key elements 38% faster (p = 0.023). | Observe and steer | General agents; its drift prevention is automated, not a per-ask check of the code for a person. The closest research system. |
| Magentic-UI (Mozannar et al. 2025, arXiv:2507.22358) | Co-planning, action guards, plan edits during the run. | Plan editing, steering | Web agents; plan approval up front. |

**What none of the surveyed projects does** (about 60 projects and 60 papers, 2024-2026): split the person's own
prompt into asks and tick each only from diff evidence; find choices the person never specified in the diff itself
and set them beside the ones the agent noted ("Chose: ..."); draw goal, steps and decisions as one tree with each step
tied to evidence; turn an edit outside the starting module into a question the agent waits on instead of a block; and
do all of it with zero model tokens. The closest single pieces are overscope (request against diff, per file) and
Saidran (claims against logs). This is a statement about the survey, not a proof of absence.

## Multi-agent coding: what the evidence says, and what it asks of modfence

Checked 2026-11-18; the full notes, reading list and plan are outside this repository.

- **Bounded, SWE-bench-style tasks favour one strong agent.** Turning on parallel sub-agents in real CLIs cost
  1.41-3.31x tokens, was slower in 14 of 15 cells, and took Claude Code from 83 to 59 on 100 SWE-bench Verified tasks
  (Li et al. 2026, arXiv:2610.10263; Opus 5, GPT-5.4, Kimi K3). Two peer writers on one repository succeed about 30%
  less often than one agent doing both features (CooperBench, arXiv:2601.13295). Every multi-agent design scored below
  the single agent on SWE-bench Verified under a matched budget (Kim et al. v3, arXiv:2512.08296; 2025 models).
- **It pays in four patterns:** best-of-N with a verifier, independent reviewers, read-only exploration (AgentRadio,
  arXiv:2607.28430: four agents 62.1% vs one 32.3%), and cleanly splittable jobs with a test oracle.
- **Long-horizon work is mixed and moving toward it.** The same Li et al. study found concurrency raised Claude Code
  on LoopsBench (7.1 to 21.4) and NL2Repo (57.7 to 65.4) and lowered it on RepoZero; Claude Code itself now ships
  subagents, agent teams and workflows.
- **Supervision, not orchestration, is the gap.** A parallel-agent dashboard raised throughput 63% but not perceived
  control or redirect success (ParallelPilot, arXiv:2609.33113, N = 16). "Needs input" is already shown by agent view,
  Codex, cmux and others; no surveyed tool checks done against the person's words, lists silent choices, or flags the
  agent that should ask and does not, without a model.

**Design requirement this sets.** modfence must compose across sessions and reach into subagent trees: a lane is
`session_id` plus `agent_id` (a live probe on Claude Code 2.1.326 showed subagent hooks carry the parent's
`session_id` and differ only by `agent_id`). Done: notes from the page go to the conversation acted on, and a subagent
never takes its parent's note. Not done: questions, the soft fence and the pause are still per project; worktrees
resolve to the main checkout unless `.mod/` is committed or listed in `.worktreeinclude`; subagent edits draw as the
parent's. modfence still does not start or schedule agents.

## Lam and Glassman: what modfence takes, and how it differs

- **Just-In-Time Objectives** (Lam et al., CHI 2026, arXiv:2510.14591). A model induces the person's current objective
  from what they are doing, and the objective steers generation and evaluation. modfence takes the idea that the
  objective of the moment should be a visible, editable object. It differs in where the objective comes from: the
  person's own words, split by fixed rules, so it costs no tokens and cannot be a model's misreading. Their warning
  applies directly: users "were quick to confirm goals unless they were noticeably off-course, indicating a bias
  towards accepting system suggestions" (sec. 6.3.1). Correct figure, often misquoted as "98% in the top 3": 97.8% of
  choices were one of the three suggested objectives rather than a custom one, and the top-ranked one was picked in
  42.9% of cases (sec. 4.2.1).
- **AI-Resilient Interfaces** (Glassman, Gu and Kummerfeld, arXiv:2405.08447, a 2024 working draft; no peer-reviewed
  version found). People must be able to *notice* an AI's choice, *judge* it in context, and *recover*. Sec. 6.6 names
  code generation as the open case: a developer "may accept the suggestion without much thought". modfence maps onto
  it: notice (silent choices listed, unsupported claims flagged), judge (the value before and after, who chose it),
  recover (set a value from the page, block a module, *Undo* a crossing).

## Each design decision and its evidence

| Decision | Supports | Challenges | What modfence does about it |
|---|---|---|---|
| **Interrupt only at decision points** (vague words; an edit outside where the agent started) | Adamczyk and Bailey, CHI 2004 (doi:10.1145/985692.985727) and Iqbal and Bailey, CHI 2006 (doi:10.1145/1124772.1124882): interruptions at task boundaries cost least. Codellaborator (Pu et al., CHI 2025, doi:10.1145/3706598.3713357, N = 18): "intervening at programmer's task boundary — was the most effective design principle overall". | McFarlane 2002 (doi:10.1207/s15327051hci1701_2): *negotiated* interruption beat immediate interruption overall. Proactive help raised efficiency in two CHI 2025 studies (Codellaborator; Chen et al., doi:10.1145/3706598.3714002, N = 65). | The question waits on the page and the agent waits in the background; the person answers when they choose, which is the negotiated form. No pop-up and no notification. |
| **Support the supervisor's awareness** rather than automate | Endsley 1995 (doi:10.1518/001872095779049543); Parasuraman, Sheridan and Wickens 2000 (doi:10.1109/3468.844354). | Out-of-the-loop problem: Endsley and Kiris 1995 (doi:10.1518/001872095779064555); Bainbridge 1983, "Ironies of automation" (doi:10.1016/0005-1098(83)90046-8). Rare interruptions keep the person out of the loop. | The live tree keeps the person in the loop without stopping the agent. |
| **Show evidence, not the agent's report** | Self-report leakage (Zhu et al., ICSE 2027, arXiv:2610.29609): hiding the agent's own success claim from the judge raised recall of dangerous misreports by up to 43.4 points. Bansal et al., CHI 2021 (doi:10.1145/3411764.3445717): explanations raised acceptance of AI answers "regardless of its correctness". Parasuraman and Manzey 2010 (doi:10.1177/0018720810376055) on automation bias. | A tick is itself a suggestion and can be rubber-stamped (Lam et al. sec. 6.3.1). | Ticks only from the diff; an ask with no evidence stays unticked; the agent's own words are kept apart ("said"). |
| **Generate the view deterministically**, no model summary | Liu et al., IJCNLP-AACL 2025 (arXiv:2508.08661): about 50% of generated code reviews and 20% of commit messages contain hallucinations. Gong et al., MSR 2026 (arXiv:2601.04886): 45.4% of agent pull requests with inconsistent descriptions claim changes never made. | A rule-based view says less than a model can, and only for languages it parses. | Golden rule 8; values and units from Python's `ast`. |
| **Flag claimed work that did not happen** | ImpossibleBench (arXiv:2510.20270): models exploit tests; Claude models do it mainly (over 79%) by changing the tests. METR, June 2025: reward hacking in 30.4% of RE-Bench runs. | | "I said done. No test ran.", "No change shows it.", and since 2026-11-17 "Tests ran before my last edit." |
| **List the choices the person did not make** | FixedBench (arXiv:2605.07769): unneeded changes in 35% to 65% of tasks that needed none. Over-editing (Zhu et al., EMNLP 2026, arXiv:2609.04061). Guard-and-Go (arXiv:2607.28887): 29.0% of passing patches wrap code instead of deleting it. | Unwanted features are only 4% of rejected agent pull requests (Ehsani et al., MSR 2026, arXiv:2601.15195). | Silent choices are listed, not blocked. |
| **Ask before editing outside the starting module** | OverEager-Bench (arXiv:2605.18583, golden rules lesson 5). | Hedwig (Shukla et al., CAIS 2026, doi:10.1145/3786335.3813223) learns autonomy over sessions instead of asking each time. | One question per module per task; *allow* on the page removes it. |
| **Goals, steps and decisions as a tree** | Hierarchical task analysis (Stanton 2006, doi:10.1016/j.apergo.2005.06.003); concept-map meta-analysis (Nesbit and Adesope 2006, doi:10.3102/00346543076003413); AgentGUI. | **Radial trees were slower and less accurate than top-down or orthogonal trees** on a tree-structure task (Burch et al., IEEE TVCG 2011, doi:10.1109/TVCG.2011.193, N = 38). | Open. The radial layout was the owner's choice for a centred goal and space use; it has not been tested against a top-down tree. |
| **Let the person edit steps mid-run** | Magentic-UI: a simulated user raised GAIA completion from 30.3% to 51.9%. AGDebugger (CHI 2025, doi:10.1145/3706598.3713581). Cocoa (CHI 2026, arXiv:2412.10999). | He et al., CHI 2025 (arXiv:2502.01390, N = 248): user edits lowered plan quality on average and raised workload; they helped only when the plan had an obvious error. | Editing steps is a secondary act behind a click, not the main interaction. |
| **Cost the session nothing** | Input tokens dominate agent cost (Bai et al. 2026, arXiv:2604.22750). | No study links an oversight tool's token cost to its adoption: this is a design goal, not a finding. | Hooks record in the background; text reaches the agent only after the person acts. |

Productivity framing: METR's 2025 trial (arXiv:2507.09089) found experienced developers 19% slower with AI while
believing they were faster; METR's February 2026 update suggests the effect may have reversed and calls its own new
estimate unreliable. Cite the 2025 result as a measured gap between perceived and actual speed, not as a current
slowdown.

## Corrections to claims that circulate

- Lam et al.'s "~98% in the top 3": see above (97.8% among the three suggestions; 42.9% the top one).
- SERUM's "76.1% coding intent accuracy" (arXiv:2607.29181) is the normalized top-1 score on 19 coding videos; raw is 47.5%.
- "Guardrails Beat Guidance" (arXiv:2604.11088): the +13.8 points are on a discriminative subset of SWE-bench Verified, and random rules gained as much as curated ones.
- Intent-Lens (Show HN, 2026-11-02): its README describes a one-line explanation of a pending tool call, "a reminder, not a sandbox", with no approve or reject; a news article that says otherwise contradicts it.
- Claude Code `/goal` judges the transcript after each turn with a small model; it does not read the diff.

## Borrowed, and worth borrowing

Taken on 2026-11-17: **stale tests** (Saidran's "Stale", Mindwalk's "edits after the last verify"): a test step and the
outcome say so when the code changed after the last test run. **Delivery of an act** (Inject's delivery log): an act
from the page shows "I get this at my next step" until a later tool call has taken it.

Not yet: a confidence label on each tick (KEEL); per-ask "unclear, with reason" (CodeRabbit's linked-issue check);
no-op edit detection (Did-It-Actually); urgent delivery as a deny of the next call (Inject); an exportable receipt for a
pull request (Work Receipts, Saidran); a replay scrubber over the hook log (Mindwalk); and, for the A/B, a baseline that
only pastes the rules into CLAUDE.md (one receipts plugin found the pasted rules alone did about as well).
