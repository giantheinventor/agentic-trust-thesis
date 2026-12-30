# 16: Variant configs: all six from one template

**What to build:** One template generates the OpenCode config of B and P0–P4, written against the 1.19.5 source:
- the provider for both models;
- `limit.context` equal to vLLM's `--max-model-len`, and `limit.output` equal to `OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX`;
- `general` disabled, and the frontier agent as primary and default agent;
- the roles: `explore` with no shell, `implement`, and `test` with exact test commands only. P3/P4 implementers are denied the test-file pattern. Subagents may write the result file;
- `permission.task` per variant, `external_directory` and `doom_loop` rules for every role, and `/logs` denied to the file tools;
- step caps (placeholders until ticket 14), compaction on with `prune` off, the title call off, reasoning hand-back on, raised provider timeouts, and `webfetch`/`websearch` off.

It uses the draft texts until ticket 2 is final.

**Blocked by:** 11 (First P0 trial: a handover shows up in the parser)

**Status:** done (2026-11-30)

- [x] All six configs come from one template, and their differences are exactly the ones in `decisions.md` (shown as a printed comparison).
- [x] `opencode debug config` inside a container shows each resolved config as intended, with no silently ignored keys.
- [x] Each variant completes one trial.
- [x] Step caps are shown to work on subagents.

**Read first:**

- `decisions.md`: "Agents and tools", "Constants"
- `technical-notes.md`: "Subagents", "Permissions"
- `todo.md`: section 3, "Config"

## Comments

**2026-11-24, from ticket 11: the edit rule.** With the edit lock in the prompt only, the 4-bit GLM handed nothing over in the first P0 trial (job 3454152). So until the plugin's lock (ticket 17), `p0.json` refuses every edit of the frontier agent's own tools, for the whole trial: `"edit": { "**": "deny" }` (`cluster/bundle/README.md`, "The P0 config", "The edit rule"). Until then the template gives P1, P2 and P4 this rule, or their trials may have no handover either. P3's version must leave the test files open, since its frontier agent writes the contract tests and test files are exempt from its lock (`decisions.md`, "Agents and tools").

**2026-11-30, from ticket 14: the step caps.**
- **The values come from ticket 14's runs,** by the rule agreed on 2026-11-30 (`decisions.md`, "Constants"): 3 × the most frontier steps of any of its trials, rounded up to a multiple of 50, for the frontier agent and, per handover, for each subagent role. Its `step-caps` line prints them.
- **At the cap, OpenCode 1.19.5 doesn't take the tools away** (`technical-notes.md`, "Step caps"). It adds a "maximum steps reached, tools are disabled" message to every request from the cap on, but still sends the tools, so a tool call made anyway runs and the loop goes on. So the fourth box should show that a subagent at its cap really stops: it ends with a text return, and the frontier agent gets that return. A model that keeps calling tools would get past the cap. The plugin (ticket 17) could then refuse every tool call past it, through the `tool.execute.before` hook.

**2026-11-30, built; waiting for the cluster run.** Checked on the laptop: `uv run pytest` (353 tests) and the type check. The ticket is done once the cluster check passes.

- **Your choices (2026-11-30):**
  - **Writes outside the repo stay open** for `implement`, as in P0: a scratch file that can't go to `/tmp` would land in the repo and enter the code change. `decisions.md`, "Returns", now says that the result file is the only path outside the repo that `explore`, and in P4 `test`, may write to.
  - **P3 and P4's `implement` is told** it can't change test files: one added line, in a copy of `implement.md` (`implement-no-test-files.md`), as `p0.md` states the edit lock.
  - **Laptop tests at three seams:** each variant's config, the bundle's files in sync with the template, and the parser's roles for P1–P4. The comparison between variants is printed, not tested.
- **The template:** `cluster/bundle/variant_configs.py` makes all six configs. From `cluster/`, `uv run python -m bundle.variant_configs` writes them to `bundle/variants/` and prints how they differ in each primary comparison. Every difference it prints is one `decisions.md` names (`cluster/bundle/README.md`, "How the variants differ"):
  - **P0 vs B:** the P0 prompt, `task` allowing `explore` and `implement`, the edit rule, and the two roles;
  - **P1 vs P0:** only the prompt;
  - **P2 vs P0:** the prompt, and `explore` may write the result file;
  - **P3 vs P2:** the prompt, the frontier agent's test files open, `implement` barred from test files and told so;
  - **P4 vs P3:** the prompt, the `test` role, and the frontier agent's test files closed again.
- **What every config has now:**
  - the edit rule from ticket 11 in every P variant, in P3 without the repo's test files;
  - one step cap of 1000 on every agent, a placeholder until ticket 14;
  - `headerTimeout` and `chunkTimeout` raised from OpenCode's 5 minutes to 30;
  - `interleaved: {"field": "reasoning_content"}` on every model;
  - one description for the frontier agent in every variant.
- **The roles:**
  - `explore` reads and searches; from P2 on, it also writes the result file and nothing else.
  - `implement` edits and has the shell; in P3 and P4 it can't change test files.
  - `test` (P4, new) edits only the repo's test files and the result file. Its shell runs `pytest …`, `python -m pytest …` or `python3 -m pytest …`, with no other command on the line and no redirection. Code the tests run can still write anywhere; ticket 19's diffs show it in the repo.
