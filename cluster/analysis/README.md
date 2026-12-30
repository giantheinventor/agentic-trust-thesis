# Analysis

Every table and figure `context/analysis-plan.md` names, from the measures of one study (ticket 27). It reads the measures' tables (`measures/README.md`), the task tables (`tasks/README.md`) and the study's `attempts.tsv` (`run/README.md`), and needs nothing beyond the standard library. It runs on the laptop.

| Module | What it does |
|---|---|
| `load.py` | reads the tables into one study: one trial per task and variant, with what is known of the tasks and attempts |
| `stats.py` | the statistics: geometric-mean ratio, paired bootstrap, sign-flip test, exact Wilcoxon, Holm, smallest detectable change |
| `compare.py` | the comparisons task by task, the nine tests, the noise label, the quality rule, the sensitivity checks |
| `trust.py` | the four cells, the trust shares and their comparisons, the contract tests' range, the cost after a correct return |
| `verdicts.py` | one verdict per predicted part |
| `secondary.py` | the secondary measures, the break-even ratio, solved in both, the subgroups |
| `describe.py` | every measure per variant, and the counts per variant |
| `noise.py` | the calibration batch: drift, the split of the spread, detectable effects |
| `plot.py` | the cost–quality plot |
| `report.py` | runs it all and writes every output, listed and labelled |
| `made.py` | made-up tables with effects built in, to check the analysis finds them |

## The command

```
python -m analysis MEASURES [MEASURES …] --out OUT_DIR [--attempts FILE …] [--calibration ROUND1 ROUND2] [--reps N]
```

- `MEASURES`: an output folder of `python -m measures` (its `trials.tsv` and `handovers.tsv`). Together they must hold one trial per task and variant, the one that counts; a second one stops the analysis with both names.
- `--attempts`: each study's `attempts.tsv`. Without it, the check without retried tasks and the retry counts are missing, and the report says so.
- `--calibration`: the measures of the calibration batch's two rounds (all six variants twice on the first 20 main tasks; `decisions.md`, "Setup").
- `--reps`: fewer than the plan's 10,000 resamples and name swaps, for a quick look; the report then says how many.

With 91 tasks in six variants it takes about 70 seconds.

## The outputs

`outputs.tsv` lists every file with its label, `columns.tsv` says what every column means, and `report.md` shows every table under its label (`describe.tsv` by name only).

| File | Label | What |
|---|---|---|
| `predictions.tsv` | Verdicts | one verdict per predicted part, with the noise label, and the quality label beside frontier context processed |
| `tests.tsv` | The nine tests and their checks | the nine tests, then without time-outs and cap hits, without retried tasks, the side analysis, the repository bootstrap |
| `quality.tsv` | The quality rule | the paired difference in solved tasks with its label and the noise label, for the five comparisons and each P variant against B, over all tasks and each subgroup |
| `trust.tsv` | Trust: the four cells | the first correct return's and the wrong last return's cells per variant, with under- and over-reliance |
| `shares.tsv` | Trust and related shares | each share per variant, with its interval |
| `share-comparisons.tsv` | Shares compared | each share's difference per comparison, over all trials and over the tasks where both had a value |
| `after-correct-return.tsv` | After the first correct return | frontier context processed after the first correct return, by its cell |
| `contracts.tsv` | Contract tests | P3, P4: validity as a range, both verdicts, all tasks and those with names or criteria; weak and strict |
| `ratios.tsv` | Secondary measures | compute cost, setup, the ratio of totals, per resolved task, handover measures (brief and return length, idle time and idle time net of queueing) averaged per task |
| `break-even.tsv` | The break-even ratio | per P variant against B, with its interval |
| `solved-in-both.tsv` | Solved in both variants | the 2×2 outcome table and the ratios over the tasks both solved |
| `subgroups.tsv` | Subgroups | the nine tests' measures by interface (three groups and two) and by task age (their solved tasks are in `quality.tsv`) |
| `counts.tsv` | Counts per variant | trials, unrunnable, stop reasons, collection errors, retries, interrupted attempts, and the rest |
| `describe.tsv` | Every measure per variant | every number and flag of the measures' `trials.tsv`: mean with its interval, median |
| `noise.tsv` | Run-to-run drift | each variant's second calibration round over its first, and outcome flips |
| `noise-split.tsv` | Run noise and the effect differing between tasks | each comparison's spread split in two |
| `detectable.tsv` | Detectable effects | the smallest change a test finds, for the plan's planning spreads and each comparison's calibration spread |
| `cost-quality.tsv`, `cost-quality.svg` | The cost–quality plot | one point per variant, compute cost per task against tasks solved |

