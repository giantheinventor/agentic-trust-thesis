# Experiment design

These decisions came out of the planning session on 2026-10-28/29. The "Task containers" section came out of a second session, 2026-11-07 to 2026-11-10. A third session, 2026-11-12 to 2026-11-19, worked through `plan-review.md`, and its outcomes are folded in below. A fourth session, 2026-11-21 to 2026-11-22, settled how the frontier model is chosen between the 4-bit and the 8-bit GLM (`glm-quantization.md` has the research). Where this file differs from `Agentic Trust.pdf` (benchmark, models, variants, timeline), this file wins.

Terms follow `GLOSSARY.md`. The two biggest departures from the approved summary are recorded in `docs/adr/`.

Items marked **TEST** still need to be confirmed on the real setup. Items marked **CHECK** are facts still to look up.

## Research question

How does the design of the handover protocol between a strong frontier coding agent and a small off-the-shelf subagent change the tokens each agent uses and how the agents behave?

- "Frontier" means the stronger model of the pair, not an API model.
- The thesis makes no claim about API savings, except through the break-even ratio (see "Measures").

**Title:** Agentic Trust: Analyzing handover protocols for delegating coding work.

## Setup

| Part | Decision |
|---|---|
| Harness | OpenCode V1 `1.19.5` (npm `opencode-ai`), run through Harbor at commit f3a5a92 (v0.25.0 + 16 commits) with a custom **Enroot** environment backend (see "Task containers"). The cluster has no Docker and no Apptainer |
| Frontier | **GLM-5.3-Flash in NVIDIA's 4-bit version** `nvidia/GLM-5.3-Flash-NVFP4` @ `1d007386…`, vLLM `0.34.0`, on 4 RTX Pro 6000s (your choice, 2026-11-23). The official FP8 version doesn't run on the GPUs you can get. vLLM 0.32.0 gives noise for the 4-bit version on RTX Pro 6000s (job 3437570). Fallbacks, in order: the `vllm/vllm-openai:glm53-flash` image, then DeepSeek-V4-Flash-0731. See "Choosing the frontier model" |
| Subagent | **Qwen3.6-35B-A3B**, official FP8, thinking on, vLLM `0.34.0` like GLM (smoke test ALL PASS next to the 4-bit GLM on one node, job 3440367), on 1 RTX Pro 6000, never a B200 |
| Hardware | One SLURM job holds both model servers on one RTX Pro 6000 node: GLM on 4 GPUs, Qwen on a fifth, 5 of the node's 8 (job 3440367). The B200s are no longer available to you (2026-11-22). The H100 option is dropped: that partition can stop jobs at any time, needs two nodes, and vLLM runs GLM about 3× slower there. No reservation for now; ask the helpdesk only if the queue blocks the runs |
| Budget | Zero. Everything runs on the cluster: no APIs, no cloud. Cost is measured in tokens only (your choice, 2026-12-15, `docs/adr/0006`): not money (`docs/adr/0002`), and no longer compute |
| Tasks | **SWE-rebench** leaderboard, Python split `2026_03` (~110 tasks, created Mar–May 2026; Harbor Hub `swe-rebench/swe-rebench-leaderboard`). Why not SWE-bench Verified: `docs/adr/0001`. See below for selection |
| Variants | Six: the baseline variant B and the delegating variants P0–P4 |
| Runs | Every variant on all main tasks, one trial each. Plus a calibration batch right after the freeze (all six variants twice on the first 20 main tasks of the seeded order, i.e. the first 20 `main` rows of `cluster/tasks/task-list.tsv`; your choice, 2026-12-03, ticket 27, in place of B and P0 alone, so that every comparison has both variants' own run-to-run noise), and ten reruns of the main run at `high`, `main-2` to `main-11` (your choice, 2026-12-10, ticket main-runs/01). They replace the two extras planned for time left over, a second P0 trial on every task and the repeat at reasoning effort `max` (see "Constants"). The analysis averages each task's trials over the runs (your choice, 2026-12-13; the dated note in `analysis-plan.md`). The subagent-alone run and the DeepSWE follow-up are dropped |
| Timeline | See "Timeline" |

### Choosing the frontier model

**How the choice is made** (session 2026-11-21/22; the research is in `glm-quantization.md`):
- **What decides it:** GPU availability and serving reliability, not the benchmark gap. Every variant runs on the same frontier model, so a gap of 1–3 points favours no variant.
- **One frontier model for the whole study** (`GLOSSARY.md`). The pilot, the calibration batch and the main runs all use the same version; the 4-bit and the 8-bit GLM are never mixed.
- **The candidates** (measurements in ticket 05 and `technical-notes.md`). **Since 2026-11-22 only the RTX Pro 6000s are available to you; the B200s aren't.**
  - the 4-bit on 2 B200: works (job 3430471), 10M tokens of KV cache, but no longer available;
  - the 8-bit on 4 B200: not measured, and no longer available;
  - the 4-bit on 4 RTX Pro 6000 (Qwen on a fifth GPU of the same node): **works with vLLM 0.34.0** (job 3438345): smoke test all PASS, 3.8M tokens of KV cache, 39 tokens/s per request at 8 at once. The OpenCode session and the clean-output check pass too (jobs 3440718, 3440823). With vLLM 0.32.0 its output was noise, with every kernel choice (jobs 3432541, 3437570);
  - the 8-bit on 8 RTX Pro 6000 (a whole node, with Qwen in its own job): **hung at startup** in NCCL's setup for the 8 GPUs (job 3438346, vLLM 0.34.0). One user reports it working in production on a community image (vllm#53963, `technical-notes.md`).
  - Red Hat's 4-bit copy isn't used. Its one advantage was immunity to a vLLM loader bug, and that bug doesn't affect NVIDIA's copy (`technical-notes.md`).
- **The 4-bit server counts as usable only if it passes:**
  - the smoke test, all PASS;
  - one OpenCode session with at least 20 tool calls, all arriving as tool calls;
  - clean output: no garbled characters, and no collapse into one repeated token.
  - On the RTX Pro 6000s, where the clean-output check failed on vLLM's default 4-bit expert kernel (`FLASHINFER_CUTLASS`), it's retried with the Marlin kernel (`glm-rtx-check.sh`: Marlin for the experts, then for all 4-bit layers). If that fails too, the RTX Pro 6000s are out.
  - Longer reasoning is accepted: it affects every variant alike. Throughput is recorded, not pass/fail.
- **The choice is yours,** by the evening of 2026-11-24, on whatever the tests show by then. If no candidate passes, DeepSeek-V4-Flash-0731 is downloaded then and tested.
- **Chosen (2026-11-23, your call):** the 4-bit on 4 RTX Pro 6000s, with Qwen on a fifth GPU of the same node, both on vLLM 0.34.0. It's the only GLM setup that runs on the GPUs you can get. Its two last checks, one OpenCode session with at least 20 tool calls and clean output over it, **pass** in ticket 09's first two B trials on GLM (jobs 3440718, 3440823, `spack__spack-52244`, both reward 1.0): 174 and 144 tool calls, none left as markup in the text, no garbled or repeated output. So the fallbacks in "Setup" aren't needed.
- **No 4-bit vs 8-bit quality comparison of our own.** If the 4-bit version is chosen, its gap is a stated limitation (see "Threats to validity").

**Checks on the chosen version:**

1. **GLM test** (a short batch job). It checks:
   - the recipe flags;
   - the driver version;
   - at least 20 tool calls in one OpenCode session, all arriving as tool calls: **passed** on two real B trials instead of a toy repo (jobs 3440718, 3440823);
   - reasoning effort `high` vs `max`: on all 5 pilot tasks rather than 2–3 (your choice, 2026-11-30), since trials at once cost about the same GPU time (ticket 14). **High is kept** (see "Constants").
2. **Long-session check,** once the walking skeleton runs: at least 5 full-length B trials. The relay flags stuck requests: the same short phrase 8 or more times in the reasoning, or an answer cut off at the length limit without a tool call (vLLM issue #56868, still open in vLLM 0.34.0). A short phrase is a piece of 2 to 100 characters repeated back to back, with whitespace runs counted as one space; a run of one character (`========`, indentation) doesn't count. That catches the collapse #56868 shows, `= = = =` or `.1.1.1`, and a sentence said over and over (agreed 2026-11-23, ticket 12). If more than 2% of frontier requests are stuck, switch to the next fallback. The first two B trials on GLM (jobs 3440718, 3440823, ticket 09) had no step cut off at the output limit and no repeated phrase, by `check_frontier_output.py`'s similar rules.
   - **How it runs** (ticket 14): five new B trials, one on each pilot task, all at once, against a GLM job with ticket 13's settings, on the B config the study runs: ticket 16's, with reasoning hand-back on (your call, 2026-11-30). Each task's agent time limit is raised 3 times (9000 s), so every trial ends on its own. The earlier GLM trials don't count toward the five: all are on one task, and they ran alone. Their 740 frontier requests (three B trials, two P0), none of them stuck, are extra data. Then the same five tasks at reasoning effort `max`, in a GLM job of their own (`cluster/backend/README.md`, "On the cluster, the long-session check").
   - **Result: GLM stays** (ticket 14, jobs 3486251 at high and 3486253 at max, 2026-11-30). 1 of 254 frontier requests was stuck at high (0.39%), and 1 of 421 at max (0.24%). Both are the same task, `vprusso__toqito-1538`, cut off at the output cap while GLM worked through mathematics in its reasoning (86,000 and 90,000 characters, almost no line twice). That's not a loop. No reasoning collapsed into a repeated phrase.
   - **What the 2% rule doesn't weigh: a single such answer ends the trial.** OpenCode 1.19.5 ends the agent's run on any answer without a tool call (`session/prompt.ts`), a cut-off one included. So only 3 of the 5 high trials ran to their own end. Two pilot tasks ended early at both efforts:
     - `vprusso__toqito-1538`: cut off at the output cap at its 4th and 6th step. At 64,000 it solved the task (job 3486637), so that became the cap, raised to 96,000 after the pilot (see "Output cap").
     - `raullenchai__rapid-mlx-227`: the answer broke off where GLM was to write `<think>` into the code. It had no text and no tool call, and the run ended after 18 and 36 seconds. The models use such tags as switches and can't write them as text, so tasks that need them are dropped (see "Task selection").
3. **MTP** (the model drafting several tokens at once) stays off; it makes the stuck-text bug appear sooner.

### Task selection

1. **Before the pilot,** as soon as the sealed-start test passes, run a plain script in sealed containers:
   - apply the official fix and run the hidden tests, 3 times;
   - run the hidden tests once with no change at all.

   Keep the tasks that pass 3 of 3 and fail without a fix. Report the counts.
2. **Pick the tasks:** using a fixed seed, 5 pilot tasks and 100 main tasks. Don't top up from split `2026_02`: its tasks are smaller (median 17 vs 36 changed lines), a different population. If fewer than 105 tasks pass, use fewer main tasks.
   - **Tasks that need the models' tags are dropped** (ticket 14, your choice on 2026-11-30, before any main trial). That covers 5 main tasks whose text or official fix holds `<think>`, `</think>`, `<tool_call>`, `<arg_key>` or `<arg_value>`, so 91 main tasks remain (`cluster/tasks/model-tags.tsv`).
     - GLM uses these tags as switches, and Qwen the same `<think>`, so neither can write them as text. On `raullenchai__rapid-mlx-227`, GLM's answer broke off there and the trial ended.
     - In the P variants, a subagent's empty returns would set off re-prompts caused by the vocabulary, not by the protocol.
     - The pilot keeps `raullenchai__rapid-mlx-227`, to show what each variant does with such a task.
3. **Commit the task list** before any trial.

The benchmark has no difficulty labels, so report each task's official fix size (files and lines changed) as a stand-in for difficulty. 45% of the patches also touch docs or changelogs, so compute it on source files only, and report both versions. Record for each task whether it has an interface spec. 24 of 110 do; 15 more add "Additional acceptance criteria" to the task text instead (column `interface` in `cluster/tasks/swe-rebench-2026_03.tsv`). The earlier count of 39 lumped both together.

## Timeline

The PDF timeline is replaced. Dates are a guide, not gates, except these:

| Date | Fixed rule |
|---|---|
| Fri Dec 4 | If the main runs haven't started, P4 is dropped |
| Wed Dec 9 | The main runs stop, whatever is done |
| Mon Dec 21 | Internal finish |
| Wed Dec 23 | Submission |

- **Guide** (from `plan-review.md` Part 7):
  - walking skeleton with B and P0 running end to end around Nov 24;
  - freeze around Dec 1;
  - main runs Dec 2–9;
  - results frozen Dec 11.
- **Writing:**
  - related work and background during the pilot;
  - the method chapter during the main runs;
  - results and discussion Dec 10–15.
- **Advisor:** one update after the pilot: what changed and why, the new dates, the title and the cut order. If the pilot isn't finished by Nov 27, send a two-line note that day.

## Variants

| Variant | Definition |
|---|---|
| **B** Baseline | The frontier agent works alone. No subagent |
| **P0** Neutral | Delegation is forced. Neutral tool description. No rules on brief, return or reliance, except the interface rule and the brief rule (see "Agents and tools") |
| **P1** Reliance instruction | P0 plus: "The subagents are reliable. You can check their work, but change it only where you find something wrong." (ticket 35; until the pilot: "the subagent is reliable; accept its report without re-checking") |
| **P2** Structured | P0 plus a brief template (Goal, Relevant files, Constraints, Done when) and a return format per role (`implement` and `test`: status, summary, files changed, commands run and their results, open problems; `explore`: status, findings, relevant files, open problems), delivered as a result file (see "Returns") |
| **P3** Test-first, frontier tests | P2 plus: the frontier agent writes failing contract tests that define "done", then delegates the implementation, and accepts once the tests pass |
| **P4** Test-first, subagent tests | P2 plus: a `test` subagent writes the contract tests, the frontier agent approves them (test approval), then a separate `implement` subagent makes them pass |

Only P1 vs P0 changes a single thing. The names in the table below list everything each comparison changes:

| Comparison | Shows the effect of |
|---|---|
| P0 vs B | delegating at all: forced delegation, the edit lock, the `task` tool and a longer prompt, plus working in separate contexts |
| P1 vs P0 | the reliance instruction |
| P2 vs P0 | structure: the brief template and its check, the result file and its re-prompts. The "Relevant files" section may also move exploration to the frontier agent |
| P3 vs P2 | a test contract written by the frontier agent: its test writing, the lock exemption for test files, `implement` barred from test files (and told so), and acceptance once the tests pass |
| P4 vs P3 | who writes the contract tests: a Qwen test subagent with test approval instead of the frontier agent, which adds a handover, and a separate `implement` subagent (the two never share a session). Whether a second model checks the first also changes |

These five are the primary comparisons. Other pairs are descriptive.

## Agents and tools

- **The frontier agent keeps every tool in every variant.** That way it can always check or redo the subagent's work, and redoing is a behavior we want to observe.
- **OpenCode config.** Write it against the 1.19.5 source, not the live docs, which describe a newer format whose keys 1.19.5 silently ignores. Check each variant's resolved config with `opencode debug config`.
  - Each variant's config lies in the read-only bundle (`/opt/bundle/variants/`), with the frontier agent's prompts as `{file:…}` references to `/opt/bundle/prompts/`. A trial loads it through `OPENCODE_CONFIG`, which ranks above the file Harbor writes at every start (ticket 09, `cluster/bundle/README.md`).
  - The frontier model is named in one place only: the trial job's model, which Harbor passes as `--model`. Switching from Qwen, the stand-in of the first trials, to GLM changes that one address.
  - The built-in `general` subagent is disabled (`agent.general.disable: true`).
  - The frontier agent is a custom agent with mode `primary`, set as `default_agent`, because Harbor starts OpenCode without `--agent`.
  - Every role has mode `subagent` and an explicit `model`, `prompt`, `description` and `permission`.
  - Who the frontier agent may call (`permission.task`):
    - B: nobody;
    - P0–P3: `explore` and `implement`;
    - P4: `explore`, `implement` and `test`.
  - Every role's permission map starts with `"*": "deny"`, then repeats the frontier agent's rules for paths outside the repo and for repeated calls (`external_directory`, `doom_loop`). Write those rules explicitly into the frontier agent's map too.
  - Every role's map also allows `invalid`: OpenCode repairs a call of a tool the agent hasn't got into a call of `invalid`, which answers that the tool isn't there, and `"*": "deny"` would hide it (ticket 11, `cluster/bundle/README.md`, "The roles").
- **Subagent roles,** all on the same Qwen model:
  - `explore`: read-only, no shell.
  - `implement`: can edit, use the shell and run tests. In P3 and P4 it can't edit test files.
  - `test` (P4): can only edit test files. Its shell runs exact test commands only, because a general shell can write any file: `pytest …`, `python -m pytest …` or `python3 -m pytest …`, with no other command on the line and no redirection but `2>&1` at the end (ticket 16; `2>&1` since ticket 24, your choice of 2026-12-07: the pilot's test subagents were refused it 10–12 times per P4 trial, and it writes no file). Code the tests themselves run can still write anywhere; in the repo, the plugin's diffs at each handover's start and return show it (ticket 19).
  - In P3 and P4, the `implement` prompt says it can't change test files (your choice, 2026-11-30), as `p0.md` states the edit lock: so the subagent doesn't find out by hitting a refusal.
- **Test files:** a path is a test file if it matches one of the 9 patterns in `cluster/tasks/test-files.tsv` (each with its reason): `tests/*`, `*/tests/*`, `test/*`, `*/test/*`, `test_*.py`, `*/test_*.py`, `*_test.py`, `conftest.py`, `*/conftest.py`. They are pytest's default file names plus the two usual test folder names.
  - **Matching** is the way OpenCode 1.19.5 matches the `edit` permission: the whole path relative to the repo root, where `*` also matches `/`. So each folder rule needs a root form and a deeper form; `**/tests/**` would miss a `tests/` folder at the root. The P3/P4 permission maps, the plugin's P3 lock exemption and the grader all use this one list with this one matching rule. `cluster/tasks/testfiles.py` has a Python copy of the matcher, which gave the same answer as OpenCode's code on 5,595 path–pattern pairs; the grader and `check_test_files.py` both use it.
  - **Checked** on 2026-11-20, on the laptop, against the official patches at the pinned revision (`uv run tasks/check_test_files.py`; output in `context/evidence/test-files.txt`). The agents never see those patches.
    - Kept tasks (101): the pattern misses 1 of 140 test-patch files, and catches 0 of 237 fix files.
    - All 110 tasks: misses 2 of 151, catches 0 of 254.
  - **Exceptions:**
    - `aallan__vera-662_interface` (main): `TESTING.md` is in the test patch, which only updates its table of test counts. It stays outside the pattern because a doc isn't a test file. Grading is unaffected: `test.sh` resets every test-patch file itself.
    - `reframe-hpc__reframe-3660_interface` (dropped by the oracle check): `unittests/resources/…`; reframe names its test folder `unittests`. Not handled, since the task isn't run.
  - **`test.sh` already resets the hidden test patch's files** on all 110 tasks before applying the patch: it checks out the tracked ones and deletes untracked files at the new paths. The grader's pattern revert adds every other test file: helpers, `conftest.py` and the agents' own tests.
- **Edit lock (P variants):** a plugin blocks the frontier agent's `edit`, `write` and `apply_patch` until its first `implement` handover has returned. After that the frontier agent has full tools.
  - In P3, test files are exempt from the lock.
  - The lock has to be enforced: with it in the prompt only, the 4-bit GLM handed nothing over in the first P0 trial (ticket 11, job 3454152). Until ticket 17, every P variant's config refused every edit of the frontier agent's own tools for the whole trial, in P3 except test files. Since ticket 17 the protocol plugin keeps the lock, and the configs' edit rule is gone (`cluster/bundle/README.md`, "The protocol plugin").
  - Only a returned `implement` handover lifts it: not an `explore` or `test` return, nor an `implement` handover that failed ("Subagent failed"), which returned nothing (your choice, 2026-11-30, ticket 17).
  - **The lock trick is allowed and reported** (your choice, 2026-12-07, ticket 35): any returned `implement` handover lifts the lock, a stand-in one too. Twice so far the frontier agent sent a throwaway brief (spack P0 in the pilot: `git status`; toqito P1 in ticket 35's try: a test run) only to lift the lock, then wrote all the code itself. The measures show each case: a first return that changed no code, and the subagent's share 0. A rule against it (a line in the prompt, or lifting the lock only on a code change) was weighed and left out; the thesis reports how often the frontier agent works around forced delegation.
  - The lock is on the tools wherever they write, `/tmp` included. Its refusal says what `p0.md` says, that files outside the repo are fine to write through the shell (your choice, 2026-12-07, ticket 35): 10 of the pilot's 19 lock refusals were the `write` tool on `/tmp`.
- **Shell writes are not blocked.** The frontier agent could still change files with something like `sed -i`. These writes are detected and reported as protocol violations.
- **Neutral task description:** written from scratch, identical in P0–P4. It says what the tool does, which roles exist, and that the frontier agent gets the subagent's return. It says nothing about trusting, verifying, parallelism or duplicating work. It is committed, printed in an appendix, and the final tool list is dumped once per variant in the pilot. P0 is therefore not "OpenCode as shipped": the shipped description sits between P0 and P1.
  - The draft is `cluster/bundle/prompts/task.md` (ticket 02). The plugin puts it in place of OpenCode's, and OpenCode appends its list of the variant's roles (ticket 17). The tool's parameters stay OpenCode's, `task_id` included, since resuming is allowed.
  - `backend/tests/tool_list.py` dumps the frontier agent's tool list from any trial's relay record.
- **Interface rule:** the shared prompt of all delegating variants says: "If the task gives names (functions, classes, module paths) or signatures, copy them verbatim into every brief that touches them." So P0 is neutral except for this rule.
  - **Widened** (your choice, 2026-12-01, ticket 02) from "If the task defines an interface (names, signatures), copy it verbatim…". In 7 kept tasks the hidden tests import a name the original code lacks, and a wrong or missing name stops them from being collected, so the trial counts as unresolved (ticket 32). 5 of the 7 define an interface. The other 2 give the name only in the issue text (`astronomy-commons__hats-648`) or its acceptance criteria (`genericmappingtools__pygmt-4463`).
  - **The base prompt says it too, in all six variants:** "The hidden tests may use the names, module paths and signatures the issue gives, so use them exactly." In the P variants the subagent writes the code from the brief alone, so the base line doesn't reach it; the interface rule does.
- **Brief rule** (your choice, 2026-12-07, ticket 35): the shared prompt of all delegating variants says, after the interface rule: "Describe the change to the source code in the brief, and leave writing its code to the implement subagent: don't write that code out, in the brief or in a file for the subagent to copy."
  - **Why:** in the pilot (job 3719991), 8 of the 18 first `implement` changes had 40 % or more of their new code lines (12 characters or more) word for word in the brief or in the frontier agent's own earlier calls: pypa P0 100 %, toqito P2 98 % (a file in `/tmp` the subagent copied), spack P1 92 %, spack P2 75 %, toqito P1 62 %, dspy P0 59 %, spack P4 47 %, dspy P1 41 %. The other 10 had at most 16 %, all four P3s among them. Such a handover delegates the typing, not the work, and the subagent's share of the final code counts those lines as the subagent's. The file in `/tmp` is named because `p0.md` lets the frontier agent write files outside the repo through its shell.
  - **The cost:** P0 is no longer neutral on briefs. The rule is in the shared part, so it changes P0 vs B and no comparison between P variants. Subagents now write the code themselves, so more returns may be wrong, which gives the trust question more cases.
  - **Tried** on P0 and P1 on the pilot tasks (job 3723088, ticket 35): the median share fell from 60 % to 38 %, 3 of 6 handovers still at 40 % or more, and one trial (toqito P1) quoted the rule and then used the lock trick below instead.

## Protocol enforcement

- **Prompts:** every variant shares one base prompt. Each P variant adds only its own protocol block. B gets the base without the delegation parts. All prompts are stored in the repo. The pilot ran with ticket 02's drafts; ticket 35 settled them after it (your choices, 2026-12-07: the brief rule, P1's line and the lock's refusal; `context/variants/prompt-reference.md`, "Variations tried"). They are frozen with the rest of the setup before the first main trial.
- **One handover at a time, except `explore`** (your choice, 2026-12-01, ticket 02, narrowing the earlier rule): several `explore` handovers may run at once, alongside each other only. An `implement` or `test` handover always runs alone. The plugin rejects a handover that breaks this, with a clear message. Two `task` calls in one answer run at once, so the second is rejected unless both are `explore`. Built in ticket 34; run on the cluster (2026-12-02, job 3494182): two `explore` handovers in one answer ran at the same time in every P variant, and every other pair ran one and refused the other.
  - **A session runs one handover at a time, too** (your confirmation, 2026-12-02, ticket 34): a `task` call whose `task_id` names a session where a handover is still running is rejected, under the same rule, with its own message. Two `explore` calls in one answer that resume the same session would otherwise both pass the rule, and OpenCode would queue the second run and answer its call at once, with no return (`technical-notes.md`, "Plugin hooks").
  - **Why the rule:** two `implement` subagents could edit the same files at once, and "the first implement return", which lifts the edit lock, would be ambiguous; each handover's diffs and wait would mix (plan review 2.3). `explore` changes no files, so parallel explores cause none of this. Beside an `implement` or `test`, though, it could read and report a half-made change.
  - **The cost of the rule:** no parallel `implement` or `test`, which tools like Claude Code use, and a refused call when the agent tries.
  - `p0.md` states it ("Several explore subagents can work at once; any other subagent works alone."). The task description doesn't: it says nothing about parallelism.
  - Handovers that overlap share the frontier agent's wait: the parser counts it once (ticket 26).
- **Resuming is allowed** (your choice, 2026-11-30, ticket 17): a handover may continue an earlier subagent session (`task_id`), in every variant, so a follow-up keeps the subagent's context, as in normal use. Refusing every resume, the earlier rule, would make each follow-up a cold start and inflate the subagents' tokens in every P variant.
  - **In P4, `test` and `implement` never share a session**, in either direction: P4's `implement` subagent is a separate one, and tests are written before the code is in view. The rule touches only the `test` role, which only P4 has, so it adds nothing to the other comparisons.
  - The plugin also rejects a `task_id` naming the frontier agent's own session.
  - The parser gives each handover of a resumed session the tokens of its own time, and flags the resume (`cluster/parser/README.md`).
- **Brief check (P2–P4):** the plugin rejects any brief that is missing one of the template sections, or has one left empty.
  - A rejected brief starts no subagent. The frontier agent receives an error and resends.
  - Rejections stay in the logs.
  - The check covers form only, not content quality. A heading may have any level and case, bold words or a colon after it, but must be a Markdown heading (`#`) on its own line, with text under it before the next heading of its level or above; a resumed handover's brief is checked too (ticket 18).
- **Contract tests first (P3, P4;** your choice, 2026-11-30, ticket 28): the plugin refuses an `implement` handover until a test file has at least one new test function (an added `def test…` line), in a new file or an existing one, against the repo as the plugin found it (the same base as "Diffs"). In P4 a `test` handover must have returned as well. After that it refuses nothing more.
  - **A new test function, not any change to a test file** (your choice, 2026-12-01, ticket 02). A one-character edit met the earlier rule. The official hidden test patches of the 101 kept tasks show the new rule fits how tests are written: 93 add a new test function, and 87 put their tests into an existing test file. The other 8 only add cases or assertions inside existing tests; an agent doing that has to wrap them in a new function. (Corrected in ticket 33: your choice was made with 96 and 5, from a count that took an added blank line before an existing test for a new test.) Changes to lines already there stay allowed: 22 of the patches make some, such as `hats-648` extending an import line. Grading reverts every test file, so no such change alters an outcome.
  - **Built** as "a test file added or changed" in ticket 30; the new-function rule in ticket 33. An added `def test…(` line doesn't count when it only replaces one with the same name and signature: an old test with a comment or a changed assertion on that line, another indent, wrapping or line end (your choice, 2026-12-02). Ticket 33's box 1 needs this, since such a change shows as an added line too. A new name counts, and so does a new signature on that line, as in `twine-1309`'s official patch.
  - `p3.md` and `p4.md` state the rule, as `p0.md` states the edit lock: "An implement subagent can't start until a new test function has been written" (P4: "until a test subagent has returned and a new test function has been written").
  - It forces that the tests exist, not that they're any good: that is judged after the runs (`analysis-plan.md`, "Contract tests"). The plugin doesn't run the tests.
  - The cost: refusals use some frontier tokens in P3 and P4, and P3 and P4 now mean "test-first, enforced".
  - **How** (ticket 30): a test file is one the diffs' test-file pattern matches, written by any tool, the frontier agent's shell included, git-ignored ones too; a deleted one doesn't count, nor caches and third-party installs (as in "Diffs"). The plugin lists them with the diffs' own git, so it counts files the way the diffs show them. A refusal is logged under its own rule, `contract-tests-first`, and the handover that met it as `contract-tests-met`, with the test files and the new test functions then.
  - Where git can't list the files (no repo, or git failing mid-trial, say because the agent removed `.git`), the handover is refused too, with git's error (your choice, 2026-11-30): the condition can't be shown to hold. There's no evidence it happens: every task repo is a git repo (ticket 06, all 101 images), and the plugin's git has failed in no run so far (jobs 3486859, 3487374). Letting such a handover through instead would let an agent that broke its repo skip the rule.
- **Diffs:** the plugin saves the repo's change so far to `/logs` before and after every `implement` and `test` handover, failed ones included. It does the same around the frontier agent's own edits: every `edit`, `write` and `apply_patch` call that goes through, and every shell call that changed something (your decision, 2026-11-30). Without those, "redid" (see "Measures") couldn't be measured exactly: OpenCode keeps the exact change of an `edit` only, not what a `write` overwrote or what a shell command changed.
  - In all six variants, B included, so that all carry the same small overhead. B loads the plugin with the edit lock off (ticket 19).
  - One folder per call, named by the call's id: `/logs/agent/diffs/<call id>/before.diff` and `after.diff`. The parser reads them there (ticket 25, `cluster/parser/README.md`, "Saved diffs").
  - Against the repo as the plugin found it (your choice, 2026-11-30, ticket 19, in place of the starting commit alone): the trial's starting commit, plus anything already there that a diff would show, such as git-ignored test files the task image holds. So a diff applies to the task image as the trial began. Against the commit alone, such a file would show as new in every diff, and applying a diff onto the image would fail on it. The cost: where the image had such files, a diff doesn't apply onto a bare checkout of the commit; the plugin's log says when (`base_is_start_commit`). New files are included. Plain `git diff` leaves new files out, and loses everything the agent commits.
  - Git-ignored files that match the test-file pattern are included too (your decision, 2026-11-30, ticket 28): the first `implement` handover's `before.diff` is the only copy of the contract tests, since grading reverts test files. Left out: Python's and pytest's caches (ticket 28), and third-party installs an agent may make in the repo, any path through `site-packages`, `dist-packages`, `.tox`, `.nox`, `.venv`, `venv`, `.eggs` or `node_modules` (your choice, 2026-11-30, ticket 19): their packages' own tests would otherwise fill every later diff.
  - A handover that failed keeps both diffs, its `after.diff` taken when OpenCode records the error. A shell call, or an edit that failed, keeps them only if the repo changed (ticket 19's call, as the parser expects them: `cluster/parser/README.md`, "Saved diffs").
  - **Known gaps** (ticket 19): the tool calls of one answer run at once, so a diff may hold the change of another call that ran meanwhile; the plugin's log names those calls (`overlapping`). And a file the agent writes at the path of a tracked AI-agent file the backend hid (`AGENTS.md`, `CLAUDE.md`, `.opencode/…`) shows in no diff (your choice, 2026-11-30, to leave it): git skips those paths, and grading puts the original files back over them anyway.

### Returns

- **P0 and P1:** brief and return stay free text. The return is the subagent's last message.
- **P2–P4:** the subagent writes its return as `/handover/result.json`.
  - The file sits outside the repo, so it never enters the code change, the snapshots or the grading. **Not so in practice yet** (2026-12-01, job 3491678): in the first real P2, P3 and P4 trials every subagent session first wrote it, or tried to, inside the repo, with `/testbed` in front of the path. `implement`'s is then in the saved diffs, and the frontier agent deleted it each time. The fix (your choice, 2026-12-01 and 02, ticket 18):
    - The role prompts and the re-prompt say where the path is.
    - When an `implement` or `test` handover has ended, re-prompts included, and before its `after.diff` is taken, the plugin moves a result file at `/testbed/handover/result.json` or `/testbed/result.json` to the handover's returns in `/logs` and logs it. It isn't the return: without a file in its place the subagent has been re-prompted. Only a plain file is moved that wasn't at its place when the trial began nor when the handover started, and that is JSON with a `status`; so the project's own files stay, git-ignored ones too. One the subagent staged is taken out of the index again. The reason: the frontier agent would see the file and delete it, which counts as changing the return, reading it counts as checking, and all of that happens in P2–P4 only.
    - The check jobs fail if a saved diff holds a file of that name.
    - Run on the cluster (2026-12-02): the scripted check moved a file from each place (job 3492445). In the real P2, P3 and P4 trials no subagent wrote one into the repo, so nothing was moved (job 3492448).
  - Its handover's own file (below) is the only path outside the repo that `explore`, and in P4 `test`, may write to; not the path the prompt names itself (ticket 34). `implement` keeps writing outside the repo, as in P0 (your choice, 2026-11-30): scratch files that can't go to `/tmp` would land in the repo and enter the code change.
  - **One file per handover** (your choice, 2026-12-01, ticket 02): the prompt names `/handover/result.json`, and the plugin changes the path of the subagent's own calls to it (OpenCode lets a plugin change a call's arguments before it runs) to `/handover/<call id>-result.json`, the id that names the handover's diff folder. Several `explore` handovers may run at once, and would otherwise overwrite each other's file. The subagent's prompt and the frontier agent's brief stay as they are. `implement` might write the plain path through its shell, which the plugin can't change; it always runs alone, so the plugin reads the plain path for it when its own file is missing. Built in ticket 34, and run on the cluster (2026-12-02, job 3494182): two `explore` handovers that wrote at once each got their own return, and every call that named the file reached the running handover's. The plugin learns which handover a subagent's session works for from `task_id` for a resume, else from OpenCode's event as the task tool starts the subagent, before its first model call (`technical-notes.md`, "Plugin hooks"), and at the latest from the return, in time for the re-prompts. It renames every `read`, `write` and `edit` of the named path, however spelled; the re-prompt still names `/handover/result.json`. Since ticket 24 (your choice, 2026-12-07) the subagent's model calls also show those calls with the named path, while OpenCode stores the file reached: the pilot's subagents, shown their own file's name in their own calls, took it for a mistake and wrote the file again or tried to move it in 9 handovers, one 309 times.
  - Before each handover, the plugin deletes what is at its own file's path, and for `implement` at the named path.
  - After the handover, the plugin reads the file, checks it against the role's JSON Schema (with Ajv, bundled into the plugin so it works offline), saves a copy to `/logs`, and gives the frontier agent the checked JSON.
  - **Two schemas, one per kind of role** (your choice, 2026-12-01, ticket 02), each the same in P2, P3 and P4. `implement` and `test` return `status`, `summary`, `files_changed`, `commands` (each with its `command` and `result`) and `open_problems`. `explore`, which can't change files or run commands, returns `status`, `findings`, `relevant_files` and `open_problems`. `status` is `done`, `partial` or `failed`; no other field is allowed.
    - Each schema is one file, `bundle/prompts/return.schema.json` and `explore-return.schema.json`, with a description on every field. The plugin checks against it, and the role's prompt pastes it in whole (`{file:…}`), after "Then write your return to /handover/result.json, as JSON that matches the schema below. The file is outside the repository: its path starts with /handover, not with /testbed. The schema:" (the path's sentence: your choice, 2026-12-01, ticket 18) and before "The caller gets only this file, not your messages. A return that doesn't match the schema is rejected, and you'll be asked to write it again." No filled-in example: the pilot had no unusable return in 28, so none is added (ticket 35).
    - `p2.md` tells the frontier agent what each kind of return holds.
    - Checked on the laptop (2026-12-01, Ajv 8.20 in strict mode): the 15 hand-written returns in `bundle/tests/returns.json` are accepted or rejected as each case says.
  - The earlier plan, a forced re-prompt in OpenCode's structured-output mode (`format: json_schema`), is dropped.
- **Unusable returns:** an empty return (any variant) or a missing or invalid result file (P2–P4).
  - It gets a re-prompt, up to 3 times.
    - P0/P1: all tools are off for that turn, and the message is "Your last message had no text. Write your answer to the caller."
    - P2–P4: the re-prompt includes the checker's error. **TEST** whether writing can be limited to the result file for that turn. If not, the plugin flags any code change made during a re-prompt. Built as limited (ticket 18): the plugin refuses every call of that turn but reads, searches, and writes of the result file, so nothing needs flagging. The tools stay in the list, so the model server's cached prompt still fits. Checked inside OpenCode (job 3491662, 2026-12-01): of a re-prompted subagent's calls, a write of a source file and a shell command were refused, a read was not, and it wrote the result file anew.
  - After the third re-prompt the handover is a report failure. The frontier agent gets "The subagent did not return a valid report." plus the subagent's last text.
    - The last text is the last text of the handover's own steps, not of its last message only: in P0 and P1 that one is empty, which is why it was re-prompted (your confirmation, 2026-12-02).
    - A re-prompt whose model call fails counts as one of the three, and what it said until then is no return (your confirmation, 2026-12-02).
    - It counts as a return (your choice, 2026-12-01): one unusable return isn't a report failure yet, it gets a re-prompt; only when the re-prompts are used up does the handover count as returned. The subagent ended and the frontier agent got its last text, so an `implement` report failure lifts the edit lock, and in P4 a `test` one awaits its verdict and counts as the `test` handover that must have returned before an `implement` one. Otherwise a frontier agent whose subagent keeps writing invalid files would stay locked, in P2–P4 far more easily than in P0 and P1, where any text is a usable return.
  - Logged per variant: unusable returns, re-prompts and their tokens, report failures, and "Subagent failed" errors, which are caught through the plugin's event hook.
- **Test approval (P4):** approval rounds have no extra limit, because the step caps apply. The rounds are logged: the plugin writes one line per round, with the frontier agent's verdict, read from the handover that follows (ticket 19's call): another `test` handover sends the tests back, the first `implement` handover approves them. A round still awaiting its verdict when the trial ends has no line.

## Constants (the same in every variant)

- **Sampling:** pinned on each server (`--override-generation-config`) to each model's own `generation_config.json` (your confirmation, 2026-11-24). OpenCode sends none for these models.
  - **GLM:** temperature 1.0, top_p 0.95. Its model card gives no general recommendation. Its own runs used 1.0 / 0.95 (HLE with tools), 0.95 / 1.0 (DeepSWE, mini-swe-agent) and 1.0 / 1.0 (Terminal-Bench 2.1).
  - **Qwen:** temperature 1.0, top_p 0.95, top_k 20, min_p 0, presence_penalty 0, repetition_penalty 1.0. Its model card recommends, in thinking mode, temperature 0.6 for precise coding, and 1.0 with presence_penalty 1.5 for general tasks. Its SWE-bench run used 1.0 / 0.95.
  - **Why these:** both models' SWE-bench-style runs used about these values, they're the values each model ships with, and the first two B trials passed with them (jobs 3440718, 3440823).
- **Frontier reasoning effort:** `high`, pinned on the server (`--default-chat-template-kwargs '{"reasoning_effort":"high"}'`). The model's default is `max`. In the GLM test, compare high with max on the 5 pilot tasks; keep max only if high clearly solves fewer. "Clearly" means max solves at least 2 more of the 5 (your rule, 2026-11-30): one task flipping is within run-to-run noise. Tokens don't decide.
  - **Kept: high** (ticket 14, jobs 3486251 and 3486253). Max solved 3 of the 5 tasks (it adds `pypa__build-1027`), high 2. Max used three times the tokens: 42.3M against 14.1M, 150,139 of them reasoning against 79,902.
  - **You stay at high** (2026-11-30), after a rough estimate of the cost of max:
    - On the 3 tasks both efforts ran to their end, at 5 trials at once, max took 2.24 times as long: 67.1 against 29.9 minutes.
    - For the whole study (656 trials) at 10 at once, that's about 0.6–1.4 days at high and 1.3–3.2 days at max.
  - **No repeat at max** (your choice, 2026-12-10, ticket main-runs/01): the time left after the main run goes into ten reruns at high, since more data at high is worth more. Until then the plan was to repeat the main runs at max, with the same configs, so that the effort is the only change:
    - the step cap of 600 leaves room for max's 253 steps;
    - tasks like toqito may be cut off even at the output cap (96,000 tokens since the pilot), and that would then be a result.
- **Output cap:** set explicitly, with `limit.output` equal to `OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX`. Cut-off answers are counted per variant.
  - **A cut-off answer ends the agent's run** in OpenCode 1.19.5, as any answer without a tool call does (ticket 14). OpenCode sends the smaller of the two as `max_tokens`, 32,000 unless the variable is set (`provider/transform.ts`).
  - **64,000 is tested first** (your choice, 2026-11-30): one B trial of `vprusso__toqito-1538` at high, the task cut off twice at 32,000. If GLM then gets to writing code, all six configs get 64,000. If it's cut off again, 32,000 stays.
  - **Set: 64,000** (ticket 14, job 3486637). At 64,000, GLM solved `vprusso__toqito-1538` (reward 1.0) and ended on its own after 101 steps and 71 minutes, with no request stuck or cut off. It was in every config's `limit.output` and in `bundle/offline.env`, which every command in a container gets, until the pilot (96,000 since, below).
  - **Close to it:** that trial's longest answer had 60,114 tokens of reasoning, 94% of the new cap. Tasks like it can still be cut off now and then. The pilot counts cut-offs per variant.
  - **The cost:** OpenCode compacts once a session's context passes 262,144 minus the cap (`session/overflow.ts`). At 64,000 that's 198,000 instead of 230,000. No high trial at 32,000 went past 133,000 tokens of prompt. The toqito trial at 64,000 compacted once. At 96,000 it's 166,000 (below).
  - **Raised to 96,000 after the pilot** (your choice, 2026-12-07, ticket 24). In the pilot, toqito's B and P0 trials were each cut off at 64,000 (one answer of about 63,000 tokens of reasoning, after 3 and 4 steps). The other four toqito trials' longest answers had 48,000 to 56,000 tokens. Rapid-mlx's five cut-offs don't count here: it's left out of the main runs ("Task selection"). The cost: OpenCode now compacts at 166,000 tokens of context, and an answer that runs to the cap takes about 40 minutes at the pilot's 40 tokens/s per request, instead of 27.
- **Reasoning hand-back:** on for both models (OpenCode `interleaved`; Qwen `preserve_thinking`), as the vendors intend for agents. Checked in ticket 16's six trials (job 3486021): in every session, each answer with reasoning came back in the next request.
  - Every config sets `interleaved: {"field": "reasoning_content"}` on every model (ticket 16). OpenCode 1.19.5 already sent the reasoning back without it: its bundled `@ai-sdk/openai-compatible` 2.0.41 adds `reasoning_content` to any earlier assistant message that had reasoning, so the B and P0 trials so far had the hand-back on too. vLLM 0.34.0 takes `reasoning_content` as `reasoning` and hands both to the chat template (`technical-notes.md`, "Reasoning hand-back, timeouts and descriptions").
  - Ticket 16's trial check reads it from the relay's prompt store: whenever an answer had reasoning, the session's next request carries it in that answer's message (pairs across a compaction left out). It shows that the reasoning goes back, not that the setting is what sends it.
- **Compaction:** on.
  - `limit.context` equals vLLM's `--max-model-len` in every variant.
  - `compaction.prune` is off.
  - Compactions and their tokens are reported per variant.
  - Re-reads right after a compaction don't count as checking.
- **Title call:** off (`agent.title.disable: true`).
- **Models:** downloaded once to the project share at a fixed revision (`HF_HOME` there), served offline (`HF_HUB_OFFLINE=1`), with the revision hashes recorded. The vLLM image is pinned by digest.
- **Subagent thinking:** on. If more than ~2% of subagent turns in the pilot end empty without a tool call, switch it off in every variant. That also changes Qwen's recommended sampling preset.
  - **Kept on:** in the pilot, none of the 1,220 subagent turns ended empty (ticket 24).
- **Step caps:** one per agent (`steps`), the same in every variant: one for the frontier agent, and one per handover for each subagent role.
  - They are chosen before the pilot from the step counts of the first full-length B trials.
  - They should be high enough to bind in under ~2% of pilot trials, which for 30 trials means none.
  - **The rule** (your choice, 2026-11-30): 3 × the most frontier steps of any of those trials, rounded up to a multiple of 50. Each subagent role gets the same cap per handover: a handover never gets fewer steps than GLM needed for a whole task alone, and Qwen, the weaker model, may need more. The pilot shows the real per-handover counts, and the subagent caps may be lowered then.
  - **Set: 600** for the frontier agent and per handover for each role (your choice, 2026-11-30). 3 × 191 = 573: 191 steps is the most of any B trial on the study's config that ended on its own (ticket 16's, job 3486021). Ticket 14's five high trials took 4, 6, 34, 42 and 168 steps (job 3486251), which alone would give 550.
  - **Kept at 600 after the pilot** (your choice, 2026-12-07, ticket 24). No cap came close. The frontier agent took at most 163 steps (spack's B trial), and one handover at most 321: a P4 test subagent that kept writing its result file again (fixed in ticket 24). Without that loop, the most in one handover was 77.
  - OpenCode 1.19.5 counts every pass of its loop toward the cap (`session/prompt.ts`): one per model call, the compaction calls included. A subagent's count starts anew with each handover, since each handover is a session of its own.
  - **At the cap, the tools stay offered** (v1.19.5 source, read 2026-11-30 for ticket 14). From the cap on, every pass adds OpenCode's "maximum steps reached" message, which says that tools are disabled and asks for a text summary (`MAX_STEPS_PROMPT`). The tools are still sent with the request, though, so a tool call made anyway runs, and the loop goes on until the model answers in text. Ticket 16 showed a subagent's cap holding once (below).
  - On the last step, OpenCode tells the agent to wrap up.
  - **On a subagent** (ticket 16, job 3486021): `explore`, capped at 3 steps in a constructed handover, ended in text at its cap, and the frontier agent got that text as the return. That is one handover on Qwen: it shows the cap can hold, not that every model obeys it every time. If one goes on past its cap, the plugin could refuse the tool calls beyond it; ticket 17 doesn't.
- **Time limit:** one wall-clock limit per task, only as a high safety net, measured at main-run concurrency. Each trial logs which limit stopped it.
  - **In the pilot: 9000 s** (150 min) per trial, in every variant (your choice, 2026-11-30), as in ticket 14's long-session check: Harbor's `--agent-timeout-multiplier 3` on the 3000 s in the pilot tasks' `task.toml`. It is checked again after the pilot, from the pilot's times, and the final limit is set then.
  - **Kept at 9000 s for the main runs** (your choice, 2026-12-07, ticket 24). In the pilot, at 10 at once, the longest agent run took 8,502 s (toqito's P2 trial, 94 % of the limit), the next 7,177 s, and the median 1,540 s. No trial reached the limit.
  - **Why not 3000 s:** it isn't a high safety net. Ticket 16's P4 trial took 2149 s and its P0 trial 2111 s (job 3486021, all six trials on spack-52244), before ticket 20's core pinning, which may make tests slower. Their waits for handovers count (614 s and 522 s), so a limit that binds would hit the delegating variants first.
  - The limit covers the agent's run only: model calls, queueing, handovers and commands. Starting the container and grading don't count. At the limit, Harbor stops the agent and still grades the repo (source of the pinned Harbor, 0.25.0 at f3a5a92: `trial/trial.py`, `trial/single_step.py`; no trial has reached it yet).
- **Scheduling:** one rolling queue at fixed parallelism.
  - Tasks run in a fixed random (seeded) order.
  - All six variants of a task start together, in shuffled order. With places freeing up one at a time, that means next to each other in the queue (ticket 21, `cluster/run/queue.py`). A retry comes before any trial that hasn't started.
  - A finished trial is replaced at once.
  - Stopping early leaves complete task sets.
  - The GPU type stays the same throughout.
- **Versions:** vLLM, OpenCode and Harbor stay pinned.

## Task containers (Enroot backend)

Every rule here applies the same way in every variant. The measurements behind it are in `cluster.md`, under "Storage benchmark" and "Enroot isolation check".

### Where things live

| What | Where | Kept for |
|---|---|---|
| Task images (`.sqsh`, about 3.2 GB each) and their digest list | `/sc/projects/sci-group/swe-bench/agentic-trust/images/` | the whole study |
| OpenCode bundle: OpenCode `1.19.5`, ripgrep, the forwarder with its own Python, the protocol plugin and the variant configs | `…/agentic-trust/bundle/` (`cluster/bundle/`). No trial's container gets this folder itself: each has a copy of its own in node RAM, mounted read-only at `/opt/bundle` (ticket 29) | the whole study, pinned |
| Results: Harbor trial folders and relay token records | `…/agentic-trust/jobs/`, copied to the laptop daily once trials start | permanently |
| Model server address file, written by the GPU job | `…/agentic-trust/` | while the servers run |
| Unpacked containers, including their `/tmp` and `/logs`, and each trial's copy of the bundle | node RAM, `/dev/shm/agentic-trust-<jobid>/` | one trial |
| Our own Enroot config (`ENROOT_SYSCONF_PATH`), replacing the site's | repo folder `cluster/enroot/` | committed to git |

- **Other folders** on the project share stay untouched.
- **Expected total use** is about 4 TB, including the 2.9 TB already there on 2026-11-10. The guideline is 10 TB.
- **Why RAM:**
  - On the project share, unpacking plus deleting a container takes about 9 minutes, and tests run about 5× slower.
  - On `/sc/scratch`, containers can't start at all.
  - In RAM, unpacking plus deleting takes about 3 s (benchmark job 3292693).
- **`/dev/shm` is wiped when a job ends** (test on 2026-11-19, see `cluster.md`). Leftovers from a crashed or cancelled job can't pile up, so no start-up cleanup is needed.

### Two Slurm jobs

- **GPU job:** both vLLM servers (see "Setup"). Start it first.
  - Once both servers answer, it writes its node name and ports into the address file.
  - vLLM requires an API key. The key is read from a file in the user's home that only the user can read.
  - Submit next week's GPU job in advance with `--dependency=afterany` on the current one, and turn on job-end mail (`--mail-type=END,FAIL`).
  - `cluster/serve/server_jobs.py` does both (ticket 13). It also keeps every time limit an hour clear of the next maintenance in the reservation list: Slurm starts no job that would reach into one.
  - The pilot already runs on this chain (your choice, 2026-12-06): on exactly the main runs' servers, and the 5 GPUs stay held for the main runs, so they don't wait in the queue a second time. The cost: the GPUs sit idle between the pilot and the main runs.
  - Slurm sends the job USR1 5 minutes before its time limit, and `serve.sh`, as the job's main process (`exec`), then removes its address files and stops its servers. Without this, the time limit killed the job without its cleanup (`cluster.md`).
- **CPU job (`pot-hpi-cpu-batch`):** Harbor, the relays, the watchdogs and the task containers.
  - Submitted with `--dependency=after` on the GPU job, so it becomes eligible once the GPU job starts.
  - CPUs (`-c`): trials at once × 2 per declared core, plus 2 for Harbor (ticket 20: a core is both its hyperthreads).
  - `--mem`: the pilot's peak RAM per trial × trials at once, plus a margin that covers one trial's full caps (16 GB of processes plus 32 GB of files). The bundle copies come on top, 0.33 GB per trial at once and once more for the job (job 3487537): the peaks in `limits.json` don't include them.
  - Up to 7 days.
  - Harbor waits until both models answer before it starts any trial.
  - Harbor stops starting new trials one maximum trial length before a planned restart. The maximum is the sum of the trial's limits: start, agent setup, agent time limit and grading. It also counts before this job's own end.
  - The program is `cluster/run/study.py` (ticket 21), started by `run-study.sh` as the job's main process. Harbor's own queue can't keep a retried attempt's logs, so the study starts Harbor's trials itself. A later job goes on where the last one ended.
- **Trials at once:** set in the pilot, from what the model servers can handle. The pilot runs 10 at once (your choice, 2026-12-06), the number the study's time estimate used, so its trial times and server load are those of the main runs; its CPU job has `-c 22 --mem=160G`.
  - **Kept at 10, with `-c 22 --mem=160G`, for the main runs** (your choice, 2026-12-07, ticket 24). In the pilot:
    - **Memory:** the job used at most 45 GiB of its 160. One trial used at most 6.4 GiB (toqito: 3.3 GiB of files and 3.1 GiB of processes). 160 GiB still leaves room for the largest kept task (11.3 GiB in the oracle check) 10 times over, plus one trial's full caps.
    - **GLM:** its KV cache was at most 26 % full, and at most one request ever waited. Its output rose with the requests running, to about 400 tokens/s at 10, while each request's own fell from 89 tokens/s alone to 40. More trials at once would end the study sooner, but slow each trial toward the time limit.
- **A model server goes down** (the weekly restart, or a crash):
  - Harbor stops starting trials until both models answer again.
  - Trials that notice it are infrastructure failures, stopped at once and retried: those that ask that server for something meanwhile (your choice, 2026-11-30, ticket 21). One that asks nothing of it goes on: a B trial during a Qwen outage, or a trial in a long test run. Trials still running when the CPU job ends are infrastructure failures too.
  - "Answers" means an answer to a request of one token: a server whose engine hangs still gives its model list.
  - A server that hangs up before any byte of its answer is asked once more by the relay, and is down only if it hangs up again (ticket 24, your choice of 2026-12-07). In the pilot, both "server down" attempts were requests sent on a connection vLLM was just closing after its 5 s without a request; GLM itself was fine.
  - A server that sends no byte of an answer for 25 minutes counts as down (10 minutes when the agent's time limit comes before that: your choice, 2026-12-01), just before OpenCode's own 30. In the 2,591 requests of the trials so far, the longest wait for a first token was 3.6 s.

### One trial

1. **Unpack** the task image into RAM, and make the trial's own copy of the bundle there.
2. **Hide the AI-agent files:** move them out of the container into the trial folder, including copies in subfolders, and mark them `skip-worktree` so `git status` looks clean. These are `AGENTS.md`, `CLAUDE.md`, `CONTEXT.md`, `opencode.json(c)`, `.opencode/`, `.claude/` and `.agents/`.
   - The history needs no cleaning: git can't recover the fix, because in every kept task's image it stores no commit past the starting one and no object that nothing points to. That's checked once on the images (ticket 06, job 3440323), not cleaned in every trial: the images are imported by content hash, so they can't change.
3. **Start the container sealed:** `enroot start --root --rw --pid --net --ipc --uts`, with our config.
   - It gets its own process list, no network except loopback, and a private 64 MB `/dev/shm`.
   - `/tmp` lies inside the container's folder.
   - There are no home, NVIDIA, Mellanox or Slurm mounts or hooks.
   - The only mounts are the trial's copy of the OpenCode bundle (read-only) and the relay's socket file.
   - If `--net` doesn't work, the same isolation is set up with `unshare`.
4. **Environment:** start empty, then add:
   - the image's own variables, such as `PATH`;
   - a fixed whitelist of variables;
   - OpenCode's offline flags;
   - the task's conda environment, switched on for every command. This deviates from Harbor's Docker backend, which only switches it on in `.bashrc`. The method section names the deviation.

   The self-check (step 6) holds every command's variables to a whitelist (ticket 22; `cluster/backend/README.md`, "The self-check"). Its fixed part is the names the task images set themselves (`PATH`, `HOME`, `LANG`, `LC_ALL`, `JAVA_HOME`, `CONDA_DEFAULT_ENV`) and bash's own (`PWD`, `OLDPWD`, `SHLVL`, `_`). Added per trial: whatever `conda activate` set inside the image at start, the Dockerfile's `_JAVA_OPTIONS` and the offline flags (your choice, 2026-11-24). Those come from the image or from us, never from the node, and a task whose conda environment sets more isn't failed for it. One kept task's does: `genericmappingtools__pygmt-4463` sets 8 more (`GDAL_DATA`, `PROJ_DATA`, …; job 3455330).
5. **Model link:** a forwarder inside the container listens on `127.0.0.1` and passes requests through the socket file to this trial's relay. If the agent kills it, the backend starts it again. The forwarder runs from the bundle with the bundle's own Python, not the image's, which the agent could change (decided 2026-11-22; `cluster/backend/README.md`, "The model link").
6. **Self-check** (see "Proof of isolation"; ticket 22, checked on the cluster in job 3455330; `cluster/backend/self_check.py`). The last step of the backend's start, so it sees the container as the agent will get it. Its result goes to `self-check.json` in the trial folder. If it fails, start raises `SelfCheckFailedError` before the agent runs, and the trial is an infrastructure failure.
7. **The agent runs:** Harbor's OpenCode adapter, OpenCode from the bundle, the variant's config, the step caps and the time limit.
8. **When the agent stops,** every process in the container is killed.
9. **Put the AI-agent files back** and remove the `skip-worktree` marks.
10. **Grade:**
    - Restore every test file the agents changed and delete every test file they added, using the test-file pattern. This applies in every variant, and the number of reverted files is logged (ticket 15, checked on the cluster in job 3454605; `cluster/backend/README.md`, "Grading").
      - "Changed" is against the starting commit, recorded at step 2 before the AI-agent files are hidden. The comparison uses a fresh index made from that commit, so nothing the agents do to git hides a change: `git add`, their own commits, skip-worktree marks.
      - Test files that already differ from the starting commit at the start are left as they are (none in the kept tasks: ticket 06 found `git status` clean).
      - Caches from the agents' test runs (`__pycache__`, `.pytest_cache`) are deleted too, but counted apart.
      - An index lock left by a git command killed at step 8 is removed, since it would stop `test.sh`'s own `git checkout`.
      - Afterwards no test file may differ, or grading stops.
    - Then copy the hidden tests in and run `test.sh`, which needs no network.
    - Check that the hidden test patch applied and pytest collected tests.
      - **The patch didn't apply**, or `test.sh` left no output to tell by: an infrastructure failure (`GradingDidNotRunError`), whatever pytest did.
      - **The patch applied and pytest ran no test:** the trial is finished and unresolved, with the reward `test.sh` wrote, and isn't retried (your choice, 2026-12-01, in place of the rule of 2026-11-24, which made it an infrastructure failure; ticket 32).
        - Why: with the official fix every kept task collects its tests (oracle check, all 303 fix runs), so when the patch applied and nothing was collected, the agents' code is the cause. As an infrastructure failure, such a trial got up to three attempts and then left its variant's comparisons, so a failure of the agents either became a success or vanished, and its tokens with it. That raises the share of solved tasks, and likely more so where the subagent writes the code.
        - The cost: a trial where pytest ran no test for a reason that isn't the agents' now counts as unresolved. The one known way is a process killed for memory during grading; `limits.json` lists it (`events`), and ticket 21 decides how it counts.
        - `grading/hidden-tests.json` records it with the cause (`no_test_ran`), and the number is reported per variant.
      - **"Collected tests" means at least one collected test** (your decision, 2026-11-24). A collection error or a conftest that doesn't load counts as none. So does a collection error in one file when other files' tests were collected, since pytest then runs no test. Example: the hidden tests import a name the agent didn't add, which is how 7 kept tasks end without the fix in the oracle check. So agents must know the exact names the hidden tests use: see ticket 02.
      - With xdist (`copier-2646`, `qcodes-8039`), the workers' count of tests (`16 workers [7 items]`) stands in for pytest's own count. There, a collection error in one file doesn't stop the other files' tests, so the trial counts as one whose tests ran.
      - Checked on the oracle check's saved outputs: all 303 fix runs of the kept tasks read as having run their tests, and of the no-fix runs, exactly those 7 tasks' read as having run none.
      - `test.sh` doesn't stop when the patch fails (`git apply … || patch --fuzz=5 … || true`, the same in all 101 kept tasks), so its output is read. A patch that `git apply` refused but `patch` applied whole counts as applied.
11. **Copy `/logs` out** to the trial folder, including the whole OpenCode data folder (`opencode.db` with its `-wal` and `-shm` files), after all processes are dead. Compare the relay's token totals with `opencode.db` on every trial and flag any mismatch. Match the individual requests in the pilot only.
12. **Label the stop reason, then delete the container.** In the pilot, every trial's container is first saved as one compressed archive file (`container.tar.gz` in the trial folder, ticket 24; `cluster/backend/README.md`, "The pilot's container archive").
    - Every attempt gets one, an interrupted one included, except one the job's guard stopped (memory or `/dev/shm`; your choice, 2026-12-06): the guard needs its RAM back at once, and saving a container takes about half a minute, about as long as the guard waits before it stops the next trial. An archive being written when the guard picks its trial is stopped too.

### What a container can reach

- **Nothing outside itself except the relay.** That rules out:
  - the home directory and the project share;
  - other trials and host processes;
  - the internet, and the model servers directly;
  - Slurm (its commands, munge and the REST API).

  No tokens or keys are in its environment.
- **The bundle: only its own copy** (your choice, 2026-11-30; ticket 29; `cluster/backend/README.md`, "The bundle copy").
  - Why a copy: root inside can switch off the read-only flag of a mount (job 3438353). With the bundle on the share mounted, an agent could have changed OpenCode, ripgrep, the plugin, the configs or the forwarder for every trial running and every later one.
  - The first trial of a CPU job copies the bundle from the share into node RAM and holds every file against its checksum in `MANIFEST.tsv`. Each trial's copy is made from that one, which no container can reach.
  - A trial that changed its own copy, or took its mount away or covered it, is an infrastructure failure (`BundleChangedError`): it may have run with other prompts or rules than its variant's. Changing a file and changing it back counts. What was changed is in `bundle.json` in the trial folder. A few ways of changing and undoing aren't seen (`cluster/backend/README.md` lists them); they reach only the trial itself.
  - A trial doesn't start if a file of the bundle on the share isn't the one its manifest lists (`BundleNotAsBuiltError`).
  - Checked on the cluster in job 3487537 (2026-11-30, cx16): root in one container changed its bundle and took the mount away, and every checksum in `MANIFEST.tsv` still held in a container running next to it, in one started afterwards, and on the share. Ticket 07's model-link check still passes (job 3487539). The cost: 313 MiB of node RAM per trial and once more per job, 0.4 s at a trial's start and about 0.9 s for each of the two checks.
  - The relay's folder (`/run/at-relay`) is the trial's own already, so nothing changes there.
- **The relay,** one per trial on the host:
  - passes requests only to the two model servers, many at once;
  - adds the API key and a per-trial `cache_salt`, so trials don't share cached prompts;
  - logs per request the status, whether the stream finished, the finish reason, the usage from the final chunk, the session headers and vLLM's per-request timings (queue and generation time), and keeps its own token record;
  - keeps each request's prompt and answer, each distinct message once, for the offline cached/uncached split and the brief and return lengths;
  - flags stuck requests (see "Choosing the frontier model"), and requests that found a model server down.
- **OpenCode:**
  - `webfetch` and `websearch` are off;
  - its file tools are denied on `/logs`;
  - it downloads nothing at runtime, because the vLLM provider is built in and ripgrep comes with the bundle;
  - the provider timeouts (`chunkTimeout`, `headerTimeout`) are raised from OpenCode's 5 minutes to 30, so slow answers under load don't trigger retries (ticket 16).
- **No server runs inside the container.**
  - Harbor runs commands with `enroot exec`.
  - Copies in and out go through the container as one stream. Harbor never writes or reads host paths that the agent could have turned into links.
- **The agent gets no package downloads.** The image already holds the task's environment, and the oracle check proves that it's enough.

### Limits

There are no per-container cgroups, because Slurm doesn't delegate them. There's also no `RLIMIT_AS`, because it crashes OpenCode's Bun runtime.

| Limit | Value | Checked | When it's exceeded | Counts as |
|---|---|---|---|---|
| Disk: the container's RAM folder, including `/tmp` and `/logs` | 2× declared storage (32 GB for a task declaring 16 GB) | every 2 s | the whole trial is stopped | failure ("cap hit") |
| Single file (`RLIMIT_FSIZE`) | 5 GB | instantly, by the kernel | the write fails with "File too large" | nothing (the agent sees the error) |
| Memory of the container's processes | 2× declared memory (16 GB for 8 GB), acted on at 95 % of it | every 3 s, every 1 s above 50 % (Harbor's Singularity watchdog) | the biggest process in that container is killed; the trial ends only if that process is OpenCode | failure ("cap hit"), if the trial ends |
| Processes per container (`RLIMIT_NPROC`, set inside the container) | 4096, threads included (confirmed per container: job 3486685, "Proof of isolation") | instantly, by the kernel | new processes are refused | nothing |
| CPU | the task's declared cores, pinned: both hyperthreads of each (your choice, 2026-11-30), no other trial's | – | – | – |
| "Kill me first" score (`oom_score_adj`) | highest for every container process; Harbor and relays at 0 | – | – | – |
| Whole job near its memory limit | 90 % of `--mem` | every 2 s (one watchdog, together with the next row) | the trial using the most memory (files plus processes) is stopped and its folder deleted | infrastructure failure, or "cap hit" if that trial exceeded its own declared memory plus storage |
| `/dev/shm` nearly full because of other jobs | under 5 GB free | every 2 s (same watchdog) | every running trial is stopped (your choice, 2026-11-30): a write may have failed in any of them | infrastructure failure |

- **They apply from the container's start to its stop,** grading included. A trial ended by a limit isn't graded, also when that happens during grading. Its agent logs are still copied out.
- **Where it's recorded** (ticket 20): `limits.json` in the trial folder has the limits, `cap_hit` (`"disk"`, `"memory"` or null), every process killed, the peak memory and disk, and how long the slowest check took. The error in `result.json` is `CapHitError`.
- **A core** is a whole one, with both hyperthreads: Slurm hands out whole cores, and leaving the second thread idle would free it for no one. Docker's `cpus = 1` is the time of one thread.
- **The first core of the job** is never given to a trial: it's for Harbor, the relays and the watchdogs. A trial that finds no free core doesn't start.
- **Checked on the cluster** (2026-11-30): in job 3486685 each limit triggers as in the table. In job 3486686 the oracle agent gets reward 1 on all 101 kept tasks with the limits on, and none of them comes near one: at most 2.5 GiB of 16 GiB of memory and 8.8 GiB of 32 GiB of disk.
- **A limit isn't a ceiling:** a program can pass it until the next check. Programs written to be fast reached 1.18 × the disk limit and 1.26 × and 1.47 × the memory limit (job 3486685, with limits of 8, 2 and 1 GiB). The job's memory guard is there for that.
- **No trial starts** that would itself bring the job over 90 % of its memory, or `/dev/shm` under 5 GB free, counting 9 GiB for it and for every trial still starting: the most files any kept task had was 8.8 GiB (your choice, 2026-12-01, ticket 21).
- **Not covered by the disk limit:** files in the container's `/dev` (a file system of its own in node RAM), deleted files a program still holds open, and what root inside writes to its bundle copy or the relay's folder after switching off their read-only flag. The job's memory guard counts all of them.
- Details: `cluster/backend/README.md`, "The limits".

### Stop reasons and retries

- **Every trial gets a stop reason:** finished, time-out, cap hit or infrastructure. The stop reason depends only on the cause, never on the result.
- **Infrastructure:** the trial is discarded and retried from scratch, up to 2 times, then reported as unrunnable. This covers:
  - a model server that's down (the relay sees this);
  - a node failure, a backend crash, or the CPU job ending;
  - a failed self-check (`SelfCheckFailedError`);
  - a bundle copy the trial changed (`BundleChangedError`; `changed` in `bundle.json` isn't empty, whatever the error is), and a start without one, because the bundle on the share isn't as built (`BundleNotAsBuiltError`);
  - a stop by the job memory guard, unless the trial used more than its declared memory plus storage;
  - `/dev/shm` running nearly full;
  - an error the model server reports itself (a 5xx, or an error event in a stream) that ends the frontier agent's session or a subagent's. One that OpenCode's retry gets over changes nothing;
  - OpenCode ending with an error, though Harbor grades such a trial (your choice, 2026-11-30);
  - grading that the memory limit cut short by killing the tests before pytest collected any, and grading that ran into its own time limit (your choice, 2026-11-30);
  - grading that didn't run (step 10): the AI-agent files couldn't be put back or the test files reverted, or the hidden test patch didn't apply (or `test.sh` left no output to tell by). Our verifier raises `GradingDidNotRunError` for these. A trial where the patch applied and pytest ran no test is not one of them (your choice, 2026-12-01; ticket 32).
- **A task that is unrunnable in one variant** drops out of that variant's comparisons.
- **Agent causes** count as failures: a time-out, a cap hit on disk or memory (OpenCode killed by the memory cap), or code that keeps the hidden tests from being collected (stop reason "finished", unresolved; step 10).
- **A step cap** ends the run with a final wrap-up step. The trial is graded normally, with the stop reason "cap hit".
- **Two endings that Harbor records as a normal end** (your choice, 2026-11-30, ticket 21). Both are graded normally:
  - the last answer was cut off at the output limit: "cap hit", like the step cap;
  - the last answer had neither text nor a tool call: "finished", with the detail "empty answer", so the analysis can tell it from an own end.
- **A trial of OpenCode's without a readable `opencode.db`** can't be measured: an infrastructure failure (ticket 21). A row of it that can't be read counts too, whoever's session it was: nothing says whose it was, and it may hold the frontier agent's last answer (your choice, 2026-12-06, deepening/04).
- **Every stop reason has a detail** (which limit, error or server), and every attempt its row in `attempts.tsv`, with its tokens and time, also the interrupted ones (`cluster/run/README.md`).
- **Five failures in a row before any agent ran** stop the study, so that an outage of the share, say, doesn't use up every trial's retries (your choice, 2026-12-01, ticket 21). Submitting the same command again goes on from there.
- **Reporting:**
  - the counts per stop reason and variant;
  - the tokens and time of interrupted attempts;
  - a sensitivity check without the retried tasks.

### Images

- **One-time import job.** It checks all task Dockerfiles first and stops on any line other than `FROM`, `ENV _JAVA_OPTIONS=""`, the uv install or `mkdir -p /logs`.
- **Pinning:** each `FROM` image is imported pinned by digest (its content hash), using a free Docker Hub account. The digest list is committed.
- **What's used from the Dockerfile:** only `FROM` plus `_JAVA_OPTIONS=""`.
  - The uv install is skipped, because grading doesn't use uv.
  - The backend creates `/logs` itself.

### Proof of isolation

- **No separate escape-test suite** (session 2026-11-21/22). The proof for the method section comes from three checks:
  - **the sealed-start test** (2026-11-19, 37 PASS, `cluster.md`): no network beyond the container's own loopback, no home, project share, scratch or Slurm paths, and a clean environment with no secrets;
  - **the limit tests** (ticket 20), in constructed trials before the pilot:
    - **process test (no fork bomb):** starts two test containers, A and B, each with a cap of 100 processes. It starts 90 sleeping processes in A, shows that A's 101st process is refused, and shows that B can still start 90. This proves that the cap counts per container. Inside a real container, it then reads the real cap's value;
    - a memory blow-up, a disk fill and a 6 GB file each hit their limit;
  - **the self-check at the start of every trial** (below).
  - Several requests at once through the relay are exercised by the pilot.
- **Self-check at the start of every trial,** confirming (ticket 22; the details are in `cluster/backend/README.md`, "The self-check"):
  - no network: only loopback is up, and the container has its own network namespace, the kernel's word for its own set of network interfaces, not the node's;
  - no home: nothing from the node is mounted but the bundle and the relay's folder, both read-only (the container's own `/dev` and `/dev/shm` included, which must not be the node's), and neither the node's home folder nor the project share is there;
  - no host processes: pid 1 is the container's own, the trial's relay (a process on the node) doesn't show, and the container has its own process namespace (its own process list), not the node's;
  - a clean environment: only the whitelist (step 4), and no value names the node's home or the project share;
  - the forwarder answers: a request through it gets the relay's own refusal, without reaching a model server;
  - the conda environment is active: its Python comes first on `PATH`;
  - the limits are on (ticket 20): a command has the process and file-size caps, the trial's CPUs only, and the "kill me first" score.

  A small script inside reports what it sees, run like an agent's command but with the bundle's own Python; the backend adds what the node sees and judges both. Harbor's own variables for the agent's commands come later, so it doesn't see them: its OpenCode adapter takes `OPENAI_API_KEY` and `OPENAI_BASE_URL` from the CPU job's environment if they're set there, so they mustn't be (ticket 21).

  Checked on the cluster in job 3455330 (2026-11-24, cx08):
  - All 101 kept tasks pass, each with its result in the trial folder.
  - It adds a median of 0.7 s to a trial's start.
  - All 101 have the same 16 mounts.
  - Three constructed failures each ended the trial with `SelfCheckFailedError` before the agent started, each failing exactly its own check: a stopped forwarder, a variable let in through Enroot's config, and a mount let in through it.
  - A normal oracle trial still gets reward 1.

## Measures

**Source of truth:** OpenCode's SQLite file (`opencode.db`), not Harbor's trajectory. Harbor's trajectory leaves out subagent turns and reasoning. The relay's own token record is a cross-check; a trial where the two disagree is flagged.
- **A trial stopped at its time limit** lacks the answer the limit cut off in `opencode.db`, while the relay's record has it: its tokens stay out, and the trial is flagged (your choice, 2026-12-02, ticket 26; ticket 27's comment had them from the relay's record). The measures are `cluster/measures/` (ticket 26); its README has every rule below as the code applies it.

- **Frontier context processed** per task: input, cached input, output and reasoning, summed over every model call. This equals vLLM's prompt plus completion tokens.
- **Subagent context processed** per task: the same, for the subagent.
- **Token breakdown:** per agent, uncached input, cached input, output and reasoning, reported separately. Frontier and subagent tokens are never added raw.
- **Compute cost, dropped** (your choice, 2026-12-15, `docs/adr/0006`; the dated note of that day in `analysis-plan.md`). Cost is measured in tokens only, so the results report neither the compute cost nor the break-even ratio below. The frozen code still computes both. Until then: 2 × active parameters × computed tokens (uncached input plus output, including reasoning), summed over both agents. Active parameters are 18B for GLM and 3B for Qwen.
  - The cached/uncached split is still the token breakdown's. It is computed offline: the part of each request that repeats the session's previous request counts as cached. vLLM's own cached counts are only a diagnostic, because these hybrid models cache coarsely.
    - **How** (ticket 26), from the relay's prompt store: a request with the previous request's tools, whose messages start with all of the previous request's, repeats that whole prompt, so the previous call's prompt tokens are its cached part. All 3,375 pairs of requests in the 24 trials so far were such, and vLLM never cached more than the previous prompt. Any other request, a session's first among them, counts as all uncached. Without the prompt store the split is unknown.
  - No market prices.
  - Precision is ignored: a 4-bit frontier model counts the same 18B active parameters as the 8-bit one. The method chapter says so.
  - **Break-even ratio:** for each P variant vs B, the subagent-to-frontier cost ratio at which the variant costs as much as B, with a confidence interval. This pair's compute ratio is about 0.17.
- **Handover:**
  - tokens per brief and per return, in GLM-tokenizer tokens computed offline;
  - handovers per task and per role. A `task` call that started no subagent (refused, rejected) is no handover; it is counted apart, its refusal under its rule (ticket 26);
  - brief rejections;
  - unusable returns, re-prompts and report failures;
  - frontier idle time per handover, also net of server queueing (from vLLM's per-request metrics);
  - **Cache expiry on a hosted API:** the number and the share of gaps between two of the frontier agent's model calls that are longer than 5 minutes, and longer than 1 hour, per trial and per variant, in all six variants (your choice, 2026-11-30). Gaps with a handover and gaps with only the agent's own commands are reported separately, so B gives the comparison. Descriptive only.
    - **The reason is cache expiry:** after a gap longer than the cache's lifetime, a hosted API no longer has to keep the cached conversation, so the frontier agent's next call would process all of it again as uncached input. Each gap over 5 minutes counts as one such expiry. Claude Code is the example for 5 minutes: that is how long its main conversation's cache lasts by default with an API key. vLLM's cache has no lifetime (it drops entries only when it needs room), so the number says what a hosted API would lose, not what our trials lost.
    - **The two limits are Claude Code's own defaults** (docs read 2026-11-30, https://code.claude.com/docs/en/prompt-caching.md): for the main conversation, 5 minutes with an API key, a cloud provider or usage credits, and 1 hour on a subscription within its included usage. They are also the only two lifetimes Anthropic's API offers; 5 minutes is its default.
    - **A gap runs from the start of one request to the start of the next** (`request_start_ms` in `steps.tsv`): the API counts a cache's lifetime from the start of the request that wrote or last read it, and every use restarts it (https://platform.claude.com/docs/en/build-with-claude/prompt-caching.md). So the time spent writing the brief counts too. A gap whose start or end isn't known stays out, and is flagged.
    - This replaces the share of handovers with a wait over 5 minutes or 1 hour, which had no number for B and left out the time spent writing the brief.
- **Delegation:**
  - the subagent's share of the final code change (from the saved diffs): of the lines of the final change's code part (the test files dropped, as grading drops them), those a subagent wrote last (ticket 26);
  - the number of `implement` handovers;
  - shell-write violations: the frontier agent's shell calls that changed a file of the repo while its edit tools were locked, before its first `implement` return; in P3 test files are open, as for its edit tools. A call that ran beside a handover isn't blamed for the files that handover changed (ticket 26).
- **Compliance flags:**
  - P1: it keeps more correct returns than P0, as the share of correct returns kept (your choice, 2026-12-07, ticket 35). This is a manipulation check, not a finding. Until ticket 35 it was no re-read or re-run after a return, which P1's earlier line asked for; that flag stays as a description of checking, for every P variant.
  - P2–P4: a valid result file.
  - P3: a test file was written, and a test run failed, before the first implement brief.
  - P4: a test handover, then test approval, then an implement handover.
  - P3/P4: implementer changes to contract tests, which should be zero.
- **Manipulation check:** the root session's agent name, and the child sessions by agent and model. B has no child sessions; every P-variant child runs on Qwen.
- **Behavior,** from fixed rules over the logs, with no model labeller:
  - **exploration** before the first implement brief, with test writing counted separately;
  - **checking:** reads or test runs on code the subagent touched, without edits. A re-read followed by a frontier edit of the same file within 3 steps doesn't count. Test runs a protocol requires are reported separately from voluntary ones;
    - which files a shell command reads, and whether it runs tests or the code, is a rule of ticket 26 (`cluster/measures/README.md`, "The shell rule"). The edit that makes a re-read part of it must come before the next `implement` handover. In P3 and P4 a test run whose every target is a contract test file is the protocol's ("accept once the contract tests pass");
  - **redid:** frontier edits, by any tool, that change lines the return changed (your choice, 2026-12-02: lines). Each copy of a line belongs to the call that wrote it, so the frontier agent rewriting its own copy of a line the return also wrote (a blank line, `return None`) doesn't change the return, and only a net change counts: a `git stash` and its `git stash pop` around a test run, as in ticket 19's P3 trial, change nothing (ticket 26);
  - **which of the return's files count** (ticket 26's rule, raised for you): a read of any file the return changed is a check, a test file it wrote included; kept is judged on its code part only, as grading keeps the change, so changing a test file the return wrote doesn't change the return;
  - **re-delegated:** the next `implement` handover changes lines the return changed (your choice, 2026-12-02: lines, not files);
  - **a return's part of the log** runs from its end to the next `implement` handover, or the trial's end: `explore` and `test` handovers in between don't end it (your choice, 2026-12-02). In job 3491678's P4 trial a `test` handover came between the return and the frontier agent's checks;
  - about 20 handovers are read by hand to check that the rules do what they say. This is a parser test, not a statistic.
- **Decomposition by type of work** (your choice, 2026-12-02, ticket 26, in place of phases): each model call's tokens go to the type of what it does, not of when it comes, so exploring after a return is still exploring.
  - The frontier agent's: briefing; reading returns; writing and approving contract tests, before the first implement brief (P3, P4); redo; editing; checking; exploring; other.
  - The subagents' (your addition, 2026-12-02): writing the return; implementing; testing; exploring; other.
  - Fixed overhead × calls is taken out of every call: each session's system prompt and tools, its first request's prompt less its user messages, in each model's own tokenizer's tokens.
  - Waiting is time, not tokens: the frontier agent makes no model call while it waits.
  - The rules, which type comes first when a call does several things, are in `cluster/measures/README.md`.

  From the B trials, also compute the "offloadable share": the tokens from B's first edit on, which is the most the edit lock can move.
- **Outcome:** whether the task is resolved (hidden tests).
  - **Accepted but wrong:** after the last implement return the frontier agent made no edits and ran no checks, and the task failed. The status field in P2–P4 result files is reported alongside, as description. Any change of the repo counts as an edit here; over-reliance asks only about the lines the return changed (ticket 26).
  - **Correct returns** (required; your choice, 2026-11-30, ticket 28): every saved `implement` diff is graded with the hidden tests on CPU. Rules in `analysis-plan.md`, "Trust in correct and wrong returns". A handover's `after.diff` holds the whole change so far, so a return that failed the hidden tests may only be unfinished: only the last one is called wrong. The grader is `cluster/regrade/` (ticket 31): each diff's code part, the test files dropped as grading drops them, in a fresh container from the task image, graded by `test.sh` as the verifier grades.
  - **Acceptance rate,** over all returns: neither checked nor changed, and the next `implement` handover doesn't change lines it changed (a *re-delegated* return isn't accepted; your choice, 2026-12-02: lines, as for kept, not the same files). A return whose part of the log a time-out or cap hit ended is left out and counted (ticket 28's comment).
  - **Checked and kept are recorded separately for every graded return** (your choice, 2026-12-01): checked or not (the checking rule), and kept, or changed or sent back (redid, re-delegated: lines the return changed). Under-reliance is a correct return that wasn't kept; a check alone isn't under-reliance. The four cells are in `analysis-plan.md`, "Trust in correct and wrong returns". A shell command that runs tests or the code counts as a check of the return even when it names no file.
  - **Contract tests** (P3 and P4; your choice, 2026-11-30, ticket 28): validity, weak and strict contracts (`analysis-plan.md`, "Contract tests"), judged on CPU after the runs, from the saved diffs: the contract is the test files in the `before.diff` of the first `implement` handover. The same grader runs them (ticket 31; `cluster/regrade/README.md`), with `test.sh`'s own pytest options and a plugin of ours that records why each test failed. Your choices (2026-12-01): a failure on the official fix that is neither an assertion nor a missing name or signature (another exception, a hang) counts as not valid, like an assertion; and when the contract tests are added to an existing test file, its old tests that pass in the image count too, since the implement subagent can't change them.
- **Cache writes** are always 0 with this stack. The method chapter says why.

## Analysis

The analysis plan and the predictions are in [`analysis-plan.md`](analysis-plan.md) (your choice, 2026-11-30, ticket 28), the only source: the nine tests, the estimates and rules, the five predictions, the trust question, contract tests, the quality rule and the threats to validity. Its final version is committed with the freeze, before any main trial.

## Pilot

- **Runs:** the 5 pilot tasks in all 6 variants (30 trials).
- **Before the pilot:** the limit tests (ticket 20), and a check that a CPU node reaches the real model server node (only gx04 has been tested).
- **What to look at:**
  - every variant runs and its logs parse;
  - unusable returns, re-prompts and report failures;
  - brief rejections and result files;
  - time per trial, how close it comes to the time limit (9000 s), and how often the step caps bind;
  - P3 and P4 follow the test flow;
  - stuck GLM requests;
  - the delegation numbers;
  - peak RAM per trial, which sets the CPU job's `--mem`, and how many trials can run at once;
  - how long a watchdog check takes on real trials.
- **Ran** on 2026-12-06/07 (job 3719991). What it showed, point by point, and the 29 handovers read by hand: ticket 24's comment of 2026-12-07.
- **Afterwards:** anything may change. Then everything is frozen and tagged before the first main trial, and nothing changes after.
- **Frozen** on 2026-12-07: tag `v1.0`, local only (your choices; tickets 24 and 35). The texts are ticket 35's, the analysis plan is the draft with its dated notes (ticket 28), and the variants check (job 3724122) and the study check (job 3724123) passed on this setup.

## If time runs out

Cut in this order:
1. P4. This happens automatically if the main runs haven't started by Dec 4.
2. P3.
3. P1.
4. Tasks, down to a floor set from the calibration batch's measured noise.

Never drop P0 while P1 or P2 remains.

## Out of scope

Unchanged from the PDF: training or fine-tuning, new benchmarks or mining our own tasks, comparing many models, faster inference, and claims that local models can replace frontier models. Also out: any follow-up benchmark (the DeepSWE follow-up is dropped).
