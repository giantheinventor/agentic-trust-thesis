# Analysis

Every table and figure `context/analysis-plan.md` names, from the measures of the experiment's repetitions (tickets 27 and main-runs/02), and every other number and figure of the thesis's results (tickets main-runs/03, 05 and 06). A repetition is one complete pass of the experiment (`GLOSSARY.md`). For each one it reads the measures' tables (`measures/README.md`) and its `attempts.tsv` (`run/README.md`), and the task tables (`tasks/README.md`). Its own code uses only the standard library, but it imports modules that need Harbor, so it runs in the project's environment: Python 3.12 and `uv sync` in `cluster/`. It runs on the laptop.

| Module | What it does |
|---|---|
| `load.py` | reads the tables into one study: one trial per task and variant in each repetition, with what is known of the tasks and attempts |
| `stats.py` | the statistics: a task's average, geometric-mean ratio, paired bootstrap, sign-flip test, exact Wilcoxon, Holm, smallest detectable change |
| `compare.py` | each task's average over its trials, the comparisons task by task, the nine tests, the noise label, the quality rule, the sensitivity checks |
| `trust.py` | the four cells, the trust shares and their comparisons, the contract tests' range and what the implementer did to them, the cost after a correct return |
| `reactions.py` | how the main agent reacted to returns: first briefs that only unlocked the editing tools, returns kept without a check, the changes behind under-reliance, what came of a wrong last return, over-reliance by how often B resolved the task, what changing a return costs within a task |
| `correctness.py` | changed returns by correctness: how often correct and wrong returns weren't kept, and how often the main agent changed at least half of their lines, over all trials and within a task (added on 2026-12-29) |
| `verdicts.py` | one verdict per predicted part |
| `secondary.py` | the secondary measures, the setup's share, the break-even ratio, solved in both, the subgroups |
| `describe.py` | every measure per variant, the counts per variant, and how many trials each task has |
| `overview.py` | each variant at a glance, the thesis's Table 5.1: its resolution rate and the level of each agent's tokens, which two variants divide to their comparison's estimate |
| `noise.py` | the calibration batch: drift, the split of the spread, detectable effects |
| `plot.py` | the cost–quality plot |
| `figures.py` | the thesis's five figures (5.1, 5.2 and F.1 to F.3): the comparisons, the tokens by kind, the types of work, the reliance errors, and what changing a return costs |
| `style.py` | the look the five figures share: one width and type, the palette, the dots and their intervals, the line at no difference, axes and legends |
| `report.py` | runs it all and writes every output, listed and labelled |
| `made.py` | made-up tables with effects built in, to check the analysis finds them |

## The command

```
python -m analysis MEASURES [MEASURES …] --out OUT_DIR [--attempts FILE …] [--calibration ROUND1 ROUND2] [--reps N]
```

- `MEASURES`: one output folder of `python -m measures` (its `trials.tsv`, `handovers.tsv` and `returns.tsv`) per repetition. Measures made before ticket main-runs/03 lack its columns: the command says so and stops, and the measures have to be made again. A repetition is named after the folder its measures are in: `trials/main-2/measures` is `main-2`. The analysis stops if two have the same name, if one has two trials of a task in a variant, or if one lacks trials the others have: it stopped partway, and the plan uses only repetitions that ran to their end.
- `--attempts`: one repetition's `attempts.tsv`, in the folder the repetition is named after (`trials/main-2/attempts.tsv`). Give one `--attempts` per repetition, or none. Without them, the check without retried tasks and the retry counts are missing, and the report says so.
- `--calibration`: the measures of the calibration batch's two rounds (all six variants twice on the first 20 main tasks; `decisions.md`, "Setup").
- `--reps`: fewer than the plan's 10,000 resamples and name swaps, for a quick look; the report then says how many.

With 91 tasks in six variants it takes about two minutes with five repetitions, about four with eleven.

