# 10: Regrading leaves out the same folders as the plugin

**What to build:** Regrading's contract tests leave out test files in the same 10 folders as the plugin:
- Python's and pytest's caches: `__pycache__`, `.pytest_cache`;
- third-party installs: `site-packages`, `dist-packages`, `.tox`, `.nox`, `.venv`, `venv`, `.eggs`, `node_modules`.

How:
- **The list lives once in Python,** in `tasks/testfiles.py`, next to the test-file patterns and the matcher. A laptop test in `backend/tests/test_protocol_plugin.py` holds it to the plugin's `SKIPPED` (`protocol.js:78`).
- **`regrade/split.py`'s `is_cache`** uses that list instead of `backend/grading.py`'s `CACHE_FOLDERS`. Its docstring and `regrade/README.md` say so.
- **Grading inside a trial keeps `CACHE_FOLDERS`** (`backend/grading.py:76`). There it means the folders that running tests fills by itself, which are counted apart when the agents' test files are reverted. Grading runs in every trial.

**Why it matters:**
- An agent may make a virtual environment in the repo, for example with `python -m venv venv`. The packages installed into it bring their own test files, such as `venv/lib/python3.11/site-packages/numpy/tests/test_numeric.py`.
- If the repo doesn't git-ignore that folder, the saved diff holds those files, because the plugin saves every new file.
- Today the plugin doesn't count them as contract tests, but regrading would, and would run them as if the agents had written them.
- No trial in `trials/` has such a folder.

**Blocked by:** None (can start immediately). Ticket 03 changes `regrade/trial.py`, not `split.py`.

**Status:** done (2026-12-06)

- [x] A laptop test: from a saved diff with `venv/lib/python3.11/site-packages/pkg/tests/test_x.py` and `tests/test_contract.py`, only the second is a contract test.
- [x] The list test fails when the plugin's `SKIPPED` and the Python list differ (tried once by hand).
- [x] For every P3 and P4 trial in `trials/`, the plans `regrade/trial.py` makes are the same before and after. The comparison goes in this ticket's comments.
- [x] `uv run pytest` passes.
- [x] No cluster run: the next regrading, the pilot's, runs it.

**Read first:**

- `cluster/regrade/split.py`, `cluster/tasks/testfiles.py`
- `cluster/bundle/plugin/protocol.js`, lines 76–79 (`SKIPPED`) and 163–185 (which test files the diffs keep)
- `cluster/backend/grading.py`, lines 74–76 (`CACHE_FOLDERS`)

## Comments

**2026-12-05, from the architecture review** (your choice). The plugin leaves out 10 folders: the caches since ticket 28, and the third-party installs since your choice of 2026-11-30. Regrading borrowed grading's two caches, a list made for a different question. The two lists of what counts as a contract test now agree.

**2026-12-06, built.** `tasks/testfiles.py` holds the list as `SKIPPED_FOLDERS`; `test_regrading_leaves_out_the_folders_the_plugin_leaves_out` (`backend/tests/test_protocol_plugin.py`) holds it to the plugin's `SKIPPED` as a set. Tried once by hand: with `node_modules` taken out of the Python list, the test fails and names it. `regrade/split.py`'s `is_cache` is now `in_skipped_folder`, since a virtual environment is no cache, and it checks every part of the path, the file's own name too, as the plugin does (`p.split("/")`, `protocol.js:184`); before, it checked only the folders above the file. The two differ only for a test file named like one of the folders, such as `tests/venv`. `regrade/tests/repos.py`, which makes diffs the way the plugin does, leaves out the git-ignored test files in all 10 folders too, not only `__pycache__`. `backend/grading.py`'s `CACHE_FOLDERS` is unchanged.

The plans before and after, from `read_trial` on every trial folder in `trials/` (33, of them 8 P3 and P4): task, variant, reward, the diffs' base, each `implement` handover with how it ended and its `after.diff`, the final code, the problems, and the contract's handover, source, test part and sections, the diffs as SHA-256. All 33 are the same, byte for byte. None of the 415 saved diffs holds a file in one of the 10 folders.

| P3/P4 trial | variant | implement handovers | contract files | contract from | problems |
|---|---|---|---|---|---|
| cluster/checks/variants/3486859 …RcPJztA | p3 | 1 | 1 | first implement handover | 0 |
| cluster/checks/variants/3486859 …p4QXouW | p4 | 1 | 4 | first implement handover | 0 |
| cluster/checks/variants/3492448 …nbwYnAS | p3 | 1 | 1 | contract-tests-met | 0 |
| cluster/checks/variants/3492448 …nZSHQor | p4 | 1 | 3 | contract-tests-met | 0 |
| variants/3486021 …EYCoVzJ | p3 | 0 | none | | 1: no diffs-ready line |
| variants/3486021 …DAUpRTM | p4 | 0 | none | | 1: no diffs-ready line |
| variants/3491678 …9ybvFte | p3 | 1 | 1 | contract-tests-met | 0 |
| variants/3491678 …vDtbpsA | p4 | 1 | 3 | contract-tests-met | 0 |

1,378 laptop tests pass (2 new); the type check gives only check_plugin.py's two known diagnostics, besides the `tasks/` scripts' own (`build_table.py`, `check_test_files.py`, `select_tasks.py`, `starting_commits.py`), which this ticket doesn't touch. Fixed after the two reviews: `regrade/README.md` names the list instead of copying its 10 names, and `repos.py` says why it reads paths as latin1. Kept: `in_skipped_folder` in `split.py`, where the ticket puts its user, and the name `SKIPPED_FOLDERS`, the plugin's own. The spec review ran the old and the new `split_diff` on all 415 saved diffs (2,338 sections): none differed.
