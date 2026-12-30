# 14: GLM long-session check

**What to build:** Five full-length B trials with GLM as the frontier agent's model. They decide whether GLM stays: if more than 2% of frontier requests are stuck, the study switches to the next fallback. They give the step counts for setting the step caps. They also compare reasoning effort high with max on 2–3 tasks, and check the last part of the GLM test: a session of at least 20 tool calls that all arrive as tool calls.

**Blocked by:** 09, 10, 12, 13, 16 (First B trial end to end, with Qwen standing in for GLM; Token accounting: parser totals match the relay; Full relay; Production server jobs; Variant configs: all six from one template)

**Status:** done (2026-11-30)

- [x] 5 full-length B trials on GLM finish and are graded.
- [x] The stuck-request rate is reported, and the decision on GLM or the fallback is recorded in `decisions.md`.
- [x] Step caps are proposed from the step counts (they should bind in under ~2% of pilot trials) and recorded.
- [x] High vs max reasoning effort on 2–3 tasks: tokens and outcomes are compared, and the decision is recorded.
- [x] At least one session with 20 or more tool calls, all arriving as tool calls.

**Read first:**

- `decisions.md`: "Choosing the frontier model", "Constants" (reasoning effort, step caps)

## Comments

**2026-11-24, from ticket 05: what the first two B trials on GLM already show** (ticket 09; jobs 3440718, 3440823; `spack__spack-52244`, reward 1.0 both).
- **The last box is met:** 174 and 144 tool calls in one session each, all arriving as tool calls, with nothing left as markup in the text (`check_frontier_output.py`).
- **No step was cut off at the output limit,** and no phrase was repeated. These are the same 306 requests.
- **They ran GLM alone on 4 GPUs,** before ticket 13's production jobs. Whether they count toward the five is this ticket's call.
- **For the high vs max comparison:** GLM's model card says `reasoning_effort` defaults to `max` and advises "For benchmark and leaderboard reproduction, keep the default `max`." The study pins `high` (`decisions.md`, "Constants").
- **Sampling is confirmed** (2026-11-24): each model's own `generation_config.json` (`decisions.md`, "Constants").

**2026-11-30, built; waiting for the cluster runs.** Checked on the laptop: `uv run pytest` (17 new tests in `test_long_session.py`) and the type check. The ticket is done once both CPU jobs end with `ALL OK` and the outcomes are recorded.

- **Your choices (2026-11-30)**, recorded in `decisions.md`:
  - high vs max on **all 5 pilot tasks**, not 2–3: trials run at once, so 5 cost about the same GPU time as 3;
  - max is kept only if it **solves at least 2 more** of them than high;
  - **frontier step cap: 3 × the most steps** of any trial, rounded up to a multiple of 50;
  - **each subagent role gets the same cap** per handover.
- **This ticket's calls:**
  - **The five are new trials,** one on each pilot task, against a GLM job with ticket 13's settings. The three earlier B trials don't count toward the five: they're all on `spack__spack-52244`, and they ran alone. They and the two P0 trials' frontier sessions are extra data.
  - **All five at once,** as in the main runs, with each task's agent time limit raised 3 times (from 3000 to 9000 s). So the trials end on their own, which the step counts need.
- **Your call (2026-11-30): the trials run on ticket 16's B config,** the one the study runs, so ticket 16 now blocks this one. Ticket 16's session has a new `b.json` in the works (not yet committed): reasoning hand-back on, raised provider timeouts, and a placeholder cap of 1000 steps. Hand-back sends GLM's earlier reasoning back with every request, which matters most for max.
  - The chain starts with a bundle build, so the trials run on the B config as copied over.
  - Each CPU job also stops at once if the share's B config or prompt differs from the repo's.
  - The placeholder cap shouldn't bind: the earlier trials took at most 190 steps. A trial that reached it would show 1000 in `frontier-steps`.
