# Grading saved diffs and contract tests

After the trials, on a CPU node (ticket 31): every saved `implement` diff is graded with the hidden tests, and in P3 and P4 the contract tests run on the original code, the official fix, each return's code and the final code. The rules are `context/analysis-plan.md`, "Trust in correct and wrong returns" and "Contract tests"; what is measured, `context/decisions.md`, "Measures". No model and no GPU: each run is a fresh container from the task image.

## What it grades

`trial.py` reads each trial folder through the trial-folder module (`trial_folder/README.md`) and opens no file itself: the task, variant and reward of `result.json`, the plugin's log (`agent/protocol.jsonl`) and its saved diffs (`bundle/README.md`, "The protocol plugin", and `parser/README.md`, "Saved diffs"). A line of the log that was cut off is left out and named in the trial's problems, since a call it logged would be missing; so is a log that is there but can't be read. It picks the log's lines by the module's names for their kinds (`trial_folder/README.md`, "The plugin's names"). The handovers it grades are those of the role that contract tests first holds back, `implement`: `bundle/variant_configs.py`'s `TESTS_FIRST_FOR`, which a laptop test holds to the plugin's (deepening/09). From the log and the diffs, the versions of the trial's code (`tables.py`):

| Version | Code | Hidden tests | Contract tests |
|---|---|---|---|
| `original` | the image's own | | P3, P4 |
| `official` | the official fix (`solution/solve.sh`, as Harbor's oracle agent runs it) | | P3, P4 |
| `implement-1`, `implement-2`, … | the code part of each `implement` handover's `after.diff`, failed handovers included (column `ended`) | every variant | P3, P4 |
| `final` | the code part of the last saved `after.diff` | P3, P4 | P3, P4 |

- **A diff's code part** is every file in it but the test files (`split.py`), as grading leaves the change once it has reverted the test files (`backend/README.md`, "Grading"). A diff holds the whole change so far, against the repo as the plugin found it, so it applies on its own to a fresh container from the image with `git apply`.
- **The contract** is the test files in the `before.diff` of the first `implement` handover: the one the plugin logged as `contract-tests-met` (ticket 30), or in older trials the first `implement` handover that started. Left out are the test files in Python's and pytest's caches and in third-party installs an agent may make in the repo, whose packages bring their own tests: any path through one of the folders where the plugin counts no contract test, `tasks/testfiles.py`'s `SKIPPED_FOLDERS`, which a laptop test holds to the plugin's `SKIPPED` (`bundle/README.md`, "The protocol plugin", lists them).
- **The contract's test modules,** which pytest is given, are its added or changed `.py` files but `conftest.py` and `__init__.py`. Its other files (a `conftest.py`, data) are put in place but not given. A contract without test modules has no tests.
- **Tests that already fail in the image** with the original test file don't count in any version. The `baseline` run finds them: pytest on the original versions of the test modules the contract changed, with nothing put in. The old tests of such a file that pass in the image count like the agent's own (your choice, 2026-12-01): the implement subagent can't change test files in P3 or P4, so an old test that contradicts the task makes the contract unpassable. `contract-tests.tsv` marks them (`pre_existing`).

## How a run goes

`runs.py`. Each run is a fresh container (`boxes.py`): `enroot create` from `images/<task>.sqsh` in node RAM, `enroot start` sealed with `enroot/sandbox.conf`, as the oracle check makes them (`oracle/README.md`). In it:

- **hidden:** the code part with `git apply`, then `/tests` copied in and `test.sh` run, as Harbor's verifier does. Its reward is the result: `passed` or `failed`. A hidden test patch that didn't apply is `not run`; one that applied with no test run (a collection error, say a name the hidden tests import is missing) keeps its reward, as the verifier does since ticket 32 (`backend/grading.py`, `check_test_output`).
- **contract:** the code, then the contract's test files with `git apply`, then pytest on the contract's test modules: the options of `test.sh`'s own pytest line without its files (all 101 kept tasks have `pytest --no-header -rA --tb=line --color=no -p no:cacheprovider <files> -v`; after the files only flags that take no value are accepted, anything else is refused rather than guessed at), the task's conda environment on as the backend switches it on (`backend/conda.py`, without printing the environment), `--continue-on-collection-errors` (so that a module that doesn't import doesn't stop the others' tests), and a plugin of ours, `report_plugin/at_contract_report.py`, which records each test's result and the exception it failed with. A contract `conftest.py` that fails to load before the session (pytest then stops at once) is recorded as one failing entry, the `conftest.py`.
- **baseline:** as contract, with nothing put in.

**Why a test failed** (`verdicts.py`), from the exception pytest caught:

- **assertion:** an `AssertionError` (`assert`, unittest's asserts, `pytest.approx`), or pytest's `Failed` (`pytest.fail`, `pytest.raises` that saw nothing raised);
- **missing-name:** an `ImportError` (`ModuleNotFoundError` included), an `AttributeError` but on `None`, or a `TypeError` about the arguments a call was given, raised in a test file itself (the test-file pattern, `conftest.py` included), where the test names what the code lacks; and the module or object that lacks the name is the repo's own, not a library's (the plugin finds the module's file; an `AttributeError`'s object only from Python 3.10 on, before which it counts). pytest wraps a test module's `ImportError` in its own errors; the plugin records the `ImportError`;
- **other:** everything else, a hang included.

A version that failed is named by its worst failure: `assertion` if any, else `other` if any, else `missing-name`.

**The verdicts,** in the plan's order: (1) no counted test fails on the original code, or there is none: not valid; (2) all pass on the official fix, or on the trial's own code (after an `implement` return, or the final code) where its hidden tests passed: valid; (3) otherwise, failing on the official fix only for missing names or signatures: can't be judged; for anything else, an assertion or other, not valid (your choice, 2026-12-01: the plan's exception is for names only). `validity_official_only` is the stricter verdict from the official fix alone. A run the verdict needs that didn't run whole, the baseline included, makes it "not graded". After each `implement` return, the contract is **weak** if it passes while the hidden tests fail, **strict** if it fails while they pass.

A run that timed out before its tests started (`solve.sh` or `git apply` hanging) didn't run; one that timed out during its tests counts its hang as a failure of kind other.

**Runs are shared and kept.** A run is named by its kind, task and a hash of what it puts in, so versions with the same code share one run. Its record, `runs/<task>/<run>/result.json`, holds the outcome, the time, and each test's message; next to it are pytest's or `test.sh`'s output, git's, and the plugin's lines. A run whose record is there isn't run again, unless its container couldn't be made or the kernel killed a process for lack of memory meanwhile (marked as the oracle check marks them): so resubmitting with the same output folder goes on where a job stopped. Each run may take 3000 s, the tasks' own test limit.

**Memory,** as the oracle check counts it: each run reserves its image's size plus the memory its task declares, and starts only while the reservations fit into `--mem` less 4 GB; at most `--workers` (8) at once.

## The tables

In the output folder; every column is explained in `columns.tsv`:

| File | One row per |
|---|---|
| `trials.tsv` | trial: its returns (how many passed the hidden tests, the first correct return), the final code against the trial's own reward, the contract, its validity with the reason, the versions it was weak or strict on, and what is missing |
| `trials/<trial>/versions.tsv` | version of the trial's code: the hidden tests, the contract tests with the counts by kind of failure, weak or strict, and the two runs' folders |
| `trials/<trial>/contract-tests.tsv` | contract test and version: outcome, kind of failure, exception, whether it was in the image already, whether it counts |

Their texts come from fixed lists, or are git's and `test.sh`'s messages about the hidden test patch; no times, paths or test messages. So the same trial graded twice gives the same tables unless a test's own result changed. `final_agrees` says where the final code's hidden tests disagree with the trial's own grading, and `base_is_start_commit` whether the diffs' base was the starting commit alone (ticket 19: either way, they apply to the image as the trial began).

## Running it

On the cluster, one CPU job per batch of trials, given the folder with the trial folders below it and an output folder (`regrade.sh`; the images, task folders and venv from `setup/` must be there). A batch of 30 pilot trials is about 30 to 50 runs. For the pilot, with its Harbor job folder in place of `JOB` (the check below gives the times to expect):

```
sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 8 --mem=64G --time=08:00:00 -J regrade -o ~/job-output/regrade-%j.txt --wrap "bash ~/agentic-trust/regrade/regrade.sh /sc/projects/sci-group/swe-bench/agentic-trust/jobs/JOB /sc/projects/sci-group/swe-bench/agentic-trust/regrade/JOB"
```

It prints one line per run and per trial and ends with `ALL RUNS RAN`, or `PROBLEM` with each trial's problems: a run that didn't run (with why), or what a trial's logs lack. Submitted again with the same output folder, it runs only what isn't done.

**Which trial folders it grades:** those the trial-folder module finds below the folder given (`trial_folder/README.md`, "Finding trial folders"), as the parser and the measures find them. Of a study job, that is each trial's attempt that counts (`trials/`): the interrupted attempts (`interrupted/`) are left out. A `result.json` that can't be read is printed at the start, since it may be a trial's, and the command then ends with `PROBLEM`.

## Checks

**On the laptop** (`uv run pytest regrade`): the diff splitter on diffs made the way the plugin makes them (`test_split.py`: the two parts each apply on their own; quoted and binary paths, deletions, caches, a virtual environment's tests and git-ignored test files); the trial reader on hand-made trial folders (`test_trial_reader.py`); the failure kinds and the verdicts (`test_verdicts.py`); and the grader end to end (`test_end_to_end.py`) on a made-up task (`tests/fake_task.py`: a small repo, a `test.sh` of the real ones' form, an official fix), with real git and real pytest, the plugin included, in a stand-in container on the laptop: a good contract added to an old test file with an old test that already fails in the image, an empty one, a wrong one, one whose names the official fix lacks, the same with the trial's own correct code having both names, a weak one, one whose `conftest.py` imports the new name, two modules of which one doesn't import and the other asserts wrongly, one that imports a library the image lacks, and a P0 trial with a failed handover. Each is graded twice into two folders, and the tables must be the same.

The tests' trial folders are made with the trial-folder module's builder (`trial_folder/tests/made.py`). `tests/calls.py` puts into them what the plugin logs and saves for a handover, an edit or a refusal.

**On the cluster** (`tests/check-regrade.sh`): ticket 19's six spack trials (job 3486859, B and P0–P4, all reward 1.0; P3's contract a new test file, P4's in four changed ones, both from before the `contract-tests-met` line) graded twice, each time from scratch, then `tests/check_regrade.py`: the pytest line of every kept task's `test.sh` reads as the contract runs need it; every run ran; every `implement` handover graded; the final code's hidden tests agree with the trial's reward in P3 and P4; both contracts judged; the two gradings' tables the same. Each grading must end with `ALL RUNS RAN` and no container left in node RAM. Copy the `cluster/` folder over first (laptop Terminal: `at-push`). Then in the cluster session:

```
sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 8 --mem=64G --time=02:00:00 -J regrade-check -o ~/job-output/regrade-check-%j.txt --wrap "bash ~/agentic-trust/regrade/tests/check-regrade.sh"
```

How long: about 16 runs per grading, and the job grades twice. A hidden-test run is about 25 s (3 s to unpack the image, 14 s of hidden tests on the official fix in the oracle check, `tasks/task-list.tsv`); P4's contract runs four of spack's test files, which may take a few minutes each. Five runs fit at once into 64 GB. So about 15 to 30 minutes in all; each run may take 3000 s at most, and the job's limit is 2 hours. It ends with `=== SUMMARY` and `ALL OK`. The tables go to `…/checks/regrade/<job id>/first/` and `second/`.

**Result** (job 3487745, 2026-12-01, `ALL OK`): 16 runs per grading, all ran (491 s and 479 s of runs, 74 s the longest), the 14 tables the same in both gradings, the pytest line of all 101 kept tasks read. Every return passed the hidden tests; the final code agreed with the trial's reward in P3 and P4. P3's contract (12 tests) and P4's (162) are both valid through the trial's own correct code, and both not valid from the official fix alone: the official fix fails 8 of P3's tests (an assertion among them) and 3 of P4's (other among them). The first run (job 3487741) stopped every contract run, because the grader refused the `-v` after `test.sh`'s files.
