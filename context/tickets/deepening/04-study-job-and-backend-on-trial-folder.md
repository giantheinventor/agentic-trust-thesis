# 04: The study job and the backend on the trial-folder module

**What to build:** The study job reads every attempt's folder through `trial_folder` (ticket 01), and every Python program that writes into a trial folder takes its file names from it.

- **Reading:**
  - `run/stop_reason.py` and `run/ledger.py` use one `TrialFolder` per attempt, each file read once. Today the relay record is parsed 6 times per attempt.
  - The ledger keeps its own answers where it asks its own question: the queue's task and variant, its own clock for `seconds`, and its "agent ran" (also a model request in the record). These are built on the module's reads.
- **`parser/ending.py` moves to `run/`.** Only `run/stop_reason.py` and `check_long_session.py` use it. Its database read goes through the module. `check_long_session.py`'s import follows; the check itself doesn't move (ticket 05).
- **`run/attempt.py`** keeps reading the relay record bit by bit while the trial runs, to notice a server going down. Reading a growing file is a different job, so it only takes the path from the module.
- **Writing:** the writers import the names from the module:
  - `backend/enroot.py` (`model-link/`);
  - `backend/model_link.py` (`requests.jsonl` and its logs);
  - `backend/relay.py` (`prompts.jsonl`, `pieces.jsonl`);
  - `backend/grading.py` (`grading/` and its three files);
  - `backend/bundle_copy.py` (`bundle.json`), `backend/watchdogs.py` (`limits.json`), `backend/self_check.py` (`self-check.json`);
  - `backend/trial_repo.py` (`agent-files/`);
  - `run/ledger.py` (`started.json`, `stop.json`).
- **The plugin's names:** the plugin is JS and keeps its own (`protocol.jsonl`, `diffs/`, `returns/`). A laptop test holds them against the module's.