- **What's built:**
  - `cluster/backend/tests/check-long-session.sh`: the CPU job. It waits for GLM and checks that the server runs at the expected reasoning effort, from the vLLM command it logged. Then it runs the 5 trials and checks each with `check_trial.py`, writes the parser's tables, and runs the analysis. Last, it ends the server job.
  - `cluster/backend/tests/check_long_session.py`: the analysis. One row per trial (`long-session.tsv`), then the five boxes as CHECK lines: `effort`, `full-length-trials`, `stuck-requests`, `frontier-steps` and `step-caps`, `session-with-20-tool-calls`. The decisions are made on the trials at the effort the study keeps. It also works on the laptop, over trials copied there.
  - The commands are in `cluster/backend/README.md`, "On the cluster, the long-session check". One paste submits the whole chain: GLM at high with its CPU job, then GLM at max with its CPU job, one after the other, since both write `glm.address`. The max server job waits until the high CPU job has ended too, so no high trial can reach the max server.
- **The analysis over the 5 earlier trials** (laptop, `trials/`):
  - 740 frontier requests, none stuck: 496 in the three B trials, 244 in the two P0 trials.
  - No request ended at the output limit. The most reasoning in one request was 2,065–3,150 tokens, against the output cap of 32,000.
  - B steps: 140, 166 and 190, which would give a cap of 600.
  - Every session has at least 120 tool calls, with no tool call left in the text.
  - `full-length-trials` fails there, as it should: only 3 trials, all on one task.
- **Found in OpenCode 1.19.5's source:**
  - It counts a step for each pass of its loop, and each pass makes one model call, compactions included. The analysis counts the same way.
  - At the cap, it only adds a "maximum steps reached, tools are disabled" message, and still sends the tools. So a tool call made anyway runs (`technical-notes.md`, "Step caps"; a comment on ticket 16, which shows whether the caps hold).

**2026-11-30, both halves ran (jobs 3486249–3486253), both `ALL OK`; four boxes are met, the first waits for one more trial.** The outputs are in `context/evidence/job-output/`. The trials, copied to the laptop, are in `trials/long-session/`.

| Task | high: reward, steps, time | max: reward, steps, time | How it ended (both) |
|---|---|---|---|
| `spack__spack-52244` | 1, 168, 20.0 min | 1, 253, 36.4 min | on its own |
| `stanfordnlp__dspy-9478_interface` | 1, 34, 2.7 min | 1, 31, 5.4 min | on its own |
| `pypa__build-1027` | 0, 42, 7.2 min | 1, 119, 25.3 min | on its own |
| `vprusso__toqito-1538` | 0, 4, 7.7 min | 0, 6, 8.7 min | cut off at the output cap |
| `raullenchai__rapid-mlx-227` | 0, 6, 0.3 min | 0, 12, 0.6 min | an answer with neither text nor a tool call |

- **Box 2: GLM stays.** 1 of 254 frontier requests was stuck at high (0.39%), and 1 of 421 at max (0.24%), both on toqito.
  - Neither is the collapse of vLLM issue #56868: no reasoning repeated a phrase.
  - On toqito, GLM did mathematics in its reasoning, 86,000 and 90,000 characters with almost no line twice, until the output cap of 32,000 tokens cut it off before it wrote any code.
- **What the rule doesn't weigh: one such answer ends the trial.** OpenCode 1.19.5 ends the agent's run on any answer without a tool call, a cut-off one included. I read that in `session/prompt.ts` and saw it in both toqito trials.
  - On rapid-mlx, GLM's answer broke off both times exactly where it was to write `<think>` into the code. The models use that tag as a switch and can't write it as text.
  - The analysis now counts neither ending as full-length (commits `67847a2`, `c1a760e`).
