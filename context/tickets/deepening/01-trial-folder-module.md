# 01: The trial-folder module

**What to build:** A new top-level package, `cluster/trial_folder/` (imported as `trial_folder`), that knows a trial folder's layout and how to read every file in it (`GLOSSARY.md`, "Trial folder"). Today 12 production modules in 3 packages spell out the folder's paths, and four readers each read it by rules of their own (comments below). Nothing moves onto it yet: tickets 02–05 do that.

- **One object per trial folder**, `TrialFolder(path)`. It opens nothing when made; it reads each file the first time it's asked for, and keeps it. A caller that only wants the reward never copies `opencode.db`.
- **The files as they lie, nothing built from them.** The parser's tables stay in the parser, the measures in `measures/`.
- **One rule per fact of `result.json`**, under its own name. Facts that answer different questions keep different names:
  - task: the name of `config.task.path`, else the last part of `task_name`;
  - variant: the file name of `config.agent.env.OPENCODE_CONFIG`, without `.json`;
  - reward: a number, or `None`;
  - graded: Harbor wrote rewards (`verifier_result.rewards` is there), as the stop reason asks it;
  - the error's type and message (`exception_info`);
  - the agent's start and end (`agent_execution`), the verifier's start, the agent's name (`config.agent.name`);
  - every other field production code reads today, each by a name.

  The whole dictionary stays reachable for the checks, but no production code digs in it any more.
