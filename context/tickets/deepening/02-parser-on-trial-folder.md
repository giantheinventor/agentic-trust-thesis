# 02: The parser reads through the trial-folder module

**What to build:** The parser reads every trial folder through `trial_folder` (ticket 01), and opens no file of one itself.

- **`Logs` and `read_logs` are deleted, with `parser/logs.py`.** The parser's functions take the `TrialFolder` object and ask it: `t.sessions`, `t.parts`, `t.reward`, `t.agent_started`, and so on.
  - `Logs` is used 73 times in 9 files (`activity.py`, `compactions.py`, `handovers.py`, `steps.py`, `tables.py`, `tokens.py`, `tool_calls.py`, `windows.py`, `work.py`), mostly as `logs.x` becoming `t.x`.
  - The places that dig in `result.json` take the module's facts instead.
- **The side readers** that open files a second time read through the module:
  - `prompts.requests_by_session` (the relay record and the prompt store);
  - `handovers.tool_parts` and `changed_files`;
  - the saved-diff read in `tool_calls.py`;
  - `diffs.saved_diff_bytes` and `saved_diffs`.
- **`parser/__main__.py`** finds trial folders with the module's rule (`trial_folders`, `trials_without_logs` go).
- **Imports follow wherever the deleted names were taken from `parser.logs`:** `DATA`, `RECORD`, `PROTOCOL_LOG`, `DB_FILES`, `database_copy`. That includes regrading, the measures, the study job and the checks; the next tickets change what those modules do.
- **`measures/load.py`** calls `trial_of`, `read_work` and `read_delegation` with the `TrialFolder` object. `measures/__main__.py` finds folders with the module.
- **Not here:** `parser/ending.py` stays until ticket 04, where it moves to `run/`.

**Blocked by:** 01

**Status:** done (2026-12-06)

