# Trial folder

One module that knows a trial folder's layout and reads every file in it (`GLOSSARY.md`, "Trial folder"; ticket deepening/01). The parser reads every trial folder through it (deepening/02), and so do the study job's stop reason and ledger, one `TrialFolder` per attempt (deepening/04). Every Python program that writes into a trial folder, the backend and the study, takes its file names from it (04); the protocol plugin is JavaScript and keeps its own, and a laptop test holds them against the module's (`backend/tests/test_protocol_plugin.py`). Regrading and the measures read every trial folder through it too, one `TrialFolder` per trial, and regrading's command finds the folders by its rule (deepening/03). The checks that run again (the plugin check, the trial checks and the frontier-output check) read every trial folder through it as well, and open none of its files themselves (deepening/05).

## The layout

| Path in the trial folder | Name | Written by | Read as |
|---|---|---|---|
| `result.json` | `RESULT` | Harbor | `result`, and its facts (below) |
| `trial.log` | `TRIAL_LOG` | Harbor, with the backend's lines in it | `trial_log`: its text |
| `verifier/` | `VERIFIER`; in it `REWARD_FILE`, `TEST_OUTPUT` | Harbor: what grading left in `/logs/verifier` (`reward.txt`, test.sh's output `test-stdout.txt`) | `verifier_files`: its files by name, as bytes |
| `agent/opencode/xdg-data/opencode/opencode.db` (with `-wal`, `-shm`) | `DATABASE`, `DATABASE_FILES` | OpenCode | `database`: its sessions, messages and parts (each with the time it was written) |
| `model-link/requests.jsonl` | `RECORD` | the relay (`backend/relay.py`) | `record`: every line as written; `chat_requests`: its chat requests the relay didn't refuse |
| `model-link/prompts.jsonl`, `pieces.jsonl` | `PROMPTS`, `PIECES` | the relay's prompt store | `prompts`, `pieces` |
| `agent/protocol.jsonl` | `PROTOCOL_LOG` | the protocol plugin | `protocol_log`: every line as written |
| `agent/diffs/<call id>/before.diff`, `after.diff` | `DIFFS` | the plugin | `saved_diff(call id, BEFORE or AFTER)` as bytes; `diff_calls` |
| `agent/returns/<call id>/` | `RETURNS` | the plugin | `saved_returns(call id)`: its files by name, as bytes |
| `grading/start.json`, `reverted.json`, `hidden-tests.json` | `GRADING_START`, `REVERTED`, `HIDDEN_TESTS` | the backend (`backend/grading.py`) | `grading_start`, `reverted`, `hidden_tests` |
| `limits.json`, `bundle.json`, `self-check.json` | `LIMITS`, `BUNDLE`, `SELF_CHECK` | the backend | `limits`, `bundle`, `self_check` |
| `started.json`, `stop.json` | `STARTED`, `STOP` | the study (`run/ledger.py`) | `started`, `stop` |
| `agent-files/` | `AGENT_FILES` | the backend (`backend/trial_repo.py`, the AI-agent files moved out of the repo while the agent runs) | not read here |
| `container.tar.gz` (`.part` while it's written) | `CONTAINER_ARCHIVE`, `CONTAINER_ARCHIVE_PART` | the backend, in the pilot only (`backend/archive.py`: the stopped container, saved before it's deleted) | not read here |
| `model-link/relay.log`, `forwarder.log` | `RELAY_LOG`, `FORWARDER_LOG` | the backend (`backend/model_link.py`) | not read here |

A call id that can't name a folder (anything but letters, digits, `_` and `-`) has nothing saved: the plugin saves nothing under it.

## Reading a trial folder

`TrialFolder(path)` opens nothing when made. It reads each file the first time it's asked for, and keeps it, so a caller that only wants the reward never copies `opencode.db`. It gives the files as they lie: the parser's tables stay in the parser, the measures in `measures/`.

**The facts of `result.json`**, one rule each, `None` when `result.json` doesn't say:

- `task`: the name of `config.task.path`, else the last part of `task_name`;
- `variant`: the file name of `config.agent.env.OPENCODE_CONFIG`, without `.json`;
- `reward`: a number, or `None`;
- `graded`: Harbor wrote rewards (`verifier_result.rewards` is there), whatever they are;
- `error`: the type and message of `exception_info`;
- `trial_started` (`started_at`), `agent_started`, `agent_ended` (`agent_execution`), `verifier_started` (`verifier.started_at`), as times;
- `agent_name` (`config.agent.name`), `trial_name`.

**Missing and broken files**, one rule for every file (ticket 25: what a log doesn't say stays empty and is flagged):

- A missing file reads as `None`. An empty JSON-lines file, diff, saved return or `trial.log` reads as empty.
- A line of a JSON-lines file that isn't a JSON object, such as one cut off when its writer was killed, is skipped, and its number is kept (`JsonLines.unreadable`). A line ends at a line break alone: the plugin's JSON keeps characters such as U+2028 as they are. A row of `opencode.db` whose data isn't a JSON object is skipped the same way, by its id (`Database.unreadable`).
- A JSON file that isn't one whole object (cut off, empty) reads as `None`, and so does an `opencode.db` that SQLite can't read: one without OpenCode's tables (a file of 0 bytes, say) or one cut off. `broken(file)` says why. An empty database, with its tables but no rows, reads as empty.
- No missing or broken file raises. Each caller decides what "not there" means for it.

`opencode.db` is read from a copy with its `-wal` and `-shm` files: opening the database itself may fold the WAL into it. A reader that asks the database something of its own (a check's SQLite integrity check, say) opens the same copy with `database_copy(path)`. The trial checks (`check_trial.py`, `check_b_trial.py`) ask it only for that integrity check (deepening/05).

## Finding trial folders

`find_trial_folders(path)` gives every folder below the path, the path itself included, whose `result.json` names its trial (`trial_name`): Harbor's trial's does, its job's doesn't. A trial that ended before its agent started counts too. A `result.json` that can't be read is reported in `unreadable`, since nobody can tell whether it was a trial's or a job's.

- **Nothing inside a trial folder is searched.** A saved return's `result.json` is the agent's, and may name a trial too.
- **Below a `result.json` that is a job's or can't be read, the agents' folders aren't searched either.** These are `agent/`, `user-agent/`, `verifier/` and `artifacts/` (`CONTAINER_LOGS`), which Harbor mounts into the container as `/logs/…`. A job's trial folders are never named so.
- **The study's interrupted attempts are left out** (`interrupted/` next to `trials/`), unless `interrupted=True` or the path is `interrupted/` itself.

## The plugin log's list

`plugin-log.json` lists every kind of line the protocol plugin writes to its log (`agent/protocol.jsonl`): what the line means, the fields it always carries and those it carries only sometimes (deepening/08). Every line also has `time`, when the plugin wrote it, and `event`, its kind. `bundle/README.md`, "Its log", names the kinds.

- **What holds it to the plugin:** the plugin's laptop tests (`bundle/tests/protocol.test.mjs`) check every line they make the plugin write: a kind the list has, all the fields that kind always carries, and no field it doesn't list. Once all of them have run, every kind and field the list names must have been written by one of them, so the list keeps nothing the plugin no longer writes.
- **What it is for:** the tests on both sides. `protocol_log` gives the lines as written, and doesn't check them against the list.
- **Why here:** the module that reads trial folders also says what the log in them holds, and both JavaScript and Python read JSON. Not in `bundle/plugin/`, which the bundle build copies whole into every trial.

## The plugin's names

The Python code that reads the plugin's log (regrading, the measures, the plugin check) takes these of the plugin's names from the module, not typed out (deepening/09). The lines stay plain dictionaries, whose other fields (`callID`, `rule`, …) the readers type out as the list names them.

- **The kinds:** `EVENT`, the field each line names its kind in, and one name for each kind of line Python reads, such as `HANDOVER_STARTED` and `REPORT_FAILURE`, all of them in `KINDS_READ`. The kind `diffs` is `DIFFS_LINE`, since `DIFFS` is the diffs' folder. `tests/test_plugin_log.py` checks that each is a kind of the list, and that `EVENT` is a field every line carries.
- **The rules a refusal names** in its `rule` field, each by its name (`EDIT_LOCK`, `BRIEF_TEMPLATE`, …), and all of them, in the plugin's order, in `REFUSAL_RULES`. `backend/tests/test_protocol_plugin.py` holds that to the plugin's `RULES`. `SEPARATE_SESSIONS` here is the rule; `bundle/variant_configs.py`'s is the option that turns it on.
- **The shell tool,** `SHELL` (`bash`): OpenCode's, whatever the shell, as `opencode.db` names its calls. `test_protocol_plugin.py` holds it to the plugin's `SHELL`.

`CALL_ID`, which call ids can name a folder, is a copy of the plugin's rule. The plugin doesn't export it, and exporting it would change the plugin.

## Tests

`uv run pytest` runs them, on hand-made trial folders: `tests/made.py` has `MadeFolder`, the builder every package's tests use. It writes `result.json`, `opencode.db` with OpenCode 1.19.5's tables, the relay's record and prompt store, and if given, the plugin's log (`log`), saved diffs and returns, and any other file (`file`): the backend's and the study's records, or a broken file.

Every line of the plugin's log a Python test writes is made by `log_line` in `tests/made.py`. It refuses a kind the list doesn't have and a field the kind doesn't carry. It doesn't ask for the fields the kind always carries: a test writes only what its reader needs. `MadeFolder.log` makes its lines with it, and `write()` passes each line through it again, so a line a test changed in the meantime is held to the list too. `MadeFolder.logged` gives the log's lines of a kind so far, those with the fields given if any, to read or change.

- `test_trial_folder.py`: each fact of `result.json`, the task name in both forms; each file whole, missing, empty and cut off, Harbor's `trial.log` and `verifier/` whole, missing and empty; `opencode.db` read from a copy (the original `-wal` and `-shm` unchanged), by the module and by a query on `database_copy`; and each file `MadeFolder` writes, read back.
- `test_plugin_log.py`: the list's kinds, each with its sentence and its fields once; each kind in `KINDS_READ` is one of the list's, each named once, and `EVENT` is a field every line carries; `log_line` refusing a kind or a field the list doesn't have (`result-file-moved` with `place`, which the plugin writes as `path`), and `MadeFolder`'s log made and written through it.
- `test_find_trial_folders.py`: a `harbor run` job (its own `result.json` left out) and a study job (`trials/` found, `interrupted/` only when asked).
