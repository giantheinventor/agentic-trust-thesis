# 32: A trial whose code stops the hidden tests from being collected counts as unresolved

**What to build:** A trial where the hidden test patch applied and pytest ran no test ends as finished and unresolved: it keeps the reward `test.sh` wrote, has no error in `result.json`, and isn't retried. Today the verifier raises `GradingDidNotRunError` for it, so the trial is an infrastructure failure, gets up to three attempts and then leaves its variant's comparisons. A hidden test patch that didn't apply, and a repo that couldn't be made ready for grading, stay infrastructure failures.

The rule and its reason are in `decisions.md`, "One trial", step 10 (your choice, 2026-12-01).

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-01)

- [x] The patch applied and pytest ran no test (a collection error, also in one file among others; a conftest that doesn't load; no test found; pytest missing): the trial ends without an error and with its reward.
- [x] The patch didn't apply: `GradingDidNotRunError`, as before, also when pytest ran no test as well.
- [x] `grading/hidden-tests.json` says that no test ran and why, so the number can be reported per variant.
- [x] On the oracle check's saved outputs: the 7 kept tasks' no-fix runs read as "ran no test", every one with reward 0, and all 303 fix runs read as before. If one of the 7 has another reward, stop and raise it.
- [x] The cluster's grading check has a case for it: the starting code of one of those 7 tasks, with no fix, ends with reward 0 and no error. The commands are plain one-liners the user starts, with a run-time estimate.
- [x] `cluster/backend/README.md` ("Grading") and the "to build" note in `decisions.md`, step 10, say what the code does then.

**Read first:**

- `decisions.md`: "One trial" (step 10), "Stop reasons and retries"
- `cluster/backend/README.md`: "Grading"
- Ticket 15, for the rule this replaces and how `test.sh`'s output is read

## Comments

**2026-12-01, from the analysis-plan review.** Why the old rule biased the results: a trial where the agents left out a name the hidden tests import failed because of the agents, but was discarded and run again. If a later attempt passed, the failure became a success; if none did, the task left the comparison instead of counting as unresolved. The discarded attempts' tokens didn't count either. The subagent likely misses or renames an interface more often than the frontier agent alone, so the delegating variants would have had more of these retries than B.

- **Not for this ticket:** a process killed for memory during grading can end pytest before it has collected anything, and would now count as unresolved. `limits.json` lists every process killed (`events`). How that counts is ticket 21's to decide (its comment of 2026-11-30).
- **Ticket 02's comment of 2026-11-24** says such a trial is retried and the task dropped after 2 retries. That no longer holds; the point that the agents must use the hidden tests' exact names does.

**2026-12-01, built; waiting for the cluster run.** Checked on the laptop: `uv run pytest` and the type check, and 56 deliberate breaks of the code, each found by a test. The ticket is done once `backend/tests/check-grading.sh` ends with `ALL OK` (command in `cluster/backend/README.md`, "On the cluster, grading").

- **Where:** `backend/grading.py` (`check_test_output` reads `test.sh`'s output) and `backend/verifier.py` (how the trial ends).
- **The record** (`grading/hidden-tests.json`) has two answers where it had one list: `patch_error`, and `no_test_ran` with the line that says so. Each is `null` if all was well. Only `patch_error` ends the trial with `GradingDidNotRunError`. `no_test_ran` is one of eleven causes (`collection error`, `conftest didn't load`, …), so it can be counted per variant. `backend/README.md`, "Grading", has the fields.
- **The 7 kept tasks' no-fix runs** read as "collection error", each with the missing name or module, and every one has reward 0. All 303 fix runs read as before. Over all 440 saved outputs, what applied the patch, how many tests were collected and whether any ran read exactly as before the change.
- **The review** (a standards and a spec reviewer) found that the new rule needs a better answer to "did the patch apply" than ticket 15's, which took any line with `error:` or `fatal:` before pytest's header for git's. Both mistakes used to end the same way; now one is retried and the other counts as unresolved.
  - *Code under test prints such a line* before the header (a plugin or a conftest that calls `git describe`, for instance): that trial would have been retried, even with its tests passing.
  - *git's refusal without such a line* (`git apply` killed, for instance), with `patch` failing too: that trial would have counted as unresolved, quietly.
  - Now `patch`'s own lines decide: `test.sh` runs it only if `git apply` refused, and it then always prints one of them, unless the patch file is empty, which git names. On 30 patches, most of them broken, the reader agrees with the exit codes of the real git 2.50 and GNU patch 2.8, where ticket 15 had patch's messages from memory. This was on the laptop: the images' own git and patch may be other versions.
- **Choices beyond the ticket text:**
  - *No output from `test.sh` at all* stays `GradingDidNotRunError`. Nothing then says that the patch applied, and a lost output would have become a failure of the agents.
  - *More counts as "no test ran"*, since it is true of them: a crash of pytest's own after collecting, a run whose every test was left out (`0 selected`), and xdist workers that collected different tests. Only the record changes: before, they counted as tests that ran, with the same reward.
  - *A quiet pytest* (`addopts = -qq` in the repo) prints neither header nor count. If it ran its tests, it now reads so; before, it read as no test collected.
- **xdist** (`copier-2646`, `qcodes-8039`) runs the other files' tests after a collection error in one file. Such a trial's tests ran, and it keeps the reward `test.sh` wrote.
- **Not covered:** tests that kill the shell `test.sh` runs in, or the parser. Then no reward is written, and Harbor's own error (`RewardFileNotFoundError`) makes it an infrastructure failure, as before.
- **Ticket 21** has a comment: its branch recognises grading cut short by the memory limit from `GradingDidNotRunError`, which such a trial no longer ends with.

**2026-12-01, done: the cluster check ends with `ALL OK`.** CPU job 3487743 on cx02; the output is in `context/evidence/job-output/grading-3487743.txt`, the trial folders in `…/checks/grading/3487743/jobs/`. The five Harbor jobs took 72 s of Harbor's run time together.

- **The starting code of `wtforms-892`:** no error and reward 0. `hidden-tests.json` says the patch was applied by `git apply`, 0 tests collected, `collection error`, and `ImportError: cannot import name 'ButtonField' from 'wtforms.fields'`; the trial log warns with the same.
- **A patch that can't apply:** still `GradingDidNotRunError` and no reward, with 20 tests collected. The patch there is a link to `/dev/null`, so it is empty: on the laptop, the one case where `patch` prints nothing and only git's own line shows it.
- **The rest as in job 3454605:** the oracle's two tasks have reward 1, the planted test files were reverted with reward 1, and without the revert the reward was 0. Nothing was left in RAM or running.
- **Not shown on the cluster:** a patch that only `patch` applied, or only in part, and the other ways no test runs. They are tested on the laptop, with lines of the real tools.
