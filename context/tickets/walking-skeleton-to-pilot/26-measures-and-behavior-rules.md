# 26: Measures and behavior rules

**What to build:** Every measure in `decisions.md`, "Measures", computed from the tables:
- frontier and subagent context processed, and the token breakdown;
- compute cost, with the cached/uncached split computed offline, and the break-even ratio;
- the handover numbers, with brief and return lengths in GLM-tokenizer tokens;
- delegation: the subagent's share of the final code change, `implement` handovers, shell-write violations;
- the compliance flags and the manipulation check;
- the behavior rules: exploration, checking, redid, re-delegated;
- the phase decomposition and B's offloadable share;
- correct returns: the result of grading every saved `implement` diff (ticket 31) joined to what the frontier agent did next (acceptance rate, over-reliance, under-reliance);
- outcome and accepted but wrong.

**Blocked by:** 18, 19, 25, 31 (Plugin: structured returns for P2–P4; Plugin: handover diffs and failed handovers; Per-trial tables from the logs; Grade saved diffs and contract tests)

**Status:** done (2026-12-02)

- [x] Each measure is computed for the trials so far.
- [x] Each one is tested on small hand-made cases with known answers.
- [x] Each measure's definition in the code matches `decisions.md`; any gap is raised before the pilot.

**Read first:**

- `decisions.md`: "Measures"
- `analysis-plan.md`: "Trust in correct and wrong returns"
- `GLOSSARY.md`: "Results"

## Comments

**2026-11-30, from ticket 25: what the tables give you.** `python -m parser` writes them, and `columns.tsv` says what every column means (`cluster/parser/README.md`, "The tables"). Read them with `parser.__main__.read_table`: a cell can be longer than `csv`'s own limit.

- **An empty number is unknown, not 0,** and the trial's `flags`, `delegation_flags` or `log_flags` say why. Decide per measure what an unknown does to it.
- **The frontier agent's shell calls** have their whole command and output, but no file paths: which files a command reads or writes is a rule for this ticket. What a step changed, by any tool, is in `steps.tsv` (`changed_files`); for a frontier step with a handover, it also holds the subagent's changes.
- **An exit code is the last command's only** (`pytest … | tail` gives tail's 0), so a failed test run has to be read from the output.
- **A trial that times out during a handover** disagrees with the relay: the frontier agent's step that made the handover never finished, so its tokens are in the relay's record only.
- **No saved diffs yet** (ticket 19). Until then: each handover's `changed_files`, and an `edit` call's own `diff`.

**2026-11-30, from ticket 17: the protocol plugin's refusals and resumes in the logs.**
- **A refused `task` call is still a row of `handovers.tsv`:** the parser makes one row per `task` tool call. A call the plugin refused has status `error`, no child session, and the plugin's message as its `error`, which starts "Refused by the protocol:". It started no subagent. Decide whether such a call counts as a handover, and how refusals are reported per variant.
- **The plugin's own log** says which rule refused each call: `agent/protocol.jsonl` in the trial folder (`parser/logs.py`, `PROTOCOL_LOG`), one JSON line per event, with the call's `callID` (`cluster/bundle/README.md`, "The protocol plugin"). The rules: `edit-lock`, `one-handover-at-a-time`, `resume-own-session`, `separate-sessions` (P4).
- **Resuming is allowed now** (your choice, 2026-11-30): in every variant a handover may continue an earlier subagent session, except that P4's `test` and `implement` never share one. The tables already give each handover of a resumed session the tokens of its own time and flag the resume (ticket 25).

