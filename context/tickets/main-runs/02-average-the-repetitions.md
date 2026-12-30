# 02: The analysis averages the repetitions

**What to build:** `python -m analysis` takes several repetitions of the experiment (`main`, `main-2`, …), averages each task's trials within a variant, and runs the plan's comparisons on those averages. First on the five repetitions `main` to `main-5`, then again on all that have finished. A repetition is one complete pass of the experiment (`GLOSSARY.md`).

**Blocked by:** None for the code. The first result needs `main-2` to `main-5` graded and copied to the laptop (commands below).

**Status:** done (2026-12-20)

- [x] The averaging rules are confirmed (2026-12-13).
- [x] The command takes one measures folder per repetition, and each repetition's own `attempts.tsv`. Two trials of a task in a variant are an error only within one repetition.
- [x] Every output either uses the averages or says over which trials it counts, and the report names the repetitions it used and how many each task has.
- [x] With `main` alone, every table is the same as today's `trials/main/analysis/`, except three: over-reliance wherever it appears, by its new rule; the outcome flips in `noise.tsv` (the two ungraded cap hits in `calibration-1` now count as not solved, so B and P1 have 20 graded tasks instead of 19), and whatever `detectable.tsv` adds for the number of repetitions.
- [x] Over-reliance follows the new rule (below). With `main` alone it is 11 of 33 (P0), 26 of 40 (P1), 16 of 36 (P2), 11 of 35 (P3) and 13 of 37 (P4).
- [x] On made-up repetitions with effects built in (`made.py`) it finds them, with narrower intervals than one repetition gives.
- [x] `main` to `main-5` are analysed, in a folder of their own (2026-12-14, `trials/analysis-main-to-main-5/`).
- [x] All finished repetitions are analysed, and the results in `.soft/` are updated from them.

**Read first:**

- `analysis-plan.md`: "Tests" and the dated note of 2026-12-13
- `cluster/analysis/README.md`: "The rules"; `load.py` (`Study`), `compare.py` (`paired`), `trust.py`, `secondary.py`, `noise.py`
- `01-reruns-at-high.md`: why averaging helps, and how a repetition is graded and copied

## Averaging rules

Your choice of 2026-12-13, in the dated note of that day in `analysis-plan.md`. The reasons, the sources and the checks on the study's own trials are in `.soft/averaging-repetitions.md`. Git ignores `.soft/`, so a worktree doesn't have that file: read it in the main checkout.

What the note means for single outputs:

