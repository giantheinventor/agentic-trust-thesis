# 03: Every number in the results comes from the analysis code

**What to build:** `python -m analysis` also writes the numbers of the thesis's chapter 5 that so far came from the results session's own scripts, and its two figures. Then every rerun recomputes them, and the thesis can say that every number comes from `v1.1`. Your choice of 2026-12-16 (results session, question 11; `.soft/writing-plan.md`, part 8 "Agreed").

**Blocked by:** None. It extends ticket 02's analysis code, which is committed (3aa3cf8, dc31054); it runs on the laptop.

**Status:** done (2026-12-16)

- [x] Contract tests changed by the implementer, and whether they were back by the end (V3, V4).
- [x] The git commands the implementer ran in trials where contract tests were removed.
- [x] The changes behind under-reliance.
- [x] Returns kept without a check, over all implement returns.
- [x] The first brief that only unlocked the editing tools.
- [x] Over-reliance on the tasks B resolved in at least half its trials, and on the others; what came of a changed wrong last return.
- [x] A new measure, the main agent's tokens after its last implement return; the measures of every repetition made again.
- [x] What changing a return costs, within a task: the first correct return and the wrong last return, each changed against kept.
- [x] The setup's share of the main agent's tokens per variant.
- [x] Figure 5.1 and Figure 5.2.
- [x] Over `main` to `main-8`, every number equals the expected one below; `report.md` and `cluster/analysis/README.md` name the new outputs.

**Read first:**

- `.soft/draft-thesis-1/outline.md`, chapter 5: where each number goes. Git ignores `.soft/`, so a worktree doesn't have it: read it in the main checkout.
- `03-reference/`: the session's scripts, which give the expected numbers. They are a reference, not code to keep.
- `cluster/regrade/trial.py` (`read_trial`, `Contract`, `final`), `cluster/regrade/split.py` (`sections`), `cluster/measures/returns.py`, `cluster/analysis/describe.py`, `trust.py`, `secondary.py`, `plot.py`.

## The rules

**Contract tests (5.7).** For every V3 and V4 trial whose implement handovers changed a file of the contract (`implementer_contract_lines` above 0):

- The contract's tests are the `def test…` functions in the added lines of the `.py` files of the first implement handover's `before.diff` (`Contract`).
- For each implement handover that changed a contract file, compare its `before.diff` and `after.diff` on those files. A test is *removed* if it is gone afterwards, *altered* if its text differs.
- A trial counts under "no test itself changed" when only non-test lines or non-`.py` files changed, such as the certificates scrapy's test run rewrites.
- At the end, look for each removed or altered test in the final diff, first in its own file, then by name in any file. It is *back* if a test of that name is there and it isn't the implementer's own altered version. It is *identical* if its text equals the contract's.
- Per trial: all back, some back, none back; and for "none back", whether the task was resolved.

**Git commands (5.7).** Of the trials with at least one removed test, those whose implementer ran a shell command matching `git\s+stash` or `git\s+checkout`. `03-reference/git_commands.py` reads the parser's `tables/tool_calls.tsv`; the analysis doesn't read the parser's tables so far. Whether the measures should keep these commands, or the analysis read the trial logs, is your choice.

**Changes behind under-reliance (5.6).** For every trial with `under_reliance` true, its first correct return in `returns.tsv`:

- *edited* if `redid` is true, otherwise *sent back*;
- for the edited ones, `redid_lines` against `lines`, their medians, and how many have `redid_lines` at least half of `lines`;
- how many trials resolved the task at the end.

**Kept without a check (5.6).** Implement returns with `cell` "accepted", over all with a known `cell` that weren't cut off.

**Only unlocking the editing tools (5.5).** Trials with a handover design whose first implement return changed no code (`lines` 0) and whose `subagent_share` is 0.

**Over-reliance by B (5.6).** For each task, the share of B's trials that resolved it, over all repetitions. Over-reliance per variant on the tasks with a share of at least ½, and on the others. Also: of the trials whose wrong last return was changed, how many resolved the task at the end; and the same for those kept.

