# 31: Grade saved diffs and contract tests

**What to build:** A CPU job over finished trials that runs, in fresh containers from the task image:
- **every saved `implement` diff** with the hidden tests: was the return correct? `after.diff` is the whole change so far, so it applies on its own, and the test-file part is dropped, as in grading;
- **the contract tests** (P3 and P4) on the original code, on the official fix, on each `implement` return's code, and on the trial's final code (the last saved `after.diff`).

It writes one table per trial: for each return, hidden tests passed or failed; for the contract, the results per version and why a failing version fails (an assertion, a missing name or signature, or other).

**Blocked by:** 19, 30 (Plugin: handover diffs and failed handovers; Plugin: contract tests before the first implement handover)

**Status:** done (2026-12-01)

- [x] The same trial graded twice gives the same table.
- [x] On the hand-made cases below, the verdicts are right: a good contract, an empty one, a wrong one, one whose names the official fix lacks, a weak one.
- [x] A contract test that the official fix fails only for a missing name or signature isn't counted as wrong (`analysis-plan.md`, "Contract tests").
- [x] Tests that already fail in the image with the original test file don't count.
- [x] The commands to run it are plain one-liners the user starts (the cluster's terms allow no AI tool to allocate compute).

**Read first:**

- `analysis-plan.md`: "Trust in correct and wrong returns", "Contract tests"
- `decisions.md`: "Measures", "Protocol enforcement" ("Diffs")
- `cluster/backend/README.md`: grading; `cluster/oracle/README.md`: running the hidden tests on a fix

## Comments

**2026-11-30, from ticket 28.** The contract is the test files in the `before.diff` of the first `implement` handover that starts a session (the plugin logs which). The hidden tests take a median of 3 s on the official fix and at most 111 s (`cluster/tasks/task-list.tsv`, `oracle_test_s`), so there's no GPU time and little CPU time in it. Where the trial's own code passes the hidden tests, it is a correct solution too, with the trial's own names; see the plan for why this matters.

**2026-11-30, from ticket 19:** each diff is against the repo as the plugin found it when OpenCode started (the starting commit, plus anything already there that a diff would show). So apply a diff with `git apply` to the task image as the trial began, not to a bare checkout of the commit. The `diffs-ready` line in `protocol.jsonl` says whether the base is just the commit's tree (`base_is_start_commit`).

**2026-11-30, from ticket 30:** in P3 and P4 the plugin logs the first `implement` handover it let through as `contract-tests-met` in `protocol.jsonl`, with the test files it saw added or changed then (`changed_test_files`, read with the diffs' own git against the diffs' base; the handover's `before.diff` is taken just after, so a call of the same answer can differ between them).

**2026-12-01, built; waiting for the cluster run.** The grader is `cluster/regrade/` (its `README.md` has what it does, the tables and the commands). A CPU job over a folder of trials: each version of a trial's code gets its runs, each in a fresh sealed container from the task image, made as the oracle check makes them.
- **Versions:** each `implement` handover's `after.diff` (failed ones too, marked), with the hidden tests in every variant; in P3 and P4 also the original code and the official fix (contract tests only) and the final code, the last saved `after.diff` (both). A diff's code part is the diff without its test files, as grading leaves it.
- **Hidden tests:** `test.sh` as the verifier runs it; the reward is the result. A return whose code keeps the hidden tests from being collected keeps its reward 0, as ticket 32 has the verifier do for trials; a hidden test patch that didn't apply is "not run".
- **Contract tests:** the test files in the first `implement` handover's `before.diff` (`contract-tests-met`, or the first one that started in trials from before ticket 30), run with `test.sh`'s own pytest options on their test modules, the conda environment on, plus a pytest plugin of ours that records why each test failed: an assertion, a missing name or signature (an import, attribute or argument error raised in the test file itself), or other.
- **Your choices (2026-12-01):** a failure on the official fix that is neither (another exception, a hang) counts as not valid; old tests of an existing test file the contract changed count too, if they pass in the image. In `decisions.md`, "Measures", and `analysis-plan.md`, "Contract tests".
- **Tables:** `trials.tsv`, and per trial `versions.tsv` and `contract-tests.tsv`, with `columns.tsv`. No times, paths or messages in them; each run's record has those. Versions with the same code share one run, and a resubmitted job runs only what isn't done.
- **Checked on the laptop:** `uv run pytest` (790 tests, 69 of them the grader's) and the type check. End to end on a made-up task with real git and pytest: the five hand-made cases, plus the names-lacking contract once with the trial's own code having both names (valid through its own correct code, can't be judged from the official fix alone), an old test that already fails in the image, and a P0 trial; all graded twice, with the same tables.
- **The code review's findings, fixed:** a contract module that doesn't import no longer stops pytest from running the others (`--continue-on-collection-errors`; without it, a contract with an assertion failure in one module read "can't be judged"); a contract `conftest.py` that fails to load counts as a failing test instead of "not run"; a library the image lacks, or a name a library lacks, is "other", not a missing name; a baseline that didn't run whole leaves the verdict "not graded"; the trial's own correct code and weak/strict count returns only, as the plan says; a time-out before the tests is "not run". The first three have hand-made cases in the end-to-end test; the others are small changes without a test of their own.
- **Cluster check:** ticket 19's six spack trials (job 3486859) graded twice from scratch; every run must run, every `implement` handover be graded, the final code agree with the trial's reward, P3's and P4's contracts be judged, and both gradings' tables be the same (`cluster/regrade/README.md`, "Checks"). The last box waits for it.

**2026-12-01, first cluster run: failed, fixed** (job 3487741, cx02; `context/evidence/job-output/regrade-check-3487741.txt`). Every contract and baseline run stopped before it started: all 101 kept tasks' `test.sh` have `pytest --no-header -rA --tb=line --color=no -p no:cacheprovider <files> -v || true`, with a `-v` after the files, and the grader refused any word there (a code-review fix; the laptop's made-up `test.sh` had nothing after its files). It now accepts flags that take no value after the files, and the made-up `test.sh` has the real line. The rest held: the five hidden-test runs of the returns and the two of the final code ran (15 to 21 s each), every return passed, the final code agreed with the trial's reward in P3 and P4, P3's contract came from the first implement handover (no `contract-tests-met` line then), no container was left in RAM, and the two gradings' tables were the same.

**2026-12-01, done: the cluster check passes** (job 3487745, cx03; `context/evidence/job-output/regrade-check-3487745.txt`; `ALL OK`). Ticket 19's six spack trials graded twice from scratch, 16 runs each time, every one ran (491 s and 479 s of runs in all, 74 s the longest); the 14 tables are the same in both gradings; no container left in RAM; the pytest line of all 101 kept tasks reads.
- Every return of P0 to P4 passed the hidden tests, and in P3 and P4 the final code's hidden tests agree with the trial's reward.
- **P3** (a new test file, 12 tests): fails on the original code (11 of 12 fail, an assertion among them) and on the official fix (8 fail, an assertion among them), passes all 12 on the return's code, and 10 of 12 on the final code, whose hidden tests pass too. Valid through the trial's own correct code; from the official fix alone, not valid.
- **P4** (four changed spack test files, 162 tests, none already failing in the image): 17 fail on the original code and 3 on the official fix, none of them by an assertion but some of kind other, none on the return's or the final code. Valid through the trial's own code; from the official fix alone, not valid.
- So in both real contracts, the plan's rule that the trial's own correct code counts decided the verdict; the stricter reading from the official fix alone made both not valid. Which failures the official fix has is in each run's record (`…/checks/regrade/3487745/first/runs/spack__spack-52244/contract-*/result.json`).
