# 03: Regrading and the measures read through the trial-folder module

**What to build:** Regrading's and the measures' own reads of a trial folder go through `trial_folder` (ticket 01).

- **`regrade/trial.py`:**
  - `task_of`, `reward_of` and `read_lines` are deleted. `read_trial` takes the task, variant, reward, the plugin log and the saved diffs from the module.
  - What it computes from them (which `implement` handovers, the contract, the final code) stays.
- **`regrade/grade.py`** finds trial folders with the module's rule.
- **`regrade/tests/trials.py` is deleted:** regrading's tests build their folders with `MadeFolder`.
- **`measures/load.py`** opens one `TrialFolder` per trial and passes it on wherever the callee takes one. Its other reads come from the module: `grading/hidden-tests.json`, the prompt store, the plugin log (read twice today), and `result.json` (three times). Whether `stop_of` takes the object is ticket 04's.

**Blocked by:** 02

**Status:** done (2026-12-06)

- [x] `regrade/trial.py` opens no file itself.
- [x] `read_trial` gives the same plan before and after for every P3 and P4 trial in `trials/`: the `implement` handovers, the contract, the final code, the problems. The comparison goes in this ticket's comments.
- [x] `python -m measures` over `trials/`, with the same arguments before and after, writes the same tables.
- [x] `regrade/tests/trials.py` is gone; `uv run pytest` passes, `regrade/tests/test_end_to_end.py` included.
- [x] `regrade/README.md` and `measures/README.md` name the module where they describe reading a trial.

**Read first:**

- Ticket 01 and its comments
- `cluster/regrade/README.md` ("What it grades"), `cluster/measures/load.py`

## Comments

**2026-12-06, built.** Regrading and the measures read every trial folder through the module, and open none of its files themselves.
- **Regrading's reader:** `read_trial` takes the module's `TrialFolder` and asks it for the task, variant and reward, the plugin's log and the saved diffs. `task_of`, `variant_of`, `reward_of` and `read_lines` are gone. `grade()` still takes the folders' paths and reads each through a `TrialFolder` of its own, as the parser's and the measures' commands do.
- **Finding:** `find_trials` is gone from `regrade/grade.py`. Its two callers, the command (`regrade/__main__.py`) and the cluster check (`check_regrade.py`), ask the module's `find_trial_folders`. The ticket names `grade.py`, which now finds nothing itself.
- **Regrading's tests:** `regrade/tests/trials.py` is gone, and the folders are made with `MadeFolder`. `regrade/tests/calls.py` puts into one what the plugin logs and saves for a handover, an edit or a refusal, through `MadeFolder.log` and `saved_diff`. It knows the plugin's lines, not the folder's layout, so ticket 08's line-maker under `MadeFolder.log` covers it.
- **The measures:** `load_trial` opens one `TrialFolder` and passes it to the parser, the stop reason and `read_trial`. The plugin's log and `grading/hidden-tests.json` come from the module. Counted over the 33 trials in `trials/`: before, 84 files were opened twice (`result.json` in all 33, the plugin's log in 12, `hidden-tests.json` in 10, and 29 saved diffs). Now none is.
- **The comparison** over the 33 trial folders in `trials/` (one-off, on the laptop; before is commit c53c070, after is 417b140 with this ticket, each run from a clean copy):
  - `read_trial` gives the same plan on all 33, the 8 P3 and P4 ones included: the task, variant and reward, every `implement` handover (its number, call id, how it ended, its `after.diff` by SHA-256), the contract (its handover, where it was read from, its test part and each file by SHA-256), the final code, and the problems. Of the 8, six have one `implement` handover, a contract and a final change, with no problem (two from before the `contract-tests-met` line, four with it). The two of job 3486021, from before ticket 19, have no saved diffs and that one problem.
  - `python -m measures` with the README's arguments writes the same 5 tables, byte for byte, and prints the same but for the output folder.
  - `python -m parser` writes the same 7 tables: two of its flag texts moved into helpers (below).
  - Regrading's old finder and the module's find the same 33 folders.
- **Checks:** 1,383 laptop tests pass (5 new), run on exactly this commit's tree. The type check gives only `check_plugin.py`'s two known diagnostics. Regrading's command was tried once on the laptop on a hand-made study job folder, as far as it gets without Enroot: the interrupted attempt and the job's own `result.json` were left out, and a cut-off `result.json` was printed and ended it with `PROBLEM`.
- **No cluster run:** the ticket asks for none. The pilot's regrading is the first on the cluster with this code; `regrade/tests/check-regrade.sh` wasn't run again.

**Raised for you: what changed beyond moving the reads.** None of it happens in `trials/`.
- **Which folders regrading's command grades,** by the module's rule:
  - The study's `interrupted/` attempts are left out. Before, each was graded like a trial.
  - Nothing inside a trial folder is searched. Before, a saved return whose `result.json` named a trial was graded as one.
  - A `result.json` that can't be read is printed at the start, and the command ends with `PROBLEM` and exit code 1. Before, it was skipped without a word. This is the parser's choice (it exits 1); the measures go on. If regrading should end with `ALL RUNS RAN` all the same, it's one line.
- **`read_trial`,** by the module's rules:
  - From ticket 01: a reward of `true` isn't a number, and a log line with U+2028 in it is kept.
  - New here: a variant config that doesn't end in `.json` keeps its ending (`p3.jsonc`; before `p3`). An empty `config.task.path` falls back to `task_name`. A `result.json` that can't be read gives an empty task and variant where it raised before; the finder keeps such a folder from both commands.
  - **A line of the plugin's log that was cut off** is still left out, and is now named in the trial's problems, so the command ends with `PROBLEM`. A lost `handover-started` or `diffs` line would otherwise drop a version or change the final code without a word. A log that is there but can't be read is a problem too.
- **Three new flags in the measures' `flags`:**
  - a `grading/hidden-tests.json` that can't be read (cut off, say): `collection_error` stays empty. Before, the command crashed on one;
  - a line of the plugin's log that was cut off, by its number. Before, it was left out without a flag;
  - a plugin log that is there but can't be read says so, instead of "no agent/protocol.jsonl". Before, the command crashed on one.
- **The parser:** `parser/tokens.py` has the two flag texts once, `not_read` (a file that isn't there, or is there but broken) and `unreadable_lines`. The parser's own flags, the measures' and regrading's problems use them.

**From the two reviews:**
- **Fixed:**
  - `grade()`'s docstring said each trial's files are let go, but the plan keeps the diffs it grades;
  - the flag text for unreadable lines written twice;
  - regrading silent about a cut-off log line that the measures flag;
  - a log that can't be opened reported as missing;
  - two parameters of a test helper that no test passed;
  - a line number in a test that nothing explained;
  - the new tests' cut-off line spelling `"event"`, which ticket 08's grep would have hit.
- **Kept:**
  - `grade()` takes paths and wraps each in a `TrialFolder` again, as the parser's and the measures' commands read each trial afresh;
  - `calls.py` as plain functions over a `MadeFolder`, as other packages' test helpers are.