- [x] `parser/logs.py` is gone, and no parser file opens a trial folder's file itself (a grep for the file names in `cluster/parser/` finds none outside comments).
- [x] `python -m parser trials/ OUT` writes the same tables, byte for byte, before and after (`trials/` is the repo's copies of real trials). The comparison goes in this ticket's comments.
- [x] `python -m measures` over `trials/`, with the same arguments before and after (`measures/README.md` has the laptop commands), writes the same tables.
- [x] `uv run pytest` passes. The parser's tests change only where they built `Logs` by hand.
- [x] `parser/README.md` names the module where it described `logs.py`.

**Read first:**

- Ticket 01 and its comments
- `cluster/parser/README.md`, `cluster/parser/tables.py`

## Comments

**2026-12-02, from the architecture review** (your choice). Keeping `Logs` as a go-between that the module fills would have left the 9 files unchanged. But every fact would then live in two containers, and every new fact would have to be added to both: `Logs` would pass things through and nothing more.

**2026-12-06, built.** `parser/logs.py` is gone. Every parser function takes the module's `TrialFolder` and asks it, mostly `logs.x` → `t.x`: `t.chat_requests`, `t.record`, `t.reward`, `t.task`, `t.variant`, `t.agent_started`, `t.error`. opencode.db comes through three small helpers in `tokens.py`: `database(t)` (empty without one), `parts_of(t, kind)` and `roots(t)`. `read_tables(path)` and `tokens.read_trial(path)` still take a path, so the tests that call them didn't change.
- **The side readers** read through the module: `prompts.requests_by_session(t)`, `handovers.tool_parts(t, …)` and `changed_files(t)`, and `diffs.saved_diffs(t, …)`. `saved_diff_bytes` and `variant_of` are gone from the parser.
- **The commands:** the parser and the measures find folders with `find_trial_folders`. A `result.json` that can't be read is printed with why. The parser then exits 1, the measures go on. Each trial is read through a fresh `TrialFolder` that is let go after its rows, so memory stays as it was: 104 MB peak over the 33 trials, against 106 MB at HEAD.
- **The comparison** over the 33 trials in `trials/` (one-off, on the laptop, before and after):
  - all 7 parser tables and all 5 measures tables are the same, byte for byte;
  - both commands print the same, but for the output folder;
  - on every trial, these are the same too: `stop_of`, the ledger's tokens and "agent ran", regrading's `read_trial` plan, `requests_by_session`, `tool_parts` and `changed_files`.
- **The grep:** in `cluster/parser/`, the file names are left only in docstrings, column meanings and flag texts, which name a file without opening it. `ending.py` still runs its own query on the database copy until ticket 04.
- **Checks:** 1,357 laptop tests pass (6 new). The type check gives only `check_plugin.py`'s two known diagnostics, now at lines 759 and 764.

**Raised for you: beyond moving imports.** The deleted names had no other home, so these changed.
- **The module:** a `Part` has the time it was written (`created_ms`). `changed_files` needs it for the edit lock's check. `database_copy` is now the module's. It takes the trial folder, not OpenCode's data folder, and the module reads the database through it too.
- **Two new flags in `flags`:**
  - an opencode.db that SQLite can't read: "… can't be read (OperationalError: no such table: session)". Before, the parser crashed on one;
  - a row of opencode.db whose data is cut off, left out by its id. Before, one crashed the parser too.
- **Finding:** what the module's rule changes. None of it happens in `trials/`.
  - **The study's `interrupted/` attempts are left out** of both commands.
  - **The measures now measure a trial that ended before its agent started,** as the parser already did. Its counts are empty. Its summary line crashed on those empty counts, and prints `?` now (a test).
- **`run/`:** `stop_reason.py` and `ledger.py` read the relay's requests as `TrialFolder(folder).chat_requests`, once per read as before. Ticket 04 makes it one `TrialFolder` per attempt.
- **Regrading:** `read_trial` takes the saved diffs from the module. `variant_of` moved next to its `task_of` and `reward_of`, so `result.json` is still read once. Ticket 03 deletes all three.
- **The measures:** `load_trial` opens one `TrialFolder` and reads the prompt store through it. The prompt store is on ticket 03's list, but the parser's path reader it used is gone.
- **The checks:**
  - `check_plugin.py`'s `TrialLogs` takes opencode.db from the module. Ticket 05 deletes `TrialLogs`, and the plugin check proves it then. Its saved diffs and prompt store are read through a fresh `TrialFolder` each time, as the old path reads were: `test_check_plugin.py` changes files after it builds `TrialLogs`.
  - `check_trial.py` and `check_step_caps.py` pass a `TrialFolder` to the side readers.
  - `check_long_session.py` finds folders by the module's rule, but skips a trial without opencode.db, as its old finder did. Otherwise `frontier_parts` would crash on it.
  - The path reader `lines(path)` moved, unchanged, from `parser/prompts.py` to `backend/tests/relay_prompts.py`. Its only users are the checks, one of which reads the record while a trial runs.
- **The parser's tests:** they changed beyond `Logs` only where a deleted name was taken:
  - `test_command.py`: the "no trial folder" message, which now names the rule;
  - `test_tokens.py`: the file names' import;
  - `test_handovers.py`: `changed_files` gets a `TrialFolder`.

**From the two reviews:**
- **Fixed:**
  - the measures crashing on a trial without logs;
  - every `TrialFolder` kept until the commands ended, about 4 MB per trial;
  - `check_long_session.py` taking a trial without logs;
  - regrading reading `result.json` twice;
  - `t` used again for counts next to the `TrialFolder` in `tokens.py`;
  - the printer of unreadable `result.json` written twice;
  - two README sentences that said more than the code does.
- **Kept, with the reasons above:**
  - a fresh `TrialFolder` per read in `run/` and the checks, until 04 and 05;
  - the checks' own `lines(path)`, which ends lines as `splitlines()` does, not at a line break alone like the module (05);
  - the helpers in `tokens.py`, not on the module's `Database`. They carry the parser's rule that a missing database reads as empty, and the module keeps `None`.