- **The same share on tasks where both variants have one** (`share-comparisons.tsv`, second line): each task's share of its eligible trials, then the paired difference over tasks, as for solved tasks.
- **`describe.tsv`, `after-correct-return.tsv`, `trust.tsv`, `contracts.tsv`, `counts.tsv`** describe trials, so they count all trials of all repetitions. Their columns say so, and any interval draws tasks.
- **`cost-quality.tsv`** uses each task's averages.
- **`detectable.tsv`** gives the calibration rows for one repetition and for the number used. With n repetitions: spread² = `spread_effect`² + `spread_noise`² ÷ n, both from `noise-split.tsv`.
- **`solved-in-both.tsv`** weights each task by how often both variants solved it (your idea, 2026-12-13), with no cut-off:
  - The weight is (share of the first variant's trials that solved it) × (the same share of the second). It is the share of all trial pairs, one from each variant, in which both solved it: 5 of 5 and 3 of 5 give 15 of 25, so 0.6.
  - The tokens compared are those of the solved trials only, their geometric mean per task and variant. The estimate is the weighted geometric mean of the tasks' ratios, and the interval draws tasks with their weights.
  - The 2×2 table sums the pairs' shares: both p·q, only the first p·(1 − q), only the second (1 − p)·q, neither (1 − p)·(1 − q). It also says how many tasks have a weight above 0.
  - With one repetition every weight is 1 or 0, which is today's table.
  - Only this table is weighted. In every other result each task counts the same.

## Over-reliance: the new rule

Your choice of 2026-12-13, in the dated note "over-reliance includes checked returns" in `analysis-plan.md`: the last implement return was wrong, the frontier agent kept it, checked or not, and the trial didn't resolve the task. Until now only an unchecked one counted, which never happened.

- The flag is `over_reliance` in `cluster/measures/returns.py` (`reliance`). It decides who counts through "not empty", so it has to stay empty for the same trials as today. A kept wrong return in a trial that resolved the task is false, not empty: 3 of the 80 in `main`.
- The measures of `main` have to be made again, since `trials.tsv` holds the flag.
- The text that describes the old rule changes with it: `measures/README.md`, `analysis/README.md`, `tables.py` (`wrong_accepted`), `trust.py` and `made.py`, and the tests that expect "checked and kept" to be no over-reliance.
- The four cells, under-reliance and "wrong last return checked and kept" stay as they are.

## Things to watch in the code

- A trial's name is its task and variant, so it is the same in every repetition. `Study.by_trial` would mix the handovers of different repetitions.
- `attempts.tsv` has the same problem: `attempts_of` looks up task and variant only.
- The sensitivity checks' filters (`without_limits`, `without_retries`, `protocol_held`) decide per task. They have to decide per trial, and a task leaves only if a variant has no trial left.
- `solved_in_both` compares with 1.0 and 0.0, so a share would silently drop out of its 2×2 table.
- `share_interval` and the acceptance rate in `trust.py`, and `describe.py`, redraw single trials. With repetitions that makes intervals far too narrow: they have to draw tasks, as `compare_share` does.
- A trial stopped by the disk or memory limit has an empty `resolved`, which the comparisons read as unknown and leave out. It has to count as not solved (`decisions.md`, "Stop reasons and retries"). It happened twice in `calibration-1` (anyio-1134, B and P1), never in `main`.

The analysis runs on the laptop, so nothing has to be pushed to the cluster, where the repetitions are still running.

## Comments

**2026-12-13, your choices:** the thesis reports only the averages. The first ones use `main` to `main-5`, so that writing can start, and the numbers are updated when the other repetitions have finished.

**Grading `main-2` to `main-5`** (cluster session). Each job takes about 2 h 10 min once it starts, judging by the files of the main run's grading (2026-12-10, 15:15 to 17:25); the queue comes on top, and `--time` caps it at 8 h. `main-5` is graded only after its study job, 3853754, has ended successfully:

```
G="-A sci-group-swe-bench -p pot-hpi-cpu-batch -c 8 --mem=64G --time=08:00:00 -J regrade -o $HOME/job-output/regrade-%j.txt"; P=/sc/projects/sci-group/swe-bench/agentic-trust; for i in 2 3 4; do sbatch $G --wrap "bash ~/agentic-trust/regrade/regrade.sh $P/jobs/main-$i $P/regrade/main-$i"; done; sbatch $G --dependency=afterok:3853754 --wrap "bash ~/agentic-trust/regrade/regrade.sh $P/jobs/main-5 $P/regrade/main-5"
```

Expect four lines "Submitted batch job …". Each output in `~/job-output/` ends with `ALL RUNS RAN`.

**Copying them** (laptop, after all four have ended; about 7 GB per repetition):

```
cd /path/to/agentic-trust && P=/sc/projects/sci-group/swe-bench/agentic-trust && rsync -a "cluster:$P/jobs/main-[2-5]" trials/ && rsync -a "cluster:$P/regrade/main-[2-5]" trials/regrade/
```

**2026-12-13, the code is done** (boxes 2 to 6). What is left needs `main-2` to `main-5` on the laptop. The rules as the code applies them: `cluster/analysis/README.md`, "Averages over the repetitions".

- **The command:** one measures folder per repetition, and one `--attempts` per repetition. A repetition is named after its folder (`trials/main-2/measures` is `main-2`), and an `attempts.tsv` belongs to the repetition whose folder it is in. The command stops if a repetition lacks trials the others have, since one that stopped partway isn't used.
- **How many trials each task has** is in a new table, `repetitions.tsv`, per variant and check, with the trials each check takes out. The report names the repetitions.
- **Over-reliance:** `main`'s measures are made again. Only this flag changed, in 77 trials, and it is empty for the same trials as before. `trials/main/analysis/` is still the analysis of 2026-12-10, by the old rule.
- **`main` alone** gives every number of `trials/main/analysis/` again, the plot included, except over-reliance and the flips of B (3 of 19, now 4 of 20) and P1 (2 of 19, now 3 of 20). Three tables have a new column: `repetitions` in `detectable.tsv`, `weighted_tasks` in `solved-in-both.tsv` (how many tasks have a weight above 0), and `tasks` in `share-comparisons.tsv` (how many tasks the interval draws, which the trials no longer say).
- **Made-up data:** five repetitions give intervals about a third narrower than one. Every built-in effect is found but P1 vs P0's 10 %, which is about the smallest a test finds there.
- **Checked by a separate script** on real trials, with `main` and the two calibration rounds as three repetitions (a trial run, not a result): the same 71 numbers.
- **"Accepted but wrong"** now counts an ungraded cap hit as not solved too. It was unknown before; `main` has none.
- **The checks' names in `tests.tsv`** still say "without tasks with a time-out or cap hit" and "without retried tasks", so that `main`'s table stays the same. With repetitions only the trials leave.
- **`detectable.tsv` for one repetition** keeps the spread the calibration shows (`spread_between`), as before. The formula with n = 1 gives the same, except where the noise alone is larger than that spread.

**Once the four repetitions are graded and copied** (laptop): first their measures, about 1.5 minutes each, then the analysis, about 2 minutes.

```
cd /path/to/agentic-trust/cluster && H=../trials/cluster/hf/hub && for i in 2 3 4 5; do uv run python -m measures ../trials/main-$i ../trials/main-$i/measures --regrade ../trials/regrade/main-$i --glm-tokenizer $H/models--nvidia--GLM-5.3-Flash-NVFP4/snapshots/1d00738646cbb0c6d0a9eb403dac5f366f1473a7/tokenizer.json --qwen-tokenizer $H/models--Qwen--Qwen3.6-35B-A3B-FP8/snapshots/c653bba46dfa06e9658dcc0b0dc87fe4685f14a2/tokenizer.json | tail -1; done
```

```
cd /path/to/agentic-trust/cluster && T=../trials && uv run python -m analysis $T/main/measures $T/main-{2..5}/measures --out $T/analysis-main-to-main-5 --attempts $T/main/attempts.tsv --attempts $T/main-2/attempts.tsv --attempts $T/main-3/attempts.tsv --attempts $T/main-4/attempts.tsv --attempts $T/main-5/attempts.tsv --calibration $T/calibration-1/measures $T/calibration-2/measures
```

**2026-12-14, `main` to `main-5` are analysed** (`trials/analysis-main-to-main-5/`, `report.md` first): 546 trials each, all 230,930 copied files checked against the cluster's list. A separate script got the same nine ratios, solved shares, compute ratios and reliance counts.

- **Main agent's tokens:** P0 vs B 0.77 (0.71–0.84), supported. P3 vs P2 1.10 (1.03–1.18), so prediction 4's lower total is contradicted, narrowly (Holm-adjusted p 0.038, Wilcoxon's 0.055). The other three show no difference.
- **Subagent's tokens:** P2 vs P0 2.06 (1.82–2.33), P4 vs P3 2.28 (2.01–2.57). The other two show no difference.
- **`main`'s saving for P1 is gone:** P1 vs P0 was 0.79 there (Holm-adjusted p 0.013) and is 0.99 (0.92–1.06) now; in `main-2` to `main-5` alone it is 1.04 (0.97–1.13). Text in `.soft/` that rests on `trials/main/analysis/` has to change.
- **Solved tasks:** P1 solves 4.6 points fewer than P0 (−7.9 to −1.3), "a quality loss, but smaller than 10 points". The nine quality comparisons aren't corrected for multiple testing. No other interval excludes 0.
- **The grading of `main-4` ended with `PROBLEM`** for one trial, anyio-1134 P0: the memory limit stopped it during the handover, so it has no `after.diff`. It counts as not solved.

The same day, four additions to the analysis (your choices): `token-types.tsv`, two quality labels for a certain loss, "a real but small difference", and the ratio per solved task beside each verdict on the main agent's tokens.

**2026-12-29, closed.** All eleven repetitions are analysed in `trials/analysis-main-to-main-11`, and the thesis's results come from there.