For all eleven repetitions, `main` to `main-11`, as in the thesis (from the repository's root, in bash or zsh):

```
cd cluster && T=../trials && uv run python -m analysis $T/main/measures $T/main-{2..11}/measures --out $T/analysis-main-to-main-11 $(printf -- '--attempts %s ' $T/main/attempts.tsv $T/main-{2..11}/attempts.tsv) --calibration $T/calibration-1/measures $T/calibration-2/measures
```

## The outputs

`outputs.tsv` lists every file with its label, `columns.tsv` says what every column means, and `report.md` shows every table under its label (`describe.tsv` by name only).

| File | Label | What |
|---|---|---|
| `predictions.tsv` | Verdicts | one verdict per predicted part, with the noise label; beside frontier context processed also the quality label and the ratio per solved task |
| `tests.tsv` | The nine tests and their checks | the nine tests, then without the trials with a time-out or cap hit, without retried trials, the side analysis, the repository bootstrap |
| `quality.tsv` | The quality rule | the paired difference in solved tasks with its label and the noise label, for the five comparisons and each P variant against B, over all tasks and each subgroup |
| `overview.tsv` | Resolution rate and token levels per variant | per variant, the share of its trials that resolved their task, and the level of the main agent's and of the subagents' tokens: the geometric mean over tasks of each task's geometric mean over its trials (the thesis's Table 5.1) |
| `comparisons.tsv`, `comparisons.svg` | The comparisons figure | every comparison as a dot with its 95 % interval in three panels: the main agent's and the subagents' token ratios and the difference in resolved tasks; the nine tests say clear or no clear |
| `trust.tsv` | Trust: the four cells | the first correct return's and the wrong last return's cells per variant, with under- and over-reliance and their cases |
| `shares.tsv` | Trust and related shares | each share per variant, with its interval |
| `share-comparisons.tsv` | Shares compared | each share's difference per comparison: over all trials, and as each task's share over the tasks where both had a value |
| `after-correct-return.tsv` | After the first correct return | frontier context processed after the first correct return, by its cell |
| `reactions.tsv` | Reactions to returns | per P variant and all together: first briefs that only unlocked the editing tools, returns kept without a check, the changes behind under-reliance, what came of a changed or kept wrong last return |
| `changed-by-correctness.tsv` | Changed returns by correctness | per P variant and all together: the first correct returns and the wrong last returns, how many of each weren't kept (changed or sent back) and of how many the main agent itself changed at least half of the lines, the shares, and the wrong returns' share minus the correct ones' with its interval |
| `changed-within-task.tsv` | Changed returns by correctness, within a task | all P variants together: the same two differences over the tasks with both kinds of return, each task weighing the same, with their intervals; the tasks with a single wrong return and what they contribute |
| `over-reliance-by-b.tsv` | Over-reliance by how often B resolved the task | per P variant, on the tasks B resolved in at least half its trials, on the others, and on those it never resolved |
| `reliance.tsv`, `reliance.svg` | The reliance figure's points; the reliance figure | per P variant, under-reliance, over-reliance, and over-reliance on the tasks B resolved in at least half its trials: share, cases over the trials that could have it, interval |
| `cost-of-changing.tsv`, `cost-of-changing.svg` | What changing a return costs; the cost of changing figure | per P variant, within a task, the main agent's tokens after the return when it was changed over when it was kept: the first correct return and the wrong last return |
| `contracts.tsv` | Contract tests | P3, P4: validity as a range, both verdicts, all tasks and those with names or criteria; weak and strict |
| `contract-changes.tsv` | Contract tests the implementer changed | P3, P4 and both: trials whose implement handovers changed a contract file, tests removed or altered, whether they were back by the end, the git commands behind removed ones |
| `ratios.tsv` | Secondary measures | compute cost, setup, the ratio of totals, per resolved task, handover measures (brief and return length, idle time and idle time net of queueing) averaged per task |
| `token-types.tsv` | Token types | each agent's cached input, uncached input, output and reasoning, and the last three together, compared task by task; and each type's share of a variant's tokens |
| `token-means.tsv`, `token-means.svg` | Mean tokens per trial, by kind; the token kinds figure | each variant's and agent's mean tokens per trial by kind, the two agents' bars side by side (M and S); a second panel excludes cached input |
| `work-shares.tsv`, `work-shares.svg` | The main agent's tokens by type of work; the types of work figure | each variant's main-agent tokens by type of work, as means per trial and as shares of its mean tokens (`describe.tsv`'s means) |
| `setup-share.tsv` | The setup's share | per P variant, the mean setup tokens over the mean of the main agent's tokens |
| `break-even.tsv` | The break-even ratio | per P variant against B, with its interval |
| `solved-in-both.tsv` | Solved in both variants | the 2×2 outcome table and the ratios over the solved trials, each task weighted by how often both solved it |
| `subgroups.tsv` | Subgroups | the nine tests' measures by interface (three groups and two) and by task age (their solved tasks are in `quality.tsv`) |
| `repetitions.tsv` | Trials behind the results | per variant, for the main results and each check: trials used, trials the check takes out, and how many each task has (a trial without a value for a measure still leaves that measure's average) |
| `counts.tsv` | Counts per variant | trials, unrunnable, stop reasons, collection errors, retries, interrupted attempts, and the rest |
| `describe.tsv` | Every measure per variant | every number and flag of the measures' `trials.tsv`: mean with its interval, median |
| `noise.tsv` | Run-to-run drift | each variant's second calibration round over its first, and outcome flips |
| `noise-split.tsv` | Run noise and the effect differing between tasks | each comparison's spread split in two |
| `detectable.tsv` | Detectable effects | the smallest change a test finds, for the plan's planning spreads and each comparison's calibration spread, with one repetition and with the number used |
| `cost-quality.tsv`, `cost-quality.svg` | The cost–quality plot | one point per variant, compute cost per task against tasks solved |

## The rules

The plan's rules, as the code applies them. Where the plan left a choice, it is said here, and in the ticket's comment for you.

### Averages over the repetitions (`stats.py`, `compare.py`)

The plan's dated note "averages over the repetitions" (2026-12-13, ticket main-runs/02).

- **A task's value** in a variant is the average of its trials, one per repetition:
  - for amounts compared as ratios, the geometric mean;
  - for sums (ratio of totals, per resolved task, break-even), the ordinary mean;
  - for solved, the share of its trials that solved it.
- **A trial leaves its task's average** if it is unrunnable (an infrastructure failure left in `trials/`: its retries ran out; the task itself leaves only if all its trials in a variant are), if its value is unknown, or, for a ratio, if its value is 0. A subagent value of 0 is "no subagent context" (no handover); in a sum it counts as 0.
- **Every task counts the same,** however many trials it has. Only solved in both is weighted.
- **An ungraded time-out or cap hit** (the disk or memory limit stopped the trial) counts as not solved everywhere, also in "accepted but wrong" (`measures/returns.py`). `counts.tsv` still says how many weren't graded. "Broke correct code" stays unknown for it, since nobody tested its final code.
- **Tables that describe trials** count all trials of all repetitions: `trust.tsv`, `shares.tsv`, the first line of `share-comparisons.tsv`, `after-correct-return.tsv`, `contracts.tsv`, `counts.tsv` and `describe.tsv`.
- **Every interval draws tasks,** each with all its trials (the repository bootstrap draws whole repositories). Drawing single trials would treat a task's repetitions as separate tasks, and the intervals would be far too narrow.
- **With one repetition** the results are those of one trial per task and variant.

### Comparisons (`compare.py`)

- **A comparison** pairs its two variants' values task by task. A task leaves it, counted per variant and why, if either variant has no trial left for its value.
- **The estimate** is the geometric mean of the tasks' ratios, first-named variant over the second.
- **The interval** is the 95 % percentile interval of 10,000 paired bootstrap resamples: tasks drawn with replacement, both variants' values of a task kept together. Fewer than 2 tasks give no interval, since every resample would be the same, and no verdict rests on them.
- **The sign-flip test** swaps the two variants' names task by task (a log ratio becomes its negative), and counts the swaps whose mean is at least as far from 0 as the result. With up to 13 tasks (2^13 ≤ 10,000) every swap is tried once, the exact value the random ones approach; otherwise 10,000 random ones, and p = (1 + those as far) / (1 + 10,000).
- **Wilcoxon's signed-rank test,** the robustness check, is exact: tasks without a difference are dropped, tied sizes share their mean rank.
- **Holm's method** corrects the nine tests whose two variants ran, within each check: the sign-flip p values together, and Wilcoxon's apart. Only which variants ran decides the family. A test whose variants ran but that has no task left stays in it, as a p of 1.
- **"Indistinguishable from run-to-run noise"** (the plan's dated note of 2026-12-05): a test with a Holm-adjusted p of 0.05 or more, or any other result whose interval holds a ratio of 1 (a difference of 0).
- **The sensitivity checks** repeat the nine tests, Holm within each, without the trials that had a time-out or cap hit, and without those that needed more than one attempt. A task leaves only if a variant has no trial of it left, which `removed` counts; `repetitions.tsv` counts the trials. The checks' names still say "tasks", as before the repetitions.
- **The side analysis** keeps B's trials, and P trials where the subagent wrote at least half the final code change (`subagent_share` ≥ 0.5) and `shell_write_violations` is 0. A trial whose share is unknown leaves.
- **The repository bootstrap** resamples whole repositories, each with all its tasks, for the nine estimates' intervals; its p values are the main ones.
- **The quality rule:** the paired difference in each task's share of solved trials, over the tasks with an outcome in both, in points, with its interval and the noise label.
  - The label: all of the interval below −10, "a quality cost"; all of it above, "no quality loss larger than 10 points"; otherwise "a quality loss of 10 points is not ruled out".
  - If all of the interval is below 0, the variant does solve fewer tasks, and the last two labels would hide it. They then read "a quality loss, but smaller than 10 points" and "a quality loss, possibly larger than 10 points" (your choice, 2026-12-14; the plan has only the first three).
  - For the five comparisons and P1–P4 against B, with frontier context processed beside it.
  - Over all tasks, then over each subgroup reported apart (by interface, and the tasks newer than Qwen's release, where memorization favours B).

### Each variant at a glance (`overview.py`)

Ticket main-runs/06, your choice of 2026-12-20: the thesis's Table 5.1 gives geometric means, so that dividing two of its rows gives the tested ratio.

- **A level** is one number for a variant's tokens that goes with the comparisons. Each task's value is taken as a comparison takes it (`compare.task_values()`, which the plot's points use too): the geometric mean of its trials, without an unrunnable trial, one whose count is unknown and one with 0 tokens (no handover, for the subagents). The level is the geometric mean of the tasks' values. There is one for the main agent's tokens (`frontier_total`) in every variant, and one for the subagents' (`subagent_total`) in every P variant. The two are never added (ADR 0006).
- **Two variants' levels divide to their comparison's estimate.** Over the same tasks, the ratio of two geometric means is the geometric mean of the tasks' ratios, the estimate of `tests.tsv` and `quality.tsv`.
- **The ordinary means stay in `token-means.tsv`** and the token kinds figure. The figure stacks the kinds, and the kinds' geometric means don't add up to the total's. Two of its rows don't divide to the tested ratio: the largest tasks weigh most in a mean over trials.
- **A task one level has and the comparison lacks:** a comparison leaves out a task if either variant has no value for it. Where only one has none, the other's level still has the task, and the comparison's estimate is not the levels' ratio. `report.md` says above the table whether that happens, for the nine tests and the main agent's four comparisons against B, and names each such comparison and its tasks. `frontier_tasks` and `subagent_tasks` count the tasks each level is over.
- **The resolution rate** is the resolved trials over the variant's trials of all repetitions whose outcome is known, not the mean of its tasks' shares. A time-out or cap hit that was never graded is not resolved. An unrunnable trial and a finished one without a grade have no part, as in the quality rule; `counts.tsv`'s `trials` has them too, so the two differ where a variant has such a trial. In the study none does.

### Verdicts (`verdicts.py`)

- **A direction** is supported or contradicted if the result excludes "no difference" in or against it: the Holm-adjusted p for the nine tests, the 95 % interval otherwise.
- **"About the same"** (P1 vs P0 subagent, P2 vs P0 frontier) uses the test's bootstrap interval and the band 0.80–1.25. If that supports it while the test still finds a difference (Holm-adjusted p < 0.05), the column `small` says "a real but small difference" (your choice, 2026-12-14): with several repetitions the test also finds differences well inside the band.
- **Per solved task:** every verdict on frontier context processed has that ratio beside it, the one of `ratios.tsv` (your choice, 2026-12-14). A variant can use fewer tokens by failing sooner, and this shows it. It rests on sums, since a task nobody solved has no tokens per solved task, so large tasks count more in it than in the verdict.
- **The setup parts** use the interval of `setup_tokens`' geometric-mean ratio.
- **The share parts** (correct returns kept: predictions 4 and 5, and P1's manipulation check) use the interval of the difference over all trials with a value.
- **Contract validity** (prediction 5) uses the difference at both ends of the range, and decides only if both agree. The low end counts "can't be judged" as not valid in both variants, the high end as valid in both: one rule for both, as the range comes from one open question. Pairing P4's high end with P3's low end and the reverse would give the widest range; that is for you to choose (the ticket's comment).
- **P1's manipulation check** is the share of correct returns kept, P1 against P0 (ticket 35: P1's line allows checking and asks to keep correct work; until then it was the share with no return re-checked, `no_recheck`, which stays as a description). It reads "check passed" or "check failed", not a verdict: it is no finding (`decisions.md`, "Compliance flags").
- **A part whose variants didn't both run** is "not tested". A variant that ran but has no result on a task (unrunnable) still counts as run.

### Trust and contracts (`trust.py`)

- **The first correct return** (from the measures): a trial counts in its cell when `under_reliance` has a value. One that had a correct return and has none is left out and counted: a time-out or cap hit before any reaction, or a cell that isn't known without saved diffs.
- **The wrong last return:** `last_return_correct` is false, and `over_reliance` has a value (not cut off by a time-out or cap hit). **Over-reliance** is that flag: the return was kept, checked or not, and the task wasn't resolved (your choice, 2026-12-13; `measures/README.md`).
- **The acceptance rate** pools the returns in a cell over the variant's trials. A trial whose `acceptance_rate` is empty (a return without a cell) leaves.
- **Shares** per variant are over all its trials with a value, with intervals from resampling tasks.
- **A share's comparison** draws tasks from those with a value in either variant, and computes each variant's share over the drawn tasks' trials that have one. This line decides the verdicts. It is repeated over the tasks where both have one, as the paired difference of each task's share.
- **Contract validity** counts the trials of the variants that write contract tests first (`variant_configs.py`, `TESTS_FIRST`) with an implement handover and a verdict of valid, not valid or can't be judged. The others are left out and counted: no implement handover, or "not graded". The low end counts "can't be judged" as not valid, the high end as valid. Weak and strict are counted over the valid contracts, from the grader's lists of returns, which it joins with spaces.
- **Contract tests the implementer changed** (`contract-changes.tsv`, ticket main-runs/03) counts the trials of P3 and P4 by the measures' columns (`measures/README.md`, "The contract's tests"), over all repetitions' trials:
  - the contract file changed: `implementer_contract_lines` above 0 (empty, with no implement handover or no saved diffs, counts as no change);
  - of those, unknown: what happened to the tests isn't known (a handover's diffs or the final code not saved), in no count below;
  - no test changed (no test removed or altered), and tests changed;
  - of the latter, all removed, all back (with all identical), some back and none back (with the task resolved);
  - the trials with a removed test, and those among them whose implementer ran `git stash`, `git checkout` or either. Without `opencode.db` that isn't known: such a trial is counted apart, in neither.

### Reactions to returns (`reactions.py`)

All per P variant and all together, over all repetitions' trials (ticket main-runs/03):
- **Only unlocking:** the first `implement` return changed no line (`lines` 0 in its row of `returns.tsv`) and the subagent wrote no line of the final change (`subagent_share` 0): the brief only unlocked the editing tools.
- **Kept without a check:** returns in the cell "accepted" over all returns with a known cell that weren't cut off (`returns.tsv`).
- **The changes behind under-reliance:** a first correct return that wasn't kept was edited if the main agent changed its lines itself (`redid`), else sent back. The medians of the lines changed and of the return's lines are over these trials; at least half counts those whose changed lines are at least half the return's.
- **A wrong last return,** as in `trust.tsv` (not cut off): changed or kept, each with the trials that resolved the task in the end.
- **Over-reliance by how often B resolved the task:** B's share of solved trials per task, over all repetitions; the tasks it resolved in at least half its trials, in fewer, and never. The share pools the trials and has an interval from resampling tasks.
- **What changing a return costs:** the main agent's tokens after the return (`frontier_after_first_correct` for the first correct return, `frontier_after_last_return` for the wrong last one), within a task. On each task with a changed and a kept trial, the geometric mean of the changed ones over that of the kept ones; then the geometric mean of the tasks' ratios, with an interval from 10,000 resamples of tasks. Kept is the cells "accepted" and "checked and kept". Trials with 0 tokens after the return leave the ratio and the medians. The medians are over all other trials of each kind, whether their task has both or not.

### Changed returns by correctness (`correctness.py`)

Added on 2026-12-29, after the main results were known, at the advisor's request. It is description without a verdict: no test, no noise label, no part in the predictions.

- **The returns** are those `trust.tsv` counts: each trial's first correct return and its wrong last return. A trial can have both.
- **Any change:** the return wasn't kept, as in `trust.tsv` (its cells "overrode unchecked" and "checked and changed").
- **A large change:** the main agent itself changed at least half of the return's lines (`lines` above 0 and `redid_lines` at least `lines` / 2), the rule of `at_least_half` in `reactions.tsv`. A return that was only sent back and one without a line of code are no large change.
- **The shares** are over all the returns of their kind that `trust.tsv` counts, not only the changed ones.
- **Over all trials** (`changed-by-correctness.tsv`): the wrong returns' share minus the correct ones', in percentage points, per P variant and for all together. The interval draws tasks, each with all its trials. A task gives more of one kind than of the other, so this difference also holds how the tasks differ.
- **Within a task** (`changed-within-task.tsv`), all P variants together: a task counts if it has a correct and a wrong return in the same variant, in at least one. The difference is taken in each such variant and averaged over them, and then over the tasks, each weighing the same. The interval draws tasks.
- **A single wrong return** makes a task's share 0 or 100 %. `single_wrong_tasks` counts the tasks with only one in the variants compared, and `single_wrong_points` is their part of the difference: the sum of their differences over the number of all tasks compared.

### The rest (`secondary.py`, `describe.py`, `noise.py`, `plot.py`, `figures.py`)

- **Ratios** are for the five comparisons and P1–P4 against B, all with intervals and no p value:
  - compute cost and setup as geometric-mean ratios;
  - the ratio of totals as the ratio of the sums; a trial without subagent context counts as 0;
  - per resolved task as (Σ of the tasks' mean frontier context processed / Σ of their solved shares) over the same for the other variant;
  - the handover measures averaged over each trial's handovers first, then over the task's trials (its `task` calls whose subagent started): brief and return length, the frontier agent's idle time, and its idle time net of server queueing (`decisions.md`, "Measures", Handover).
  - Re-prompts are mostly 0, so they are no ratio. `describe.tsv` has them per variant.
- **Token types** (your choice, 2026-12-14), for the same pairs, each agent by itself:
  - each type is compared like the totals: a task's trials averaged with the geometric mean, the two variants' ratio per task, the geometric mean of the ratios over the tasks. Comparing averages over the whole benchmark would let the largest tasks decide: in `main`, 10 of the 91 tasks have 44 % of B's tokens.
  - Cached and uncached input are the offline split (`measures/README.md`), not the model server's counts. "Newly computed" is uncached input, output and reasoning, what compute cost rests on. "All types" is `tests.tsv`'s ratio.
  - The types' ratios don't add up to the total's, so the table says how much each type changed, not which part of the total's change it makes.
  - A type's share of a variant's tokens comes from sums. It describes the variant.
- **The setup's share** per P variant: the mean of `setup_tokens` over the mean of `frontier_total`, each over the trials where it is known, as in `describe.tsv`. A trial without an implement handover has no setup, but its main agent's tokens count.
- **The break-even ratio** per P variant: (Σ B's frontier computed − Σ its frontier computed) / Σ its subagent computed, over the tasks both have, with its interval.
- **Solved in both,** conditioned on outcome, with no cut-off:
  - **Weight:** if the two variants solved a task in the shares p and q of their trials, its weight is p·q, the share of all trial pairs, one from each variant, in which both solved it. 5 of 5 and 3 of 5 give 0.6.
  - **Estimate:** the weighted geometric mean of the tasks' ratios, each from the geometric means of the solved trials alone. The interval draws the tasks with a weight above 0, each with its weight.
  - **The 2×2 table** adds up the tasks' shares of pairs: p·q, p·(1 − q), (1 − p)·q and (1 − p)·(1 − q). `weighted_tasks` is how many tasks have a weight above 0.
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
  - The spreads are the planning values 0.4, 0.6 and 0.8, and the calibration's between-variant spread of each comparison. With n repetitions a calibration spread is √(`spread_effect`² + `spread_noise`² ÷ n), from `noise-split.tsv`. A power from the study's own spread, after the fact, isn't given.
  - n is 91 tasks, or the comparison's own in the study.
  - At 0.6 and 91 tasks it gives the plan's 16 % uncorrected and 20 % at 0.05/9.
- **The plot:** x is the geometric mean of compute cost per task (PFLOP, log scale), y the mean of the tasks' solved shares, both from the tasks' averages and with intervals. Six variants are too many to tell apart by colour, so every point has one colour and its variant's name beside it.
- **The thesis's figures** (tickets main-runs/03 and 05) say V0 to V4 and "main agent", as the thesis does; the tables keep P0 to P4.
  - **One look** (`style.py`): every figure is 720 px wide, so that each, scaled to the thesis's text width, prints its text at the same size (about 7 pt at a 15 cm text width); Helvetica at 12 px; no title, since the thesis's caption carries it. The colours are eight categorical colours in a fixed order, the first four those the token kinds had, ordered so that neighbours stay apart for colour-blind readers; a ninth type of work, other, is grey. The drafts' muted colours were not used: two of their nine, and two of the three reliance series, are hard to tell apart even with full colour vision. A series keeps its colour and marker in every figure: the first correct return a blue circle, the wrong last return an orange square, the third series of Figure F.2 an aqua diamond. Intervals are 2 px grey lines without caps, the line at no difference is dashed and always labelled, and text is never in a series colour; a label inside a block is white or near-black, whichever contrasts more with it.
  - **The comparisons figure** (Figure 5.1) draws `comparisons.tsv`: the five comparisons, then V1 to V4 against B, as dots with their 95 % intervals and a line at no difference. The main agent's ratios and the difference in resolved tasks come from `quality.tsv`'s rows over all tasks and the main agent's token ratios there, the subagents' ratios from `tests.tsv`. The nine tests say "clear" where the Holm-adjusted p of `tests.tsv` is below 0.05 (its `noise` column empty), else "no clear". B has no subagents, so the subagents' panel has the five comparisons only.
  - **The token kinds figure** (Figure 5.2) draws `token-means.tsv`: the mean tokens per trial of each kind, over the trials where all four kinds are known, as stacked bars; the main agent's bar and the subagents' stand side by side and are never added (ADR 0006). A second panel, "Excluding cached input", has the new tokens alone (uncached input, output, reasoning), which the cached input would otherwise hide. Below the bars, M marks the main agent's and S the subagents'; the figure says no more, since the thesis's caption explains them (tickets main-runs/04 and 05).
  - **The types of work figure** (Figure F.1) draws `work-shares.tsv`: one bar per variant, B and V0 to V4, its blocks each type of work's mean tokens per trial over the mean of the main agent's tokens, as in `describe.tsv`; they add up to all of them, since the types and the fixed prompt split every call (`measures/README.md`). Contract tests are writing them in V3 and approving them in V4; B's checks of its own work count as exploring (checking needs an implement return). A block prints its share where the text fits with 6 px on either side; the legend names all nine types.
  - **The reliance figure** (Figure F.2) draws `reliance.tsv`: per P variant, under-reliance and over-reliance from `trust.tsv`, and over-reliance on the tasks B resolved in at least half its trials from `over-reliance-by-b.tsv`, whose tasks come from B's trials in the repetitions analysed; each a dot with its interval on one percentage axis from 0, its share and its cases over the trials that could have it on the right.
  - **The cost of changing figure** (Figure F.3) draws `cost-of-changing.tsv`: per P variant, the within-task ratio for the first correct return and the wrong last return, each a dot with its interval on a log axis with a line at 1, its ratio and the tasks with both on the right. A ratio without a task with both has no dot and a dash.

## Checks

**On the laptop** (`uv run pytest analysis`), 151 tests:
- `test_analysis_stats.py`: the statistics on worked examples:
  - the sign-flip p of five tasks (10 of 32 swaps, counted by hand);
  - Wilcoxon's rank sums (25 subsets of 1..8, counted by hand);
  - Holm's step-down;
  - t quantiles from the tables;
  - the plan's 16 % and 20 %.
- `test_analysis_compare.py`, `test_analysis_trust.py`, `test_analysis_reactions.py`, `test_analysis_correctness.py`, `test_analysis_verdicts.py`, `test_analysis_secondary.py`, `test_analysis_describe.py`, `test_analysis_overview.py`, `test_analysis_noise.py`, `test_analysis_plot.py`, `test_analysis_figures.py`: each rule on small hand-made studies (`tests/made_study.py`), with one repetition and with several.
- `test_analysis_command.py`: the command end to end on `made.py`'s tables (91 tasks, six variants, the calibration, 1,000 resamples), with one repetition and with four:
  - every output is written, listed, and its columns explained;
  - the built-in effects are found;
  - the comparisons with no effect built in are labelled noise, with an interval that holds 1;
  - trials the relay disagrees with count;
  - the changed returns by correctness are the cells of `trust.tsv`, and the large changes of correct ones `reactions.tsv`'s `at_least_half`;
  - four repetitions give a narrower interval than one in all nine tests, each holding the effect built in;
  - the report names the repetitions;
  - the five figures draw their tables' rows, and each variant's types of work add up to all its tokens;
  - with four repetitions, two variants' levels in `overview.tsv` divide to the estimate of each of the nine tests and of the main agent's four comparisons against B, and the report says that every comparison is over the tasks of both its levels; with one, the report names exactly the comparisons whose levels don't divide to the estimate (all thirteen, with seed 1);
  - the overview's resolution rate is `counts.tsv`'s resolved over its trials without the unrunnable ones (the made-up study grades every trial that ran);
  - a repetition that lacks trials, an `attempts.tsv` missing or from another repetition, or a repeated name stops the command.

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

**With five made-up repetitions** (`python -m analysis.made --repetitions 5`, the same seed and resamples), the intervals are about a third narrower:

| Comparison | Built in | One repetition | Five |
|---|---|---|---|
| P0 vs B, frontier | 0.70 | 0.66 (0.59–0.75) | 0.66 (0.61–0.71) |
| P1 vs P0, frontier | 0.90 | 0.92 (0.81–1.03) | 0.92 (0.85–1.00) |
| P3 vs P2, frontier | 0.85 | 0.83 (0.75–0.93) | 0.81 (0.76–0.87) |
| P2 vs P0, frontier | 1.00 | 0.97 (0.87–1.09) | 1.04 (0.96–1.12) |
| P4 vs P3, frontier | 1.00 | 1.03 (0.92–1.15) | 1.05 (0.97–1.14) |
| P2 vs P0, subagent | 1.30 | 1.35 (1.18–1.54) | 1.30 (1.21–1.40) |
| P4 vs P3, subagent | 1.30 | 1.09 (0.96–1.24) | 1.27 (1.19–1.36) |

P1 vs P0's 10 % stays inconclusive with five (Holm-adjusted p 0.18): it is about the smallest drop a test finds there.

**On the study's trials** (2026-12-13, ticket main-runs/02):
- **`main` alone** gives every number of the analysis before the repetitions (2026-12-10) again, the plot included, with two differences:
  - over-reliance, by its new rule: 11 of 33 (P0), 26 of 40 (P1), 16 of 36 (P2), 11 of 35 (P3) and 13 of 37 (P4), 0 in all before;
  - the outcome flips of B and P1 in `noise.tsv`, over 20 tasks instead of 19: `calibration-1`'s two ungraded cap hits now count as not solved.

  New are `repetitions.tsv`, `token-types.tsv` and the columns `repetitions` (`detectable.tsv`), `tasks` (`share-comparisons.tsv`), `weighted_tasks` (`solved-in-both.tsv`), `small` and `per_solved` with its interval (`predictions.tsv`).
- **`main` and the two calibration rounds as three repetitions,** a trial run only: a separate script that shares no code with the analysis got the same 71 numbers (ratios, totals, per resolved task, solved shares, solved in both, correct returns kept on both lines, brief length, break-even, the plot's points).

**On the study's trials** (2026-12-16, ticket main-runs/03): over `main` to `main-8`, measured again with the new columns, every number the ticket expects comes out (its "Expected numbers"; the results session's scripts in `context/tickets/main-runs/03-reference/` gave them):
- the contract tests the implementer changed and the git commands, in V3 and V4;
- only unlocking, kept without a check, the changes behind under-reliance and what came of the wrong last return (84 of 793 changed and 26 of 671 kept resolved the task: the ticket's 794 and 675 included the 5 trials a time-out or cap hit cut off, which `trust.tsv` leaves out);
- over-reliance by how often B resolved the task, what changing the first correct return costs (the intervals within 0.01 of the scripts', whose draws differ) and the setup's share.

Every table that was there before is the same as in `trials/analysis-main-to-main-8` of 2026-12-16, except the redo and editing tokens of V3 and V4 in `describe.tsv` (`measures/README.md`, the types of work: two trials). Both figures were rendered and looked at.

**On the study's trials** (2026-12-20, ticket main-runs/06): over `main` to `main-11` (6,006 trials):
- the ratio of two variants' levels in `overview.tsv` is the estimate of each of the nine tests (`tests.tsv`, check main) and of the main agent's four comparisons against B (`quality.tsv`), to a relative difference of at most 2·10⁻¹⁵. V3 over V2 is 1.542 / 1.363 million = 1.13 for the main agent; the means over trials gave 2.78 / 2.60 = 1.07;
- every level and every comparison is over all 91 tasks, so the report names no comparison;
- the resolution rates are `counts.tsv`'s resolved over its 1,001 trials per variant;
- every file that was there before is the same byte for byte as in `trials/analysis-main-to-main-11` of 2026-12-19, `token-means.tsv`, `cost-quality.tsv` and all six figures among them, except the three that list the outputs: `outputs.tsv`, `columns.tsv` and `report.md` gained the new table's lines and lost none.

**On the study's trials** (2026-12-29, changed returns by correctness): over `main` to `main-11`, from their `trials.tsv` and `returns.tsv` alone:
- any change: 1,445 of 2,952 correct returns and 1,093 of 2,043 wrong ones, +4.5 points (−4.8 to +14.0) over all trials and +7.1 (−3.8 to +18.0) within a task;
- a large change: 277 of the correct ones and 223 of the wrong ones, +1.5 points (−2.1 to +5.3) over all trials and +12.7 (+4.9 to +20.9) within a task;
- 67 tasks have both kinds of return in a variant. 13 of them have a single wrong return there, and make 6.4 of the 12.7 points (4.1 of the 7.1 for any change);
- a separate script that shares no code with the analysis and draws other random numbers got the same counts and estimates, and intervals whose ends are at most 0.3 points away.

A full run on 2026-12-29 gave every other file in `trials/analysis-main-to-main-11` the same byte for byte. Its `outputs.tsv`, `columns.tsv` and `report.md` are now from that run and include the two new tables.

**On real tables:** job 3486859's six spack trials (ticket 19, all six variants on one task), measured again with the new column, ran end to end. P4's trial there has stop reason infrastructure, so it counts as unrunnable and leaves P4's comparisons. With one task there is no interval, so no part is decided.

**The pilot** (ticket 24) runs the parser, the measures and this analysis on its trials. Once its measures exist, on the laptop:

```
cd cluster && uv run python -m analysis ../trials/pilot/measures --out ../trials/pilot/analysis --attempts ../trials/pilot/attempts.tsv
```
