# 11: The conda switch-on in a module of its own

**What to build:** The shell text that switches a task's conda environment on moves from `backend/enroot.py` (`CONDA_ACTIVATE`, line 85) into a small module of its own, `backend/conda.py`, in two parts:
- **Switching on:** read the environment's name from the image's `.bashrc` (`testbed` if none), run `conda activate`, and check `CONDA_DEFAULT_ENV`. It exits with 3 or 4 when it can't.
- **Printing the environment:** `env -0`, after the switch-on. Only the backend's start uses this, to see which variables `conda activate` set.

Who uses what:
- **The backend's start** (`enroot.py:352`) runs both parts, as today.
- **Regrading** (`regrade/boxes.py`) imports the first part as `EnrootBox.prelude`. Its own `CONDA_ON`, which cuts the `env -0` line out by its text, goes, and so does its import of `backend.enroot`.
- **The docs:** `backend/README.md` ("The conda environment") and `regrade/README.md` ("contract") name `backend/conda.py`.

**Why it matters:** today, if the `env -0` line were ever changed (say to `env --null`), regrading's text match would silently miss it. Nothing would break, but every contract run would print its whole environment into its output. Regrading also loads the backend's whole container module for one piece of text: the bundle copy, the limits, the model link and the watchdogs.

**Not in scope:**
- **Harbor stays in regrading's imports.** `regrade/runs.py` takes `check_test_output` from `backend/grading.py`, which imports `backend/trial_repo.py`, which imports Harbor's `ExecResult`. Regrading runs in the same environment as the backend, so that does no harm.
- **`activation_overlay` and `parse_environ` stay in `enroot.py`.** Only the backend's start uses them.
- **The oracle check's own copy** (`oracle/oracle-check.sh`) stays: it ran once and won't run again (`docs/adr/0005-grading-outside-a-trial-keeps-its-own-box.md`).

**Blocked by:** None (can start immediately). Ticket 04 waits for this one: it changes `backend/enroot.py` too, and its study check runs the backend's start after this ticket.

**Status:** done (2026-12-06)

- [x] A laptop test holds both texts to what they are before the move, byte for byte: the one the backend's start passes to `bash -c` (today's `CONDA_ACTIVATE`), and regrading's `EnrootBox.prelude` (today's `CONDA_ON`, which has no `env -0` line and no newline at the end). Write the test first, against today's code.
- [x] A laptop test imports `regrade.boxes` in a fresh Python and finds `backend.enroot` not loaded.
- [x] Outside the tests, only `backend/conda.py` has `conda shell.bash hook` or a line that is `env -0` (a grep). Comments, docstrings and log messages that name them may stay.
- [x] `uv run pytest` passes (`backend/tests/test_conda.py`, the regrading tests).
- [x] No cluster run of its own: both texts stay the same bytes (the first box). Ticket 04's study check runs the backend's start in real containers after this, and the pilot's regrading runs regrading's.

**Read first:**

- `cluster/backend/enroot.py`, lines 83–91 (`CONDA_ACTIVATE`) and 345–356 (the start)
- `cluster/regrade/boxes.py`, lines 23–35
- `cluster/regrade/runs.py`, `Box` (line 48) and line 157 (where the prelude goes)
- `cluster/backend/README.md`, "The conda environment"

## Comments

**2026-12-06, from the architecture review** (your choice). The review's candidate "one sealed-box module for grading outside a trial" was dropped (`docs/adr/0005-grading-outside-a-trial-keeps-its-own-box.md`): the oracle check won't run again, regrading's box already has two adapters, and the copies agree in value. This ticket is what was left of it.

**2026-12-06, done.** `backend/conda.py` has the two parts: `SWITCH_ON` (exits with 3 or 4) and `PRINT_ENVIRONMENT` (`env -0`), and `SWITCH_ON_AND_PRINT`, which the backend's start passes to `bash -c`. Regrading's `EnrootBox.prelude` is `SWITCH_ON`; `CONDA_ON` and its import of `backend.enroot` are gone. `backend/tests/test_conda.py` holds both texts to their bytes before the move, written out by hand; it passed against the old code first and passes now. It also imports `regrade.boxes` in a fresh Python and finds `backend.enroot` not loaded (it failed before the move). The grep finds `conda shell.bash hook` and `env -0` outside the tests only in `backend/conda.py`. `uv run pytest`: 1,249 passed. The type check has two errors in `backend/tests/check_plugin.py` (lines 762 and 767), which are on `main` already (7075fb0) and not this ticket's. From the review: regrading puts the switch-on into baseline runs too, not only contract runs (`regrade/runs.py`, `script`), and the docs say so now.

**2026-12-06, the cluster run this ticket counted on:** deepening/04's study check, job 3690386 (`ALL OK`), ran the backend's start in real containers with the switch-on from `conda.py`. No trial failed its start or its self-check, whose `conda` check holds the switched-on environment.