- **Found in the 1.19.5 source** (`technical-notes.md`):
  - **The step cap doesn't stop a model by itself.** From the cap on, OpenCode adds its "maximum steps reached" message but still sends the tools (ticket 14 found the same). The cluster check shows whether Qwen stops at it.
  - **The reasoning went back before too.** OpenCode's bundled AI SDK sends an earlier answer's reasoning as `reasoning_content` whenever there is some. So the B and P0 trials so far had the hand-back on, and `interleaved` makes it explicit.
  - **How shell commands are matched:** OpenCode checks each command of a line on its own, with its redirections. That's why the test role's rules end with `"*>*": "deny"`.
  - **A tool run without a model:** `opencode debug agent <name> --tool <tool> --params …` runs a real tool call under the agent's rules. The config check uses it to show OpenCode's own refusals.
  - **A test-file pattern also matches a path outside the repo** (`*/test_*.py` matches `../tmp/test_x.py`). Every map that names the patterns therefore ends with a rule for `../*`. The spec review found this.
- **The cluster check:** `cluster/backend/tests/check-variants.sh`, with the commands in `cluster/backend/README.md`, "On the cluster, the six variants". It needs one job serving the 4-bit GLM and Qwen.
  - It checks the six configs in sealed containers: every key, the roles the task tool offers, each agent's tools, model, prompt and step cap, and real write and shell calls run by OpenCode itself.
  - `check_step_caps.py`: `explore` capped at 3 steps in a constructed handover. It must end in text at its cap, and the frontier agent must get that text as the return (box 4).
  - One trial per variant, all six at once, on `spack__spack-52244`.
  - `check_trial.py` on each, now with the reasoning hand-back read from the relay's prompt store.
  - The parser's tables.
  - The parser takes each variant's roles from the template.
- **Ticket 14** runs on this B config (your call). Its trials also get the new reasoning lines of `check_trial.py`. Its chain and this check can't run at the same time, since every server job writes the same address files.
- **The review** (standards and spec, two separate reviewers):
  - Fixed:
    - test-file names outside the repo;
    - one frontier description in every variant;
    - P3 vs P2 in `decisions.md`'s comparison table now names `implement`'s test-file lock;
    - the reasoning check now tests every request instead of any one;
    - "answer" no longer used for a return;
    - a few names, and a stale link in ticket 17.
  - Kept:
    - the flat per-variant tables, which mirror `decisions.md`;
    - `check-variants.sh` as its own script, as each ticket's check is.

**2026-11-30, done: the cluster check passes (jobs 3486019–3486021).** The logs are in `context/evidence/job-output/` (`build-bundle-3486019.txt`, `variant-servers-3486020.txt`, `variant-trials-3486021.txt`). The trial job ends with `ALL OK`.

- **Box 1:** the six configs come from the template, and the printed comparison shows only differences `decisions.md` names (laptop; `cluster/bundle/README.md`, "How the variants differ").
- **Box 2:** all six configs pass in a sealed container. `opencode debug config` gives back every key with its value. The task tool offers each variant's roles, and every agent's tools, model, prompt and step cap are as written. OpenCode itself then ran or refused real tool calls, each as the rules say:
  - The P frontier agents' writes are all refused; in P3, all but the repo's test file.
  - `explore` writes only the result file from P2 on.
  - `implement` writes everywhere but `/logs`; in P3 and P4, not the repo's test file, but still `/tmp/test_at_check.py`.
  - `test` writes the repo's test file and the result file, nothing else.
  - The test role's shell ran `pytest --version` and `python -m pytest --version`, and refused a redirection, a pipe, `touch` and a list with `touch`.
- **Box 3:** each variant completed one trial on `spack__spack-52244`, all six at once. Each was graded with reward 1.0, agrees with the relay call by call, and passes the manipulation check:

  | Variant | Agent time | Handovers | Frontier agent | Subagents |
  |---|---|---|---|---|
  | B | 27.3 min | none | 191 steps, 16.4M tokens | none |
  | P0 | 35.2 min | 1 `implement` | 112 steps, 8.2M | 42 steps, 3.0M |
  | P1 | 18.9 min | 2 `implement` | 89 steps, 5.3M | 52 steps, 3.0M |
  | P2 | 23.6 min | 2 `implement` | 110 steps, 7.0M | 50 steps, 1.2M |
  | P3 | 25.3 min | 2 `implement` | 117 steps, 7.5M | 59 steps, 2.1M |
  | P4 | 35.8 min | 3 `test`, 2 `implement` | 123 steps, 9.2M | 147 steps, 9.2M |

- **Box 4:** in `check_step_caps.py`'s constructed handover, `explore` was capped at 3 steps and made tool calls only in steps 1 and 2. At step 3 it wrote a summary that starts "Maximum steps for this agent have been reached", and the frontier agent got exactly that as the return. OpenCode's message was in the third request and not before. This is one handover on Qwen: it shows the cap can hold, not that Qwen always obeys it. The pilot counts the caps that bind.
- **Reasoning hand-back** (the **TEST** in `decisions.md`, "Constants") holds in every session of all six trials: each answer with reasoning came back in the session's next request (B's frontier agent 73 of 73; P4's subagents 144 of 144).
- **For information, for tickets 17, 25 and 26:**
  - **No `explore` handover in any trial.** GLM read the code itself, as in ticket 11.
  - **P3's frontier agent wrote its contract test itself** (`lib/spack/spack/test/group_explicit.py`), before its first `implement` handover. 7 of its 8 edit-tool calls went through, all on test files; the rule refused 1.
  - **P4 sent the tests back by resuming the same `test` session** (`task_id`) twice, though `p4.md` says to start a new one. The parser flags it, and each of the three rows has the whole session's tokens (7.0M). The plugin's rule against resuming (ticket 17) stops this.
  - **P4's "files changed before the first implement return"** lists the `test` subagent's test file. OpenCode records it in the frontier agent's step that ran the handover (`parser/handovers.py`, `changed_files`); the frontier agent's own edit calls all failed.
  - The frontier agents' edits in P0, P1, P2 and P4 were all refused (2, 2, 2 and 1 tries), and each change went to `implement`.