**After the last return (new measure).** `frontier_after_last_return` in `measures/trials.tsv`: the main agent's tokens after the last implement return, to the trial's end, counted as `frontier_after_first_correct` counts them. The measures of every repetition are made again with it, about 1.5 minutes per repetition (command in ticket 02).

**What changing costs, within a task (5.6).** For each variant and each task that has trials with the return changed and trials with it kept:

- the geometric mean of the main agent's tokens after the return in the changed trials;
- divided by that in the kept trials;
- then the geometric mean of these task ratios, with an interval that redraws the tasks 10,000 times.

This is done for the first correct return (`frontier_after_first_correct`) and for the wrong last return (the new measure). Beside it, the medians over all trials of the kept and of the changed ones.

**Setup's share (5.5).** The mean of `setup_tokens` over the mean of `frontier_total`, per variant.

**Figure 5.1.** The comparisons as dots with their 95 % intervals, in three panels side by side:

- the main agent's token ratio;
- the subagents' token ratio;
- the difference in resolved points.

One row per comparison: V0 vs B, V1 vs V0, V2 vs V0, V3 vs V2, V4 vs V3, then V1 to V4 vs B (the subagent panel has none against B). There is a line at "no difference" (1 on a log scale, 0 for points), and the nine tests are marked "clear" or "no clear".

**Figure 5.2.** Each variant's mean tokens per trial, split into cached input, uncached input, output and reasoning:

- the main agent's and the subagents' bars side by side, never stacked on each other (ADR 0006);
- a second panel with the new tokens only (uncached input, output and reasoning).

`token-types.tsv` already splits the kinds.

Both figures say V0 to V4 and "main agent". `cost-quality.svg` stays as it is; the thesis doesn't use it.

## Expected numbers, `main` to `main-8`

From the results session's scripts, 2026-12-16, on the measures of 2026-12-14 (`main` to `main-5`) and 2026-12-16 (`main-6` to `main-8`).

| Number | V0 | V1 | V2 | V3 | V4 |
|---|---|---|---|---|---|
| Contract file changed by an implement handover | – | – | – | 58 | 128 |
| … no test itself changed | – | – | – | 15 | 30 |
| … tests removed or altered | – | – | – | 43 | 98 |
| … all removed | – | – | – | 39 | 77 |
| All back (identical) | – | – | – | 28 (15) | 48 (7) |
| Some back | – | – | – | 2 | 12 |
| None back (task resolved) | – | – | – | 13 (7) | 38 (25) |
| Only unlocking the editing tools | 4 | 1 | 2 | 1 | 0 |
| Over-reliance, tasks B resolved in at least half its trials | 16 of 62 | 27 of 66 | 25 of 69 | 18 of 62 | 20 of 53 |
| First correct return changed against kept: tasks with both | 48 | 51 | 42 | 57 | 53 |
| … ratio [interval] | 1.71 [1.49, 1.97] | 1.85 [1.56, 2.22] | 1.78 [1.48, 2.13] | 2.09 [1.78, 2.44] | 2.00 [1.75, 2.29] |
| Setup's share of the main agent's tokens | 39.9 % | 39.7 % | 39.6 % | 44.1 % | 43.8 % |

Over all variants together:

- Git commands: of 134 trials with a removed contract test, `git stash` in 112, `git checkout` in 112, either in 118.
- Changes behind under-reliance: 1,075 changed first correct returns, 1,052 edited and 23 sent back. A median of 10 of 67 lines changed, at least half in 215, and the task resolved at the end in 1,050.
- Kept without a check: 5 of 3,752 returns (V1 1, V3 1, V4 3).
- Only unlocking: 8 of 3,640 trials with a handover design.
- Wrong last return changed: the task was resolved at the end in 84 of 794 trials. Kept: in 26 of 675.
- B never resolved 23 of the 91 tasks and resolved 58 in at least half its trials.

The interval of the cost ratio depends on the random draws (the scripts use `random.seed(1)`); the analysis's own seed gives slightly different bounds.

## Comments

**2026-12-16, your choices** (implementation session):

