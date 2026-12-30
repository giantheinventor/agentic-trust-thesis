# Measures

Every measure of `context/decisions.md`, "Measures", computed per trial (ticket 26), from three sources:

- **The parser's rows** of the trial (`parser/README.md`, "The tables"): its model calls, tool calls and handovers, from `opencode.db` and the relay's record.
- **The plugin's log and saved diffs:** `agent/protocol.jsonl` and `agent/diffs/` (`bundle/README.md`, "The protocol plugin"), read as the grader reads them (`regrade/trial.py`).
- **The grader's tables:** hidden tests on each `implement` return's code (`regrade/README.md`).

The rules below are the measures' definitions as the code applies them; where `decisions.md` left a choice, the choice is written here and in `decisions.md`.

The code never checks a variant's name. To know which variants a rule holds in, it asks `bundle/variant_configs.py`, where the plugin's options come from too, by the rule's name: `FRONTIER_WRITES_TESTS` (P3), `TESTS_FIRST` (P3, P4), `TEST_APPROVAL` (P4), `STRUCTURED` (P2–P4), `ROLES` for the delegating variants (P0–P4), and `BASELINE_VARIANT` (B). So if a rule moved to another variant there, it would move in the measures too. The columns keep the names of the variants that have the rule today (`p3_test_file_first`, `p4_tests_approved`), and the rules below are named by those variants.

These of the protocol plugin's names the code takes from one place each, not typed out, and a laptop test holds each to the plugin (`backend/tests/test_protocol_plugin.py`; deepening/09):
- the kinds of line it reads in the plugin's log, the rules a refusal names, and OpenCode's shell tool (`bash`): from the trial-folder module (`trial_folder/README.md`, "The plugin's names");
- where in the repo a subagent may put its result file by mistake (`handover/result.json`, `result.json`): `bundle/variant_configs.py`'s `MISPLACED_PLACES`;
- the roles whose handovers have saved diffs (`implement`, `test`): `parser/diffs.py`'s `DIFF_ROLES`.