- **Box 4: high is kept.** Max solved 3 of the 5 tasks, high 2: max adds `pypa__build-1027`, one task short of your rule's 2 more. It took three times the tokens: 42.3M against 14.1M.
- **Box 3: the step cap is 600** for the frontier agent and per handover for each role (your choice, 2026-11-30). 3 × 191, the most steps of a B trial on this config that ended on its own (ticket 16's, job 3486021). The five new high trials alone, 168 at most, would give 550. `bundle/variant_configs.py` now sets it in all six configs, in place of the placeholder 1000.
- **Box 5:** 6 of the 10 sessions have 20 or more tool calls (up to 260), with no tool call left in the text.
- **Your choices on what the early endings showed (2026-11-30):**
  - **The output cap: test 64,000 first.** One B trial of toqito at high with the cap raised (`OUTPUT_CAP=64000`, `backend/README.md`). If GLM then gets to writing code, all six configs get 64,000; otherwise 32,000 stays. The cost: OpenCode compacts at 198,000 tokens of context instead of 230,000, and no high trial so far went past 133,000.
  - **Tasks that need the models' tags are dropped:** 5 main tasks whose text or official fix holds `<think>`, `</think>`, `<tool_call>`, `<arg_key>` or `<arg_value>`. I found them with a grep on the cluster. The main set goes from 96 to 91 (`cluster/tasks/model-tags.tsv`, role `dropped` in `task-list.tsv`). The pilot keeps rapid-mlx-227.
- **Box 1 after the 64k test:** if toqito then ends on its own, five full-length B trials on GLM at high, on the study's config, are there: the three above, toqito, and ticket 16's B trial. rapid-mlx-227 can't be one, for the reason above.


**2026-11-30, the 64k test's first try failed before the model was asked anything** (jobs 3486605–3486607; outputs in `context/evidence/job-output/`). OpenCode exited at once with code 1: no session, no request to GLM.
- **The cause:** my override gave the model's `limit` only `output`. OpenCode 1.19.5 checks each config source against its schema on its own, before merging, and a model's `limit` needs both `context` and `output` (`packages/core/src/v1/config/provider.ts`; the check is `decodeConfig` in `config/config.ts`).
- **Fixed:** `check-long-session.sh` now puts in `context` too, read from `b.json` (262,144). Every other field of a model and provider entry is optional there.
- `check_trial.py` caught it (`agent-ran-to-its-end` FAIL). The analysis showed the trial with `output cap None`, since no request was made.

**2026-11-30, done: at 64,000 GLM solved toqito, so the output cap is 64,000 and box 1 is met** (jobs 3486635–3486637, `ALL OK`; outputs in `context/evidence/job-output/`).
- **The trial:** `vprusso__toqito-1538` at high, with the cap raised to 64,000 (the requests carried it, from the prompt store). Reward 1.0 (31 tests pass). It ended on its own after 71.3 minutes: 101 steps, one of them a compaction, 113 tool calls. No request was stuck or cut off.
- **Close to the new cap:** its longest answer had 60,114 tokens of reasoning, 94% of 64,000. So toqito-like tasks can still be cut off now and then. The pilot counts cut-offs per variant.
- **Set, by your rule:** 64,000 in all six configs' `limit.output` (`bundle/variant_configs.py`) and in `bundle/offline.env`, so every command has OpenCode's own cap at 64,000 too. A test now holds the two equal (`test_variant_configs.py`), and one checks the variable (`test_bundle_env.py`). The step cap stays 600: toqito took 101 steps.
- **Box 1: five full-length B trials on GLM at high, on the study's config:**
  - `spack__spack-52244` (168 steps), `stanfordnlp__dspy-9478_interface` (34) and `pypa__build-1027` (42), job 3486251;
  - `vprusso__toqito-1538` at 64,000 (101), job 3486637;
  - ticket 16's B trial (191), job 3486021.

  The first four and ticket 16's trial ran at 32,000. Their longest answer was 5,508 tokens, so the cap didn't matter for them. `raullenchai__rapid-mlx-227` can't be one: its task needs the `<think>` tags, which the models can't write as text.
- **Outcomes, in short:**
  - GLM stays: 1 of 254 requests stuck at high.
  - High is kept: max solved 3 of 5, high 2, at three times the tokens.
  - Step cap 600, output cap 64,000.
  - The 5 main tasks with the models' tags are dropped (91 main).

**2026-11-30, after closing: you stay at high.** A rough estimate from these runs puts max at about 2.2 times the time (0.6–1.4 days for the whole study at high, 1.3–3.2 at max, 10 trials at once). If time remains after the main runs, they're repeated at max with the same configs (`decisions.md`, "Setup" and "Constants").