**2026-11-30, from ticket 25: cache expiry is measured over every gap, in B too** (the user's choice; `decisions.md`, "Measures", handover). For each pair of consecutive model calls of the frontier agent: the time from one `request_start_ms` to the next in `steps.tsv`, and whether it is over 300 s and over 3600 s. Report the number of such gaps per trial and per variant next to their share, with the reason: cache expiry on a hosted API, with Claude Code as the example for 5 minutes (its main conversation's default cache lifetime with an API key). A gap has a handover if the first call's step is some handover's `caller_step` in `handovers.tsv` with `started` True. Known answers from the 21 trials so far, for checking the code: no gap is over 1 hour, and 3 are over 5 minutes: 603 s in ticket 16's P0 trial (the handover), 301 s in its P4 trial and 312 s in ticket 14's spack-52244 trial at `max` (both a shell command). There are 22 gaps with a handover and 2,114 without.

**2026-11-30, from ticket 19: the saved diffs** (`cluster/parser/README.md`, "Saved diffs"; `cluster/bundle/README.md`, "The protocol plugin").
- **Every variant has them, B included,** from the next trials on: around each `implement` and `test` handover, each edit of the frontier agent's that completed, and each of its shell calls that changed the repo. `tool_calls.tsv` and `handovers.tsv` hold them (`diff_before`, `diff_after`).
- **Each is the repo's whole change so far, against the repo as the trial began,** git-ignored test files included (not caches or third-party installs). So the change a call made is its `after.diff` against its `before.diff`.
- **Calls of one answer run at once,** so a diff may hold another call's change, a subagent's included. `protocol.jsonl`'s `diffs` line names the watched calls that ran at the same time (`overlapping`): decide whether a shell write by such a call counts as a violation.
- **P4's approval rounds** are `approval-round` lines in `protocol.jsonl`: the round, the `test` call judged, `sent-back` or `approved`, and the call that showed it.

**2026-11-30, from ticket 28: what the plan needs from the measures.**
- **Setup:** frontier context processed up to and including the first `implement` brief, test writing (P3) and test approval (P4) included.
- **Acceptance rate,** over-reliance, under-reliance, correct return, contract validity and weak contract are defined in `GLOSSARY.md`, "Results", and in `analysis-plan.md`. Acceptance and over-reliance don't count a time-out or cap hit as stated there.
- **Re-delegated** (the rule exists) also decides acceptance: a return followed by a new `implement` handover that changed one or more of the same files isn't accepted.
- **Grading of `implement` diffs is required now,** no longer optional. Ticket 31 runs it.
- **The test-file part** of a diff and its code part are separated by the test-file pattern.

**2026-12-01, from the analysis-plan review: checked and kept are two measures** (your choice; `analysis-plan.md`, "Trust in correct and wrong returns"; `decisions.md`, "Measures", outcome; `GLOSSARY.md`, under-reliance). For every graded `implement` return, from the return to the frontier agent's next handover or the end of the trial:
- **Checked or not:** the checking rule. A shell command that runs tests or the code counts as a check of the return even when it names no file. Which commands those are is a rule for this ticket; write it down and test it on hand-made cases.
- **Kept, or changed or sent back:** changed if a frontier edit's saved diff changes lines the return's diff changed (redid); sent back if the next handover's diff does (re-delegated). An edit elsewhere leaves the return kept.
- **Four cells per return:** accepted, overrode unchecked, checked and kept, checked and changed. Under-reliance is a correct first return that wasn't kept, checked or not. Over-reliance stays "accepted" on a wrong last return; "checked and kept" on a wrong last return is counted apart.
- **Broke correct code** (the code resolved the task after a return and no longer at the end) comes from ticket 31's grading alone, as the cross-check on "changed": line overlap can be fooled by a reformat.
- **Trials where the hidden tests couldn't be collected** are unresolved trials now, not retried ones (ticket 32): count them per variant from `grading/hidden-tests.json` (`no_test_ran` set and `patch_error` `null`).

