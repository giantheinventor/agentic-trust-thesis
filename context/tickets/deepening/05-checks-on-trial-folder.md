# 05: The plugin and trial checks read through the trial-folder module

**What to build:** The cluster checks that run again read trial folders through `trial_folder` (ticket 01):
- **`backend/tests/check_plugin.py`:** its `TrialLogs` and its `RETURNS` constant are deleted.
- **`check_trial.py`** reads through the module.
- **`check_b_trial.py`:** its own parse of the relay record goes.
- **`check_frontier_output.py`:** its own `DATA`, `DB_FILES` and database copy go.

`test_check_plugin.py` builds the folders it writes with `MadeFolder`. What each check checks stays as it is.

**Not moved** (your choice, 2026-12-02): `check_long_session.py`, `check_self_check.py` and `check_relay_record.py`. Their tickets are done and they won't run again. Moving them would cost one cluster run each to prove them (the long-session one runs five full-length B trials) for no new evidence. Their laptop tests (`test_long_session.py`, `test_frontier_output.py`) still catch a helper they import breaking.

**Blocked by:** 02

**Status:** done

- [x] The four checks open no trial folder's file themselves.
- [x] `uv run pytest` passes (`test_check_plugin.py`, `test_frontier_output.py`, `test_long_session.py`).
- [x] On the cluster, the plugin check (`backend/tests/check-plugin.sh`) and a trial check (`backend/tests/check-trial.sh`) pass with this ticket's code. They don't run for this ticket alone. The plugin check runs once, when 05, 07 and 09 are all done, before the pilot. The trial check runs with the next variants check (ticket 35's), or before the freeze at the latest. Ticket 09 has both (your choice, 2026-12-05). This ticket stays open until then. The plugin check passed in job 3722456 (2026-12-07), after the pilot; the trial check in ticket 35's variants check, job 3724122 (2026-12-07).

**Read first:**

- Ticket 01 and its comments
- `cluster/backend/README.md` ("On the cluster, the protocol plugin")

## Comments

**2026-12-07, built on the laptop; the two cluster checks are still to run, with ticket 09's.** The four checks find and read every trial folder through the trial-folder module, and open none of its files themselves.
- **The plugin check (`check_plugin.py`):**
  - `TrialLogs` and `RETURNS` are gone. Each check takes the run's `TrialFolder` and its variant. A run of this check has no `result.json`, so the variant is passed along.
  - Five small helpers over the module take `TrialLogs`'s place: `root_session`, `subagent_sessions`, `tool_parts`, `frontier_calls` and `logged`.
  - The saved diffs, the calls with diffs and the saved returns come from the module. So does the tool list: `tool_list.frontier_tools` takes a `TrialFolder`.
- **`check_trial.py`** finds its trial by the module's rule and reads it through one `TrialFolder`. The parser (through `parser/tables.py`'s new `tables_of`), the plugin's checks and the side readers all share it. Harbor's `TrialResult` is gone.
- **`check_b_trial.py`:** its own parse of the relay record goes. So does its own copy of `opencode.db` (its `DATA` and `DB_FILES`), which the ticket doesn't name but box 1 needs. `check_one_trial` finds the trial for both trial checks.
- **`check_frontier_output.py`:** its `DATA`, `DB_FILES` and database copy go. It reads `opencode.db` through the module and finds the trial by the module's rule.
- **The module gains** what the trial checks read that it didn't know yet, each with tests for whole, missing and empty:
  - Harbor's `trial.log` (`TRIAL_LOG`, `trial_log`);
  - what grading left in `verifier/` (`VERIFIER`, `verifier_files`, and the names `REWARD_FILE` and `TEST_OUTPUT`);
  - when the trial started (`trial_started`, from `started_at`).
- **The tests:**
  - `test_check_plugin.py` builds each run with `MadeFolder`: the plugin's log through `MadeFolder.log`, the saved returns through `saved_return`, the prompt store through `file`. Each test changes the folder before it is written and read.
  - `test_frontier_output.py` builds with `MadeFolder` too. Its own database had no message table, which the module reads.
  - `test_protocol_plugin.py` no longer holds the check's copy of the returns folder against the plugin: the check has none, and the module's is held there already.

**The comparisons** (one-off, on the laptop; before is HEAD 057533b, each run from a clean copy):
- **The trial checks, over the 33 trial folders in `trials/`.** These ran on copies, since `check_trial.py` writes the tool list into the trial folder:
  - `check_trial.py` and `check_b_trial.py` as far as the laptop gets (all but the scan for leftover processes), with a made-up wait log;
  - `check_frontier_output.py` on each job folder and each trial folder;
  - `tool_list` on each trial.
  - That is 157 runs and 2,620 CHECK lines, the same before and after, byte for byte, but two. The two are the long-session job folders, which hold 5 trials each: `check_frontier_output.py` fails them as before, and now also says it found 5 trial folders there. The three tool lists it rewrites are byte for byte the ones the cluster's check wrote.
