"""The calibration batch: all six variants twice on the first 20 main tasks, in two rounds (decisions.md, "Setup",
your choice of 2026-12-03), and the table of detectable effects (analysis-plan.md, "Other measures", Noise, and the
dated note of 2026-12-05).

- **Drift** (noise.tsv): each variant's second round over its first, task by task, as a geometric-mean ratio with its
  interval; the spread (standard deviation) of the tasks' log drifts; how often the outcome flips between the rounds.
- **The split** (noise-split.tsv): a comparison's per-task log ratio is the effect on that task plus each trial's
  run-to-run noise, so its variance over tasks is the variance of the effect between tasks plus both variants' noise.
  One trial's noise variance is half the variance of the drift between the two rounds, so the two variants' together
  is the mean of their drift variances. The between-variant variance is the mean over the two rounds. What is left is
  the effect differing between tasks (0 if the noise is larger).
- **Detectable effects** (detectable.tsv): the smallest decrease and increase a two-sided test finds with 80 % power,
  uncorrected (0.05) and at Holm's first step over the tests that ran (0.05/9 with all nine), for the plan's planning
  spreads (0.4, 0.6, 0.8) and each comparison's spread in the calibration batch, over 91 tasks and over the
  comparison's own tasks in the study. A power from the study's own spread, after the fact, isn't given.
- **With n repetitions,** averaging a task's trials leaves 1/n of their noise: the spread is
  √(spread_effect² + spread_noise² / n), both from the split (ticket main-runs/02). The calibration
  rows are given for one repetition, with the spread the batch itself shows, and for the number the study has.

The label "indistinguishable from run-to-run noise" isn't set here: it is the paired test's (analysis/compare.py).
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from statistics import variance
from typing import Annotated, Any

from analysis import stats
from analysis.compare import (
    COMPARISONS,
    FRONTIER,
    NINE,
    SUBAGENT,
    B,
    column,
    logs_of,
    name,
    paired,
    ran,
    task_average,
)
from analysis.load import Row, Study, solved

MEASURES = (FRONTIER, SUBAGENT, "compute_pflop")
PLANNING, CALIBRATION = "planning value (analysis-plan.md)", "calibration batch"
MAIN_TASKS = 91
POWER = 0.8


@dataclass
class DriftRow:
    """noise.tsv: one variant's second calibration round against its first."""

    variant: Annotated[str, "the variant"]
    measure: Annotated[str, "the measures' column"]
    tasks: Annotated[int, "tasks with a value in both rounds (0 in subagent context: left out)"]
    estimate: Annotated[float | None, "geometric mean over tasks of the second round's value over the first's"]
    low: Annotated[float | None, "its 95 % interval, tasks resampled"]
    high: Annotated[float | None, "the interval's upper end"]
    spread: Annotated[float | None, "standard deviation of the tasks' log drift; its variance is twice one trial's "
                                    "run-to-run noise variance"]  # fmt: skip
    flips: Annotated[int, "tasks solved in one round and not in the other"]
    flip_of: Annotated[int, "tasks with an outcome in both rounds (an ungraded time-out or cap hit: not solved)"]


def both_rounds(first: Study, second: Study, variant: str, value: Callable[[Row], Any],
                positive: bool = True) -> tuple[list, list]:  # fmt: skip
    """A variant's values in each round, for the tasks with one in both."""
    a, b = [], []
    for task in sorted(set(first.task_names(variant)) & set(second.task_names(variant))):
        x, y = (task_average(s.every_trial(task, variant), value, positive=positive)[0] for s in (first, second))
        if x is not None and y is not None:
            a.append(x)
            b.append(y)
    return a, b


def drift_logs(first: Study, second: Study, variant: str, measure: str) -> list[float]:
    a, b = both_rounds(first, second, variant, column(measure))
    return [math.log(y / x) for x, y in zip(a, b, strict=True)]


def drift_rows(first: Study, second: Study) -> list[DriftRow]:
    rows = []
    for v in sorted(set(first.variants) & set(second.variants)):
        solved_a, solved_b = both_rounds(first, second, v, solved, positive=False)
        flips = sum(x != y for x, y in zip(solved_a, solved_b, strict=True))
        for m in MEASURES if v != B else (FRONTIER, "compute_pflop"):
            logs = drift_logs(first, second, v, m)
            row = DriftRow(variant=v, measure=m, tasks=len(logs), estimate=None, low=None, high=None, spread=None,
                           flips=flips, flip_of=len(solved_a))  # fmt: skip
            if logs:
                b = stats.ratio_interval(logs, f"drift|{v}|{m}")
                row.estimate, row.low, row.high = stats.geometric_mean_ratio(logs), b.low, b.high
                row.spread = math.sqrt(variance(logs)) if len(logs) > 1 else None
            rows.append(row)
    return rows