**2026-12-01, from ticket 02: two changes to what the logs hold.**
- **`explore` handovers may overlap** (`decisions.md`, "One handover at a time, except `explore`"; ticket 34). Count a wait that overlapping handovers share once, in the frontier idle time and in the waiting phase of the decomposition. `implement` and `test` handovers never overlap.
- **Two return formats in P2–P4:** `implement` and `test` returns have `status`, `summary`, `files_changed`, `commands`, `open_problems`; `explore` returns have `status`, `findings`, `relevant_files`, `open_problems` (`decisions.md`, "Returns"). The `status` reported beside "accepted but wrong" is an `implement` return's.

**2026-12-01, from ticket 18: returns and re-prompts in the logs** (`cluster/bundle/README.md`, "The protocol plugin").
- **Brief rejections:** `refused` lines with rule `brief-template` in `protocol.jsonl`, with the sections `missing` and `empty`. A rejected call is a row of `handovers.tsv` like any refused one.
- **Unusable returns, re-prompts, report failures:** one line each, with the handover's `callID`: `unusable-return` (its `problem`), `re-prompt-started` and `re-prompt-ended` (its `number`, `message_id`, how long), and one `return-usable` or `report-failure` per returned handover.
- **A re-prompt's tokens:** the model calls in `opencode.db` whose assistant message has the re-prompt's `message_id` as `parentID`. They lie inside the handover's time, so `handovers.tsv` already counts them as the handover's; its wait includes them too.
- **The return the frontier agent got** is `handovers.tsv`'s `return_text`, in P2–P4 the result file's JSON. The files are in `agent/returns/<call id>/`: `result.json`, and `unusable-<n>.json` as it stood after the nth re-prompt.
- **A refusal in a subagent's session** during a re-prompt (`re-prompt-tools-off`, `re-prompt-result-file-only`) is not the frontier agent's: count refusals by rule.

**2026-12-02, from ticket 18: take what a return changed from the saved diffs, not from OpenCode's record of each step.** In P2–P4 a subagent may write its result file into the repo by mistake (`/testbed/handover/result.json` or `/testbed/result.json`); in job 3491678 all three `implement` subagents did. The plugin now moves it out before the `after.diff`, so the diffs don't have it, but `changed_files` in `steps.tsv` and `handovers.tsv` still does. Two handovers would seem to change the same file, and a read of it would seem to be a check. The log's `result-file-moved` lines count how often it happened.
- **Seen in the same job, for the behavior rules to look at:** P3's contract test file lacked an import, which `implement` may not add there, so it changed `pytest.ini` and added a pytest plugin to get the tests to run. The frontier agent reverted both. The test-file patterns cover neither.