- **`opencode.db`:** its sessions, messages and parts, as `parser/logs.py` reads them today (`Session`, `Message`, `Part`), opened from a copy with its `-wal` and `-shm` files.
- **The relay's files in `model-link/`:** the record (`requests.jsonl`), every line as written, and its chat requests that reached a server (today's `read_record`). Also the prompt store (`prompts.jsonl`, `pieces.jsonl`).
- **The plugin's files:** the plugin log (`agent/protocol.jsonl`), line by line, each line as written. Each call's saved diffs (`agent/diffs/<call id>/before.diff`, `after.diff`), as bytes, `None` for a call id that can't name a folder, as `parser/diffs.py` does. Its saved returns (`agent/returns/<call id>/`). Named event types come later, with the candidate "the plugin log as one contract between JS and Python".
- **The backend's and the study's records:** `grading/start.json`, `reverted.json`, `hidden-tests.json`, `limits.json`, `bundle.json`, `self-check.json`, `started.json`, `stop.json`.
- **One rule for missing and broken files, every file** (ticket 25's rule, "what a log doesn't say stays empty and is flagged"):
  - a missing file reads as "not there" (`None`), an empty one as empty;
  - a cut-off or unreadable line is skipped and counted, per file, so the caller can flag it;
  - a missing or cut-off `result.json` doesn't raise either. Each caller decides what "not there" means for it.
- **Finding trial folders**, one rule for every caller: every folder below a path whose `result.json` has a `trial_name` (Harbor's trial, not its job, and a trial that ended before its agent started counts too). The study's `interrupted/` attempts are left out unless asked for. A `result.json` that can't be read is reported, not silently skipped.
- **The file names as constants**, which the writers take in ticket 04.
- **The builder:**
  - `parser/tests/trial_folder.py` moves next to the module and is renamed `MadeFolder` ("a hand-made trial folder"; the module's class takes the name `TrialFolder`).
  - It learns to write the plugin log, saved diffs and returns, the `grading/` records, `limits.json`, `bundle.json`, `self-check.json`, `started.json` and `stop.json`.
  - The imports of its ten users follow. Regrading's own builder goes in ticket 03.

**Blocked by:** walking-skeleton-to-pilot/26 (Measures and behavior rules; done 2026-12-02)

**Status:** done (2026-12-06)

- [x] `trial_folder` gives every fact and file above. Its tests cover, for each file, missing, empty and cut-off, and the database read from a copy (the original `-wal` and `-shm` unchanged).
- [x] Each fact of `result.json` has a test, the task name in both forms.
- [x] Finding trial folders has tests for a study job (`trials/` found, `interrupted/` only when asked) and a `harbor run` job (the job's own `result.json` left out).
- [x] `MadeFolder` replaces the parser's builder. Its users' tests pass with only their imports changed.
- [x] Over the trials in `trials/` (the repo's copies, 24 trial folders), the module's task, variant and reward equal what `parser/tokens.py`, `parser/handovers.py` and `regrade/trial.py` give today. A one-off laptop comparison, its result in this ticket's comments.
- [x] `cluster/pyproject.toml` lists the module's tests; `uv run pytest` passes.

**Read first:**

- `GLOSSARY.md`: "Trial folder"
- `cluster/parser/logs.py`, `cluster/parser/README.md` (the token accounting's two rules)
- `cluster/regrade/trial.py`, `cluster/run/stop_reason.py`, `cluster/measures/load.py`: the readers 02–04 move onto the module
- The comments below

## Comments

**2026-12-02, from the architecture review** (your choices, one by one).
- **Why:** nothing owns the trial folder. `opencode.db` is spelled out in 11 production files, `result.json` in 19, `requests.jsonl` in 4.
  - The relay record is written as `"model-link"` (`backend/enroot.py:215`) plus `"requests.jsonl"` (`backend/model_link.py:63`) and read back as a third constant (`parser/logs.py:18`).
  - `measures/load.py` reads one trial through 8 modules in 4 packages: `result.json` three times, and the plugin log, the relay record and the prompt store twice each.
  - `run/stop_reason.py` and `run/ledger.py` parse the relay record 6 times per attempt.
- **The rules that differed:**
  - Task: the last part of `task_name` in `parser/tokens.py`, the name of `config.task.path` in `regrade/trial.py`. They are the same on all 24 trials here.
  - Reward: the raw value in `parser/tokens.py`, a float or `None` in `regrade/trial.py`. Harbor writes `0.0` or `1.0` every time.
  - Finding trial folders: five rules (`parser/__main__.py`, `regrade/grade.py`, `check_relay_record`, `check_frontier_output`, the checks' `glob("*/result.json")`). None leaves out `interrupted/`; only a comment in `run/ledger.py` says to point the parser at `trials/`.
- **What stays where it is, on purpose** (different questions, not the same one written twice):
  - the ledger's task and variant come from the study's queue: what it started, known even when no `result.json` was written;
  - the ledger's `seconds` comes from its own clock: the whole attempt, setup and grading included;
  - its "agent ran" also counts a model request in the record.
- **Not chosen:** reading everything at once, as `parser/logs.py` does. That copies the database for callers that only want the reward, which the stop reason (after every attempt) and regrading (hundreds of folders) are.
- **Where it lives:** its own package, not the parser: otherwise the backend would import the parser for file names.

**2026-12-06, built.** `cluster/trial_folder/`, imported as `trial_folder`. Its README has the layout, the rules and the tests. No production code uses it yet (02–05).
- **The module:** `TrialFolder(path)` gives the facts of `result.json` by name, every file of the ticket's list, and `broken(file)`, which says why a file that is there can't be read. `find_trial_folders(path)` gives `Found(folders, unreadable)`. The file names are constants (`RESULT`, `DATABASE`, `RECORD`, `PROTOCOL_LOG`, `DIFFS`, `RETURNS`, `LIMITS`, …).
- **The builder:** `MadeFolder` in `trial_folder/tests/made.py`. Besides what the parser's builder wrote, it writes the plugin's log (`log`), saved returns (`saved_return`), and any other file by its constant (`file`): the backend's and the study's records, or a broken file. The records' contents stay with each writer's tests (02–04). Its 11 users changed their import and the class name, and their docstrings now name the new file. Nothing else in them changed.
- **The comparison over the trials in `trials/`** (one-off, on the laptop): there are 33 trial folders now, the 24 of the ticket and 9 that ticket 26 copied to `trials/cluster/`. On all 33, the module's task, variant and reward are the same as `parser/tokens.py`'s, `parser/handovers.py`'s and `regrade/trial.py`'s. All three rules for finding trial folders find the same 33. Every other file the module reads also agrees with today's readers on all 33: `opencode.db`'s sessions, messages and parts, the chat requests and the record's unreadable lines, the plugin's log, the prompt store, the saved diffs and the backend's records.
- **Checks:** 94 tests of the module's own. The laptop suite passes. The type check passes, except for 2 errors in `backend/tests/check_plugin.py` (lines 762 and 767), which were there before this ticket.
- **Rules that differ from today's readers, raised for you:**
  - **A line of a JSON-lines file ends at a line break alone.** Today all three readers split with Python's `splitlines()`, which also splits at U+2028 and similar characters. The plugin's JSON (JavaScript's `JSON.stringify`) leaves those characters as they are, so regrading would drop such a line of the plugin's log as unreadable. None of the 33 trials has one.
  - **An empty JSON record and an `opencode.db` of 0 bytes read as broken, not as empty.** Both give `None`, and `broken()` says why. A JSON record has no empty form, and an empty file is one cut off before its first byte. An empty database is one with OpenCode's tables and no rows. One without the tables, as OpenCode leaves it when it dies before making them, can't be told apart from a broken one. The stop reason today calls it "opencode.db can't be read" too. Empty JSON-lines files, diffs and saved returns read as empty.
  - **A row of `opencode.db` whose data is cut off is skipped and counted,** a message as well as a part. Today one cut-off message makes the parser's session query fail for the whole database.
  - **A reward of `true` or `false` isn't a number.** Regrading takes `True` as 1.0 today. Harbor writes 0.0 or 1.0.
  - **Finding:** below a `result.json` that is a job's or can't be read, the folders Harbor mounts into the container (`agent/`, `user-agent/`, `verifier/`, `artifacts/`) aren't searched, since the agents can write anything there. A path that is the study's `interrupted/` itself is searched.
  - **`MadeFolder` writes `config.task.path`** by default, as Harbor does. `task_in_config = False` leaves it out, for the other form of the task name.
- **From the two reviews:** fixed the cut-off message row and a saved return found as a trial below a cut-off `result.json`, both confirmed on hand-made folders. Also fixed: the stale pointers to the old builder, the glossary's term ("folders", not "trials", for what is found), `interrupted/` when given itself, and names and repeated code in the tests. Kept: the code in `trial_folder/__init__.py`, unlike the other packages' empty one, so that callers import `trial_folder` as the ticket says.