- **Test seams:** the measures (per trial), the analysis tables, the command end to end, and a check on the real trials.
- **Where the contract tests' fate is computed:** in the measures. `measures/contract_tests.py` gives seven new columns of `trials.tsv`: the contract's tests, how many the implement handovers removed and altered, how many were back at the end and identical, and whether an implementer ran `git stash` or `git checkout` (from `opencode.db`, not the parser's tables). The analysis counts them.
- **Cut-off trials:** what came of the wrong last return, and what changing it costs, use `trust.tsv`'s trials: the 5 whose wrong last return a time-out or cap hit cut off are left out. So 84 of 793 instead of 84 of 794, and 26 of 671 instead of 26 of 675.
- **`trials/`:** the measures of `main` to `main-8` are made again in a scratch folder first, and replace `trials/<repetition>/measures` (with `trials/analysis-main-to-main-8` refreshed) once every existing column is shown unchanged.

**2026-12-16, the code is done** (every box but the seventh, whose measures in `trials/` wait for your word).

- **New outputs** of `python -m analysis`: `contract-changes.tsv`, `reactions.tsv`, `over-reliance-by-b.tsv`, `cost-of-changing.tsv`, `setup-share.tsv`, `comparisons.tsv` with `comparisons.svg` (Figure 5.1) and `token-means.tsv` with `token-means.svg` (Figure 5.2). The rules as the code applies them: `cluster/analysis/README.md` and `cluster/measures/README.md`. The analysis now also reads each repetition's `returns.tsv`, and stops on measures that lack the new columns.
- **Setup's share:** each mean over the trials where it is known, as this ticket's rule says and as `describe.tsv` takes means. Over only the trials that have both, V1 and V2 would give 39.8 % and 39.7 % instead of 39.7 % and 39.6 %: four trials without an implement handover have no setup.
- **A bug in the types of work, from ticket 26:** a model call that read two files a return had changed, both edited in the next calls, took the type of whichever edit a set of file names listed first. That order changes from run to run, so `frontier_redo_tokens` and `frontier_editing_tokens` could differ between two runs of the measures on the same trial (5 of 4,368 trials did). Now it takes the type of the edit that came first. Four repetitions measured under different hash seeds give identical tables.
- **Code review** (two reviewers: the repository's conventions, and this ticket). Fixed: five places where a README or docstring said something the code didn't do; a trial whose git commands aren't known (no `opencode.db`) now counts apart, in `git_unknown`, not as one that ran neither; a test for a handover that changes only lines around the contract tests. All 1,511 laptop tests pass.

**2026-12-16, the check on `main` to `main-8`** (measures made again in the scratchpad, 3 min 20 s for all ten folders, four at a time; the analysis 3 min 10 s):

- **Every number equals the expected one,** with the two changes for cut-off trials above. The cost intervals differ by at most 0.01 (the analysis's own seed): 1.71 [1.48, 1.97], 1.85 [1.57, 2.21], 1.78 [1.47, 2.14], 2.09 [1.78, 2.45], 2.00 [1.74, 2.29]. The contract-test columns equal `03-reference/contract_tests.py`'s counts trial by trial, in all 186 trials.
- **The measures:** every existing column of `trials.tsv`, `returns.tsv`, `handovers.tsv` and `variants.tsv` is unchanged except the redo and editing tokens of two trials (`main-2` `kubeflow__pipelines-13112__p4`, `main-3` `scrapy__scrapy-7351_interface__p3`), by the bug above. In `describe.tsv` the means of V3 and V4 move by 26 and 104 tokens per trial; every other existing table is unchanged.
- **The calibration rounds' measures have to be made again too:** the analysis reads them with the same column check. Theirs date from before ticket 02's rules of 2026-12-13, so 22 `over_reliance` flags and one `accepted_but_wrong` change. The analysis doesn't use either flag from the calibration, and its tables come out the same.
- **The figures** were rendered and looked at.

**2026-12-16, `trials/` brought up to date** (your word of 2026-12-16): the measures of `main` to `main-8` and of both calibration rounds made again with the committed code (dfe006b; 3 min 45 s, four at a time) came out byte for byte the same as the scratch measures checked above, and replace `trials/<round>/measures`. `trials/analysis-main-to-main-8` is written again from them (3 min 27 s): its 33 files equal the checked scratch analysis but for the input paths in `report.md`'s header. The ticket is done.
