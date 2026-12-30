# 15: Grading reverts the agents' test-file changes

**What to build:** Grading as `decisions.md` describes it, the same in every variant. When the agent stops, every process in the container is killed and the AI-agent files are put back. Every test file the agents changed is restored and every test file they added is deleted, using the pattern from ticket 1; the number of reverted files is logged. Then the hidden tests are copied in and `test.sh` runs. If the hidden test patch didn't apply, or pytest collected no tests, the trial is an infrastructure failure.

**Blocked by:** 01, 09 (Test-file pattern checked against the official patches; First B trial end to end, with Qwen standing in for GLM)

**Status:** done (2026-11-24)

- [x] In a constructed trial where the agent changes one test file and adds another, both are reverted and logged, and grading gives the same result as without them.
- [x] A constructed trial whose test patch can't apply is labelled an infrastructure failure.
- [x] The oracle tasks from ticket 4 still pass.

**Read first:**

- `decisions.md`: "One trial" step 10, "Stop reasons and retries"

## Comments

**2026-11-24, built; waiting for the cluster run.** Checked on the laptop: `uv run pytest` (197 tests) and the type check. `uv run tasks/check_test_files.py` gives output identical to `context/evidence/test-files.txt` after its matcher moved. The ticket is done once `backend/tests/check-grading.sh` ends with `ALL OK` (command in `cluster/backend/README.md`, "On the cluster, grading").

- **Where:**
  - `backend/grading.py`: the start record, the revert, and the check of `test.sh`'s output;
  - `backend/verifier.py`: the order of the steps;
  - `backend/enroot.py`: the start record, before the AI-agent files are hidden;
  - `tasks/testfiles.py`: the matcher, moved out of `check_test_files.py`, which now imports it. Ticket 01 said to use it or an exact copy.
  - The design is in `cluster/backend/README.md`, "Grading", and `decisions.md`, "One trial", step 10.
- **The agent's end** (step 8) is still done when Harbor copies the agent's logs out. The verifier now calls it again first. It runs only once, so this just makes sure nothing the agent left running can change the repo while it's graded.
- **The revert** compares the work tree with the starting commit through a fresh index made from that commit. A skip-worktree mark, `git add` or a commit of the agent's own can't hide a change. On the laptop, git applied only the last of `--no-skip-worktree --no-assume-unchanged` in one `update-index` call, and `git reset` kept the agent's mark, so each mark is cleared in its own call.
- **Choices beyond the ticket text:**
  - Test files that already differ from the starting commit at the start are left as they are. They're recorded before the AI-agent files are hidden, so an untracked AI-agent file in a test folder isn't deleted after it's put back.
  - Caches in test folders (`__pycache__`, `.pytest_cache`) are deleted but counted apart, so the logged count means test files.
  - A stale `.git/index.lock` from a git command killed at the agent's end is removed: it would stop `test.sh`'s own `git checkout`.
  - Paths go to the container in batches of 64 KB: Linux takes at most 128 KiB for the one string `bash -c` runs.
- **"pytest collected tests"** means at least one collected test, your decision (2026-11-24). A collection error or a conftest that doesn't load counts as none. Your point that the agents must then use the hidden tests' exact names is in ticket 02, with the 7 kept tasks it applies to.
- **`test.sh`'s output is read** because all 101 kept `test.sh` files share one form, `git apply … || patch --fuzz=5 … || true`: a patch that doesn't apply doesn't stop them. The oracle check's 440 runs all applied it with `git apply`. A patch `git apply` refused but `patch` applied whole counts as applied, since that is the task's own fallback. No trial has shown GNU patch's messages yet; the laptop tests use its message texts, because macOS has a different `patch`.
- **The infrastructure label** is an exception, `GradingDidNotRunError`, which Harbor records by name in `result.json`. Ticket 21 can retry it with `--retry-include`. It's raised for every way grading doesn't run: the AI-agent files can't be put back, the revert fails, the hidden test patch doesn't apply, or pytest runs no test. Until ticket 21, it's only that exception, not yet a stop-reason label.
- **The review** (a standards and a spec reviewer):
  - **The main finding:** `copier-2646` and `qcodes-8039` run pytest with xdist, which prints `16 workers [7 items]` and no `collected` line. Every trial on them would have been an infrastructure failure; now that count is read too.
  - A collection error in one file while other files' tests were collected now counts as no test too. pytest then runs none, so this follows your rule.
  - `test.sh`'s output reader is now tested on all 404 saved oracle outputs for the kept tasks. All 303 fix runs read as graded, and of the no-fix runs, exactly the 7 flagged tasks' read as not graded. Ticket 04's two tasks alone would never have shown the xdist case.
  - The rest were names, the glossary's terms, and duplicated filters. `decisions.md` had "9 kept tasks" where 7 is right.
- **Not shown by the cluster check:** a patch that applies only in part. That case is tested only on the laptop, with GNU patch's message texts.
- **The cluster check** (`check-grading.sh`, one CPU job, no model) runs four Harbor jobs:
  1. the oracle on ticket 04's tasks (box 3);
  2. a constructed agent that applies the official fix, then changes `delgan__loguru-1451`'s nearest tracked `conftest.py` and adds a new one, each with a fixture that makes every test fail. Our verifier must revert both, and the reward must be 1 as in job 1 (box 1);
  3. the same with Harbor's own verifier: reward 0, so the planted files matter;
  4. the fix, then `test.sh`'s copy of the patch made a link to `/dev/null`, so nothing applies: `GradingDidNotRunError` (box 2).

**2026-11-24, done: the cluster check ends with `ALL OK`.** CPU job 3454605 on cx04; the output is in `context/evidence/job-output/grading-3454605.txt`, the trial folders in `…/checks/grading/3454605/jobs/`. All four Harbor jobs ran in about a minute each, next to ticket 13's server jobs.

- **The oracle on ticket 04's tasks (box 3):** reward 1 for both, as in the oracle check. The starting commit was recorded with no test file differing from it, nothing was reverted, and the hidden tests ran: the patch applied by `git apply`, 24 and 224 tests collected.
- **A changed and an added test file (box 1):** the constructed agent applied loguru's official fix, then appended a raising fixture to `tests/conftest.py` and added a root `conftest.py` with another. Our verifier restored the first and deleted the second, exactly those two (`Reverted 2 test file(s) …: 1 restored, 1 deleted`), and the reward was 1, as in the oracle job.
- **The same without the revert** (Harbor's own verifier): reward 0, with the added conftest's fixture error in the test output. So the planted files would have changed the outcome. Only one fixture's error shows, as expected: each test stops at the first fixture that raises, and the root conftest's comes first.
- **A test patch that can't apply (box 2):** `GradingDidNotRunError` (`the hidden test patch didn't apply: error: No valid patches in input`), no reward. pytest still collected 20 tests, the hidden test file's old version. Without the check, the trial would have been graded quietly as a failure.
- **Nothing left** in RAM or running.