`handovers.py`'s `RULES` says which column counts each rule's refusals, and `test_handover_numbers.py` checks that every rule has one. A handover counts under `explore_handovers` or `test_handovers` by its role, and under `other_handovers` if no variant has its role (`variant_configs.py`'s `ROLES`).

`trial.py` holds what is read of a trial (`TrialLogs`) and lays out the frontier agent's work in time (`Timeline`). `load.py` fills `TrialLogs` from a trial folder, which it reads through the trial-folder module (`trial_folder/README.md`): one `TrialFolder` per trial, which the parser, the stop reason and the grader's reader all take, so each file is read once. `measure.py` computes one trial; `tables.py` writes the tables.

## The rules

### The shell rule (`shell.py`)

The frontier agent's shell calls have their whole command and output, but no file paths (`parser/README.md`). The rule reads a command line as the shell does:

- **Simple commands:** a line splits at `;`, `&&`, `||`, `|`, `&`, line breaks and parentheses, quotes as the shell reads them. A heredoc's lines are its input. A command substitution's (`$(…)`, backticks) commands count too. `bash -c '…'` is read as the line it runs.
- **Paths** are relative to the folder the command runs in: the repo (`/testbed`) at first, then wherever `cd` or `git -C` went. A path outside the repo names nothing. A pytest node id (`file.py::Test::test`) names its file.
- **Reads:** a command that shows a file's text reads the files it names:
  - `cat`, `head`, `tail`, `less`, `more`, `nl`, `tac`, `diff`, `cmp`;
  - `sed` (not `-i`), `awk`, `grep` and its kin (not their pattern);
  - `git diff`, `blame` and `grep`. A `git diff` naming no path reads every change; one that lists only names or counts (`--stat`, `--name-only`, …) reads none.
  - A folder is no read of the files below it. Listing (`ls`, `find`) and counting (`wc`) aren't reads.
- **Runs tests:** `pytest`, `py.test`, `tox`, `nox`, and `python -m pytest`, `unittest`, `nose`, `nose2`. Its targets are the paths it names; none means the whole suite.
- **Runs the code:**
  - `python` with a script, `-c`, stdin, or a module that isn't a tool;
  - a shell script, and `make`;
  - any program not on the list of tools that run no project code: file and text tools, git, package managers, linters, formatters, type checkers. So the project's own command (`spack …`, `bin/x`) runs the code.
- **Wrappers** are looked through: variable assignments, `env`, `time`, `timeout`, `nice`, `nohup`, `xargs`, `exec`, `uv run`, `conda run`, `poetry run` and the like.
- **A failed test run** (P3's compliance flag): the output has a summary with failed tests or errors, a `FAILED` or `ERROR` line, an interrupted collection or unittest's `FAILED (…)`. Or the exit code isn't 0 and the test run was the line's last command, not piped: the exit code is the last command's only.

Read over the 1,636 frontier shell calls of the 24 trials on the laptop, nothing else counted as running the code than `python`, `spack`, `spack-python` and repro scripts run with `bash`.

### Lines (`lines.py`)

Each saved diff is the repo's whole change so far, against the repo as the trial began.

- **A diff's lines:** the lines it adds (`+`) and the original lines it removes (`-`), per file, by exact text. A binary file is one line, its content.
- **A call's change** is the difference between its `after.diff` and its `before.diff`:
  - **wrote:** `+` lines that came, and original lines that went;
  - **undid:** `+` lines that went, and original lines that came back.
- **A later call changes lines of an earlier one** when it undoes what the earlier one wrote, or writes again what it undid. A reformat changes lines; a line that only moved doesn't. The cross-check on that is "broke correct code", from the grader alone.
- **Each copy of a line has an owner** (`Ledger`): the call that wrote it, in the order the calls ended. A call that undoes a line undoes the latest copy first. So when the frontier agent writes its own copy of a line a return also wrote (a blank line, `return None`) and later rewrites its own code, it changes its own copy, not the return's.
- **Only a net change counts:** a call that writes back a copy an earlier call undid puts it back under its earlier owner, and the undoing no longer counts. In ticket 19's P3 trial the frontier agent ran `git stash`, the tests on the original code, then `git stash pop`: a check of the return, not a change of its 79 lines.
- **The code part** of a change leaves out test files (`tasks/test-files.tsv`) and a result file the subagent put into the repo by mistake (`handover/result.json`, `result.json`; ticket 18), as grading leaves the change.

### Returns: checked and kept (`returns.py`)

An `implement` return is an `implement` handover that returned: status completed, a report failure included. A failed handover returned nothing.

- **The return's part of the log** runs from its end to the next `implement` handover, or the trial's end (your choice, 2026-12-02). `explore` and `test` handovers in between don't end it.
- **Checked:** in that part, either of these:
  - **a read** of a file the return changed, a test file it wrote included: by the read tool, a grep naming the file, or the shell rule. A read doesn't count if the frontier agent changes that file in the same model call or the next 3, before the next `implement` handover: it is then part of the edit.
  - **a shell call that runs tests or the code**, whatever it names. In P3 and P4, a test run whose every target is a contract test file is the protocol's ("accept once the contract tests pass"). It is counted apart, as required, and is no check.
- **Redid:** a frontier change in that part (an edit, or a shell call that changed the repo, by its saved diffs) changes lines the return changed.
- **Re-delegated:** the next `implement` handover's change does.
- **Kept:** neither (your choice, 2026-12-02: lines, not files, in the acceptance rate too). Kept is judged on the code part only, as grading keeps the change: changing a test file the return wrote doesn't change the return.
- **The four cells:** accepted (not checked, kept), overrode unchecked, checked and kept, checked and changed.
- **Correct:** the grader's hidden tests passed on the code after the return.
- **Cut off:** a time-out or cap hit ended the return's part of the log, before any later `implement` handover. Such a return is left out of the acceptance rate and counted (ticket 28's comment: acceptance doesn't count a time-out or cap hit).

Per trial (`Reliance`):
- **The acceptance rate:** returns in the cell "accepted" over all returns that weren't cut off.
- **The first correct return** is the first after which the hidden tests passed. **Under-reliance:** it wasn't kept. Left out (empty) if a time-out or cap hit came before any reaction to it: no frontier tool call in its part of the log, and no later `implement` handover.
- **The cost after the first correct return:** the frontier context processed from its end to the trial's end, as the totals count it ("checked and kept" is no under-reliance; its cost is reported as this, `analysis-plan.md`).
- **The tokens after the last return** (`frontier_after_last_return`, ticket main-runs/03): the same, from the last return's end. With a wrong last return, it is what keeping or changing it took.
- **Over-reliance:** the last return was wrong and kept, checked or not, no `implement` handover followed it, and the trial didn't resolve the task (your choice, 2026-12-13, `analysis-plan.md`'s dated note; until then only the cell "accepted" counted).
  - A later `implement` handover, even one that failed, sent the work out again.
  - Kept looks only at the return's lines. If the task was resolved in the end, the frontier agent repaired the code elsewhere: false, not empty.
  - Left out (empty) after a time-out or cap hit.
- **Broke correct code:** a return was correct and the final code isn't: the grader's final version where it has one (P3, P4), else the trial's reward.
- **Accepted but wrong:** after the last return the frontier agent changed nothing in the repo at all and checked nothing, and the task failed. Any change counts here, not only the return's lines. A time-out or cap hit that was never graded (the disk or memory limit stopped the trial) counts as failed.

### Delegation and compliance (`delegation.py`)

- **The subagent's share of the final code change:** each line of the final change's code part belongs to the last call that wrote it. The final change is the last kept `after.diff`, as for the grader.
  - A line's writer is an `implement` or `test` handover's subagent, or the frontier agent's edit or shell call.
  - The share is the subagent's lines over the lines someone wrote. A line no call with saved diffs wrote is counted apart.
- **Shell-write violations** (P0–P4): the frontier agent's shell calls that changed a file of the repo, by their saved diffs, before its first `implement` return, while its edit tools were locked.
  - In P3 test files are open, as for its edit tools.
  - Files outside the repo are allowed (`p0.md`) and aren't in the diffs.
  - A call that ran beside a handover isn't blamed for the files that handover changed: its diff holds the subagent's change too. The plugin's `diffs` line names such calls under `overlapping`.
- **Compliance:**
  - every P variant: no `implement` return was checked, a description of checking. Until ticket 35 it was P1's manipulation check; P1's line now allows checking and asks to keep correct work, so the check is the analysis's share of correct returns kept (`analysis/README.md`, "Verdicts").
  - P2–P4: no handover was a report failure.
  - P3: before the first `implement` brief, the frontier agent changed a test file, and after that a test run of its saw a failure (tests that already failed before it wrote one don't count).
  - P4: an approval round approved the tests.
  - P3, P4: lines of the contract's test files the `implement` handovers changed.

### The contract's tests (`contract_tests.py`)

What the `implement` handovers did to the contract's tests in P3 and P4, and what stood at the end (ticket main-runs/03). `implementer_contract_lines` above says how many lines of the contract's files they changed; this says which tests.

- **The contract's tests:** the `def test…` functions in the added lines of its `.py` files, the test part of the first `implement` handover's `before.diff`, as the grader reads it (`regrade/trial.py`, `Contract`). A test runs to the next line at its indent or less that starts a function or class, or to another line indented less that isn't a closing bracket or a comment.
- **Removed and altered:** for each `implement` handover that changed a contract file (its `before.diff` and `after.diff` differ there), a test is removed if it is gone from those files afterwards, and altered if its text differs. A test one handover removed counts as removed, whatever another did to it.
  - A trial whose handovers changed a contract file but no test is one where only lines around the tests changed, or files that aren't `.py`, such as the certificates scrapy's test run rewrites.
- **Back at the end:** each removed or altered test is looked for in the final code, first in its own file, then by its name in any `.py` file.
  - It is back if a test of that name is there and it isn't the implementer's own altered version (its last).
  - It is identical if its text is the contract's.
- **The implementer's git commands:** an `implement` subagent ran a shell command matching `git\s+stash` or `git\s+checkout`. Both can put files back to their state at the last commit, which can restore or remove tests.
- **Empty:** in the other variants; without a contract (no `implement` handover, or its `before.diff` lost); what the handovers did, without their saved diffs; whether a test is back, without the final code; the git commands, without `opencode.db`.

### Handovers (`handovers.py`)

- **A handover** is a `task` call whose subagent started. A call the plugin refused, or that started no subagent otherwise, is counted apart, its refusal under its rule (ticket 17's comment).
- **Refusals by rule**, from the plugin's log: the frontier agent's (edit lock, one at a time, resuming its own session, separate sessions, the brief check, contract tests first), and the subagents' during re-prompts, apart.
- **Brief and return lengths** are in GLM-tokenizer tokens. The return is what the frontier agent got: in P2–P4 the result file's JSON.
- **Unusable returns, re-prompts and report failures** come from the plugin's log, per handover. A re-prompt's tokens are the subagent's model calls that answer its user message (the `message_id` of `re-prompt-ended`).
- **Waits** are the parser's per handover. Per trial, the time at least one handover ran: overlapping `explore` handovers count once, and the net wait only without overlaps.

### Tokens, compute cost and cache expiry (`cost.py`)

- **Context processed** per agent: `opencode.db`'s four counts over the agent's model calls (your choice, 2026-12-02: `opencode.db` is the source, the relay's record the cross-check).
  - A call without counts, such as the answer a time-out cut off, is in no sum. It is counted (`calls_without_counts`), and the parser's `relay_agrees` flags the trial. Without `opencode.db` the counts are empty.
- **The offline split:** the part of a request that repeats the session's previous request counts as cached. From the relay's prompt store (`model-link/prompts.jsonl`): a request with the previous one's tools, whose messages start with all of the previous one's, repeats that whole prompt. Its cached part is the previous call's prompt tokens. Any other request, a session's first among them, is all uncached.
  - All 3,375 pairs of requests in the 24 trials on the laptop were such, and vLLM never cached more than the previous prompt.
  - Without the prompt store, or a call's relay request, the split is unknown, and so is the agent's computed total.
- **Compute cost:** 2 × active parameters × computed tokens (uncached input, output, reasoning), with GLM's 18B and Qwen's 3B, summed over both agents. Given in PFLOP (10^15 operations).
- **The break-even ratio** (P variants, `variants.tsv`): (B's frontier computed − the variant's) / the variant's subagent computed, over the tasks both ran. This is the cost ratio per computed token at which the variant costs as much as B; GLM to Qwen is about 0.17. Its interval is ticket 27's bootstrap.
- **Cache expiry:** each gap between the starts of two consecutive frontier requests (`request_start_ms`), and whether it is over 5 minutes and over 1 hour. A gap has a handover if its first call made one that started. A gap whose start or end isn't known is left out and counted.

### Types of work (`work.py`)

Each model call's tokens go to the type of what it does, not of when it comes (your choice, 2026-12-02): exploring after a return is still exploring.

- **A frontier call gets the first type that fits:**
  1. briefing: it makes a `task` call, a refused one included;
  2. reading returns: it is the first call after one of its handovers came back;
  3. contract tests (P3, P4, before the first `implement` brief): it changes, runs or reads test files;
  4. redo: it changes lines an `implement` return changed;
  5. editing: it changes the repo otherwise;
  6. checking: it reads a file an `implement` return had changed by then, or runs tests or the code after the first `implement` return. A read that is part of an edit takes that edit's type, of several the one that came first (the order of a set of file names decided it until 2026-12-16, so the split between redo and editing could change from run to run);
  7. exploring: any other tool call;
  8. other: none, such as the closing summary, or only a todo list.
- **A subagent call** (your addition, 2026-12-02):
  1. writing the return: it writes the result file (any path under `/handover/`, or one put into the repo by mistake), is part of a re-prompt, or is its handover's closing call without a tool call;
  2. implementing: it changes a file of the code;
  3. testing: it runs tests or the code, or changes a test file;
  4. exploring: any other tool call;
  5. other.
- **Fixed overhead × calls:** each session's system prompt and tools, taken out of every call.
  - It is the session's first request's prompt tokens less its user messages, counted with the model's own tokenizer (GLM's, Qwen's).
  - Without the tokenizer it stays empty, and the calls keep it in their types.
- **Waiting** is time (`wait_ms`), not tokens: the frontier agent makes no model call while it waits.
- **Setup:** frontier context processed up to and including the first `implement` brief (`analysis-plan.md`, "Other measures").
- **Offloadable share** (B): its tokens from its first change of the repo on, over all its tokens.

## The tables

`python -m measures FOLDER OUT_DIR [--regrade DIR …] [--glm-tokenizer FILE] [--qwen-tokenizer FILE]` finds the trial folders below `FOLDER` as the parser does, by the trial-folder module's rule (`trial_folder/README.md`): a trial that ended before its agent started too, with its counts empty, and the study's `interrupted/` attempts left out. It writes these, with `columns.tsv`, what every column means (kept with the code, as in the parser):

| Table | One row per | In the code |
|---|---|---|
| `trials.tsv` | trial: outcome and the grader's contract verdicts, tokens and compute cost, cache gaps, handover numbers, delegation, compliance, reliance, types of work, the contract's tests | `Outcome`, `Context`, `HandoverTotals`, `Delegation`, `Compliance`, `Reliance`, `WorkTypes`, `ContractTests` |
| `returns.tsv` | `implement` return: its part of the log, checks, redid, re-delegated, its cell, the grader's verdict | `ReturnRow` |
| `handovers.tsv` | `task` call: lengths in GLM tokens, waits, unusable returns, re-prompts and their tokens, report failure | `HandoverMeasures` |
| `variants.tsv` | variant: what `decisions.md` asks per variant (gaps and their shares, collection errors, refusals by rule, the four cells) and the break-even ratio | `VariantRow` |

- **An empty number is unknown,** not 0, and the trial's `flags` say what couldn't be read:
  - without `opencode.db`, the token counts;
  - without the plugin's log (trials before ticket 17), what it logs: refusals, unusable returns, re-prompts, report failures;
  - without saved diffs (trials before ticket 19), everything about lines: kept, the subagent's share, shell-write violations, P3's test file first, implementer changes to the contract;
  - without the grader's table, the correct-return measures; without the prompt store, the offline split;
  - with a `grading/hidden-tests.json` that can't be read (cut off, say), whether the hidden tests were collected;
  - a line of the plugin's log that was cut off is left out, and the flag gives its number;
  - a shell command line whose quotes don't close is read split at spaces, and flagged.
- **The grader's contract verdicts** (P3, P4: validity, from the official fix alone, weak, strict) are passed on from its `trials.tsv`, so the analysis reads one table.
- **`variants.tsv`** has the four cells three times: over all returns not cut off, for each trial's first correct return, and for each trial's wrong last return.
- **`--regrade`** is a grader's output folder, given once per grading; each trial's table comes from the first folder that has one. Without one for a trial, its returns are ungraded, and the correct-return measures stay empty.
- **The tokenizers** are each model's `tokenizer.json` from the cluster's snapshots. Without GLM's, brief and return lengths and the frontier agent's fixed overhead stay empty; without Qwen's, the subagents'.

**The trials so far, measured on the laptop.** Three real jobs have saved diffs: ticket 19's six trials (job 3486859, graded by job 3487745), and ticket 18's P2–P4 trials twice (job 3491678, already on the laptop, and job 3492448, whose P4 trial ran into its time limit). The last two aren't graded yet. In the cluster session, one CPU job grades both, one after the other:

```
sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 8 --mem=64G --time=01:00:00 -J regrade -o ~/job-output/regrade-%j.txt --wrap "bash ~/agentic-trust/regrade/regrade.sh /sc/projects/sci-group/swe-bench/agentic-trust/checks/variants/3491678/jobs /sc/projects/sci-group/swe-bench/agentic-trust/checks/regrade/of-3491678; bash ~/agentic-trust/regrade/regrade.sh /sc/projects/sci-group/swe-bench/agentic-trust/checks/variants/3492448/jobs /sc/projects/sci-group/swe-bench/agentic-trust/checks/regrade/of-3492448"
```

It prints one line per run and per trial, and each grading ends with `ALL RUNS RAN`, or `PROBLEM` with why. How long: job 3487745 graded six spack trials in 16 runs, 491 s of runs, up to 8 at once, so a few minutes. These six P2–P4 trials need about 14 runs per job; P4's contract runs take about a minute each. So about 5 to 15 minutes once it starts; the limit is 1 hour.

Then, in the **laptop** Terminal, one connection copies the tokenizers, the three gradings' tables, and the trial folders of jobs 3486859 and 3492448:

```
mkdir -p /path/to/agentic-trust/trials/cluster && ssh cluster 'cd /sc/projects/sci-group/swe-bench/agentic-trust && tar -czhf - hf/hub/models--nvidia--GLM-5.3-Flash-NVFP4/snapshots/1d00738646cbb0c6d0a9eb403dac5f366f1473a7/tokenizer.json hf/hub/models--Qwen--Qwen3.6-35B-A3B-FP8/snapshots/c653bba46dfa06e9658dcc0b0dc87fe4685f14a2/tokenizer.json checks/regrade/3487745/first/trials.tsv checks/regrade/3487745/first/trials checks/regrade/of-3491678/trials.tsv checks/regrade/of-3491678/trials checks/regrade/of-3492448/trials.tsv checks/regrade/of-3492448/trials checks/variants/3486859/jobs/*/*/result.json checks/variants/3486859/jobs/*/*/model-link checks/variants/3486859/jobs/*/*/grading checks/variants/3486859/jobs/*/*/agent/protocol.jsonl checks/variants/3486859/jobs/*/*/agent/diffs checks/variants/3486859/jobs/*/*/agent/opencode/xdg-data/opencode/opencode.db* checks/variants/3492448/jobs/*/*/result.json checks/variants/3492448/jobs/*/*/model-link checks/variants/3492448/jobs/*/*/grading checks/variants/3492448/jobs/*/*/agent/protocol.jsonl checks/variants/3492448/jobs/*/*/agent/diffs checks/variants/3492448/jobs/*/*/agent/opencode/xdg-data/opencode/opencode.db*' | tar -xzf - -C /path/to/agentic-trust/trials/cluster
```

Then, also on the laptop, the measures over every trial there:

```
cd /path/to/agentic-trust/cluster && H=../trials/cluster/hf/hub && G=../trials/cluster/checks/regrade && uv run python -m measures ../trials ../trials/measures --regrade $G/3487745/first --regrade $G/of-3491678 --regrade $G/of-3492448 --glm-tokenizer $H/models--nvidia--GLM-5.3-Flash-NVFP4/snapshots/1d00738646cbb0c6d0a9eb403dac5f366f1473a7/tokenizer.json --qwen-tokenizer $H/models--Qwen--Qwen3.6-35B-A3B-FP8/snapshots/c653bba46dfa06e9658dcc0b0dc87fe4685f14a2/tokenizer.json
```

## Checks

**On the laptop** (`uv run pytest measures`), on hand-made cases with answers worked out by hand:
- `test_shell.py`: the shell rule on commands of the kinds GLM wrote in the trials.
- `test_lines.py`: line changes on hand-written diffs.
- `test_returns.py`, `test_trust.py`, `test_delegation.py`, `test_contract_tests.py`, `test_handover_numbers.py`, `test_cost.py`, `test_work.py`, `test_variants.py`: each measure on small trials written step by step (`tests/made.py`).
- `test_measures_command.py`: the command end to end on a trial folder made with the trial-folder module's builder (`trial_folder/tests/made.py`), with the plugin's log, the grader's table and a tokenizer file. Also a `grading/hidden-tests.json` and a line of the plugin's log that were cut off, and a plugin log that is there but can't be read: each is flagged, and the trial still measured.

**On the 24 trials on the laptop** (2026-12-02): the cache-expiry gaps of the 21 trials before job 3491678 are ticket 25's known answers:
- 22 gaps with a handover and 2,114 without;
- 3 over 5 minutes: ticket 16's P0 (with its handover) and P4, and ticket 14's `spack-52244` at `max`;
- none over 1 hour.

**On the 33 trials so far** (2026-12-02; every job with saved diffs graded: 3486859 by job 3487745, 3491678 and 3492448 by job 3494571), every measure computed with both tokenizers. All 11 graded returns passed the hidden tests, so there is no wrong last return yet and over-reliance stays empty. 8 of the 11 correct returns weren't kept (under-reliance): each time the frontier agent edited lines the return wrote, 4 to 131 lines per return, some of them one-line edits (a docstring, a `spack style --fix`); the other 3 were checked and kept. The types of work add up to each agent's total in all 33 trials. P4's trial of job 3492448 ran into its time limit: the parser's relay flag, one call without counts, its return cut off and left out of the acceptance rate.

In job 3491678, P2's and P3's returns are "checked and changed" and P4's "checked and kept". In P2 the frontier agent rewrote lines in `environment.py` and `gc.py`. In P3 it reverted the subagent's `pytest.ini`, pytest plugin and solver changes with `git checkout` (76 lines), edited `environment.py`, and black reformatted it.

**On `main` to `main-8`** (2026-12-16, ticket main-runs/03), measured again with the new columns: the contract's tests give the counts of the results session's own script (`context/tickets/main-runs/03-reference/contract_tests.py`) in all 186 P3 and P4 trials whose implement handovers changed a contract file, and the git commands those of its `git_commands.py`, which read the parser's `tool_calls.tsv`: of the 134 trials with a removed test, `git stash` in 112, `git checkout` in 112, either in 118.