**Blocked by:** 02, 11 (the conda switch-on moves out of `backend/enroot.py`; this ticket's study check runs it), walking-skeleton-to-pilot/36 (the ledger counts tokens by session; it changes `run/ledger.py` first)

**Status:** done (2026-12-06)

- [x] `run/` and `backend/` spell out no trial folder's file name outside the module: a grep finds none outside comments and tests.
- [x] The laptop test of the plugin's names fails when one side is renamed.
- [x] `stop_of` gives the same stop reason before and after for every trial in `trials/`. The comparison goes in this ticket's comments.
- [x] `uv run pytest` passes (`run/tests/test_stop_reason.py`, `test_ledger.py`, the backend's tests).
- [x] The study check passes on the cluster: `run/tests/check-study.sh`, one CPU job, no GPU, about 17 minutes (jobs 3487721, 3492451). The command goes to the user as a plain one-liner with that estimate.
- [x] `run/README.md` and `backend/README.md` name the module where they list a trial folder's files.

**Read first:**

- Ticket 01 and its comments
- `cluster/run/README.md`, `cluster/run/stop_reason.py`, `cluster/run/ledger.py`
- `cluster/backend/README.md` ("What it does in a trial")

## Comments

**2026-12-02, from the architecture review** (your choice).
- **Why this blocks the pilot:** this ticket changes code that runs in every trial. Done after the pilot, the main runs would use code the pilot never ran.
- **Why the study check is enough:** it runs the study's program in real containers through the real backend, with stand-in model servers. That covers every backend file name. The trial check, which runs a real trial against a model server, isn't needed here; it runs with ticket 05.

**2026-12-06, from the architecture review** (your choice). Ticket 11 moves the conda switch-on from `backend/enroot.py` into `backend/conda.py`, with the same bytes, and needs no cluster run of its own. This ticket's study check runs the backend's start in real containers, so it shows the switch-on still works there. That's why 11 comes first.

**2026-12-06, built on the laptop; the study check on the cluster is still to run.**
- **Reading:**
  - `stop_of` takes the attempt's `TrialFolder`, and `Ledger.end` takes the same one (`files`). `attempt.py` makes it when the attempt begins and reads it only after the trial has ended.
  - Each file is now read once per attempt. On the 33 trials in `trials/`, counted for the stop reason and the ledger's row together, every file is read at most once. At HEAD, the relay record was read up to 4 times, and `result.json` and `limits.json` twice each.
  - The ledger keeps its own answers: the queue's task and variant, its own clock for `seconds`, and "agent ran". "Agent ran" is now the module's agent start, or a model request in the record.
  - The ledger also reads `started.json` and `stop.json` through the module when it sweeps up and writes the table. `trials/` and `interrupted/` are the module's `TRIALS` and `INTERRUPTED`.
- **`run/ending.py`**, moved from the parser: `frontier_parts` takes the module's `Database`. `check_long_session.py` imports it from there and passes it the database. An unreadable database or row still raises there, as its query did.
- **`attempt.py`'s watch of the growing record** takes only `RECORD` from the module, as before.
- **The writers:**
  - The module gains `AGENT_FILES`, `RELAY_LOG` and `FORWARDER_LOG` (its README: "not read here").
  - Gone: `BUNDLE_FILE`, `LIMITS_FILE`, `SELF_CHECK_FILE`, `START_FILE`, `REVERTED_FILE`, `HIDDEN_TESTS_FILE`, `grading_dir`, `agent_files_dir`, `STARTED_FILE`, `STOP_FILE`, and the stop reason's `RESULT` and `read_json`. Their users take the module's names.
  - `record_start`, `revert_test_files` and `ModelLink` now take the trial folder rather than `grading/` or `model-link/`.
  - The relay's prompt store writes next to the record, under the module's names.
  - `bundle_copy.py`, `watchdogs.py` and `self_check.py` already took their record's path from the caller. They only lost their constants: `enroot.py` makes the paths from the module's names.
- **The grep:** in `run/*.py` and `backend/*.py`, the file names are left only in docstrings, comments and one column meaning. Two log texts in `enroot.py` take `AGENT_FILES`, with the same bytes.
- **The plugin's names:** `test_the_plugin_s_file_names_are_the_trial_folder_module_s` holds the plugin's `DEFAULT_LOG`, `DIFFS` and `returns.RETURNS` against `PROTOCOL_LOG`, `DIFFS` and `RETURNS`. It does so through Harbor's mount of the trial folder's `agent/` at `/logs/agent`. The diffs-folder line moved there from the diff-names test.
  - It failed on six copies, each with one name renamed: the plugin's three and the module's three. An unchanged copy passed. The copies were in the scratchpad.
  - Like the file's other tests, it is skipped where Node is missing.
- **Writers and readers agree:** two new tests write through the writer and read back through the module, `grading/`'s records (`test_grading.py`) and the relay's record and prompt store (`test_model_link.py`). The second fails on a copy where the module moves the prompt store away from the record.
- **The comparison** over the 33 trials in `trials/` (one-off, on the laptop, HEAD's code against this ticket's):
  - `stop_of` gives the same reason and detail for all 33: 26 finished (own end), 2 finished (empty answer), 2 cap hit (output cap), 2 infrastructure (server down: one qwen, one glm) and 1 time-out.
  - The ledger's tokens, "agent ran" and failed limit checks are also the same for all 33.
- **Checks:**
  - 1,360 laptop tests pass. Four tests are new, and one analysis test went with ticket 27's commit.
  - The type check, now with `run/` in its list, gives only `check_plugin.py`'s two known diagnostics.
  - Every check whose import changed imports on the laptop.
- **Also changed, outside `run/` and `backend/`:**
  - `measures/load.py`: `stop_of(files)`, and `hidden-tests.json`'s path from the module. Ticket 03 reads it through the module.
  - The imports of the cluster checks `check_bundle_copy`, `check_self_check`, `check_limits`, `check_grading_job`, `check_oracle_job`, `check_trial_repo` and `check_study`. None of them checks anything different. Of these, only the study check runs again, for this ticket.
- **`run/README.md`'s study check command** now runs from `~/agentic-trust`. Before, it ran from the ticket-21 branch's folder, which job 3492451 already didn't use.

**Raised for you: one rule changed.** A row of `opencode.db` that can't be read now makes the attempt an infrastructure failure, whoever's session it was. The detail is "opencode.db can't be read: unreadable rows …".
- Before, only a row in the frontier agent's session did; a subagent's was ignored. On a hand-made folder at HEAD, a subagent's cut-off row gave `finished: own end`.
- The module leaves such a row out and can't say whose session it was. The frontier agent's last answer may be in it, and that decides how the run ended.
- As before, the database is read only for a trial that Harbor recorded no error for. A time-out with such a row stays a time-out.
- None of the 33 trials has such a row, and SQLite writes a row whole, so it would take a damaged file.
- The other way is to ignore such rows, as the parser does, and flag them there. A row cut from the frontier agent's last answer could then hide an output cap.
- The rule is in `run/README.md`'s stop-reason table.

**From the two reviews:**
- **Fixed:**
  - the glossary's avoided "trial dir" in the new names;
  - the `TrialFolder`'s names (`files`, as in `measures/load.py`);
  - the long-session check, which skipped a cut-off row silently;
  - the prompt store, which had no test that ties it to the module;
  - a README sentence that said more than the module does;
  - the duplicated detail line.
- **Kept:**
  - `Ledger.end`'s `files` is optional. The sweep and the tests have read nothing before.
  - The stop reason asks whether `opencode.db` is there without reading it, so that a time-out's database isn't copied.

**2026-12-06, the study check on the cluster: job 3690386 (cx22, 16 minutes), `ALL OK`.** It ran from `~/agentic-trust` after the rsync of this ticket's code. Output: `context/evidence/job-output/study-check-3690386.txt`.
- **Every part passed:**
  - the outage: 5 attempts stopped when the server went down, then retried; all 17 attempts have one stop reason and one row each;
  - the job's memory guard;
  - a cap hit;
  - `/dev/shm` nearly full;
  - the restart window;
  - the job's end.
- **The ledger read each attempt through the module:**
  - the 5 interrupted attempts kept their tokens (110 each) and their logs;
  - the rows match the folders in every part.
- **The backend's start ran in real containers,** with the conda switch-on from `backend/conda.py` (deepening/11). No trial failed its start or its self-check.

**2026-12-06, your answer on the rule raised above:** kept. A row of `opencode.db` that can't be read makes the attempt an infrastructure failure, whoever's session it was. `decisions.md` ("Stop reasons and retries") and `run/README.md` say so.