- **The plugin check.** HEAD's test builder made six runs, one per variant. On these, every check of `check_plugin.py` gives the same 188 CHECK lines. The roots, the subagent sessions, the six `tools-<variant>.json` and P0's printed tool list are the same too. The new builder makes the same 157 files (`opencode.db` compared by its rows).
- **Box 1, tried by hand:** an audit hook watched every file opened during those runs. Every file of a trial folder was opened by `trial_folder/__init__.py` (5,683 opens), none by the checks. The checks still list OpenCode's data folder, for `opencode-data-folder`, and `check_trial.py` still writes `tools-<variant>.json` into the trial folder, as before.

**Checks:** 1,387 laptop tests pass (4 new), on exactly this commit's tree. The type check gives only `check_plugin.py`'s two known diagnostics.

**Raised for you: what changed beyond moving the reads.** None of it happens in `trials/`.
- **A file the module can't read now fails a check, where it crashed the check before.** Each was tried by hand on copies of a B trial:
  - a cut-off row of `opencode.db` fails `database-intact` in `check_b_trial.py` and `opencode-database` in `check_frontier_output.py`;
  - a cut-off line of the relay's record fails `relay-record`;
  - a cut-off `result.json` fails `one-trial`, which names it (Harbor's parser crashed on it before).
- **`check_frontier_output.py` fails on a subagent's cut-off row too.** The module can't say whose session a row was, as with your answer in 04. Before, it read only the frontier agent's rows, so a subagent's was ignored.
- **`check_frontier_output.py` finds the trial in a job folder by its `result.json`,** the module's rule; ticket 01 counted its old rule among the five. Before, it took the one folder with OpenCode's data folder in it.
  - So a trial whose Harbor run was killed before it wrote `result.json` is found only when its own folder is given.
  - In `check-b-trial.sh` and `check-trial.sh`, Harbor's run has ended by then.
- **A line of the plugin's log, and of the record and prompt store the tool list reads, ends at a line break alone,** the module's rule. Before, these lines were split as Python's `splitlines()` does.
- **Smaller ones:**
  - only folders in `agent/diffs/` count as stray diffs; before, any entry did;
  - the result-file scan reads each call's `before.diff` and `after.diff`; before, any `*.diff`. The plugin writes nothing else there.

**From the two reviews:**
- **Fixed:**
  - the verifier's file names, now the module's;
  - the flag texts for unreadable rows and lines, now written once (`unreadable_rows` next to `unreadable_lines` in `parser/tokens.py`, and `not_read`);
  - a misleading message when no trial was found in a job folder;
  - two names (`check_one_trial`, `written`) and a helper that only passed a value on;
  - two missing `# fmt: skip`;
  - two log lines copied by hand in the tests, which now go through `MadeFolder.log`;
  - "run folder", which the glossary avoids.
- **Kept:**
  - the variant passed alongside the `TrialFolder`: a run of the plugin check has no `result.json`, and a bundle of the two would be `TrialLogs` again;
  - `v = variant`, as `v = logs.variant` was;
  - `agent_info` read from the whole dictionary, which ticket 01 keeps reachable for the checks;
  - `verifier_files` reading as `saved_returns` does: a file it can't open raises, as there;
  - the test helpers that change `MadeFolder`'s lists. Ticket 08 reworks its log writer, and `test_check_plugin.py` still picks and changes log lines by their `"event"` key, which 08's grep will meet.

**2026-12-07, the plugin check on the cluster:** job 3722456 (cx19), run after the pilot (job 3719991) had ended, with the code of commit f82a4a9 (05, 07 and 09 built): `ALL OK`, the bundle copy and the plugin check both. Its 202 CHECK lines (192 PASS, 10 INFO, none failed) are those of job 3494182, the last plugin check before these tickets (ticket 34), word for word but for the times, the session ids, the stand-in model's port and the job's number. So reading through the trial-folder module (05), asking `variant_configs.py` (07) and taking the plugin's names from one place (09) change nothing the check sees. Its output: `context/evidence/job-output/plugin-check-3722456.txt`.

The trial check is still to run, with ticket 35's variants check or before the freeze at the latest; this ticket stays open until then.

**2026-12-07, the trial check on the cluster, in ticket 35's variants check:** job 3724122 (2026-12-07, cx12, against the study's server job 3719866 with `KEEP_SERVER=1`, on commit `a76b23a`'s code): `ALL OK`. Both servers answered, the six configs and the step cap passed, all six spack trials ran (`harbor run` exit 0), and `check_trial.py` and the parser passed on each: 356 CHECK lines PASS, 49 INFO, none failed. Its output: `context/evidence/job-output/variant-trials-3724122.txt`. With 09's check passed too, this ticket is done.
