# Analysis

Written by `python -m analysis` (tickets 27 and main-runs/02) from:

- `measures: ../trials/main/measures`
- `measures: ../trials/main-2/measures`
- `measures: ../trials/main-3/measures`
- `measures: ../trials/main-4/measures`
- `measures: ../trials/main-5/measures`
- `measures: ../trials/main-6/measures`
- `measures: ../trials/main-7/measures`
- `measures: ../trials/main-8/measures`
- `measures: ../trials/main-9/measures`
- `measures: ../trials/main-10/measures`
- `measures: ../trials/main-11/measures`
- `attempts: ../trials/main/attempts.tsv`
- `attempts: ../trials/main-2/attempts.tsv`
- `attempts: ../trials/main-3/attempts.tsv`
- `attempts: ../trials/main-4/attempts.tsv`
- `attempts: ../trials/main-5/attempts.tsv`
- `attempts: ../trials/main-6/attempts.tsv`
- `attempts: ../trials/main-7/attempts.tsv`
- `attempts: ../trials/main-8/attempts.tsv`
- `attempts: ../trials/main-9/attempts.tsv`
- `attempts: ../trials/main-10/attempts.tsv`
- `attempts: ../trials/main-11/attempts.tsv`
- `calibration round 1: ../trials/calibration-1/measures`
- `calibration round 2: ../trials/calibration-2/measures`

- Repetitions: 11 (main, main-2, main-3, main-4, main-5, main-6, main-7, main-8, main-9, main-10, main-11). A task's value in a variant is the average of its trials over them; repetitions.tsv says how many each task has.
- Variants that ran: B, P0, P1, P2, P3, P4. The nine tests' family has the 9 whose two variants ran.

Every file, with its label (`outputs.tsv`):