@dataclass
class SplitRow:
    """noise-split.tsv: a comparison's spread over the calibration tasks, split."""

    comparison: Annotated[str, "first-named variant vs the second"]
    measure: Annotated[str, "the measures' column"]
    tasks: Annotated[int, "calibration tasks with a value in both variants in both rounds"]
    spread_between: Annotated[float | None, "SD of the tasks' log ratios between the variants, both rounds pooled"]
    spread_noise: Annotated[float | None, "the part of it run-to-run noise explains: both variants' noise"]
    spread_effect: Annotated[float | None, "the rest: the effect differing from task to task (0 if noise is larger)"]
    noise_share: Annotated[float | None, "run-to-run noise's share of the variance between the variants (at most 1)"]


def only(study: Study, tasks: list[str]) -> Study:
    """The study with these tasks' trials alone."""
    return Study([r for r in study.rows if r["task"] in tasks], tasks=study.tasks)


def split_rows(first: Study, second: Study) -> list[SplitRow]:
    rows = []
    for pair, m in [x for x in NINE + [(c, "compute_pflop") for c in COMPARISONS]
                    if ran(first, x[0]) and ran(second, x[0])]:  # fmt: skip
        both = sorted(set(paired(first, pair, column(m), positive=True).tasks)
                      & set(paired(second, pair, column(m), positive=True).tasks))  # fmt: skip
        ratios = [logs_of(paired(s, pair, column(m), positive=True, keep=lambda r, both=both: r["task"] in both))
                  for s in (first, second)]  # fmt: skip
        drifts = [drift_logs(only(first, both), only(second, both), v, m) for v in pair]
        row = SplitRow(comparison=name(pair), measure=m, tasks=len(both), spread_between=None, spread_noise=None,
                       spread_effect=None, noise_share=None)  # fmt: skip
        if len(both) > 1 and all(len(d) > 1 for d in drifts):
            between = (variance(ratios[0]) + variance(ratios[1])) / 2
            noise = (variance(drifts[0]) + variance(drifts[1])) / 2
            row.spread_between, row.spread_noise = math.sqrt(between), math.sqrt(noise)
            row.spread_effect = math.sqrt(max(0.0, between - noise))
            row.noise_share = min(1.0, noise / between) if between else None
        rows.append(row)
    return rows


@dataclass
class DetectableRow:
    """detectable.tsv: the smallest change a test finds, 80 % power, two-sided."""

    source: Annotated[str, f"where the spread comes from: '{PLANNING}' or the '{CALIBRATION}'"]
    comparison: Annotated[str, "the comparison it is for; empty for a planning value"]
    measure: Annotated[str, "the measures' column; empty for a planning value"]
    repetitions: Annotated[int, "how many trials of each variant a task's ratio averages: 1, or as many as the study "
                                "has repetitions"]  # fmt: skip
    spread: Annotated[float, "standard deviation of the tasks' log ratios; with several repetitions, from "
                             "noise-split.tsv: √(spread_effect² + spread_noise² / repetitions)"]  # fmt: skip
    tasks: Annotated[int, "tasks the test is over: 91 (the main tasks), or the comparison's own in the study"]
    alpha_name: Annotated[str, "'uncorrected', or 'Holm's first step' over the nine tests that ran"]
    alpha: Annotated[float, "the test's two-sided level"]
    decrease: Annotated[float, "the smallest decrease of the geometric-mean ratio it finds, as a share"]
    increase: Annotated[float, "the smallest increase"]


def averaged_spread(s: SplitRow, repetitions: int) -> float | None:
    """The spread of a comparison's log ratios once each task averages this many trials per variant."""
    if repetitions == 1 or s.spread_effect is None or s.spread_noise is None:
        return s.spread_between
    return math.sqrt(s.spread_effect**2 + s.spread_noise**2 / repetitions)


def detectable_rows(study: Study | None, split: list[SplitRow]) -> list[DetectableRow]:
    """study: the main study, for how many repetitions it has, how many tests ran and each comparison's own number of
    tasks."""
    tests = [x for x in NINE if study is None or ran(study, x[0])]
    alphas = [("uncorrected", 0.05), ("Holm's first step", 0.05 / max(len(tests), 1))]
    own = {}
    repetitions = [1]
    if study is not None:
        own = {(name(pair), m): len(paired(study, pair, column(m), positive=True).tasks) for pair, m in tests}
        repetitions = sorted({1, len(study.repetitions)})
    found: list[tuple[str, str, str, int, float, list[int]]] = [(PLANNING, "", "", 1, s, [MAIN_TASKS])
                                                                for s in (0.4, 0.6, 0.8)]  # fmt: skip
    for s in split:
        n = own.get((s.comparison, s.measure))
        for times in repetitions:
            spread = averaged_spread(s, times)
            if spread is not None:
                found.append((CALIBRATION, s.comparison, s.measure, times, spread,
                              [MAIN_TASKS] + ([n] if n and n != MAIN_TASKS else [])))  # fmt: skip
    rows = []
    for source, comparison, measure, times, spread, ns in found:
        for n in ns:
            for alpha_name, alpha in alphas:
                if n > 1:
                    dec, inc = stats.detectable(spread, n, alpha, POWER)
                    rows.append(DetectableRow(source=source, comparison=comparison, measure=measure, repetitions=times,
                                              spread=spread, tasks=n, alpha_name=alpha_name, alpha=alpha,
                                              decrease=dec, increase=inc))  # fmt: skip
    return rows