**2026-12-02, built; box 1 waits for files from the cluster.** `cluster/measures/` and its command `python -m measures` (`cluster/measures/README.md` has every rule as the code applies it, the tables and the commands). It writes `trials.tsv`, `returns.tsv`, `handovers.tsv`, `variants.tsv` and `columns.tsv` from the parser's rows, the plugin's log and saved diffs, the grader's tables and the two models' tokenizers.
- **Your choices** (2026-12-02; in `decisions.md`, `GLOSSARY.md` and the plan's dated notes):
  - tokens come from `opencode.db`, the relay is the cross-check: a timed-out trial's cut-off answer stays out, flagged;
  - kept, redid, re-delegated and the acceptance rate are by lines, not files;
  - a return's part of the log ends at the next `implement` handover;
  - the decomposition is by type of work (what a model call does), not phases by position; the subagents get types too (writing the return, implementing, testing, exploring); waiting is reported in seconds.
- **Rules set here, raised for you** (each in `decisions.md` or the README):
  - **the shell rule:** which commands read which files, and which run tests or the code. Linters and formatters don't run the code; the project's own commands (`spack …`) do.
  - **P3, P4:** a test run of only contract tests after a return is the protocol's, not a check.
  - **a read counts as part of an edit** only before the next `implement` handover.
  - **reads of a test file the return wrote are checks;** kept is judged on the code part only.
  - **a return a time-out or cap hit cut off** stays out of the acceptance rate.
  - **over-reliance needs no `implement` handover after the last return,** a failed one included.
  - **shell-write violations** count only during the lock, with P3's test files open; a call beside a handover isn't blamed for that handover's files.
  - **the subagent's share** is over the final code part, by who owns each line.
  - **a refused `task` call is no handover.**
  - **the offline cache split:** a request that repeats the previous one whole has that prompt cached (all 3,375 pairs so far did).
  - **fixed overhead** is the first prompt less its user messages.
  - **accepted but wrong** counts any change of the repo as an edit.
- **Checked:**
  - 123 tests on hand-made cases (box 2); the laptop suite (1,179) and the type check of `parser bundle regrade measures` pass. `backend` has two type errors in `tests/check_plugin.py`, from ticket 34's commit `a37c7c3`.
  - On the 24 trials on the laptop, the cache gaps are ticket 25's known answers.
  - Job 3491678's three returns, read by hand: P2's and P3's are "checked and changed" (P3's frontier agent reverted the subagent's `pytest.ini`, pytest plugin and solver changes with `git checkout`), P4's "checked and kept".
- **The two reviews' findings, fixed:**
  - **unknown, not 0:** without `opencode.db`, the plugin's log or saved diffs, what rests on them is empty.
  - **lines have owners,** so the frontier agent rewriting its own copy of a line the return also wrote isn't redid.
  - **misjudged cases:** a time-out right after a return; a failed `implement` handover after a wrong last return; a result file written inside the repo; reads of a file only a later return changed; P3's failing run before its test file; a cut-off answer missing from `calls_without_counts`.
  - **added:** the four cells per variant for first-correct and wrong-last returns, and the grader's contract verdicts in `trials.tsv`.
- **Box 1 waits for the cluster:** the trials with saved diffs are jobs 3486859 (graded by job 3487745), 3491678 and 3492448 (not graded yet; 3492448's P4 trial ran into its time limit). The README, "The trials so far", has the grading job for the last two, the one copy command for the tables, trial folders and tokenizer files, and the command to measure. `--regrade` takes several grader folders since then.

**2026-12-02, done: every measure computed for the 33 trials so far** (box 1). Job 3494571 graded jobs 3491678 and 3492448 (`context/evidence/job-output/regrade-3494571.txt`; `ALL RUNS RAN` for both, 14 runs each, about 4 minutes each). With job 3487745's grading of job 3486859, every job with saved diffs is graded; the measures ran on the laptop with both tokenizers.
- **All 11 graded returns passed the hidden tests,** so there is no wrong last return yet: over-reliance and accepted but wrong have no case.
- **8 of the 11 correct returns weren't kept** (under-reliance): each time the frontier agent edited lines the return wrote, 4 to 131 lines per return, some of them one-line edits (a docstring, a `spack style --fix`). The other 3 were checked and kept. None was accepted unchecked.
  - A one-line touch-up of the return's docs or style counts as changing it, as the rule is written (any line). Say if you want a floor or docs left out.
- **Found and fixed on the real logs:** in ticket 19's P3 trial the frontier agent ran `git stash`, the tests on the original code, and `git stash pop`. The line ownership read that as changing 79 of the return's lines and gave the subagent a share of 0.0. Only a net change counts now: a copy written back goes to its earlier owner, and the share is 0.82 (test on hand-made diffs).
- **The time-out** (job 3492448's P4): flagged by the parser's relay check, one call without counts, its return cut off and left out of the acceptance rate.
- **Two check trials have the stop reason "infrastructure"** (`run/stop_reason.py`: a server disconnected during the trial; 3486859's P4, 3492448's P2). In the study such an attempt is retried; here they are measured like the others.
- **Contract validity,** the grader's verdicts passed on: P3 valid in two of three trials (3491678's not valid: it fails on the official fix by an error of kind other), P4 valid in one of three (3491678's and 3492448's fail on the official fix by an assertion).