- **Verdicts:** `predictions.tsv`. One verdict per predicted part (analysis-plan.md, "Predictions"), with the noise label and, for frontier context processed, the quality label and the ratio per solved task.
- **The nine tests and their checks:** `tests.tsv`. Frontier context processed in the five comparisons and subagent context processed in the four after P0 vs B: the geometric-mean ratio with its paired bootstrap interval, the sign-flip p value and Holm's correction, Wilcoxon's as the robustness check; then the same without the trials with a time-out or cap hit, without retried trials, in the side analysis (protocol held), and with the repository-level bootstrap. A task leaves a check only if a variant has no trial of it left (repetitions.tsv counts the trials).
- **The quality rule:** `quality.tsv`. The paired difference in solved tasks, with its interval, its label and the noise label, for the five comparisons and each P variant against B, over all tasks and over each subgroup reported apart; frontier context processed beside it.
- **Resolution rate and token levels per variant:** `overview.tsv`. Per variant, the share of its trials over all repetitions that resolved their task, and each agent's level of tokens: the geometric mean over the tasks of each task's value, itself the geometric mean of its trials, as the comparisons take it, so that two variants' levels divide to their comparison's estimate (the table view of the thesis's Table 5.1); the two agents are never added together.
- **The comparisons figure's points:** `comparisons.tsv`. Each comparison's estimate and 95 % interval in the three panels of comparisons.svg: the main agent's and the subagents' token ratios (tests.tsv, and quality.tsv's frontier columns against B) and the difference in resolved tasks (quality.tsv, all tasks); the nine tests say clear or no clear (the table view of comparisons.svg).
- **Trust: the four cells:** `trust.tsv`. Per variant, the first correct return's cell and the wrong last return's cell, counted over the trials of all repetitions; under-reliance and over-reliance with intervals from resampling tasks.
- **Trust and related shares:** `shares.tsv`. Per variant, each share over the trials of all repetitions, with its interval from resampling tasks (the shares' meanings are in report.md).
- **Shares compared:** `share-comparisons.tsv`. Each share's difference between the two variants of each comparison: pooled over the trials of all repetitions, and as each task's share over the tasks where both had a value.
- **After the first correct return:** `after-correct-return.tsv`. Frontier context processed after the first correct return, by its cell, over the trials of all repetitions: what checking and keeping it, or changing it, took.
- **Reactions to returns:** `reactions.tsv`. Per P variant and all together, over the trials of all repetitions: first briefs that only unlocked the editing tools, returns kept without a check, the changes behind under-reliance, and what came of a changed or kept wrong last return.
- **Changed returns by correctness:** `changed-by-correctness.tsv`. Per P variant and all together, over the trials of all repetitions: how many first correct returns and wrong last returns weren't kept (the main agent changed lines of them or sent them back), and of how many it changed at least half of the lines itself; and the wrong returns' share minus the correct ones', with its interval from resampling tasks.
- **Changed returns by correctness, within a task:** `changed-within-task.tsv`. All P variants together: the same difference over the tasks that have both kinds of return in a variant, each task weighing the same, with its interval; and how many of those tasks have a single wrong return, and what they contribute to it.
- **Over-reliance by how often B resolved the task:** `over-reliance-by-b.tsv`. Per P variant, over-reliance on the tasks B resolved in at least half its trials over all repetitions, on the others, and on those B never resolved.
- **The reliance figure's points:** `reliance.tsv`. Per P variant, under-reliance and over-reliance (trust.tsv) and over-reliance on the tasks B resolved in at least half its trials (over-reliance-by-b.tsv), each with its cases over the trials that could have it and its interval (the table view of reliance.svg).
- **What changing a return costs:** `cost-of-changing.tsv`. Per P variant, within a task: the main agent's tokens after the return in the trials that changed it over those that kept it, for the first correct return and the wrong last return; and the medians over all trials (the table view of cost-of-changing.svg).
- **Contract tests:** `contracts.tsv`. P3 and P4, over the trials of all repetitions: validity as a range, from the trial's own correct code or the official fix and from the official fix alone, for all tasks and for the tasks that define names or acceptance criteria; weak and strict contracts.
- **Contract tests the implementer changed:** `contract-changes.tsv`. P3 and P4, over the trials of all repetitions: the trials whose implement handovers changed a contract file, the tests they removed or altered, whether those were back by the end, and the git commands the implementer ran.
- **Secondary measures:** `ratios.tsv`. Compute cost, setup, the ratio of totals, frontier context per resolved task, and the handover measures averaged per task, for the five comparisons and each P variant against B.
- **Token types:** `token-types.tsv`. Each agent's cached input, uncached input, output and reasoning, and the last three together, compared task by task like the totals, for the five comparisons and each P variant against B; and each type's share of a variant's tokens.
- **Mean tokens per trial, by kind:** `token-means.tsv`. Per variant and agent, over the trials of all repetitions: the mean cached input, uncached input, output and reasoning, the new tokens and all together (the table view of token-means.svg); the two agents are never added together.
- **The main agent's tokens by type of work:** `work-shares.tsv`. Per variant, each type of work's mean tokens per trial over the mean of the main agent's tokens, from describe.tsv (the table view of work-shares.svg).
- **The setup's share:** `setup-share.tsv`. Per P variant, over the trials of all repetitions: the mean setup tokens over the mean of the main agent's tokens.
- **The break-even ratio:** `break-even.tsv`. Per P variant against B, with its interval.
- **Solved in both variants:** `solved-in-both.tsv`. Conditioned on outcome: the 2×2 outcome table and the ratios over the trials that solved their task, each task weighted by how often both variants solved it.
- **Subgroups:** `subgroups.tsv`. The nine tests' measures by interface, in three groups and in two (reported apart), and by whether the task is newer than Qwen's release (contamination), as intervals; their solved tasks are in quality.tsv.
- **Trials behind the results:** `repetitions.tsv`. Per variant, for the main results and each check: the trials used, those the check takes out, and how many trials each task has.
- **Counts per variant:** `counts.tsv`. Over the trials of all repetitions: unrunnable ones, stop reasons, collection errors, retries and interrupted attempts, trials without subagent context or without an implement handover.
- **Every measure per variant:** `describe.tsv`. Every number and flag of the measures' trials.tsv, per variant, over the trials of all repetitions: known values, mean with its interval, median.
- **Run-to-run drift:** `noise.tsv`. The calibration batch: each variant's second round over its first, the spread of the drift, and how often the outcome flips.
- **Run noise and the effect differing between tasks:** `noise-split.tsv`. The calibration batch: each comparison's spread over tasks, split into run-to-run noise and the effect differing from task to task.
- **Detectable effects:** `detectable.tsv`. The smallest decrease and increase a test finds with 80 % power, for the plan's planning spreads and each comparison's spread in the calibration batch, for one repetition and for the number used.
- **The cost–quality plot's points:** `cost-quality.tsv`. Per variant, from its tasks' averages: compute cost per task and the share solved, each with its interval (the table view of cost-quality.svg).
- **The comparisons figure:** `comparisons.svg`. Every comparison as a dot with its 95 % interval: the main agent's and the subagents' token ratios and the difference in resolved tasks, the nine tests marked clear or no clear.
- **The token kinds figure:** `token-means.svg`. Each variant's mean tokens per trial, split into cached input, uncached input, output and reasoning, the main agent's (M) and the subagents' (S) bars side by side; a second panel excludes cached input.
- **The types of work figure:** `work-shares.svg`. One bar per variant: the main agent's tokens split by type of work, each type's share printed where it fits.
- **The reliance figure:** `reliance.svg`. Per P variant, under-reliance, over-reliance, and over-reliance on the tasks B resolved in at least half its trials, as dots with their 95 % intervals; each one's share and cases over trials beside it.
- **The cost of changing figure:** `cost-of-changing.svg`. Per P variant, within a task, the main agent's tokens after a changed return over a kept one, for the first correct return and the wrong last return, with 95 % intervals on a log scale; the ratio and the tasks with both beside it.
- **The cost–quality plot:** `cost-quality.svg`. One point per variant: compute cost per task against tasks solved, with 95 % intervals.
- **Columns:** `columns.tsv`. What every column of every table means.
- **Report:** `report.md`. Every table above under its label.
- **Outputs:** `outputs.tsv`. This list.

## Verdicts

`predictions.tsv`: One verdict per predicted part (analysis-plan.md, "Predictions"), with the noise label and, for frontier context processed, the quality label and the ratio per solved task.

| number | comparison | part | rule | measure | estimate | low | high | p_holm | high_end_estimate | high_end_low | high_end_high | verdict | noise | small | quality | per_solved | per_solved_low | per_solved_high |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | P0 vs B | Frontier context processed ↓ | test | frontier_total | 0.77 | 0.73 | 0.813 | 0.0009 |  |  |  | supported |  |  | no quality loss larger than 10 points | 0.739 | 0.691 | 0.791 |
| 2 | P1 vs P0 | Frontier ↓ (it redoes less) | test | frontier_total | 0.997 | 0.954 | 1.04 | 0.8829 |  |  |  | inconclusive | indistinguishable from run-to-run noise |  | no quality loss larger than 10 points | 1.02 | 0.958 | 1.09 |
| 2 | P1 vs P0 | Subagent about the same | about the same | subagent_total | 1.08 | 0.984 | 1.19 | 0.5471 |  |  |  | supported | indistinguishable from run-to-run noise |  |  |  |  |  |
| 3 | P2 vs P0 | Frontier setup ↑ | interval | setup_tokens | 0.999 | 0.957 | 1.04 |  |  |  |  | inconclusive | indistinguishable from run-to-run noise |  |  |  |  |  |
| 3 | P2 vs P0 | Frontier total about the same | about the same | frontier_total | 0.976 | 0.928 | 1.03 | 0.6783 |  |  |  | supported | indistinguishable from run-to-run noise |  | no quality loss larger than 10 points | 1.03 | 0.949 | 1.1 |
| 3 | P2 vs P0 | Subagent ↑ | test | subagent_total | 1.98 | 1.81 | 2.18 | 0.0009 |  |  |  | supported |  |  |  |  |  |  |
| 4 | P3 vs P2 | Frontier setup ↑ | interval | setup_tokens | 1.31 | 1.24 | 1.39 |  |  |  |  | supported |  |  |  |  |  |  |
| 4 | P3 vs P2 | Frontier total ↓ | test | frontier_total | 1.13 | 1.07 | 1.19 | 0.0009 |  |  |  | contradicted |  |  | no quality loss larger than 10 points | 1.07 | 0.996 | 1.15 |
| 4 | P3 vs P2 | Correct returns kept ↑ | share | correct returns kept | -3.91 | -8.95 | 0.838 |  |  |  |  | inconclusive | indistinguishable from run-to-run noise |  |  |  |  |  |
| 4 | P3 vs P2 | Subagent ↑ | test | subagent_total | 1.16 | 1.03 | 1.31 | 0.1040 |  |  |  | inconclusive | indistinguishable from run-to-run noise |  |  |  |  |  |
| 5 | P4 vs P3 | Frontier ↓ | test | frontier_total | 0.97 | 0.931 | 1.01 | 0.5471 |  |  |  | inconclusive | indistinguishable from run-to-run noise |  | no quality loss larger than 10 points | 0.934 | 0.881 | 0.996 |
| 5 | P4 vs P3 | Frontier setup ↓ | interval | setup_tokens | 0.929 | 0.887 | 0.972 |  |  |  |  | supported |  |  |  |  |  |  |
| 5 | P4 vs P3 | Correct returns kept slightly ↓ | share | correct returns kept | 8.3 | 3.71 | 13.1 |  |  |  |  | contradicted |  |  |  |  |  |  |
| 5 | P4 vs P3 | Subagent ↑ | test | subagent_total | 2.16 | 1.94 | 2.4 | 0.0009 |  |  |  | supported |  |  |  |  |  |  |
| 5 | P4 vs P3 | Contract validity ↓ | range | contract valid | 3.8 | -0.0999 | 7.79 |  | 3.2 | -0.799 | 7.29 | inconclusive | indistinguishable from run-to-run noise |  |  |  |  |  |
| 0 | P1 vs P0 | Manipulation check: P1 keeps more correct returns (correct returns kept ↑) | share | correct returns kept | -2.15 | -6.51 | 2.2 |  |  |  |  | inconclusive | indistinguishable from run-to-run noise |  |  |  |  |  |

## The nine tests and their checks

`tests.tsv`: Frontier context processed in the five comparisons and subagent context processed in the four after P0 vs B: the geometric-mean ratio with its paired bootstrap interval, the sign-flip p value and Holm's correction, Wilcoxon's as the robustness check; then the same without the trials with a time-out or cap hit, without retried trials, in the side analysis (protocol held), and with the repository-level bootstrap. A task leaves a check only if a variant has no trial of it left (repetitions.tsv counts the trials).

| check | comparison | measure | tasks | left_out | left_out_why | removed | estimate | low | high | p | p_holm | p_wilcoxon | p_wilcoxon_holm | noise |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| main | P0 vs B | frontier_total | 91 | 0 |  | 0 | 0.77 | 0.73 | 0.813 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| main | P1 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.997 | 0.954 | 1.04 | 0.8829 | 0.8829 | 0.3154 | 0.7405 | indistinguishable from run-to-run noise |
| main | P2 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.976 | 0.928 | 1.03 | 0.3392 | 0.6783 | 0.2735 | 0.7405 | indistinguishable from run-to-run noise |
| main | P3 vs P2 | frontier_total | 91 | 0 |  | 0 | 1.13 | 1.07 | 1.19 | 0.0001 | 0.0009 | 0.0000 | 0.0002 |  |
| main | P4 vs P3 | frontier_total | 91 | 0 |  | 0 | 0.97 | 0.931 | 1.01 | 0.1545 | 0.5471 | 0.1851 | 0.7405 | indistinguishable from run-to-run noise |
| main | P1 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.08 | 0.984 | 1.19 | 0.1368 | 0.5471 | 0.2000 | 0.7405 | indistinguishable from run-to-run noise |
| main | P2 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.98 | 1.81 | 2.18 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| main | P3 vs P2 | subagent_total | 91 | 0 |  | 0 | 1.16 | 1.03 | 1.31 | 0.0208 | 0.1040 | 0.0193 | 0.0967 | indistinguishable from run-to-run noise |
| main | P4 vs P3 | subagent_total | 91 | 0 |  | 0 | 2.16 | 1.94 | 2.4 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| without tasks with a time-out or cap hit | P0 vs B | frontier_total | 91 | 0 |  | 0 | 0.767 | 0.727 | 0.81 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| without tasks with a time-out or cap hit | P1 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.996 | 0.953 | 1.04 | 0.8584 | 0.8584 | 0.3097 | 0.8153 | indistinguishable from run-to-run noise |
| without tasks with a time-out or cap hit | P2 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.976 | 0.928 | 1.03 | 0.3564 | 0.7127 | 0.2876 | 0.8153 | indistinguishable from run-to-run noise |
| without tasks with a time-out or cap hit | P3 vs P2 | frontier_total | 91 | 0 |  | 0 | 1.13 | 1.07 | 1.19 | 0.0001 | 0.0009 | 0.0000 | 0.0002 |  |
| without tasks with a time-out or cap hit | P4 vs P3 | frontier_total | 91 | 0 |  | 0 | 0.972 | 0.934 | 1.01 | 0.1608 | 0.6431 | 0.2000 | 0.8001 | indistinguishable from run-to-run noise |
| without tasks with a time-out or cap hit | P1 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.07 | 0.972 | 1.18 | 0.1778 | 0.6431 | 0.2718 | 0.8153 | indistinguishable from run-to-run noise |
| without tasks with a time-out or cap hit | P2 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.96 | 1.79 | 2.17 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| without tasks with a time-out or cap hit | P3 vs P2 | subagent_total | 91 | 0 |  | 0 | 1.16 | 1.03 | 1.32 | 0.0197 | 0.0985 | 0.0193 | 0.0967 | indistinguishable from run-to-run noise |
| without tasks with a time-out or cap hit | P4 vs P3 | subagent_total | 91 | 0 |  | 0 | 2.16 | 1.95 | 2.39 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| without retried tasks | P0 vs B | frontier_total | 91 | 0 |  | 0 | 0.771 | 0.731 | 0.813 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| without retried tasks | P1 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.996 | 0.953 | 1.04 | 0.8522 | 0.8522 | 0.2770 | 0.7352 | indistinguishable from run-to-run noise |
| without retried tasks | P2 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.975 | 0.928 | 1.02 | 0.3260 | 0.6519 | 0.2666 | 0.7352 | indistinguishable from run-to-run noise |
| without retried tasks | P3 vs P2 | frontier_total | 91 | 0 |  | 0 | 1.13 | 1.07 | 1.19 | 0.0001 | 0.0009 | 0.0000 | 0.0001 |  |
| without retried tasks | P4 vs P3 | frontier_total | 91 | 0 |  | 0 | 0.97 | 0.931 | 1.01 | 0.1501 | 0.6003 | 0.1799 | 0.7196 | indistinguishable from run-to-run noise |
| without retried tasks | P1 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.07 | 0.977 | 1.18 | 0.1616 | 0.6003 | 0.2451 | 0.7352 | indistinguishable from run-to-run noise |
| without retried tasks | P2 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.98 | 1.8 | 2.18 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| without retried tasks | P3 vs P2 | subagent_total | 91 | 0 |  | 0 | 1.16 | 1.02 | 1.32 | 0.0194 | 0.0970 | 0.0193 | 0.0967 | indistinguishable from run-to-run noise |
| without retried tasks | P4 vs P3 | subagent_total | 91 | 0 |  | 0 | 2.15 | 1.94 | 2.39 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| side analysis: subagent wrote at least half, no shell-write violation | P0 vs B | frontier_total | 91 | 0 |  | 0 | 0.745 | 0.706 | 0.788 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| side analysis: subagent wrote at least half, no shell-write violation | P1 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.997 | 0.951 | 1.05 | 0.9187 | 0.9187 | 0.5245 | 1.0000 | indistinguishable from run-to-run noise |
| side analysis: subagent wrote at least half, no shell-write violation | P2 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.951 | 0.901 | 1.01 | 0.0757 | 0.3785 | 0.0514 | 0.2572 | indistinguishable from run-to-run noise |
| side analysis: subagent wrote at least half, no shell-write violation | P3 vs P2 | frontier_total | 91 | 0 |  | 0 | 1.15 | 1.09 | 1.22 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| side analysis: subagent wrote at least half, no shell-write violation | P4 vs P3 | frontier_total | 91 | 0 |  | 0 | 0.981 | 0.943 | 1.02 | 0.3418 | 0.7268 | 0.5611 | 1.0000 | indistinguishable from run-to-run noise |
| side analysis: subagent wrote at least half, no shell-write violation | P1 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.08 | 0.983 | 1.18 | 0.1212 | 0.4848 | 0.2248 | 0.8990 | indistinguishable from run-to-run noise |
| side analysis: subagent wrote at least half, no shell-write violation | P2 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.91 | 1.74 | 2.09 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| side analysis: subagent wrote at least half, no shell-write violation | P3 vs P2 | subagent_total | 91 | 0 |  | 0 | 1.08 | 0.95 | 1.22 | 0.2423 | 0.7268 | 0.2700 | 0.8990 | indistinguishable from run-to-run noise |
| side analysis: subagent wrote at least half, no shell-write violation | P4 vs P3 | subagent_total | 91 | 0 |  | 0 | 2.27 | 2.01 | 2.57 | 0.0001 | 0.0009 | 0.0000 | 0.0000 |  |
| repository bootstrap | P0 vs B | frontier_total | 91 | 0 |  | 0 | 0.77 | 0.732 | 0.813 |  |  |  |  |  |
| repository bootstrap | P1 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.997 | 0.949 | 1.04 |  |  |  |  | indistinguishable from run-to-run noise |
| repository bootstrap | P2 vs P0 | frontier_total | 91 | 0 |  | 0 | 0.976 | 0.93 | 1.03 |  |  |  |  | indistinguishable from run-to-run noise |
| repository bootstrap | P3 vs P2 | frontier_total | 91 | 0 |  | 0 | 1.13 | 1.07 | 1.19 |  |  |  |  |  |
| repository bootstrap | P4 vs P3 | frontier_total | 91 | 0 |  | 0 | 0.97 | 0.93 | 1.01 |  |  |  |  | indistinguishable from run-to-run noise |
| repository bootstrap | P1 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.08 | 0.986 | 1.18 |  |  |  |  | indistinguishable from run-to-run noise |
| repository bootstrap | P2 vs P0 | subagent_total | 91 | 0 |  | 0 | 1.98 | 1.81 | 2.2 |  |  |  |  |  |
| repository bootstrap | P3 vs P2 | subagent_total | 91 | 0 |  | 0 | 1.16 | 1.01 | 1.33 |  |  |  |  |  |
| repository bootstrap | P4 vs P3 | subagent_total | 91 | 0 |  | 0 | 2.16 | 1.94 | 2.41 |  |  |  |  |  |

## The quality rule

`quality.tsv`: The paired difference in solved tasks, with its interval, its label and the noise label, for the five comparisons and each P variant against B, over all tasks and over each subgroup reported apart; frontier context processed beside it.

| subset | comparison | tasks | left_out | left_out_why | solved_a | solved_b | difference_points | low | high | label | noise | frontier_estimate | frontier_low | frontier_high | frontier_p_holm | frontier_noise |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all tasks | P0 vs B | 91 | 0 |  | 0.614 | 0.608 | 0.6 | -1.6 | 2.8 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.77 | 0.73 | 0.813 | 0.0009 |  |
| all tasks | P1 vs P0 | 91 | 0 |  | 0.613 | 0.614 | -0.1 | -2.4 | 2.2 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.997 | 0.954 | 1.04 | 0.883 | indistinguishable from run-to-run noise |
| all tasks | P2 vs P0 | 91 | 0 |  | 0.607 | 0.614 | -0.7 | -3 | 1.7 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.976 | 0.928 | 1.03 | 0.678 | indistinguishable from run-to-run noise |
| all tasks | P3 vs P2 | 91 | 0 |  | 0.609 | 0.607 | 0.2 | -1.8 | 2.2 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.13 | 1.07 | 1.19 | 0.0009 |  |
| all tasks | P4 vs P3 | 91 | 0 |  | 0.618 | 0.609 | 0.9 | -1.3 | 3.1 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.97 | 0.931 | 1.01 | 0.547 | indistinguishable from run-to-run noise |
| all tasks | P1 vs B | 91 | 0 |  | 0.613 | 0.608 | 0.5 | -1.7 | 2.8 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.767 | 0.724 | 0.816 |  |  |
| all tasks | P2 vs B | 91 | 0 |  | 0.607 | 0.608 | -0.1 | -2.4 | 2.2 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.751 | 0.707 | 0.799 |  |  |
| all tasks | P3 vs B | 91 | 0 |  | 0.609 | 0.608 | 0.1 | -2.1 | 2.4 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.85 | 0.802 | 0.899 |  |  |
| all tasks | P4 vs B | 91 | 0 |  | 0.618 | 0.608 | 1.0 | -1.6 | 3.5 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.825 | 0.778 | 0.875 |  |  |
| interface: spec | P0 vs B | 18 | 0 |  | 0.823 | 0.818 | 0.5 | -2.02 | 3.03 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.8 | 0.701 | 0.901 |  |  |
| interface: spec | P1 vs P0 | 18 | 0 |  | 0.823 | 0.823 | 0.0 | -2.02 | 2.02 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.914 | 0.857 | 0.982 |  |  |
| interface: spec | P2 vs P0 | 18 | 0 |  | 0.808 | 0.823 | -1.5 | -3.54 | 0.505 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.952 | 0.851 | 1.07 |  | indistinguishable from run-to-run noise |
| interface: spec | P3 vs P2 | 18 | 0 |  | 0.823 | 0.808 | 1.5 | -1.01 | 4.55 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.11 | 1.01 | 1.21 |  |  |
| interface: spec | P4 vs P3 | 18 | 0 |  | 0.803 | 0.823 | -2.0 | -5.05 | 0.505 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.949 | 0.863 | 1.04 |  | indistinguishable from run-to-run noise |
| interface: spec | P1 vs B | 18 | 0 |  | 0.823 | 0.818 | 0.5 | -1.52 | 2.53 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.731 | 0.652 | 0.829 |  |  |
| interface: spec | P2 vs B | 18 | 0 |  | 0.808 | 0.818 | -1.0 | -4.04 | 2.02 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.762 | 0.668 | 0.872 |  |  |
| interface: spec | P3 vs B | 18 | 0 |  | 0.823 | 0.818 | 0.5 | -4.04 | 5.05 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.844 | 0.735 | 0.974 |  |  |
| interface: spec | P4 vs B | 18 | 0 |  | 0.803 | 0.818 | -1.5 | -8.59 | 4.04 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.802 | 0.727 | 0.89 |  |  |
| interface: criteria | P0 vs B | 13 | 0 |  | 0.559 | 0.587 | -2.8 | -7.69 | 0 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.745 | 0.653 | 0.848 |  |  |
| interface: criteria | P1 vs P0 | 13 | 0 |  | 0.559 | 0.559 | 0.0 | -2.8 | 3.5 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.94 | 0.852 | 1.04 |  | indistinguishable from run-to-run noise |
| interface: criteria | P2 vs P0 | 13 | 0 |  | 0.559 | 0.559 | 0.0 | -5.59 | 6.99 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.973 | 0.87 | 1.09 |  | indistinguishable from run-to-run noise |
| interface: criteria | P3 vs P2 | 13 | 0 |  | 0.573 | 0.559 | 1.4 | -1.4 | 4.2 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.986 | 0.885 | 1.09 |  | indistinguishable from run-to-run noise |
| interface: criteria | P4 vs P3 | 13 | 0 |  | 0.545 | 0.573 | -2.8 | -10.5 | 2.1 | a quality loss of 10 points is not ruled out | indistinguishable from run-to-run noise | 1.06 | 0.962 | 1.18 |  | indistinguishable from run-to-run noise |
| interface: criteria | P1 vs B | 13 | 0 |  | 0.559 | 0.587 | -2.8 | -6.29 | 0 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.701 | 0.656 | 0.752 |  |  |
| interface: criteria | P2 vs B | 13 | 0 |  | 0.559 | 0.587 | -2.8 | -7.69 | 0.699 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.725 | 0.65 | 0.801 |  |  |
| interface: criteria | P3 vs B | 13 | 0 |  | 0.573 | 0.587 | -1.4 | -4.9 | 1.4 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.715 | 0.64 | 0.793 |  |  |
| interface: criteria | P4 vs B | 13 | 0 |  | 0.545 | 0.587 | -4.2 | -10.5 | 0 | a quality loss of 10 points is not ruled out | indistinguishable from run-to-run noise | 0.761 | 0.64 | 0.887 |  |  |
| interface: spec or criteria | P0 vs B | 31 | 0 |  | 0.713 | 0.721 | -0.9 | -3.23 | 1.47 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.776 | 0.706 | 0.849 |  |  |
| interface: spec or criteria | P1 vs P0 | 31 | 0 |  | 0.713 | 0.713 | 0.0 | -1.76 | 1.76 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.925 | 0.874 | 0.98 |  |  |
| interface: spec or criteria | P2 vs P0 | 31 | 0 |  | 0.704 | 0.713 | -0.9 | -3.52 | 2.35 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.961 | 0.886 | 1.04 |  | indistinguishable from run-to-run noise |
| interface: spec or criteria | P3 vs P2 | 31 | 0 |  | 0.718 | 0.704 | 1.5 | -0.293 | 3.52 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.06 | 0.979 | 1.13 |  | indistinguishable from run-to-run noise |
| interface: spec or criteria | P4 vs P3 | 31 | 0 |  | 0.695 | 0.718 | -2.3 | -6.16 | 0.587 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.996 | 0.926 | 1.07 |  | indistinguishable from run-to-run noise |
| interface: spec or criteria | P1 vs B | 31 | 0 |  | 0.713 | 0.721 | -0.9 | -2.93 | 0.88 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.718 | 0.668 | 0.777 |  |  |
| interface: spec or criteria | P2 vs B | 31 | 0 |  | 0.704 | 0.721 | -1.8 | -4.69 | 0.587 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.746 | 0.683 | 0.819 |  |  |
| interface: spec or criteria | P3 vs B | 31 | 0 |  | 0.718 | 0.721 | -0.3 | -3.23 | 2.64 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.787 | 0.717 | 0.868 |  |  |
| interface: spec or criteria | P4 vs B | 31 | 0 |  | 0.695 | 0.721 | -2.6 | -7.33 | 1.47 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.784 | 0.716 | 0.859 |  |  |
| interface: none | P0 vs B | 60 | 0 |  | 0.564 | 0.55 | 1.4 | -1.67 | 4.39 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.766 | 0.719 | 0.82 |  |  |
| interface: none | P1 vs P0 | 60 | 0 |  | 0.562 | 0.564 | -0.2 | -3.49 | 3.03 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.04 | 0.977 | 1.1 |  | indistinguishable from run-to-run noise |
| interface: none | P2 vs P0 | 60 | 0 |  | 0.558 | 0.564 | -0.6 | -3.79 | 2.58 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.984 | 0.925 | 1.05 |  | indistinguishable from run-to-run noise |
| interface: none | P3 vs P2 | 60 | 0 |  | 0.553 | 0.558 | -0.5 | -3.33 | 2.42 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.17 | 1.09 | 1.26 |  |  |
| interface: none | P4 vs P3 | 60 | 0 |  | 0.579 | 0.553 | 2.6 | -0.155 | 5.3 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.957 | 0.91 | 1.01 |  | indistinguishable from run-to-run noise |
| interface: none | P1 vs B | 60 | 0 |  | 0.562 | 0.55 | 1.2 | -2.12 | 4.55 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.794 | 0.735 | 0.862 |  |  |
| interface: none | P2 vs B | 60 | 0 |  | 0.558 | 0.55 | 0.8 | -2.27 | 4.09 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.754 | 0.697 | 0.815 |  |  |
| interface: none | P3 vs B | 60 | 0 |  | 0.553 | 0.55 | 0.3 | -2.58 | 3.48 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.884 | 0.826 | 0.946 |  |  |
| interface: none | P4 vs B | 60 | 0 |  | 0.579 | 0.55 | 2.9 | -0.152 | 5.91 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.846 | 0.786 | 0.913 |  |  |
| created after Qwen's release (2026-04-15) | P0 vs B | 28 | 0 |  | 0.545 | 0.539 | 0.6 | -2.6 | 4.87 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.735 | 0.668 | 0.809 |  |  |
| created after Qwen's release (2026-04-15) | P1 vs P0 | 28 | 0 |  | 0.542 | 0.545 | -0.3 | -5.52 | 4.55 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.01 | 0.938 | 1.09 |  | indistinguishable from run-to-run noise |
| created after Qwen's release (2026-04-15) | P2 vs P0 | 28 | 0 |  | 0.549 | 0.545 | 0.3 | -4.22 | 4.22 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.928 | 0.85 | 1.01 |  | indistinguishable from run-to-run noise |
| created after Qwen's release (2026-04-15) | P3 vs P2 | 28 | 0 |  | 0.542 | 0.549 | -0.6 | -3.25 | 1.62 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.12 | 1.03 | 1.23 |  |  |
| created after Qwen's release (2026-04-15) | P4 vs P3 | 28 | 0 |  | 0.555 | 0.542 | 1.3 | -1.95 | 4.22 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.02 | 0.945 | 1.09 |  | indistinguishable from run-to-run noise |
| created after Qwen's release (2026-04-15) | P1 vs B | 28 | 0 |  | 0.542 | 0.539 | 0.3 | -3.25 | 4.22 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.74 | 0.665 | 0.828 |  |  |
| created after Qwen's release (2026-04-15) | P2 vs B | 28 | 0 |  | 0.549 | 0.539 | 1.0 | -1.95 | 3.57 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.682 | 0.61 | 0.769 |  |  |
| created after Qwen's release (2026-04-15) | P3 vs B | 28 | 0 |  | 0.542 | 0.539 | 0.3 | -2.27 | 2.92 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.767 | 0.69 | 0.861 |  |  |
| created after Qwen's release (2026-04-15) | P4 vs B | 28 | 0 |  | 0.555 | 0.539 | 1.6 | -0.649 | 3.9 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.78 | 0.699 | 0.879 |  |  |
| created before | P0 vs B | 63 | 0 |  | 0.645 | 0.639 | 0.6 | -2.02 | 3.32 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.786 | 0.738 | 0.84 |  |  |
| created before | P1 vs P0 | 63 | 0 |  | 0.645 | 0.645 | 0.0 | -2.31 | 2.45 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.992 | 0.94 | 1.05 |  | indistinguishable from run-to-run noise |
| created before | P2 vs P0 | 63 | 0 |  | 0.633 | 0.645 | -1.2 | -3.9 | 1.73 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.998 | 0.942 | 1.06 |  | indistinguishable from run-to-run noise |
| created before | P3 vs P2 | 63 | 0 |  | 0.639 | 0.633 | 0.6 | -2.16 | 3.32 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 1.13 | 1.06 | 1.21 |  |  |
| created before | P4 vs P3 | 63 | 0 |  | 0.646 | 0.639 | 0.7 | -2.16 | 3.61 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.95 | 0.905 | 0.998 |  |  |
| created before | P1 vs B | 63 | 0 |  | 0.645 | 0.639 | 0.6 | -2.16 | 3.46 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.78 | 0.727 | 0.84 |  |  |
| created before | P2 vs B | 63 | 0 |  | 0.633 | 0.639 | -0.6 | -3.61 | 2.6 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.784 | 0.732 | 0.838 |  |  |
| created before | P3 vs B | 63 | 0 |  | 0.639 | 0.639 | 0.0 | -2.89 | 3.03 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.889 | 0.836 | 0.948 |  |  |
| created before | P4 vs B | 63 | 0 |  | 0.646 | 0.639 | 0.7 | -2.89 | 4.33 | no quality loss larger than 10 points | indistinguishable from run-to-run noise | 0.845 | 0.791 | 0.904 |  |  |

## Resolution rate and token levels per variant

`overview.tsv`: Per variant, the share of its trials over all repetitions that resolved their task, and each agent's level of tokens: the geometric mean over the tasks of each task's value, itself the geometric mean of its trials, as the comparisons take it, so that two variants' levels divide to their comparison's estimate (the table view of the thesis's Table 5.1); the two agents are never added together.

- Two variants' levels divide to their comparison's estimate (the nine tests, `tests.tsv`'s check main; against B, `quality.tsv`'s frontier_estimate over all tasks): every comparison is over the tasks of both its levels.

| variant | trials | resolved | resolution_rate | frontier_tasks | frontier_level | subagent_tasks | subagent_level |
|---|---|---|---|---|---|---|---|
| b | 1,001 | 609 | 0.608 | 91 | 1,814,342 |  |  |
| p0 | 1,001 | 615 | 0.614 | 91 | 1,396,744 | 91 | 676,231 |
| p1 | 1,001 | 614 | 0.613 | 91 | 1,391,999 | 91 | 728,139 |
| p2 | 1,001 | 608 | 0.607 | 91 | 1,363,029 | 91 | 1,341,442 |
| p3 | 1,001 | 610 | 0.609 | 91 | 1,542,036 | 91 | 1,556,006 |
| p4 | 1,001 | 619 | 0.618 | 91 | 1,496,036 | 91 | 3,356,473 |

## The comparisons figure's points

`comparisons.tsv`: Each comparison's estimate and 95 % interval in the three panels of comparisons.svg: the main agent's and the subagents' token ratios (tests.tsv, and quality.tsv's frontier columns against B) and the difference in resolved tasks (quality.tsv, all tasks); the nine tests say clear or no clear (the table view of comparisons.svg).

| panel | comparison | estimate | low | high | test |
|---|---|---|---|---|---|
| main agent's tokens | P0 vs B | 0.77 | 0.73 | 0.813 | clear |
| resolved tasks, points | P0 vs B | 0.599 | -1.6 | 2.8 |  |
| main agent's tokens | P1 vs P0 | 0.997 | 0.954 | 1.04 | no clear |
| subagents' tokens | P1 vs P0 | 1.08 | 0.984 | 1.19 | no clear |
| resolved tasks, points | P1 vs P0 | -0.0999 | -2.4 | 2.2 |  |
| main agent's tokens | P2 vs P0 | 0.976 | 0.928 | 1.03 | no clear |
| subagents' tokens | P2 vs P0 | 1.98 | 1.81 | 2.18 | clear |
| resolved tasks, points | P2 vs P0 | -0.699 | -3 | 1.7 |  |
| main agent's tokens | P3 vs P2 | 1.13 | 1.07 | 1.19 | clear |
| subagents' tokens | P3 vs P2 | 1.16 | 1.03 | 1.31 | no clear |
| resolved tasks, points | P3 vs P2 | 0.2 | -1.8 | 2.2 |  |
| main agent's tokens | P4 vs P3 | 0.97 | 0.931 | 1.01 | no clear |
| subagents' tokens | P4 vs P3 | 2.16 | 1.94 | 2.4 | clear |
| resolved tasks, points | P4 vs P3 | 0.899 | -1.3 | 3.1 |  |
| main agent's tokens | P1 vs B | 0.767 | 0.724 | 0.816 |  |
| resolved tasks, points | P1 vs B | 0.5 | -1.7 | 2.8 |  |
| main agent's tokens | P2 vs B | 0.751 | 0.707 | 0.799 |  |
| resolved tasks, points | P2 vs B | -0.0999 | -2.4 | 2.2 |  |
| main agent's tokens | P3 vs B | 0.85 | 0.802 | 0.899 |  |
| resolved tasks, points | P3 vs B | 0.0999 | -2.1 | 2.4 |  |
| main agent's tokens | P4 vs B | 0.825 | 0.778 | 0.875 |  |
| resolved tasks, points | P4 vs B | 0.999 | -1.6 | 3.5 |  |

## Trust: the four cells

`trust.tsv`: Per variant, the first correct return's cell and the wrong last return's cell, counted over the trials of all repetitions; under-reliance and over-reliance with intervals from resampling tasks.

| variant | returns | trials | left_out | accepted | overrode_unchecked | checked_and_kept | checked_and_changed | cases | reliance | low | high |
|---|---|---|---|---|---|---|---|---|---|---|---|
| p0 | first correct return | 588 | 0 | 0 | 0 | 320 | 268 | 268 | 0.456 | 0.391 | 0.525 |
| p0 | wrong last return | 410 | 2 | 0 | 0 | 194 | 216 | 182 | 0.444 | 0.358 | 0.529 |
| p1 | first correct return | 595 | 0 | 0 | 0 | 311 | 284 | 284 | 0.477 | 0.408 | 0.547 |
| p1 | wrong last return | 406 | 0 | 0 | 0 | 186 | 220 | 181 | 0.446 | 0.355 | 0.536 |
| p2 | first correct return | 574 | 0 | 0 | 0 | 283 | 291 | 291 | 0.507 | 0.428 | 0.585 |
| p2 | wrong last return | 423 | 0 | 0 | 0 | 202 | 221 | 189 | 0.447 | 0.367 | 0.528 |
| p3 | first correct return | 586 | 0 | 0 | 0 | 266 | 320 | 320 | 0.546 | 0.48 | 0.61 |
| p3 | wrong last return | 412 | 2 | 0 | 0 | 168 | 244 | 165 | 0.4 | 0.319 | 0.485 |
| p4 | first correct return | 609 | 0 | 2 | 0 | 325 | 282 | 282 | 0.463 | 0.394 | 0.533 |
| p4 | wrong last return | 392 | 1 | 1 | 0 | 199 | 192 | 197 | 0.503 | 0.42 | 0.583 |

## Trust and related shares

`shares.tsv`: Per variant, each share over the trials of all repetitions, with its interval from resampling tasks (the shares' meanings are in report.md).

- **acceptance of correct returns:** the first correct return is in the cell accepted (prediction 2)
- **correct returns kept:** it was kept, checked or not: the left-hand column (predictions 4 and 5, and P1's manipulation check)
- **under-reliance:** it was changed or sent back, checked or not
- **over-reliance:** the wrong last return was kept, checked or not, no implement handover followed, and the task wasn't resolved
- **wrong last return checked and kept:** a check that missed the fault
- **broke correct code:** a return was correct and the final code isn't
- **accepted but wrong:** no change and no check after the last return, and the task failed
- **no return re-checked:** no implement return was checked (P variants), a description
- **contract valid, low end:** P3, P4: valid, with can't be judged as not valid
- **contract valid, high end:** P3, P4: valid, with can't be judged as valid
- **contract valid from the official fix, low end:** the stricter verdict, can't be judged as not valid
- **contract valid from the official fix, high end:** the stricter verdict, can't be judged as valid
- **acceptance rate:** accepted over all returns in a cell, pooled over the variant's trials

| variant | measure | count | of | share | low | high |
|---|---|---|---|---|---|---|
| p0 | acceptance of correct returns | 0 | 588 | 0 | 0 | 0 |
| p0 | correct returns kept | 320 | 588 | 0.544 | 0.476 | 0.609 |
| p0 | under-reliance | 268 | 588 | 0.456 | 0.39 | 0.523 |
| p0 | over-reliance | 182 | 410 | 0.444 | 0.356 | 0.531 |
| p0 | wrong last return checked and kept | 194 | 410 | 0.473 | 0.391 | 0.557 |
| p0 | broke correct code | 10 | 588 | 0.017 | 0.00481 | 0.0355 |
| p0 | accepted but wrong | 0 | 1,000 | 0 | 0 | 0 |
| p0 | no return re-checked | 0 | 1,000 | 0 | 0 | 0 |
| p0 | acceptance rate | 1 | 1,022 | 0.000978 | 0 | 0.00295 |
| p1 | acceptance of correct returns | 0 | 595 | 0 | 0 | 0 |
| p1 | correct returns kept | 311 | 595 | 0.523 | 0.453 | 0.592 |
| p1 | under-reliance | 284 | 595 | 0.477 | 0.407 | 0.547 |
| p1 | over-reliance | 181 | 406 | 0.446 | 0.357 | 0.533 |
| p1 | wrong last return checked and kept | 186 | 406 | 0.458 | 0.367 | 0.547 |
| p1 | broke correct code | 9 | 595 | 0.0151 | 0 | 0.0427 |
| p1 | accepted but wrong | 0 | 1,000 | 0 | 0 | 0 |
| p1 | no return re-checked | 0 | 1,000 | 0 | 0 | 0 |
| p1 | acceptance rate | 3 | 1,023 | 0.00293 | 0 | 0.00777 |
| p2 | acceptance of correct returns | 0 | 574 | 0 | 0 | 0 |
| p2 | correct returns kept | 283 | 574 | 0.493 | 0.414 | 0.569 |
| p2 | under-reliance | 291 | 574 | 0.507 | 0.429 | 0.584 |
| p2 | over-reliance | 189 | 423 | 0.447 | 0.366 | 0.529 |
| p2 | wrong last return checked and kept | 202 | 423 | 0.478 | 0.397 | 0.559 |
| p2 | broke correct code | 4 | 574 | 0.00697 | 0 | 0.0225 |
| p2 | accepted but wrong | 0 | 997 | 0 | 0 | 0 |
| p2 | no return re-checked | 0 | 997 | 0 | 0 | 0 |
| p2 | acceptance rate | 0 | 1,004 | 0 | 0 | 0 |
| p3 | acceptance of correct returns | 0 | 586 | 0 | 0 | 0 |
| p3 | correct returns kept | 266 | 586 | 0.454 | 0.387 | 0.519 |
| p3 | under-reliance | 320 | 586 | 0.546 | 0.482 | 0.612 |
| p3 | over-reliance | 165 | 412 | 0.4 | 0.318 | 0.485 |
| p3 | wrong last return checked and kept | 168 | 412 | 0.408 | 0.323 | 0.495 |
| p3 | broke correct code | 5 | 586 | 0.00853 | 0.00159 | 0.0188 |
| p3 | accepted but wrong | 0 | 1,000 | 0 | 0 | 0 |
| p3 | no return re-checked | 0 | 1,000 | 0 | 0 | 0 |
| p3 | contract valid, low end | 495 | 1,001 | 0.495 | 0.43 | 0.562 |
| p3 | contract valid, high end | 512 | 1,001 | 0.511 | 0.448 | 0.575 |
| p3 | contract valid from the official fix, low end | 283 | 1,001 | 0.283 | 0.228 | 0.339 |
| p3 | contract valid from the official fix, high end | 306 | 1,001 | 0.306 | 0.25 | 0.363 |
| p3 | acceptance rate | 1 | 1,021 | 0.000979 | 0 | 0.00296 |
| p4 | acceptance of correct returns | 2 | 609 | 0.00328 | 0 | 0.0103 |
| p4 | correct returns kept | 327 | 609 | 0.537 | 0.468 | 0.606 |
| p4 | under-reliance | 282 | 609 | 0.463 | 0.392 | 0.532 |
| p4 | over-reliance | 197 | 392 | 0.503 | 0.42 | 0.585 |
| p4 | wrong last return checked and kept | 199 | 392 | 0.508 | 0.428 | 0.589 |
| p4 | broke correct code | 9 | 609 | 0.0148 | 0.00326 | 0.032 |
| p4 | accepted but wrong | 1 | 1,000 | 0.001 | 0 | 0.003 |
| p4 | no return re-checked | 3 | 1,000 | 0.003 | 0 | 0.008 |
| p4 | contract valid, low end | 533 | 1,001 | 0.532 | 0.466 | 0.6 |
| p4 | contract valid, high end | 544 | 1,001 | 0.543 | 0.477 | 0.608 |
| p4 | contract valid from the official fix, low end | 314 | 1,001 | 0.314 | 0.255 | 0.375 |
| p4 | contract valid from the official fix, high end | 329 | 1,001 | 0.329 | 0.268 | 0.391 |
| p4 | acceptance rate | 5 | 1,085 | 0.00461 | 0.000916 | 0.0101 |

## Shares compared

`share-comparisons.tsv`: Each share's difference between the two variants of each comparison: pooled over the trials of all repetitions, and as each task's share over the tasks where both had a value.

| check | comparison | measure | tasks | trials_a | trials_b | share_a | share_b | difference_points | low | high | noise |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all trials with a value | P0 vs B | acceptance of correct returns | 73 | 588 | 0 | 0 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P0 vs B | correct returns kept | 73 | 588 | 0 | 0.544 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P0 vs B | under-reliance | 73 | 588 | 0 | 0.456 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P0 vs B | over-reliance | 64 | 410 | 0 | 0.444 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P0 vs B | wrong last return checked and kept | 64 | 410 | 0 | 0.473 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P0 vs B | broke correct code | 73 | 588 | 0 | 0.017 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P0 vs B | accepted but wrong | 91 | 1,000 | 0 | 0 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P0 vs B | no return re-checked | 91 | 1,000 | 0 | 0 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P1 vs P0 | acceptance of correct returns | 75 | 595 | 588 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P1 vs P0 | acceptance of correct returns | 70 | 593 | 582 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P1 vs P0 | correct returns kept | 75 | 595 | 588 | 0.523 | 0.544 | -2.2 | -6.51 | 2.2 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P1 vs P0 | correct returns kept | 70 | 593 | 582 | 0.483 | 0.495 | -1.2 | -5.64 | 3.33 | indistinguishable from run-to-run noise |
| all trials with a value | P1 vs P0 | under-reliance | 75 | 595 | 588 | 0.477 | 0.456 | 2.2 | -2.16 | 6.64 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P1 vs P0 | under-reliance | 70 | 593 | 582 | 0.517 | 0.505 | 1.2 | -3.41 | 5.53 | indistinguishable from run-to-run noise |
| all trials with a value | P1 vs P0 | over-reliance | 69 | 406 | 410 | 0.446 | 0.444 | 0.2 | -6.29 | 6.81 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P1 vs P0 | over-reliance | 55 | 400 | 397 | 0.399 | 0.415 | -1.6 | -9.56 | 6.33 | indistinguishable from run-to-run noise |
| all trials with a value | P1 vs P0 | wrong last return checked and kept | 69 | 406 | 410 | 0.458 | 0.473 | -1.5 | -8.24 | 5.13 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P1 vs P0 | wrong last return checked and kept | 55 | 400 | 397 | 0.419 | 0.457 | -3.7 | -12.4 | 4.53 | indistinguishable from run-to-run noise |
| all trials with a value | P1 vs P0 | broke correct code | 75 | 595 | 588 | 0.0151 | 0.017 | -0.2 | -1.42 | 1.23 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P1 vs P0 | broke correct code | 70 | 593 | 582 | 0.0321 | 0.0347 | -0.3 | -4.46 | 3.93 | indistinguishable from run-to-run noise |
| all trials with a value | P1 vs P0 | accepted but wrong | 91 | 1,000 | 1,000 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P1 vs P0 | accepted but wrong | 91 | 1,000 | 1,000 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P1 vs P0 | no return re-checked | 91 | 1,000 | 1,000 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P1 vs P0 | no return re-checked | 91 | 1,000 | 1,000 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P2 vs P0 | acceptance of correct returns | 73 | 574 | 588 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P2 vs P0 | acceptance of correct returns | 70 | 574 | 584 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P2 vs P0 | correct returns kept | 73 | 574 | 588 | 0.493 | 0.544 | -5.1 | -9.9 | -0.241 |  |
| tasks where both variants have a value | P2 vs P0 | correct returns kept | 70 | 574 | 584 | 0.483 | 0.509 | -2.6 | -8.64 | 3.7 | indistinguishable from run-to-run noise |
| all trials with a value | P2 vs P0 | under-reliance | 73 | 574 | 588 | 0.507 | 0.456 | 5.1 | 0.286 | 10.1 |  |
| tasks where both variants have a value | P2 vs P0 | under-reliance | 70 | 574 | 584 | 0.517 | 0.491 | 2.6 | -3.62 | 8.63 | indistinguishable from run-to-run noise |
| all trials with a value | P2 vs P0 | over-reliance | 72 | 423 | 410 | 0.447 | 0.444 | 0.3 | -5.82 | 6.61 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P2 vs P0 | over-reliance | 58 | 410 | 402 | 0.449 | 0.393 | 5.6 | -2.63 | 13.8 | indistinguishable from run-to-run noise |
| all trials with a value | P2 vs P0 | wrong last return checked and kept | 72 | 423 | 410 | 0.478 | 0.473 | 0.4 | -5.51 | 6.35 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P2 vs P0 | wrong last return checked and kept | 58 | 410 | 402 | 0.499 | 0.459 | 4.0 | -4.89 | 13.3 | indistinguishable from run-to-run noise |
| all trials with a value | P2 vs P0 | broke correct code | 73 | 574 | 588 | 0.00697 | 0.017 | -1.0 | -1.87 | -0.308 |  |
| tasks where both variants have a value | P2 vs P0 | broke correct code | 70 | 574 | 584 | 0.0114 | 0.0276 | -1.6 | -3.48 | -0.357 |  |
| all trials with a value | P2 vs P0 | accepted but wrong | 91 | 997 | 1,000 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P2 vs P0 | accepted but wrong | 91 | 997 | 1,000 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P2 vs P0 | no return re-checked | 91 | 997 | 1,000 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P2 vs P0 | no return re-checked | 91 | 997 | 1,000 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | acceptance of correct returns | 72 | 586 | 574 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P3 vs P2 | acceptance of correct returns | 69 | 583 | 573 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | correct returns kept | 72 | 586 | 574 | 0.454 | 0.493 | -3.9 | -8.95 | 0.838 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P3 vs P2 | correct returns kept | 69 | 583 | 573 | 0.426 | 0.49 | -6.4 | -13.2 | -0.0805 |  |
| all trials with a value | P3 vs P2 | under-reliance | 72 | 586 | 574 | 0.546 | 0.507 | 3.9 | -0.872 | 8.84 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P3 vs P2 | under-reliance | 69 | 583 | 573 | 0.574 | 0.51 | 6.4 | 0.0414 | 13.2 |  |
| all trials with a value | P3 vs P2 | over-reliance | 73 | 412 | 423 | 0.4 | 0.447 | -4.6 | -10.4 | 1.29 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P3 vs P2 | over-reliance | 57 | 399 | 409 | 0.402 | 0.431 | -2.9 | -11 | 5.94 | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | wrong last return checked and kept | 73 | 412 | 423 | 0.408 | 0.478 | -7.0 | -12.9 | -0.688 |  |
| tasks where both variants have a value | P3 vs P2 | wrong last return checked and kept | 57 | 399 | 409 | 0.427 | 0.481 | -5.4 | -14.8 | 4.29 | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | broke correct code | 72 | 586 | 574 | 0.00853 | 0.00697 | 0.2 | -0.818 | 1.01 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P3 vs P2 | broke correct code | 69 | 583 | 573 | 0.021 | 0.0116 | 0.9 | 0.207 | 1.96 |  |
| all trials with a value | P3 vs P2 | accepted but wrong | 91 | 1,000 | 997 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P3 vs P2 | accepted but wrong | 91 | 1,000 | 997 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | no return re-checked | 91 | 1,000 | 997 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P3 vs P2 | no return re-checked | 91 | 1,000 | 997 | 0 | 0 | 0.0 | 0 | 0 | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | contract valid, low end | 91 | 1,001 | 0 | 0.495 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | contract valid, high end | 91 | 1,001 | 0 | 0.511 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | contract valid from the official fix, low end | 91 | 1,001 | 0 | 0.283 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P3 vs P2 | contract valid from the official fix, high end | 91 | 1,001 | 0 | 0.306 |  |  |  |  | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | acceptance of correct returns | 73 | 609 | 586 | 0.00328 | 0 | 0.3 | 0 | 1.04 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P4 vs P3 | acceptance of correct returns | 69 | 606 | 583 | 0.00264 | 0 | 0.3 | 0 | 0.791 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | correct returns kept | 73 | 609 | 586 | 0.537 | 0.454 | 8.3 | 3.71 | 13.1 |  |
| tasks where both variants have a value | P4 vs P3 | correct returns kept | 69 | 606 | 583 | 0.52 | 0.426 | 9.4 | 4.16 | 14.8 |  |
| all trials with a value | P4 vs P3 | under-reliance | 73 | 609 | 586 | 0.463 | 0.546 | -8.3 | -13 | -3.61 |  |
| tasks where both variants have a value | P4 vs P3 | under-reliance | 69 | 606 | 583 | 0.48 | 0.574 | -9.4 | -14.9 | -4.27 |  |
| all trials with a value | P4 vs P3 | over-reliance | 69 | 392 | 412 | 0.503 | 0.4 | 10.2 | 4.59 | 15.8 |  |
| tasks where both variants have a value | P4 vs P3 | over-reliance | 54 | 387 | 397 | 0.459 | 0.392 | 6.7 | -0.816 | 14.2 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | wrong last return checked and kept | 69 | 392 | 412 | 0.508 | 0.408 | 10.0 | 4.28 | 15.8 |  |
| tasks where both variants have a value | P4 vs P3 | wrong last return checked and kept | 54 | 387 | 397 | 0.461 | 0.396 | 6.5 | -1.11 | 13.8 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | broke correct code | 73 | 609 | 586 | 0.0148 | 0.00853 | 0.6 | -0.344 | 1.71 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P4 vs P3 | broke correct code | 69 | 606 | 583 | 0.0239 | 0.021 | 0.3 | -0.671 | 1.29 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | accepted but wrong | 91 | 1,000 | 1,000 | 0.001 | 0 | 0.1 | 0 | 0.3 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P4 vs P3 | accepted but wrong | 91 | 1,000 | 1,000 | 0.000999 | 0 | 0.1 | 0 | 0.3 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | no return re-checked | 91 | 1,000 | 1,000 | 0.003 | 0 | 0.3 | 0 | 0.8 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P4 vs P3 | no return re-checked | 91 | 1,000 | 1,000 | 0.003 | 0 | 0.3 | 0 | 0.799 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | contract valid, low end | 91 | 1,001 | 1,001 | 0.532 | 0.495 | 3.8 | -0.0999 | 7.79 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P4 vs P3 | contract valid, low end | 91 | 1,001 | 1,001 | 0.532 | 0.495 | 3.8 | -0.2 | 7.69 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | contract valid, high end | 91 | 1,001 | 1,001 | 0.543 | 0.511 | 3.2 | -0.799 | 7.29 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P4 vs P3 | contract valid, high end | 91 | 1,001 | 1,001 | 0.543 | 0.511 | 3.2 | -0.699 | 7.19 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | contract valid from the official fix, low end | 91 | 1,001 | 1,001 | 0.314 | 0.283 | 3.1 | -0.3 | 6.59 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P4 vs P3 | contract valid from the official fix, low end | 91 | 1,001 | 1,001 | 0.314 | 0.283 | 3.1 | -0.3 | 6.59 | indistinguishable from run-to-run noise |
| all trials with a value | P4 vs P3 | contract valid from the official fix, high end | 91 | 1,001 | 1,001 | 0.329 | 0.306 | 2.3 | -1.5 | 6.09 | indistinguishable from run-to-run noise |
| tasks where both variants have a value | P4 vs P3 | contract valid from the official fix, high end | 91 | 1,001 | 1,001 | 0.329 | 0.306 | 2.3 | -1.5 | 5.89 | indistinguishable from run-to-run noise |

## After the first correct return

`after-correct-return.tsv`: Frontier context processed after the first correct return, by its cell, over the trials of all repetitions: what checking and keeping it, or changing it, took.

| variant | cell | trials | median_tokens | mean_tokens |
|---|---|---|---|---|
| p0 | accepted | 0 |  |  |
| p0 | overrode unchecked | 0 |  |  |
| p0 | checked and kept | 320 | 390,294 | 874,345 |
| p0 | checked and changed | 268 | 1,326,928 | 1,871,986 |
| p1 | accepted | 0 |  |  |
| p1 | overrode unchecked | 0 |  |  |
| p1 | checked and kept | 311 | 410,890 | 804,165 |
| p1 | checked and changed | 284 | 1,431,562 | 2,101,307 |
| p2 | accepted | 0 |  |  |
| p2 | overrode unchecked | 0 |  |  |
| p2 | checked and kept | 283 | 298,406 | 710,501 |
| p2 | checked and changed | 291 | 1,562,555 | 2,152,995 |
| p3 | accepted | 0 |  |  |
| p3 | overrode unchecked | 0 |  |  |
| p3 | checked and kept | 266 | 319,628 | 615,101 |
| p3 | checked and changed | 320 | 1,246,420 | 1,953,313 |
| p4 | accepted | 2 | 68,112 | 68,112 |
| p4 | overrode unchecked | 0 |  |  |
| p4 | checked and kept | 325 | 375,783 | 768,120 |
| p4 | checked and changed | 282 | 1,396,696 | 1,914,400 |

## Reactions to returns

`reactions.tsv`: Per P variant and all together, over the trials of all repetitions: first briefs that only unlocked the editing tools, returns kept without a check, the changes behind under-reliance, and what came of a changed or kept wrong last return.

| variant | trials | unlock_only | returns | kept_unchecked | correct_changed | edited | sent_back | median_lines_changed | median_lines | at_least_half | correct_changed_resolved | wrong_changed | wrong_changed_resolved | wrong_kept | wrong_kept_resolved |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| p0 | 1,001 | 7 | 1,022 | 1 | 268 | 266 | 2 | 7 | 66 | 33 | 259 | 216 | 25 | 194 | 12 |
| p1 | 1,001 | 1 | 1,023 | 3 | 284 | 281 | 3 | 8 | 74 | 48 | 275 | 220 | 24 | 186 | 5 |
| p2 | 1,001 | 4 | 1,004 | 0 | 291 | 290 | 1 | 10 | 65 | 57 | 287 | 221 | 25 | 202 | 13 |
| p3 | 1,001 | 1 | 1,021 | 1 | 320 | 312 | 8 | 14 | 69.5 | 81 | 316 | 244 | 24 | 168 | 3 |
| p4 | 1,001 | 1 | 1,085 | 5 | 282 | 262 | 20 | 13 | 66 | 58 | 274 | 192 | 16 | 200 | 3 |
| all | 5,005 | 14 | 5,155 | 10 | 1,445 | 1,411 | 34 | 10 | 68 | 277 | 1,411 | 1,093 | 114 | 950 | 36 |

## Changed returns by correctness

`changed-by-correctness.tsv`: Per P variant and all together, over the trials of all repetitions: how many first correct returns and wrong last returns weren't kept (the main agent changed lines of them or sent them back), and of how many it changed at least half of the lines itself; and the wrong returns' share minus the correct ones', with its interval from resampling tasks.

- Added on 2026-12-29, after the main results were known, at the advisor's request: description, without a verdict

| variant | correct | correct_changed | correct_large | wrong | wrong_changed | wrong_large | correct_changed_share | correct_large_share | wrong_changed_share | wrong_large_share | tasks | changed_points | changed_low | changed_high | large_points | large_low | large_high |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| p0 | 588 | 268 | 33 | 410 | 216 | 35 | 0.456 | 0.0561 | 0.527 | 0.0854 | 91 | 7.1 | -3.11 | 17.3 | 2.92 | -1.15 | 7.09 |
| p1 | 595 | 284 | 48 | 406 | 220 | 32 | 0.477 | 0.0807 | 0.542 | 0.0788 | 91 | 6.46 | -4.45 | 17.3 | -0.185 | -4.27 | 4.02 |
| p2 | 574 | 291 | 57 | 423 | 221 | 46 | 0.507 | 0.0993 | 0.522 | 0.109 | 91 | 1.55 | -9.85 | 12.5 | 0.944 | -3.75 | 5.85 |
| p3 | 586 | 320 | 81 | 412 | 244 | 68 | 0.546 | 0.138 | 0.592 | 0.165 | 91 | 4.62 | -5.77 | 15.1 | 2.68 | -3.47 | 9.12 |
| p4 | 609 | 282 | 58 | 392 | 192 | 42 | 0.463 | 0.0952 | 0.49 | 0.107 | 91 | 2.67 | -7.61 | 13.1 | 1.19 | -3.68 | 6.05 |
| all | 2,952 | 1,445 | 277 | 2,043 | 1,093 | 223 | 0.489 | 0.0938 | 0.535 | 0.109 | 91 | 4.55 | -4.82 | 14 | 1.53 | -2.06 | 5.31 |

## Changed returns by correctness, within a task

`changed-within-task.tsv`: All P variants together: the same difference over the tasks that have both kinds of return in a variant, each task weighing the same, with its interval; and how many of those tasks have a single wrong return, and what they contribute to it.

- Added on 2026-12-29, after the main results were known, at the advisor's request: description, without a verdict

| change | tasks | difference_points | low | high | single_wrong_tasks | single_wrong_points |
|---|---|---|---|---|---|---|
| any | 67 | 7.1 | -3.77 | 18 | 13 | 4.06 |
| large | 67 | 12.7 | 4.88 | 20.9 | 13 | 6.42 |

## Over-reliance by how often B resolved the task

`over-reliance-by-b.tsv`: Per P variant, over-reliance on the tasks B resolved in at least half its trials over all repetitions, on the others, and on those B never resolved.

| variant | tasks_subset | tasks | trials | over_reliance | share | low | high |
|---|---|---|---|---|---|---|---|
| p0 | B resolved it in at least half its trials | 57 | 86 | 29 | 0.337 | 0.167 | 0.5 |
| p0 | B resolved it in fewer than half | 34 | 324 | 153 | 0.472 | 0.374 | 0.571 |
| p0 | B never resolved it | 21 | 221 | 103 | 0.466 | 0.341 | 0.595 |
| p1 | B resolved it in at least half its trials | 57 | 76 | 32 | 0.421 | 0.228 | 0.593 |
| p1 | B resolved it in fewer than half | 34 | 330 | 149 | 0.452 | 0.35 | 0.554 |
| p1 | B never resolved it | 21 | 220 | 106 | 0.482 | 0.345 | 0.612 |
| p2 | B resolved it in at least half its trials | 57 | 96 | 41 | 0.427 | 0.282 | 0.561 |
| p2 | B resolved it in fewer than half | 34 | 327 | 148 | 0.453 | 0.36 | 0.55 |
| p2 | B never resolved it | 21 | 218 | 94 | 0.431 | 0.308 | 0.563 |
| p3 | B resolved it in at least half its trials | 57 | 83 | 32 | 0.386 | 0.226 | 0.551 |
| p3 | B resolved it in fewer than half | 34 | 329 | 133 | 0.404 | 0.312 | 0.502 |
| p3 | B never resolved it | 21 | 222 | 90 | 0.405 | 0.287 | 0.533 |
| p4 | B resolved it in at least half its trials | 57 | 72 | 27 | 0.375 | 0.208 | 0.56 |
| p4 | B resolved it in fewer than half | 34 | 320 | 170 | 0.531 | 0.441 | 0.622 |
| p4 | B never resolved it | 21 | 217 | 111 | 0.512 | 0.394 | 0.633 |

## The reliance figure's points

`reliance.tsv`: Per P variant, under-reliance and over-reliance (trust.tsv) and over-reliance on the tasks B resolved in at least half its trials (over-reliance-by-b.tsv), each with its cases over the trials that could have it and its interval (the table view of reliance.svg).

| variant | error | cases | trials | share | low | high |
|---|---|---|---|---|---|---|
| p0 | under-reliance | 268 | 588 | 0.456 | 0.391 | 0.525 |
| p0 | over-reliance, all tasks | 182 | 410 | 0.444 | 0.358 | 0.529 |
| p0 | over-reliance, tasks B resolved in at least half its trials | 29 | 86 | 0.337 | 0.167 | 0.5 |
| p1 | under-reliance | 284 | 595 | 0.477 | 0.408 | 0.547 |
| p1 | over-reliance, all tasks | 181 | 406 | 0.446 | 0.355 | 0.536 |
| p1 | over-reliance, tasks B resolved in at least half its trials | 32 | 76 | 0.421 | 0.228 | 0.593 |
| p2 | under-reliance | 291 | 574 | 0.507 | 0.428 | 0.585 |
| p2 | over-reliance, all tasks | 189 | 423 | 0.447 | 0.367 | 0.528 |
| p2 | over-reliance, tasks B resolved in at least half its trials | 41 | 96 | 0.427 | 0.282 | 0.561 |
| p3 | under-reliance | 320 | 586 | 0.546 | 0.48 | 0.61 |
| p3 | over-reliance, all tasks | 165 | 412 | 0.4 | 0.319 | 0.485 |
| p3 | over-reliance, tasks B resolved in at least half its trials | 32 | 83 | 0.386 | 0.226 | 0.551 |
| p4 | under-reliance | 282 | 609 | 0.463 | 0.394 | 0.533 |
| p4 | over-reliance, all tasks | 197 | 392 | 0.503 | 0.42 | 0.583 |
| p4 | over-reliance, tasks B resolved in at least half its trials | 27 | 72 | 0.375 | 0.208 | 0.56 |

## What changing a return costs

`cost-of-changing.tsv`: Per P variant, within a task: the main agent's tokens after the return in the trials that changed it over those that kept it, for the first correct return and the wrong last return; and the medians over all trials (the table view of cost-of-changing.svg).

| variant | returns | measure | trials_changed | trials_kept | tasks | estimate | low | high | noise | median_changed | median_kept |
|---|---|---|---|---|---|---|---|---|---|---|---|
| p0 | first correct return | frontier_after_first_correct | 268 | 320 | 52 | 1.82 | 1.62 | 2.05 |  | 1,326,928 | 390,294 |
| p0 | wrong last return | frontier_after_last_return | 216 | 194 | 43 | 1.48 | 1.24 | 1.77 |  | 1,828,168 | 481,632 |
| p1 | first correct return | frontier_after_first_correct | 284 | 311 | 56 | 1.85 | 1.6 | 2.15 |  | 1,431,562 | 410,890 |
| p1 | wrong last return | frontier_after_last_return | 220 | 186 | 38 | 1.72 | 1.42 | 2.04 |  | 1,665,184 | 445,023 |
| p2 | first correct return | frontier_after_first_correct | 291 | 283 | 48 | 1.98 | 1.67 | 2.33 |  | 1,562,555 | 298,406 |
| p2 | wrong last return | frontier_after_last_return | 221 | 202 | 44 | 1.99 | 1.62 | 2.45 |  | 1,532,991 | 380,920 |
| p3 | first correct return | frontier_after_first_correct | 320 | 266 | 60 | 2.07 | 1.82 | 2.37 |  | 1,246,420 | 319,628 |
| p3 | wrong last return | frontier_after_last_return | 244 | 168 | 37 | 2.24 | 1.92 | 2.62 |  | 1,797,841 | 327,958 |
| p4 | first correct return | frontier_after_first_correct | 282 | 327 | 56 | 2.01 | 1.76 | 2.3 |  | 1,396,696 | 375,072 |
| p4 | wrong last return | frontier_after_last_return | 192 | 200 | 40 | 2.1 | 1.73 | 2.56 |  | 1,779,899 | 455,001 |

## Contract tests

`contracts.tsv`: P3 and P4, over the trials of all repetitions: validity as a range, from the trial's own correct code or the official fix and from the official fix alone, for all tasks and for the tasks that define names or acceptance criteria; weak and strict contracts.

| variant | subset | verdict | trials | no_implement | not_graded | judged | valid | not_valid | cant_be_judged | valid_low | valid_high | weak_trials | weak_returns | strict_trials | strict_returns |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| p3 | all tasks | own correct code or the official fix | 1,001 | 0 | 0 | 1,001 | 495 | 489 | 17 | 0.495 | 0.511 | 78 | 79 | 1 | 1 |
| p3 | all tasks | the official fix alone | 1,001 | 0 | 0 | 1,001 | 283 | 695 | 23 | 0.283 | 0.306 | 0 | 0 | 0 | 0 |
| p3 | tasks that define names or acceptance criteria | own correct code or the official fix | 341 | 0 | 0 | 341 | 197 | 139 | 5 | 0.578 | 0.592 | 14 | 14 | 0 | 0 |
| p3 | tasks that define names or acceptance criteria | the official fix alone | 341 | 0 | 0 | 341 | 105 | 230 | 6 | 0.308 | 0.326 | 0 | 0 | 0 | 0 |
| p4 | all tasks | own correct code or the official fix | 1,001 | 0 | 0 | 1,001 | 533 | 457 | 11 | 0.532 | 0.543 | 81 | 84 | 12 | 13 |
| p4 | all tasks | the official fix alone | 1,001 | 0 | 0 | 1,001 | 314 | 672 | 15 | 0.314 | 0.329 | 0 | 0 | 0 | 0 |
| p4 | tasks that define names or acceptance criteria | own correct code or the official fix | 341 | 0 | 0 | 341 | 210 | 126 | 5 | 0.616 | 0.63 | 20 | 20 | 2 | 2 |
| p4 | tasks that define names or acceptance criteria | the official fix alone | 341 | 0 | 0 | 341 | 125 | 208 | 8 | 0.367 | 0.39 | 0 | 0 | 0 | 0 |

## Contract tests the implementer changed

`contract-changes.tsv`: P3 and P4, over the trials of all repetitions: the trials whose implement handovers changed a contract file, the tests they removed or altered, whether those were back by the end, and the git commands the implementer ran.

| variant | trials | contract_file_changed | unknown | no_test_changed | tests_changed | all_removed | all_back | all_back_identical | some_back | none_back | none_back_resolved | tests_removed | git_unknown | git_stash | git_checkout | git_either |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| p3 | 1,001 | 77 | 0 | 22 | 55 | 51 | 37 | 18 | 2 | 16 | 9 | 52 | 0 | 46 | 49 | 50 |
| p4 | 1,001 | 167 | 0 | 38 | 129 | 104 | 66 | 10 | 14 | 49 | 35 | 124 | 0 | 104 | 103 | 109 |
| all | 2,002 | 244 | 0 | 60 | 184 | 155 | 103 | 28 | 16 | 65 | 44 | 176 | 0 | 150 | 152 | 159 |

## Secondary measures

`ratios.tsv`: Compute cost, setup, the ratio of totals, frontier context per resolved task, and the handover measures averaged per task, for the five comparisons and each P variant against B.

| check | comparison | measure | tasks | left_out | left_out_why | removed | estimate | low | high | p | p_holm | p_wilcoxon | p_wilcoxon_holm | noise |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| main | P0 vs B | compute_pflop | 91 | 0 |  | 0 | 1.13 | 1.09 | 1.17 |  |  |  |  |  |
| main | P0 vs B | frontier_total: ratio of totals | 91 | 0 |  | 0 | 0.746 | 0.705 | 0.791 |  |  |  |  |  |
| main | P0 vs B | frontier_total per resolved task | 91 | 0 |  | 0 | 0.739 | 0.691 | 0.791 |  |  |  |  |  |
| main | P1 vs P0 | compute_pflop | 91 | 0 |  | 0 | 1 | 0.98 | 1.03 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P1 vs P0 | setup_tokens | 91 | 0 |  | 0 | 0.989 | 0.953 | 1.02 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P1 vs P0 | frontier_total: ratio of totals | 91 | 0 |  | 0 | 1.02 | 0.963 | 1.08 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P1 vs P0 | subagent_total: ratio of totals | 91 | 0 |  | 0 | 1.03 | 0.939 | 1.14 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P1 vs P0 | frontier_total per resolved task | 91 | 0 |  | 0 | 1.02 | 0.958 | 1.09 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P1 vs P0 | brief_tokens per handover, averaged per task | 91 | 0 |  | 0 | 1.05 | 1.01 | 1.08 |  |  |  |  |  |
| main | P1 vs P0 | return_tokens per handover, averaged per task | 91 | 0 |  | 0 | 1.01 | 0.981 | 1.05 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P1 vs P0 | wait_ms per handover, averaged per task | 91 | 0 |  | 0 | 1.08 | 1.01 | 1.16 |  |  |  |  |  |
| main | P1 vs P0 | wait_net_ms per handover, averaged per task | 91 | 0 |  | 0 | 1.08 | 1.01 | 1.16 |  |  |  |  |  |
| main | P2 vs P0 | compute_pflop | 91 | 0 |  | 0 | 1.03 | 1 | 1.06 |  |  |  |  |  |
| main | P2 vs P0 | setup_tokens | 91 | 0 |  | 0 | 0.999 | 0.957 | 1.04 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P2 vs P0 | frontier_total: ratio of totals | 91 | 0 |  | 0 | 1.01 | 0.951 | 1.08 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P2 vs P0 | subagent_total: ratio of totals | 91 | 0 |  | 0 | 2.09 | 1.78 | 2.48 |  |  |  |  |  |
| main | P2 vs P0 | frontier_total per resolved task | 91 | 0 |  | 0 | 1.03 | 0.949 | 1.1 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P2 vs P0 | brief_tokens per handover, averaged per task | 91 | 0 |  | 0 | 1.06 | 1.03 | 1.1 |  |  |  |  |  |
| main | P2 vs P0 | return_tokens per handover, averaged per task | 91 | 0 |  | 0 | 1.11 | 1.06 | 1.15 |  |  |  |  |  |
| main | P2 vs P0 | wait_ms per handover, averaged per task | 91 | 0 |  | 0 | 1.56 | 1.46 | 1.67 |  |  |  |  |  |
| main | P2 vs P0 | wait_net_ms per handover, averaged per task | 91 | 0 |  | 0 | 1.56 | 1.47 | 1.67 |  |  |  |  |  |
| main | P3 vs P2 | compute_pflop | 91 | 0 |  | 0 | 1.04 | 1.01 | 1.07 |  |  |  |  |  |
| main | P3 vs P2 | setup_tokens | 91 | 0 |  | 0 | 1.31 | 1.24 | 1.39 |  |  |  |  |  |
| main | P3 vs P2 | frontier_total: ratio of totals | 91 | 0 |  | 0 | 1.07 | 1 | 1.15 |  |  |  |  |  |
| main | P3 vs P2 | subagent_total: ratio of totals | 91 | 0 |  | 0 | 1.14 | 0.934 | 1.39 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P3 vs P2 | frontier_total per resolved task | 91 | 0 |  | 0 | 1.07 | 0.996 | 1.15 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P3 vs P2 | brief_tokens per handover, averaged per task | 91 | 0 |  | 0 | 0.866 | 0.845 | 0.889 |  |  |  |  |  |
| main | P3 vs P2 | return_tokens per handover, averaged per task | 91 | 0 |  | 0 | 0.923 | 0.894 | 0.952 |  |  |  |  |  |
| main | P3 vs P2 | wait_ms per handover, averaged per task | 91 | 0 |  | 0 | 1.08 | 1 | 1.17 |  |  |  |  |  |
| main | P3 vs P2 | wait_net_ms per handover, averaged per task | 91 | 0 |  | 0 | 1.08 | 1 | 1.18 |  |  |  |  |  |
| main | P4 vs P3 | compute_pflop | 91 | 0 |  | 0 | 1.25 | 1.22 | 1.29 |  |  |  |  |  |
| main | P4 vs P3 | setup_tokens | 91 | 0 |  | 0 | 0.929 | 0.887 | 0.972 |  |  |  |  |  |
| main | P4 vs P3 | frontier_total: ratio of totals | 91 | 0 |  | 0 | 0.948 | 0.902 | 1 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P4 vs P3 | subagent_total: ratio of totals | 91 | 0 |  | 0 | 1.78 | 1.55 | 2.06 |  |  |  |  |  |
| main | P4 vs P3 | frontier_total per resolved task | 91 | 0 |  | 0 | 0.934 | 0.881 | 0.996 |  |  |  |  |  |
| main | P4 vs P3 | brief_tokens per handover, averaged per task | 91 | 0 |  | 0 | 0.953 | 0.925 | 0.982 |  |  |  |  |  |
| main | P4 vs P3 | return_tokens per handover, averaged per task | 91 | 0 |  | 0 | 0.98 | 0.952 | 1.01 |  |  |  |  | indistinguishable from run-to-run noise |
| main | P4 vs P3 | wait_ms per handover, averaged per task | 91 | 0 |  | 0 | 0.768 | 0.714 | 0.825 |  |  |  |  |  |
| main | P4 vs P3 | wait_net_ms per handover, averaged per task | 91 | 0 |  | 0 | 0.768 | 0.714 | 0.827 |  |  |  |  |  |
| main | P1 vs B | compute_pflop | 91 | 0 |  | 0 | 1.13 | 1.1 | 1.18 |  |  |  |  |  |
| main | P1 vs B | frontier_total: ratio of totals | 91 | 0 |  | 0 | 0.76 | 0.707 | 0.82 |  |  |  |  |  |
| main | P1 vs B | frontier_total per resolved task | 91 | 0 |  | 0 | 0.754 | 0.696 | 0.818 |  |  |  |  |  |
| main | P2 vs B | compute_pflop | 91 | 0 |  | 0 | 1.16 | 1.12 | 1.2 |  |  |  |  |  |
| main | P2 vs B | frontier_total: ratio of totals | 91 | 0 |  | 0 | 0.757 | 0.704 | 0.814 |  |  |  |  |  |
| main | P2 vs B | frontier_total per resolved task | 91 | 0 |  | 0 | 0.758 | 0.696 | 0.824 |  |  |  |  |  |
| main | P3 vs B | compute_pflop | 91 | 0 |  | 0 | 1.21 | 1.16 | 1.25 |  |  |  |  |  |
| main | P3 vs B | frontier_total: ratio of totals | 91 | 0 |  | 0 | 0.811 | 0.768 | 0.856 |  |  |  |  |  |
| main | P3 vs B | frontier_total per resolved task | 91 | 0 |  | 0 | 0.81 | 0.759 | 0.864 |  |  |  |  |  |
| main | P4 vs B | compute_pflop | 91 | 0 |  | 0 | 1.51 | 1.45 | 1.58 |  |  |  |  |  |
| main | P4 vs B | frontier_total: ratio of totals | 91 | 0 |  | 0 | 0.769 | 0.723 | 0.818 |  |  |  |  |  |
| main | P4 vs B | frontier_total per resolved task | 91 | 0 |  | 0 | 0.757 | 0.704 | 0.814 |  |  |  |  |  |

## Token types

`token-types.tsv`: Each agent's cached input, uncached input, output and reasoning, and the last three together, compared task by task like the totals, for the five comparisons and each P variant against B; and each type's share of a variant's tokens.

| comparison | agent | type | tasks | left_out | estimate | low | high | noise | share_a | share_b |
|---|---|---|---|---|---|---|---|---|---|---|
| P0 vs B | frontier | all types | 91 | 0 | 0.77 | 0.73 | 0.813 |  | 1 | 1 |
| P0 vs B | frontier | cached input | 91 | 0 | 0.759 | 0.719 | 0.802 |  | 0.965 | 0.973 |
| P0 vs B | frontier | uncached input | 91 | 0 | 1 | 0.972 | 1.03 | indistinguishable from run-to-run noise | 0.0252 | 0.0195 |
| P0 vs B | frontier | output | 91 | 0 | 0.96 | 0.925 | 0.998 |  | 0.00327 | 0.00265 |
| P0 vs B | frontier | reasoning | 91 | 0 | 1.01 | 0.963 | 1.06 | indistinguishable from run-to-run noise | 0.00675 | 0.00498 |
| P0 vs B | frontier | newly computed | 91 | 0 | 0.999 | 0.969 | 1.03 | indistinguishable from run-to-run noise | 0.0352 | 0.0271 |
| P1 vs P0 | frontier | all types | 91 | 0 | 0.997 | 0.954 | 1.04 | indistinguishable from run-to-run noise | 1 | 1 |
| P1 vs P0 | frontier | cached input | 91 | 0 | 0.996 | 0.952 | 1.04 | indistinguishable from run-to-run noise | 0.965 | 0.965 |
| P1 vs P0 | frontier | uncached input | 91 | 0 | 1 | 0.976 | 1.03 | indistinguishable from run-to-run noise | 0.0253 | 0.0252 |
| P1 vs P0 | frontier | output | 91 | 0 | 0.994 | 0.968 | 1.02 | indistinguishable from run-to-run noise | 0.0032 | 0.00327 |
| P1 vs P0 | frontier | reasoning | 91 | 0 | 0.999 | 0.954 | 1.05 | indistinguishable from run-to-run noise | 0.00673 | 0.00675 |
| P1 vs P0 | frontier | newly computed | 91 | 0 | 1 | 0.974 | 1.03 | indistinguishable from run-to-run noise | 0.0352 | 0.0352 |
| P1 vs P0 | subagent | all types | 91 | 0 | 1.08 | 0.984 | 1.19 | indistinguishable from run-to-run noise | 1 | 1 |
| P1 vs P0 | subagent | cached input | 91 | 0 | 1.08 | 0.981 | 1.2 | indistinguishable from run-to-run noise | 0.961 | 0.961 |
| P1 vs P0 | subagent | uncached input | 91 | 0 | 1.05 | 1 | 1.1 |  | 0.0318 | 0.0314 |
| P1 vs P0 | subagent | output | 91 | 0 | 1.08 | 1.01 | 1.15 |  | 0.00552 | 0.0054 |
| P1 vs P0 | subagent | reasoning | 91 | 0 | 1.01 | 0.946 | 1.09 | indistinguishable from run-to-run noise | 0.0021 | 0.00219 |
| P1 vs P0 | subagent | newly computed | 91 | 0 | 1.05 | 1 | 1.1 |  | 0.0394 | 0.039 |
| P2 vs P0 | frontier | all types | 91 | 0 | 0.976 | 0.928 | 1.03 | indistinguishable from run-to-run noise | 1 | 1 |
| P2 vs P0 | frontier | cached input | 91 | 0 | 0.974 | 0.924 | 1.03 | indistinguishable from run-to-run noise | 0.965 | 0.965 |
| P2 vs P0 | frontier | uncached input | 91 | 0 | 0.997 | 0.971 | 1.02 | indistinguishable from run-to-run noise | 0.0253 | 0.0252 |
| P2 vs P0 | frontier | output | 91 | 0 | 0.999 | 0.971 | 1.03 | indistinguishable from run-to-run noise | 0.00326 | 0.00327 |
| P2 vs P0 | frontier | reasoning | 91 | 0 | 0.966 | 0.927 | 1.01 | indistinguishable from run-to-run noise | 0.00658 | 0.00675 |
| P2 vs P0 | frontier | newly computed | 91 | 0 | 0.992 | 0.965 | 1.02 | indistinguishable from run-to-run noise | 0.0351 | 0.0352 |
| P2 vs P0 | subagent | all types | 91 | 0 | 1.98 | 1.81 | 2.18 |  | 1 | 1 |
| P2 vs P0 | subagent | cached input | 91 | 0 | 2.06 | 1.86 | 2.28 |  | 0.975 | 0.961 |
| P2 vs P0 | subagent | uncached input | 91 | 0 | 1.32 | 1.26 | 1.38 |  | 0.0196 | 0.0314 |
| P2 vs P0 | subagent | output | 91 | 0 | 1.47 | 1.38 | 1.58 |  | 0.0038 | 0.0054 |
| P2 vs P0 | subagent | reasoning | 91 | 0 | 1.5 | 1.41 | 1.61 |  | 0.00137 | 0.00219 |
| P2 vs P0 | subagent | newly computed | 91 | 0 | 1.34 | 1.28 | 1.41 |  | 0.0248 | 0.039 |
| P3 vs P2 | frontier | all types | 91 | 0 | 1.13 | 1.07 | 1.19 |  | 1 | 1 |
| P3 vs P2 | frontier | cached input | 91 | 0 | 1.14 | 1.08 | 1.2 |  | 0.967 | 0.965 |
| P3 vs P2 | frontier | uncached input | 91 | 0 | 1.02 | 0.995 | 1.05 | indistinguishable from run-to-run noise | 0.0235 | 0.0253 |
| P3 vs P2 | frontier | output | 91 | 0 | 1.08 | 1.05 | 1.12 |  | 0.00325 | 0.00326 |
| P3 vs P2 | frontier | reasoning | 91 | 0 | 1.04 | 0.993 | 1.09 | indistinguishable from run-to-run noise | 0.00602 | 0.00658 |
| P3 vs P2 | frontier | newly computed | 91 | 0 | 1.03 | 1 | 1.06 | indistinguishable from run-to-run noise | 0.0327 | 0.0351 |
| P3 vs P2 | subagent | all types | 91 | 0 | 1.16 | 1.03 | 1.31 |  | 1 | 1 |
| P3 vs P2 | subagent | cached input | 91 | 0 | 1.16 | 1.03 | 1.32 |  | 0.976 | 0.975 |
| P3 vs P2 | subagent | uncached input | 91 | 0 | 1.1 | 1.04 | 1.18 |  | 0.019 | 0.0196 |
| P3 vs P2 | subagent | output | 91 | 0 | 0.95 | 0.88 | 1.03 | indistinguishable from run-to-run noise | 0.00315 | 0.0038 |
| P3 vs P2 | subagent | reasoning | 91 | 0 | 1.64 | 1.49 | 1.8 |  | 0.00207 | 0.00137 |
| P3 vs P2 | subagent | newly computed | 91 | 0 | 1.11 | 1.04 | 1.18 |  | 0.0242 | 0.0248 |
| P4 vs P3 | frontier | all types | 91 | 0 | 0.97 | 0.931 | 1.01 | indistinguishable from run-to-run noise | 1 | 1 |
| P4 vs P3 | frontier | cached input | 91 | 0 | 0.965 | 0.926 | 1.01 | indistinguishable from run-to-run noise | 0.963 | 0.967 |
| P4 vs P3 | frontier | uncached input | 91 | 0 | 1.08 | 1.05 | 1.11 |  | 0.0267 | 0.0235 |
| P4 vs P3 | frontier | output | 91 | 0 | 1.02 | 0.986 | 1.05 | indistinguishable from run-to-run noise | 0.00344 | 0.00325 |
| P4 vs P3 | frontier | reasoning | 91 | 0 | 1 | 0.955 | 1.05 | indistinguishable from run-to-run noise | 0.00655 | 0.00602 |
| P4 vs P3 | frontier | newly computed | 91 | 0 | 1.06 | 1.04 | 1.09 |  | 0.0367 | 0.0327 |
| P4 vs P3 | subagent | all types | 91 | 0 | 2.16 | 1.94 | 2.4 |  | 1 | 1 |
| P4 vs P3 | subagent | cached input | 91 | 0 | 2.15 | 1.93 | 2.39 |  | 0.969 | 0.976 |
| P4 vs P3 | subagent | uncached input | 91 | 0 | 2.52 | 2.37 | 2.69 |  | 0.0256 | 0.019 |
| P4 vs P3 | subagent | output | 91 | 0 | 2.21 | 2.06 | 2.39 |  | 0.00352 | 0.00315 |
| P4 vs P3 | subagent | reasoning | 91 | 0 | 1.79 | 1.65 | 1.94 |  | 0.00176 | 0.00207 |
| P4 vs P3 | subagent | newly computed | 91 | 0 | 2.41 | 2.26 | 2.57 |  | 0.0309 | 0.0242 |
| P1 vs B | frontier | all types | 91 | 0 | 0.767 | 0.723 | 0.816 |  | 1 | 1 |
| P1 vs B | frontier | cached input | 91 | 0 | 0.756 | 0.713 | 0.806 |  | 0.965 | 0.973 |
| P1 vs B | frontier | uncached input | 91 | 0 | 1 | 0.969 | 1.04 | indistinguishable from run-to-run noise | 0.0253 | 0.0195 |
| P1 vs B | frontier | output | 91 | 0 | 0.954 | 0.914 | 0.996 |  | 0.0032 | 0.00265 |
| P1 vs B | frontier | reasoning | 91 | 0 | 1.01 | 0.957 | 1.06 | indistinguishable from run-to-run noise | 0.00673 | 0.00498 |
| P1 vs B | frontier | newly computed | 91 | 0 | 1 | 0.966 | 1.04 | indistinguishable from run-to-run noise | 0.0352 | 0.0271 |
| P2 vs B | frontier | all types | 91 | 0 | 0.751 | 0.709 | 0.797 |  | 1 | 1 |
| P2 vs B | frontier | cached input | 91 | 0 | 0.739 | 0.695 | 0.786 |  | 0.965 | 0.973 |
| P2 vs B | frontier | uncached input | 91 | 0 | 0.996 | 0.965 | 1.03 | indistinguishable from run-to-run noise | 0.0253 | 0.0195 |
| P2 vs B | frontier | output | 91 | 0 | 0.959 | 0.922 | 1 |  | 0.00326 | 0.00265 |
| P2 vs B | frontier | reasoning | 91 | 0 | 0.973 | 0.927 | 1.02 | indistinguishable from run-to-run noise | 0.00658 | 0.00498 |
| P2 vs B | frontier | newly computed | 91 | 0 | 0.991 | 0.958 | 1.02 | indistinguishable from run-to-run noise | 0.0351 | 0.0271 |
| P3 vs B | frontier | all types | 91 | 0 | 0.85 | 0.805 | 0.899 |  | 1 | 1 |
| P3 vs B | frontier | cached input | 91 | 0 | 0.842 | 0.794 | 0.892 |  | 0.967 | 0.973 |
| P3 vs B | frontier | uncached input | 91 | 0 | 1.02 | 0.989 | 1.05 | indistinguishable from run-to-run noise | 0.0235 | 0.0195 |
| P3 vs B | frontier | output | 91 | 0 | 1.04 | 0.994 | 1.08 | indistinguishable from run-to-run noise | 0.00325 | 0.00265 |
| P3 vs B | frontier | reasoning | 91 | 0 | 1.01 | 0.962 | 1.06 | indistinguishable from run-to-run noise | 0.00602 | 0.00498 |
| P3 vs B | frontier | newly computed | 91 | 0 | 1.02 | 0.988 | 1.05 | indistinguishable from run-to-run noise | 0.0327 | 0.0271 |
| P4 vs B | frontier | all types | 91 | 0 | 0.825 | 0.778 | 0.876 |  | 1 | 1 |
| P4 vs B | frontier | cached input | 91 | 0 | 0.813 | 0.765 | 0.864 |  | 0.963 | 0.973 |
| P4 vs B | frontier | uncached input | 91 | 0 | 1.1 | 1.06 | 1.14 |  | 0.0267 | 0.0195 |
| P4 vs B | frontier | output | 91 | 0 | 1.06 | 1.01 | 1.11 |  | 0.00344 | 0.00265 |
| P4 vs B | frontier | reasoning | 91 | 0 | 1.01 | 0.961 | 1.07 | indistinguishable from run-to-run noise | 0.00655 | 0.00498 |
| P4 vs B | frontier | newly computed | 91 | 0 | 1.08 | 1.05 | 1.12 |  | 0.0367 | 0.0271 |

## Mean tokens per trial, by kind

`token-means.tsv`: Per variant and agent, over the trials of all repetitions: the mean cached input, uncached input, output and reasoning, the new tokens and all together (the table view of token-means.svg); the two agents are never added together.

| variant | agent | trials | cached_input | uncached_input | output | reasoning | new | total |
|---|---|---|---|---|---|---|---|---|
| b | main agent | 1,001 | 3,338,832 | 66,806 | 9,091 | 17,091 | 92,989 | 3,431,820 |
| p0 | main agent | 1,001 | 2,470,924 | 64,543 | 8,373 | 17,282 | 90,199 | 2,561,123 |
| p0 | subagents | 1,001 | 1,444,513 | 47,168 | 8,110 | 3,294 | 58,572 | 1,503,085 |
| p1 | main agent | 1,001 | 2,515,989 | 65,899 | 8,341 | 17,558 | 91,798 | 2,607,787 |
| p1 | subagents | 1,001 | 1,494,003 | 49,425 | 8,588 | 3,266 | 61,278 | 1,555,281 |
| p2 | main agent | 1,001 | 2,506,392 | 65,592 | 8,458 | 17,101 | 91,150 | 2,597,542 |
| p2 | subagents | 1,001 | 3,067,145 | 61,646 | 11,959 | 4,317 | 77,922 | 3,145,068 |
| p3 | main agent | 1,001 | 2,691,868 | 65,308 | 9,055 | 16,760 | 91,123 | 2,782,991 |
| p3 | subagents | 1,001 | 3,501,740 | 68,107 | 11,293 | 7,445 | 86,845 | 3,588,585 |
| p4 | main agent | 1,001 | 2,541,939 | 70,523 | 9,085 | 17,292 | 96,901 | 2,638,840 |
| p4 | subagents | 1,001 | 6,190,443 | 163,590 | 22,488 | 11,238 | 197,317 | 6,387,760 |

## The main agent's tokens by type of work

`work-shares.tsv`: Per variant, each type of work's mean tokens per trial over the mean of the main agent's tokens, from describe.tsv (the table view of work-shares.svg).

| variant | work | column | tokens | share |
|---|---|---|---|---|
| b | exploring | frontier_exploring_tokens | 2,610,189 | 0.761 |
| b | checking subagent work | frontier_checking_tokens | 0 | 0 |
| b | fixed prompt | frontier_fixed_overhead_tokens | 290,014 | 0.0845 |
| b | editing | frontier_editing_tokens | 465,117 | 0.136 |
| b | redoing subagent work | frontier_redo_tokens | 0 | 0 |
| b | writing briefs | frontier_briefing_tokens | 0 | 0 |
| b | reading returns | frontier_reading_returns_tokens | 0 | 0 |
| b | contract tests | frontier_contract_tests_tokens | 0 | 0 |
| b | other | frontier_other_tokens | 66,501 | 0.0194 |
| p0 | exploring | frontier_exploring_tokens | 1,098,606 | 0.429 |
| p0 | checking subagent work | frontier_checking_tokens | 803,643 | 0.314 |
| p0 | fixed prompt | frontier_fixed_overhead_tokens | 253,127 | 0.0988 |
| p0 | editing | frontier_editing_tokens | 137,553 | 0.0537 |
| p0 | redoing subagent work | frontier_redo_tokens | 103,079 | 0.0402 |
| p0 | writing briefs | frontier_briefing_tokens | 43,160 | 0.0169 |
| p0 | reading returns | frontier_reading_returns_tokens | 43,746 | 0.0171 |
| p0 | contract tests | frontier_contract_tests_tokens | 0 | 0 |
| p0 | other | frontier_other_tokens | 78,209 | 0.0305 |
| p1 | exploring | frontier_exploring_tokens | 1,126,751 | 0.432 |
| p1 | checking subagent work | frontier_checking_tokens | 813,033 | 0.312 |
| p1 | fixed prompt | frontier_fixed_overhead_tokens | 255,956 | 0.0982 |
| p1 | editing | frontier_editing_tokens | 143,961 | 0.0552 |
| p1 | redoing subagent work | frontier_redo_tokens | 105,240 | 0.0404 |
| p1 | writing briefs | frontier_briefing_tokens | 41,378 | 0.0159 |
| p1 | reading returns | frontier_reading_returns_tokens | 41,983 | 0.0161 |
| p1 | contract tests | frontier_contract_tests_tokens | 0 | 0 |
| p1 | other | frontier_other_tokens | 79,484 | 0.0305 |
| p2 | exploring | frontier_exploring_tokens | 1,119,145 | 0.431 |
| p2 | checking subagent work | frontier_checking_tokens | 816,556 | 0.314 |
| p2 | fixed prompt | frontier_fixed_overhead_tokens | 258,569 | 0.0995 |
| p2 | editing | frontier_editing_tokens | 124,760 | 0.048 |
| p2 | redoing subagent work | frontier_redo_tokens | 113,734 | 0.0438 |
| p2 | writing briefs | frontier_briefing_tokens | 41,431 | 0.016 |
| p2 | reading returns | frontier_reading_returns_tokens | 41,654 | 0.016 |
| p2 | contract tests | frontier_contract_tests_tokens | 0 | 0 |
| p2 | other | frontier_other_tokens | 81,693 | 0.0315 |
| p3 | exploring | frontier_exploring_tokens | 932,507 | 0.335 |
| p3 | checking subagent work | frontier_checking_tokens | 767,688 | 0.276 |
| p3 | fixed prompt | frontier_fixed_overhead_tokens | 285,123 | 0.102 |
| p3 | editing | frontier_editing_tokens | 182,606 | 0.0656 |
| p3 | redoing subagent work | frontier_redo_tokens | 133,761 | 0.0481 |
| p3 | writing briefs | frontier_briefing_tokens | 47,623 | 0.0171 |
| p3 | reading returns | frontier_reading_returns_tokens | 44,195 | 0.0159 |
| p3 | contract tests | frontier_contract_tests_tokens | 317,598 | 0.114 |
| p3 | other | frontier_other_tokens | 71,890 | 0.0258 |
| p4 | exploring | frontier_exploring_tokens | 945,137 | 0.358 |
| p4 | checking subagent work | frontier_checking_tokens | 702,359 | 0.266 |
| p4 | fixed prompt | frontier_fixed_overhead_tokens | 270,140 | 0.102 |
| p4 | editing | frontier_editing_tokens | 124,771 | 0.0473 |
| p4 | redoing subagent work | frontier_redo_tokens | 110,466 | 0.0419 |
| p4 | writing briefs | frontier_briefing_tokens | 115,966 | 0.0439 |
| p4 | reading returns | frontier_reading_returns_tokens | 108,529 | 0.0411 |
| p4 | contract tests | frontier_contract_tests_tokens | 149,303 | 0.0566 |
| p4 | other | frontier_other_tokens | 112,170 | 0.0425 |

## The setup's share

`setup-share.tsv`: Per P variant, over the trials of all repetitions: the mean setup tokens over the mean of the main agent's tokens.

| variant | setup_trials | frontier_trials | setup_mean | frontier_mean | share |
|---|---|---|---|---|---|
| p0 | 1,001 | 1,001 | 1,010,597 | 2,561,123 | 0.395 |
| p1 | 1,000 | 1,001 | 1,044,609 | 2,607,787 | 0.401 |
| p2 | 998 | 1,001 | 1,037,515 | 2,597,542 | 0.399 |
| p3 | 1,001 | 1,001 | 1,224,328 | 2,782,991 | 0.44 |
| p4 | 1,001 | 1,001 | 1,180,666 | 2,638,840 | 0.447 |

## The break-even ratio

`break-even.tsv`: Per P variant against B, with its interval.

| variant | tasks | estimate | low | high |
|---|---|---|---|---|
| p0 | 91 | 0.0476 | -0.0117 | 0.111 |
| p1 | 91 | 0.0194 | -0.0556 | 0.091 |
| p2 | 91 | 0.0236 | -0.0349 | 0.0824 |
| p3 | 91 | 0.0215 | -0.0177 | 0.0642 |
| p4 | 91 | -0.0198 | -0.0411 | 0.000351 |

## Solved in both variants

`solved-in-both.tsv`: Conditioned on outcome: the 2×2 outcome table and the ratios over the trials that solved their task, each task weighted by how often both variants solved it.

| comparison | measure | both | only_a | only_b | neither | weighted_tasks | tasks | estimate | low | high |
|---|---|---|---|---|---|---|---|---|---|---|
| P0 vs B | frontier_total | 49.6 | 6.35 | 5.8 | 29.3 | 70 | 70 | 0.771 | 0.715 | 0.83 |
| P1 vs P0 | frontier_total | 50 | 5.85 | 5.94 | 29.2 | 69 | 69 | 1.03 | 0.972 | 1.09 |
| P1 vs P0 | subagent_total | 50 | 5.85 | 5.94 | 29.2 | 69 | 69 | 1.08 | 0.954 | 1.24 |
| P2 vs P0 | frontier_total | 49.2 | 6.07 | 6.7 | 29 | 70 | 70 | 1.02 | 0.949 | 1.09 |
| P2 vs P0 | subagent_total | 49.2 | 6.07 | 6.7 | 29 | 70 | 70 | 2 | 1.78 | 2.25 |
| P3 vs P2 | frontier_total | 48.9 | 6.54 | 6.36 | 29.2 | 69 | 69 | 1.1 | 1.03 | 1.17 |
| P3 vs P2 | subagent_total | 48.9 | 6.54 | 6.36 | 29.2 | 69 | 69 | 1.14 | 0.993 | 1.31 |
| P4 vs P3 | frontier_total | 49.6 | 6.7 | 5.88 | 28.8 | 69 | 69 | 0.982 | 0.932 | 1.03 |
| P4 vs P3 | subagent_total | 49.6 | 6.7 | 5.88 | 28.8 | 69 | 69 | 2.06 | 1.79 | 2.36 |

## Subgroups

`subgroups.tsv`: The nine tests' measures by interface, in three groups and in two (reported apart), and by whether the task is newer than Qwen's release (contamination), as intervals; their solved tasks are in quality.tsv.

| check | comparison | measure | tasks | left_out | left_out_why | removed | estimate | low | high | p | p_holm | p_wilcoxon | p_wilcoxon_holm | noise |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| interface: spec | P0 vs B | frontier_total | 18 | 0 |  | 73 | 0.8 | 0.701 | 0.901 |  |  |  |  |  |
| interface: spec | P1 vs P0 | frontier_total | 18 | 0 |  | 73 | 0.914 | 0.857 | 0.982 |  |  |  |  |  |
| interface: spec | P2 vs P0 | frontier_total | 18 | 0 |  | 73 | 0.952 | 0.851 | 1.07 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec | P3 vs P2 | frontier_total | 18 | 0 |  | 73 | 1.11 | 1.01 | 1.21 |  |  |  |  |  |
| interface: spec | P4 vs P3 | frontier_total | 18 | 0 |  | 73 | 0.949 | 0.863 | 1.04 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec | P1 vs P0 | subagent_total | 18 | 0 |  | 73 | 0.99 | 0.808 | 1.22 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec | P2 vs P0 | subagent_total | 18 | 0 |  | 73 | 1.91 | 1.57 | 2.35 |  |  |  |  |  |
| interface: spec | P3 vs P2 | subagent_total | 18 | 0 |  | 73 | 1.01 | 0.807 | 1.25 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec | P4 vs P3 | subagent_total | 18 | 0 |  | 73 | 2.04 | 1.69 | 2.47 |  |  |  |  |  |
| interface: criteria | P0 vs B | frontier_total | 13 | 0 |  | 78 | 0.745 | 0.653 | 0.848 |  |  |  |  |  |
| interface: criteria | P1 vs P0 | frontier_total | 13 | 0 |  | 78 | 0.94 | 0.852 | 1.04 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: criteria | P2 vs P0 | frontier_total | 13 | 0 |  | 78 | 0.973 | 0.87 | 1.09 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: criteria | P3 vs P2 | frontier_total | 13 | 0 |  | 78 | 0.986 | 0.885 | 1.09 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: criteria | P4 vs P3 | frontier_total | 13 | 0 |  | 78 | 1.06 | 0.962 | 1.18 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: criteria | P1 vs P0 | subagent_total | 13 | 0 |  | 78 | 0.988 | 0.868 | 1.16 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: criteria | P2 vs P0 | subagent_total | 13 | 0 |  | 78 | 1.89 | 1.51 | 2.36 |  |  |  |  |  |
| interface: criteria | P3 vs P2 | subagent_total | 13 | 0 |  | 78 | 1.01 | 0.776 | 1.34 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: criteria | P4 vs P3 | subagent_total | 13 | 0 |  | 78 | 2.25 | 1.74 | 2.89 |  |  |  |  |  |
| interface: spec or criteria | P0 vs B | frontier_total | 31 | 0 |  | 60 | 0.776 | 0.706 | 0.849 |  |  |  |  |  |
| interface: spec or criteria | P1 vs P0 | frontier_total | 31 | 0 |  | 60 | 0.925 | 0.874 | 0.98 |  |  |  |  |  |
| interface: spec or criteria | P2 vs P0 | frontier_total | 31 | 0 |  | 60 | 0.961 | 0.886 | 1.04 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec or criteria | P3 vs P2 | frontier_total | 31 | 0 |  | 60 | 1.06 | 0.979 | 1.13 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec or criteria | P4 vs P3 | frontier_total | 31 | 0 |  | 60 | 0.996 | 0.926 | 1.07 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec or criteria | P1 vs P0 | subagent_total | 31 | 0 |  | 60 | 0.989 | 0.865 | 1.13 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec or criteria | P2 vs P0 | subagent_total | 31 | 0 |  | 60 | 1.9 | 1.64 | 2.21 |  |  |  |  |  |
| interface: spec or criteria | P3 vs P2 | subagent_total | 31 | 0 |  | 60 | 1.01 | 0.851 | 1.2 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: spec or criteria | P4 vs P3 | subagent_total | 31 | 0 |  | 60 | 2.12 | 1.82 | 2.48 |  |  |  |  |  |
| interface: none | P0 vs B | frontier_total | 60 | 0 |  | 31 | 0.766 | 0.719 | 0.82 |  |  |  |  |  |
| interface: none | P1 vs P0 | frontier_total | 60 | 0 |  | 31 | 1.04 | 0.977 | 1.1 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: none | P2 vs P0 | frontier_total | 60 | 0 |  | 31 | 0.984 | 0.925 | 1.05 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: none | P3 vs P2 | frontier_total | 60 | 0 |  | 31 | 1.17 | 1.09 | 1.26 |  |  |  |  |  |
| interface: none | P4 vs P3 | frontier_total | 60 | 0 |  | 31 | 0.957 | 0.91 | 1.01 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: none | P1 vs P0 | subagent_total | 60 | 0 |  | 31 | 1.12 | 0.996 | 1.28 |  |  |  |  | indistinguishable from run-to-run noise |
| interface: none | P2 vs P0 | subagent_total | 60 | 0 |  | 31 | 2.03 | 1.79 | 2.31 |  |  |  |  |  |
| interface: none | P3 vs P2 | subagent_total | 60 | 0 |  | 31 | 1.25 | 1.06 | 1.47 |  |  |  |  |  |
| interface: none | P4 vs P3 | subagent_total | 60 | 0 |  | 31 | 2.18 | 1.89 | 2.5 |  |  |  |  |  |
| created after Qwen's release (2026-04-15) | P0 vs B | frontier_total | 28 | 0 |  | 63 | 0.735 | 0.668 | 0.809 |  |  |  |  |  |
| created after Qwen's release (2026-04-15) | P1 vs P0 | frontier_total | 28 | 0 |  | 63 | 1.01 | 0.938 | 1.09 |  |  |  |  | indistinguishable from run-to-run noise |
| created after Qwen's release (2026-04-15) | P2 vs P0 | frontier_total | 28 | 0 |  | 63 | 0.928 | 0.85 | 1.01 |  |  |  |  | indistinguishable from run-to-run noise |
| created after Qwen's release (2026-04-15) | P3 vs P2 | frontier_total | 28 | 0 |  | 63 | 1.12 | 1.03 | 1.23 |  |  |  |  |  |
| created after Qwen's release (2026-04-15) | P4 vs P3 | frontier_total | 28 | 0 |  | 63 | 1.02 | 0.945 | 1.09 |  |  |  |  | indistinguishable from run-to-run noise |
| created after Qwen's release (2026-04-15) | P1 vs P0 | subagent_total | 28 | 0 |  | 63 | 1.09 | 0.938 | 1.27 |  |  |  |  | indistinguishable from run-to-run noise |
| created after Qwen's release (2026-04-15) | P2 vs P0 | subagent_total | 28 | 0 |  | 63 | 1.79 | 1.53 | 2.1 |  |  |  |  |  |
| created after Qwen's release (2026-04-15) | P3 vs P2 | subagent_total | 28 | 0 |  | 63 | 1.11 | 0.88 | 1.42 |  |  |  |  | indistinguishable from run-to-run noise |
| created after Qwen's release (2026-04-15) | P4 vs P3 | subagent_total | 28 | 0 |  | 63 | 2.06 | 1.7 | 2.46 |  |  |  |  |  |
| created before | P0 vs B | frontier_total | 63 | 0 |  | 28 | 0.786 | 0.738 | 0.84 |  |  |  |  |  |
| created before | P1 vs P0 | frontier_total | 63 | 0 |  | 28 | 0.992 | 0.94 | 1.05 |  |  |  |  | indistinguishable from run-to-run noise |
| created before | P2 vs P0 | frontier_total | 63 | 0 |  | 28 | 0.998 | 0.942 | 1.06 |  |  |  |  | indistinguishable from run-to-run noise |
| created before | P3 vs P2 | frontier_total | 63 | 0 |  | 28 | 1.13 | 1.06 | 1.21 |  |  |  |  |  |
| created before | P4 vs P3 | frontier_total | 63 | 0 |  | 28 | 0.95 | 0.905 | 0.998 |  |  |  |  |  |
| created before | P1 vs P0 | subagent_total | 63 | 0 |  | 28 | 1.07 | 0.955 | 1.22 |  |  |  |  | indistinguishable from run-to-run noise |
| created before | P2 vs P0 | subagent_total | 63 | 0 |  | 28 | 2.08 | 1.86 | 2.35 |  |  |  |  |  |
| created before | P3 vs P2 | subagent_total | 63 | 0 |  | 28 | 1.18 | 1.03 | 1.37 |  |  |  |  |  |
| created before | P4 vs P3 | subagent_total | 63 | 0 |  | 28 | 2.2 | 1.94 | 2.5 |  |  |  |  |  |

## Trials behind the results

`repetitions.tsv`: Per variant, for the main results and each check: the trials used, those the check takes out, and how many trials each task has.

| check | variant | trials | removed | tasks | per_task |
|---|---|---|---|---|---|
| main | b | 1,001 | 0 | 91 | 11 on 91 tasks |
| main | p0 | 1,001 | 0 | 91 | 11 on 91 tasks |
| main | p1 | 1,001 | 0 | 91 | 11 on 91 tasks |
| main | p2 | 1,001 | 0 | 91 | 11 on 91 tasks |
| main | p3 | 1,001 | 0 | 91 | 11 on 91 tasks |
| main | p4 | 1,001 | 0 | 91 | 11 on 91 tasks |
| without tasks with a time-out or cap hit | b | 994 | 7 | 91 | 11 on 87 tasks, 10 on 2 tasks, 9 on 1 task, 8 on 1 task |
| without tasks with a time-out or cap hit | p0 | 994 | 7 | 91 | 11 on 85 tasks, 10 on 5 tasks, 9 on 1 task |
| without tasks with a time-out or cap hit | p1 | 1,000 | 1 | 91 | 11 on 90 tasks, 10 on 1 task |
| without tasks with a time-out or cap hit | p2 | 996 | 5 | 91 | 11 on 87 tasks, 10 on 3 tasks, 9 on 1 task |
| without tasks with a time-out or cap hit | p3 | 997 | 4 | 91 | 11 on 87 tasks, 10 on 4 tasks |
| without tasks with a time-out or cap hit | p4 | 997 | 4 | 91 | 11 on 87 tasks, 10 on 4 tasks |
| without retried tasks | b | 1,000 | 1 | 91 | 11 on 90 tasks, 10 on 1 task |
| without retried tasks | p0 | 999 | 2 | 91 | 11 on 89 tasks, 10 on 2 tasks |
| without retried tasks | p1 | 1,001 | 0 | 91 | 11 on 91 tasks |
| without retried tasks | p2 | 1,001 | 0 | 91 | 11 on 91 tasks |
| without retried tasks | p3 | 1,000 | 1 | 91 | 11 on 90 tasks, 10 on 1 task |
| without retried tasks | p4 | 1,000 | 1 | 91 | 11 on 90 tasks, 10 on 1 task |
| side analysis: subagent wrote at least half, no shell-write violation | b | 1,001 | 0 | 91 | 11 on 91 tasks |
| side analysis: subagent wrote at least half, no shell-write violation | p0 | 870 | 131 | 91 | 11 on 38 tasks, 10 on 18 tasks, 9 on 13 tasks, 8 on 10 tasks, 7 on 7 tasks, 6 on 2 tasks, 5 on 2 tasks, 4 on 1 task |
| side analysis: subagent wrote at least half, no shell-write violation | p1 | 865 | 136 | 91 | 11 on 40 tasks, 10 on 13 tasks, 9 on 18 tasks, 8 on 7 tasks, 7 on 5 tasks, 6 on 4 tasks, 5 on 3 tasks, 3 on 1 task |
| side analysis: subagent wrote at least half, no shell-write violation | p2 | 836 | 165 | 91 | 11 on 34 tasks, 10 on 13 tasks, 9 on 15 tasks, 8 on 10 tasks, 7 on 7 tasks, 6 on 9 tasks, 5 on 2 tasks, 4 on 1 task |
| side analysis: subagent wrote at least half, no shell-write violation | p3 | 859 | 142 | 91 | 11 on 33 tasks, 10 on 19 tasks, 9 on 13 tasks, 8 on 17 tasks, 7 on 3 tasks, 6 on 4 tasks, 5 on 1 task, 3 on 1 task |
| side analysis: subagent wrote at least half, no shell-write violation | p4 | 887 | 114 | 91 | 11 on 41 tasks, 10 on 21 tasks, 9 on 11 tasks, 8 on 9 tasks, 7 on 5 tasks, 6 on 1 task, 5 on 2 tasks, 4 on 1 task |

## Counts per variant

`counts.tsv`: Over the trials of all repetitions: unrunnable ones, stop reasons, collection errors, retries and interrupted attempts, trials without subagent context or without an implement handover.

| variant | trials | unrunnable | finished | time_out | cap_hit | stop_unknown | resolved | not_graded | collection_errors | retried | interrupted_attempts | interrupted_seconds | interrupted_frontier_total | interrupted_subagent_total | no_subagent_context | no_implement_handover | relay_disagrees | flagged |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| b | 1,001 | 0 | 994 | 5 | 2 | 0 | 609 | 2 | 0 | 1 | 1 | 318 | 1,193,275 | 0 |  |  | 7 | 2 |
| p0 | 1,001 | 0 | 994 | 5 | 2 | 0 | 615 | 2 | 0 | 2 | 2 | 3,065 | 7,297,665 | 1,797,329 | 0 | 0 | 8 | 6 |
| p1 | 1,001 | 0 | 1,000 | 1 | 0 | 0 | 614 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1 | 1 | 2 |
| p2 | 1,001 | 0 | 996 | 4 | 1 | 0 | 608 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 3 | 5 | 3 |
| p3 | 1,001 | 0 | 997 | 3 | 1 | 0 | 610 | 1 | 0 | 1 | 1 | 883 | 1,082,000 | 4,397,824 | 0 | 0 | 4 | 4 |
| p4 | 1,001 | 0 | 997 | 3 | 1 | 0 | 619 | 1 | 0 | 1 | 1 | 1,335 | 8,949,697 | 0 | 0 | 0 | 4 | 3 |

## Every measure per variant

`describe.tsv`: Every number and flag of the measures' trials.tsv, per variant, over the trials of all repetitions: known values, mean with its interval, median.

648 rows; read the file.

## Run-to-run drift

`noise.tsv`: The calibration batch: each variant's second round over its first, the spread of the drift, and how often the outcome flips.

| variant | measure | tasks | estimate | low | high | spread | flips | flip_of |
|---|---|---|---|---|---|---|---|---|
| b | frontier_total | 20 | 1.04 | 0.714 | 1.55 | 0.911 | 4 | 20 |
| b | compute_pflop | 20 | 0.933 | 0.733 | 1.2 | 0.577 | 4 | 20 |
| p0 | frontier_total | 20 | 0.959 | 0.706 | 1.31 | 0.741 | 2 | 20 |
| p0 | subagent_total | 20 | 0.621 | 0.386 | 1.05 | 1.19 | 2 | 20 |
| p0 | compute_pflop | 20 | 0.963 | 0.822 | 1.13 | 0.379 | 2 | 20 |
| p1 | frontier_total | 20 | 1.08 | 0.7 | 1.63 | 0.992 | 3 | 20 |
| p1 | subagent_total | 20 | 1.02 | 0.444 | 2.42 | 1.98 | 3 | 20 |
| p1 | compute_pflop | 20 | 0.98 | 0.718 | 1.29 | 0.688 | 3 | 20 |
| p2 | frontier_total | 20 | 0.925 | 0.683 | 1.21 | 0.681 | 2 | 20 |
| p2 | subagent_total | 20 | 0.887 | 0.543 | 1.4 | 1.12 | 2 | 20 |
| p2 | compute_pflop | 20 | 0.951 | 0.805 | 1.1 | 0.375 | 2 | 20 |
| p3 | frontier_total | 20 | 0.844 | 0.623 | 1.12 | 0.688 | 3 | 20 |
| p3 | subagent_total | 20 | 0.83 | 0.466 | 1.53 | 1.38 | 3 | 20 |
| p3 | compute_pflop | 20 | 0.83 | 0.675 | 1.01 | 0.469 | 3 | 20 |
| p4 | frontier_total | 20 | 0.856 | 0.716 | 1.02 | 0.409 | 1 | 20 |
| p4 | subagent_total | 20 | 0.817 | 0.521 | 1.27 | 1.05 | 1 | 20 |
| p4 | compute_pflop | 20 | 0.89 | 0.763 | 1.05 | 0.363 | 1 | 20 |

## Run noise and the effect differing between tasks

`noise-split.tsv`: The calibration batch: each comparison's spread over tasks, split into run-to-run noise and the effect differing from task to task.

| comparison | measure | tasks | spread_between | spread_noise | spread_effect | noise_share |
|---|---|---|---|---|---|---|
| P0 vs B | frontier_total | 20 | 0.761 | 0.83 | 0 | 1 |
| P1 vs P0 | frontier_total | 20 | 0.819 | 0.876 | 0 | 1 |
| P2 vs P0 | frontier_total | 20 | 0.701 | 0.712 | 0 | 1 |
| P3 vs P2 | frontier_total | 20 | 0.692 | 0.685 | 0.0997 | 0.979 |
| P4 vs P3 | frontier_total | 20 | 0.566 | 0.566 | 0.026 | 0.998 |
| P1 vs P0 | subagent_total | 20 | 1.63 | 1.63 | 0 | 1 |
| P2 vs P0 | subagent_total | 20 | 1.27 | 1.16 | 0.534 | 0.825 |
| P3 vs P2 | subagent_total | 20 | 1.32 | 1.26 | 0.379 | 0.917 |
| P4 vs P3 | subagent_total | 20 | 1.32 | 1.23 | 0.479 | 0.868 |
| P0 vs B | compute_pflop | 20 | 0.471 | 0.488 | 0 | 1 |
| P1 vs P0 | compute_pflop | 20 | 0.534 | 0.555 | 0 | 1 |
| P2 vs P0 | compute_pflop | 20 | 0.393 | 0.377 | 0.11 | 0.922 |
| P3 vs P2 | compute_pflop | 20 | 0.502 | 0.425 | 0.267 | 0.716 |
| P4 vs P3 | compute_pflop | 20 | 0.425 | 0.419 | 0.0683 | 0.974 |

## Detectable effects

`detectable.tsv`: The smallest decrease and increase a test finds with 80 % power, for the plan's planning spreads and each comparison's spread in the calibration batch, for one repetition and for the number used.

| source | comparison | measure | repetitions | spread | tasks | alpha_name | alpha | decrease | increase |
|---|---|---|---|---|---|---|---|---|---|
| planning value (analysis-plan.md) |  |  | 1 | 0.4 | 91 | uncorrected | 0.0500 | 0.112 | 0.126 |
| planning value (analysis-plan.md) |  |  | 1 | 0.4 | 91 | Holm's first step | 0.0056 | 0.143 | 0.167 |
| planning value (analysis-plan.md) |  |  | 1 | 0.6 | 91 | uncorrected | 0.0500 | 0.163 | 0.195 |
| planning value (analysis-plan.md) |  |  | 1 | 0.6 | 91 | Holm's first step | 0.0056 | 0.207 | 0.261 |
| planning value (analysis-plan.md) |  |  | 1 | 0.8 | 91 | uncorrected | 0.0500 | 0.211 | 0.268 |
| planning value (analysis-plan.md) |  |  | 1 | 0.8 | 91 | Holm's first step | 0.0056 | 0.266 | 0.362 |
| calibration batch | P0 vs B | frontier_total | 1 | 0.761 | 91 | uncorrected | 0.0500 | 0.202 | 0.253 |
| calibration batch | P0 vs B | frontier_total | 1 | 0.761 | 91 | Holm's first step | 0.0056 | 0.255 | 0.342 |
| calibration batch | P0 vs B | frontier_total | 11 | 0.25 | 91 | uncorrected | 0.0500 | 0.0716 | 0.0771 |
| calibration batch | P0 vs B | frontier_total | 11 | 0.25 | 91 | Holm's first step | 0.0056 | 0.0922 | 0.102 |
| calibration batch | P1 vs P0 | frontier_total | 1 | 0.819 | 91 | uncorrected | 0.0500 | 0.216 | 0.275 |
| calibration batch | P1 vs P0 | frontier_total | 1 | 0.819 | 91 | Holm's first step | 0.0056 | 0.271 | 0.372 |
| calibration batch | P1 vs P0 | frontier_total | 11 | 0.264 | 91 | uncorrected | 0.0500 | 0.0754 | 0.0815 |
| calibration batch | P1 vs P0 | frontier_total | 11 | 0.264 | 91 | Holm's first step | 0.0056 | 0.097 | 0.107 |
| calibration batch | P2 vs P0 | frontier_total | 1 | 0.701 | 91 | uncorrected | 0.0500 | 0.188 | 0.231 |
| calibration batch | P2 vs P0 | frontier_total | 1 | 0.701 | 91 | Holm's first step | 0.0056 | 0.237 | 0.311 |
| calibration batch | P2 vs P0 | frontier_total | 11 | 0.215 | 91 | uncorrected | 0.0500 | 0.0617 | 0.0658 |
| calibration batch | P2 vs P0 | frontier_total | 11 | 0.215 | 91 | Holm's first step | 0.0056 | 0.0796 | 0.0865 |
| calibration batch | P3 vs P2 | frontier_total | 1 | 0.692 | 91 | uncorrected | 0.0500 | 0.186 | 0.228 |
| calibration batch | P3 vs P2 | frontier_total | 1 | 0.692 | 91 | Holm's first step | 0.0056 | 0.235 | 0.307 |
| calibration batch | P3 vs P2 | frontier_total | 11 | 0.229 | 91 | uncorrected | 0.0500 | 0.0658 | 0.0704 |
| calibration batch | P3 vs P2 | frontier_total | 11 | 0.229 | 91 | Holm's first step | 0.0056 | 0.0848 | 0.0927 |
| calibration batch | P4 vs P3 | frontier_total | 1 | 0.566 | 91 | uncorrected | 0.0500 | 0.155 | 0.183 |
| calibration batch | P4 vs P3 | frontier_total | 1 | 0.566 | 91 | Holm's first step | 0.0056 | 0.197 | 0.245 |
| calibration batch | P4 vs P3 | frontier_total | 11 | 0.173 | 91 | uncorrected | 0.0500 | 0.0499 | 0.0526 |
| calibration batch | P4 vs P3 | frontier_total | 11 | 0.173 | 91 | Holm's first step | 0.0056 | 0.0645 | 0.069 |
| calibration batch | P1 vs P0 | subagent_total | 1 | 1.63 | 91 | uncorrected | 0.0500 | 0.383 | 0.622 |
| calibration batch | P1 vs P0 | subagent_total | 1 | 1.63 | 91 | Holm's first step | 0.0056 | 0.467 | 0.877 |
| calibration batch | P1 vs P0 | subagent_total | 11 | 0.492 | 91 | uncorrected | 0.0500 | 0.136 | 0.157 |
| calibration batch | P1 vs P0 | subagent_total | 11 | 0.492 | 91 | Holm's first step | 0.0056 | 0.173 | 0.21 |
| calibration batch | P2 vs P0 | subagent_total | 1 | 1.27 | 91 | uncorrected | 0.0500 | 0.315 | 0.46 |
| calibration batch | P2 vs P0 | subagent_total | 1 | 1.27 | 91 | Holm's first step | 0.0056 | 0.389 | 0.636 |
| calibration batch | P2 vs P0 | subagent_total | 11 | 0.637 | 91 | uncorrected | 0.0500 | 0.172 | 0.208 |
| calibration batch | P2 vs P0 | subagent_total | 11 | 0.637 | 91 | Holm's first step | 0.0056 | 0.218 | 0.279 |
| calibration batch | P3 vs P2 | subagent_total | 1 | 1.32 | 91 | uncorrected | 0.0500 | 0.323 | 0.478 |
| calibration batch | P3 vs P2 | subagent_total | 1 | 1.32 | 91 | Holm's first step | 0.0056 | 0.399 | 0.663 |
| calibration batch | P3 vs P2 | subagent_total | 11 | 0.537 | 91 | uncorrected | 0.0500 | 0.147 | 0.173 |
| calibration batch | P3 vs P2 | subagent_total | 11 | 0.537 | 91 | Holm's first step | 0.0056 | 0.187 | 0.231 |
| calibration batch | P4 vs P3 | subagent_total | 1 | 1.32 | 91 | uncorrected | 0.0500 | 0.324 | 0.478 |
| calibration batch | P4 vs P3 | subagent_total | 1 | 1.32 | 91 | Holm's first step | 0.0056 | 0.399 | 0.664 |
| calibration batch | P4 vs P3 | subagent_total | 11 | 0.605 | 91 | uncorrected | 0.0500 | 0.165 | 0.197 |
| calibration batch | P4 vs P3 | subagent_total | 11 | 0.605 | 91 | Holm's first step | 0.0056 | 0.209 | 0.264 |
| calibration batch | P0 vs B | compute_pflop | 1 | 0.471 | 91 | uncorrected | 0.0500 | 0.13 | 0.15 |
| calibration batch | P0 vs B | compute_pflop | 1 | 0.471 | 91 | Holm's first step | 0.0056 | 0.166 | 0.2 |
| calibration batch | P0 vs B | compute_pflop | 11 | 0.147 | 91 | uncorrected | 0.0500 | 0.0427 | 0.0447 |
| calibration batch | P0 vs B | compute_pflop | 11 | 0.147 | 91 | Holm's first step | 0.0056 | 0.0553 | 0.0585 |
| calibration batch | P1 vs P0 | compute_pflop | 1 | 0.534 | 91 | uncorrected | 0.0500 | 0.147 | 0.172 |
| calibration batch | P1 vs P0 | compute_pflop | 1 | 0.534 | 91 | Holm's first step | 0.0056 | 0.186 | 0.229 |
| calibration batch | P1 vs P0 | compute_pflop | 11 | 0.167 | 91 | uncorrected | 0.0500 | 0.0485 | 0.051 |
| calibration batch | P1 vs P0 | compute_pflop | 11 | 0.167 | 91 | Holm's first step | 0.0056 | 0.0626 | 0.0668 |
| calibration batch | P2 vs P0 | compute_pflop | 1 | 0.393 | 91 | uncorrected | 0.0500 | 0.11 | 0.124 |
| calibration batch | P2 vs P0 | compute_pflop | 1 | 0.393 | 91 | Holm's first step | 0.0056 | 0.141 | 0.164 |
| calibration batch | P2 vs P0 | compute_pflop | 11 | 0.158 | 91 | uncorrected | 0.0500 | 0.0459 | 0.0481 |
| calibration batch | P2 vs P0 | compute_pflop | 11 | 0.158 | 91 | Holm's first step | 0.0056 | 0.0593 | 0.063 |
| calibration batch | P3 vs P2 | compute_pflop | 1 | 0.502 | 91 | uncorrected | 0.0500 | 0.138 | 0.161 |
| calibration batch | P3 vs P2 | compute_pflop | 1 | 0.502 | 91 | Holm's first step | 0.0056 | 0.176 | 0.214 |
| calibration batch | P3 vs P2 | compute_pflop | 11 | 0.296 | 91 | uncorrected | 0.0500 | 0.0842 | 0.092 |
| calibration batch | P3 vs P2 | compute_pflop | 11 | 0.296 | 91 | Holm's first step | 0.0056 | 0.108 | 0.121 |
| calibration batch | P4 vs P3 | compute_pflop | 1 | 0.425 | 91 | uncorrected | 0.0500 | 0.119 | 0.134 |
| calibration batch | P4 vs P3 | compute_pflop | 1 | 0.425 | 91 | Holm's first step | 0.0056 | 0.151 | 0.179 |
| calibration batch | P4 vs P3 | compute_pflop | 11 | 0.144 | 91 | uncorrected | 0.0500 | 0.0418 | 0.0436 |
| calibration batch | P4 vs P3 | compute_pflop | 11 | 0.144 | 91 | Holm's first step | 0.0056 | 0.054 | 0.0571 |

## The cost–quality plot's points

`cost-quality.tsv`: Per variant, from its tasks' averages: compute cost per task and the share solved, each with its interval (the table view of cost-quality.svg).

| variant | compute_trials | compute_pflop | compute_low | compute_high | graded_trials | solved | solved_low | solved_high |
|---|---|---|---|---|---|---|---|---|
| b | 1,001 | 2.57 | 2.24 | 2.94 | 1,001 | 0.608 | 0.519 | 0.693 |
| p0 | 1,001 | 2.9 | 2.56 | 3.28 | 1,001 | 0.614 | 0.528 | 0.698 |
| p1 | 1,001 | 2.91 | 2.57 | 3.3 | 1,001 | 0.613 | 0.523 | 0.699 |
| p2 | 1,001 | 2.98 | 2.63 | 3.38 | 1,001 | 0.607 | 0.521 | 0.69 |
| p3 | 1,001 | 3.1 | 2.75 | 3.48 | 1,001 | 0.609 | 0.524 | 0.693 |
| p4 | 1,001 | 3.88 | 3.46 | 4.32 | 1,001 | 0.618 | 0.53 | 0.704 |

## The comparisons figure

![Every comparison as a dot with its 95 % interval: the main agent's and the subagents' token ratios and the difference in resolved tasks, the nine tests marked clear or no clear](comparisons.svg)

## The token kinds figure

![Each variant's mean tokens per trial, split into cached input, uncached input, output and reasoning, the main agent's (M) and the subagents' (S) bars side by side; a second panel excludes cached input](token-means.svg)

## The types of work figure

![One bar per variant: the main agent's tokens split by type of work, each type's share printed where it fits](work-shares.svg)

## The reliance figure

![Per P variant, under-reliance, over-reliance, and over-reliance on the tasks B resolved in at least half its trials, as dots with their 95 % intervals; each one's share and cases over trials beside it](reliance.svg)

## The cost of changing figure

![Per P variant, within a task, the main agent's tokens after a changed return over a kept one, for the first correct return and the wrong last return, with 95 % intervals on a log scale; the ratio and the tasks with both beside it](cost-of-changing.svg)

## The cost–quality plot

![One point per variant: compute cost per task against tasks solved, with 95 % intervals](cost-quality.svg)