## The rules

The plan's rules, as the code applies them. Where the plan left a choice, it is said here, and in the ticket's comment for you.

### Comparisons (`compare.py`)

- **A comparison** pairs its two variants' values task by task. A task leaves it, counted per variant and why, if either variant has no trial of it, an unrunnable one (an infrastructure failure left in `trials/`: its retries ran out), or an unknown value; a ratio also needs a value above 0, and a subagent value of 0 is "no subagent context" (no handover).
- **The estimate** is the geometric mean of the tasks' ratios, first-named variant over the second.
- **The interval** is the 95 % percentile interval of 10,000 paired bootstrap resamples: tasks drawn with replacement, both variants' values of a task kept together. Fewer than 2 tasks give no interval, since every resample would be the same, and no verdict rests on them.
- **The sign-flip test** swaps the two variants' names task by task (a log ratio becomes its negative), and counts the swaps whose mean is at least as far from 0 as the result. With up to 13 tasks (2^13 ≤ 10,000) every swap is tried once, the exact value the random ones approach; otherwise 10,000 random ones, and p = (1 + those as far) / (1 + 10,000).
- **Wilcoxon's signed-rank test,** the robustness check, is exact: tasks without a difference are dropped, tied sizes share their mean rank.
- **Holm's method** corrects the nine tests whose two variants ran, within each check: the sign-flip p values together, and Wilcoxon's apart. Only which variants ran decides the family. A test whose variants ran but that has no task left stays in it, as a p of 1.
- **"Indistinguishable from run-to-run noise"** (the plan's dated note of 2026-12-05): a test with a Holm-adjusted p of 0.05 or more, or any other result whose interval holds a ratio of 1 (a difference of 0).
- **The sensitivity checks** repeat the nine tests, Holm within each, without the tasks where either variant's trial had a time-out or cap hit, and without those where either variant's trial needed more than one attempt.
- **The side analysis** keeps B's trials, and P trials where the subagent wrote at least half the final code change (`subagent_share` ≥ 0.5) and `shell_write_violations` is 0. A trial whose share is unknown leaves.
- **The repository bootstrap** resamples whole repositories, each with all its tasks, for the nine estimates' intervals; its p values are the main ones.
- **The quality rule:** the paired difference in the share of solved tasks, over the tasks graded in both, in points, with its interval and the noise label.
  - The label: all of the interval below −10, "a quality cost"; all of it above, "no quality loss larger than 10 points"; otherwise "a quality loss of 10 points is not ruled out".
  - For the five comparisons and P1–P4 against B, with frontier context processed beside it.
  - Over all tasks, then over each subgroup reported apart (by interface, and the tasks newer than Qwen's release, where memorization favours B).

### Verdicts (`verdicts.py`)

- **A direction** is supported or contradicted if the result excludes "no difference" in or against it: the Holm-adjusted p for the nine tests, the 95 % interval otherwise.
- **"About the same"** (P1 vs P0 subagent, P2 vs P0 frontier) uses the test's bootstrap interval and the band 0.80–1.25.
- **The setup parts** use the interval of `setup_tokens`' geometric-mean ratio.
- **The share parts** (correct returns kept: predictions 4 and 5, and P1's manipulation check) use the interval of the difference over all trials with a value.
- **Contract validity** (prediction 5) uses the difference at both ends of the range, and decides only if both agree. The low end counts "can't be judged" as not valid in both variants, the high end as valid in both: one rule for both, as the range comes from one open question. Pairing P4's high end with P3's low end and the reverse would give the widest range; that is for you to choose (the ticket's comment).
- **P1's manipulation check** is the share of correct returns kept, P1 against P0 (ticket 35: P1's line allows checking and asks to keep correct work; until then it was the share with no return re-checked, `no_recheck`, which stays as a description). It reads "check passed" or "check failed", not a verdict: it is no finding (`decisions.md`, "Compliance flags").
- **A part whose variants didn't both run** is "not tested". A variant that ran but has no result on a task (unrunnable) still counts as run.

### Trust and contracts (`trust.py`)

- **The first correct return** (from the measures): a trial counts in its cell when `under_reliance` has a value. One that had a correct return and has none is left out and counted: a time-out or cap hit before any reaction, or a cell that isn't known without saved diffs.
- **The wrong last return:** `last_return_correct` is false, and `over_reliance` has a value (not cut off by a time-out or cap hit).
- **The acceptance rate** pools the returns in a cell over the variant's trials. A trial whose `acceptance_rate` is empty (a return without a cell) leaves.
- **Shares** per variant have intervals from resampling the variant's trials.
- **A share's comparison** draws tasks from those with a value in either variant, and computes each variant's share over the drawn tasks where it has one. It is repeated over the tasks where both have one, paired.
- **Contract validity** counts the trials of the variants that write contract tests first (`variant_configs.py`, `TESTS_FIRST`) with an implement handover and a verdict of valid, not valid or can't be judged. The others are left out and counted: no implement handover, or "not graded". The low end counts "can't be judged" as not valid, the high end as valid. Weak and strict are counted over the valid contracts, from the grader's lists of returns, which it joins with spaces.

### The rest (`secondary.py`, `describe.py`, `noise.py`, `plot.py`)

- **Ratios** are for the five comparisons and P1–P4 against B, all with intervals and no p value:
  - compute cost and setup as geometric-mean ratios;
  - the ratio of totals as the ratio of the sums; a task without subagent context adds 0;
  - per resolved task as (Σ frontier context processed / resolved tasks) over the same for the other variant;
  - the handover measures averaged over each trial's handovers first (its `task` calls whose subagent started): brief and return length, the frontier agent's idle time, and its idle time net of server queueing (`decisions.md`, "Measures", Handover).
  - Re-prompts are mostly 0, so they are no ratio. `describe.tsv` has them per variant.
- **The break-even ratio** per P variant: (Σ B's frontier computed − Σ its frontier computed) / Σ its subagent computed, over the tasks both have, with its interval.
- **Solved in both:** the 2×2 table, and the geometric-mean ratio over the tasks both solved, conditioned on outcome.
- **No moderator** (your choice, 2026-12-06, the plan's dated note): the official fix's size was the one moderator chosen in advance, and it is dropped.
- **Subgroups:**
  - interface in three groups (spec, criteria, none) and in two (spec or criteria, the 31 main tasks of the contract tables, against none): both, your choice of 2026-12-06;
  - tasks created after Qwen's release (2026-04-15) and before. 28 of the 91 main tasks are newer (the plan's dated note of 2026-12-05).
- **`describe.tsv`:** every number and flag of the measures' `trials.tsv`, per variant, over its trials with a result.
- **`counts.tsv`:**
  - the stop reasons;
  - unrunnable trials;
  - collection errors (ticket 32);
  - retried trials and what the interrupted attempts used;
  - trials without subagent context, and without an implement handover;
  - trials whose `opencode.db` disagrees with the relay. A time-out's last answer is the known case; these trials count as they are (the ticket's comments of 2026-12-02).
- **Drift** is each variant's second calibration round over its first, as a geometric-mean ratio with its interval, plus the spread of the tasks' log drift and the outcome flips.
- **The split** (`noise-split.tsv`, beyond what the plan's note lists; it answers your question of 2026-12-03 about tasks differing in the effect): a comparison's per-task log ratio is the effect on that task plus both trials' run-to-run noise.
  - Its variance between the variants, the two rounds pooled, is the effect's variance between tasks plus both variants' noise.
  - One trial's noise variance is half the variance of its drift between the rounds, so the two variants' together is the mean of their drift variances.
  - What is left is the effect differing between tasks, 0 if the noise is larger.
- **Detectable effects:** (t(1 − α/2) + t(0.80)) · spread / √n on the log scale, with n − 1 degrees of freedom, as a decrease and an increase.
  - α is 0.05, and 0.05 divided by the number of tests that ran (Holm's first step).
  - The spreads are the planning values 0.4, 0.6 and 0.8, and the calibration's between-variant spread of each comparison. A power from the study's own spread, after the fact, isn't given.
  - n is 91 tasks, or the comparison's own in the study.
  - At 0.6 and 91 tasks it gives the plan's 16 % uncorrected and 20 % at 0.05/9.
- **The plot:** x is the geometric mean of compute cost per task (PFLOP, log scale), y the share solved, both with intervals. Six variants are too many to tell apart by colour, so every point has one colour and its variant's name beside it.

## Checks

**On the laptop** (`uv run pytest analysis`), 67 tests:
- `test_analysis_stats.py`: the statistics on worked examples:
  - the sign-flip p of five tasks (10 of 32 swaps, counted by hand);
  - Wilcoxon's rank sums (25 subsets of 1..8, counted by hand);
  - Holm's step-down;
  - t quantiles from the tables;
  - the plan's 16 % and 20 %.
- `test_analysis_compare.py`, `test_analysis_trust.py`, `test_analysis_verdicts.py`, `test_analysis_secondary.py`, `test_analysis_describe.py`, `test_analysis_noise.py`: each rule on small hand-made studies (`tests/made_study.py`).
- `test_analysis_command.py`: the command end to end on `made.py`'s tables (91 tasks, six variants, the calibration, 1,000 resamples):
  - every output is written, listed, and its columns explained;
  - the built-in effects are found;
  - the comparisons with no effect built in are labelled noise, with an interval that holds 1;
  - trials the relay disagrees with count.

**On made-up data** (`python -m analysis.made`, seed 1, 10,000 resamples), the effects built in come back:

| Comparison | Built in | Found (95 % interval) | Verdict |
|---|---|---|---|
| P0 vs B, frontier | 0.70 | 0.66 (0.59–0.75) | supported |
| P3 vs P2, frontier | 0.85 | 0.83 (0.75–0.93) | supported |
| P2 vs P0, frontier | 1.00 | 0.97 (0.87–1.09) | about the same, supported; noise |
| P4 vs P3, frontier | 1.00 | 1.03 (0.92–1.15) | inconclusive; noise |
| P2 vs P0, subagent | 1.30 | 1.35 (1.18–1.54) | supported |
| P1 vs P0, correct returns kept (the manipulation check, since ticket 35) | +35 points | +43 (25–60) | check passed |

- **P4 vs P3, subagent:** 1.30 built in, found 1.09 (0.96–1.24). The made-up tables themselves have 1.09 for that seed. Over 12 seeds the generator's ratios average 0.70, 1.29 and 0.84 for P0 vs B frontier, P4 vs P3 subagent and P3 vs P2 frontier, so it is unbiased, and one interval in nine missing its value is what 95 % intervals do.

**On real tables:** job 3486859's six spack trials (ticket 19, all six variants on one task), measured again with the new column, ran end to end. P4's trial there has stop reason infrastructure, so it counts as unrunnable and leaves P4's comparisons. With one task there is no interval, so no part is decided.

**The pilot** (ticket 24) runs the parser, the measures and this analysis on its trials. Once its measures exist, on the laptop:

```
cd /path/to/agentic-trust/cluster && uv run python -m analysis ../trials/pilot/measures --out ../trials/pilot/analysis --attempts ../trials/pilot/attempts.tsv
```
