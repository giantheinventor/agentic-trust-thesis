"""The comparisons of two variants, task by task (analysis-plan.md, "Tests" and "Other measures").

- **A task's value** in a variant is the average of its trials, one per repetition (the plan's dated note "averages
  over the repetitions"): the geometric mean for a ratio, the ordinary mean for a sum or a share. An unrunnable trial
  (an infrastructure failure whose retries ran out) and one with an unknown value have no part in it; for a ratio nor
  has one with a value of 0, which in subagent context processed means no handover.
- **A comparison** pairs the two variants' values of a measure task by task. A task leaves it, counted with why, if
  either variant has no trial left for its value.
- **The estimate** is the geometric mean of the tasks' ratios (first-named variant over the second), with its 95 %
  paired bootstrap interval; for the nine tests also the sign-flip p value, Wilcoxon's as the robustness check, and
  both corrected with Holm's method over the tests whose two variants ran.
- **"Indistinguishable from run-to-run noise"** (the plan's dated note of 2026-12-05): a test whose Holm-adjusted p is
  0.05 or more, or any other result whose interval holds a ratio of 1 (a difference of 0).
- **The quality rule:** the paired difference in the share of solved tasks, with its interval and one of five
  labels, for the five comparisons and each P variant against B, over all tasks and over the subgroups; frontier
  context processed beside it.
- **The sensitivity checks** repeat the nine tests without some trials; the side analysis keeps only trials in which
  the protocol held. A task leaves only if a variant has no trial of it left. The repository bootstrap resamples whole
  repositories instead of tasks.
"""

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any

from analysis import stats
from analysis.load import QWEN_RELEASE, Row, Study, by_task, counts, solved
from bundle.variant_configs import COMPARISONS as PRIMARY
from bundle.variant_configs import BASELINE_VARIANT, VARIANTS
from run.stop_reason import CAP_HIT, TIME_OUT

B = BASELINE_VARIANT  # the baseline variant, as variant_configs.py names it
COMPARISONS = [(variant, reference) for variant, reference, _ in PRIMARY]  # the five, as variant_configs.py has them
VERSUS_B = [(v, B) for v in VARIANTS if v != B and (v, B) not in COMPARISONS]  # the quality rule's other pairs
FRONTIER, SUBAGENT = "frontier_total", "subagent_total"
NINE = [(c, FRONTIER) for c in COMPARISONS] + [(c, SUBAGENT) for c in COMPARISONS[1:]]

NOISE = "indistinguishable from run-to-run noise"
QUALITY_COST, NO_LOSS, NOT_RULED_OUT = ("a quality cost", "no quality loss larger than 10 points",
                                        "a quality loss of 10 points is not ruled out")  # fmt: skip
# The same two where the interval also excludes 0: fewer tasks are solved, and the label has to say so.
SMALLER_LOSS, LOSS_OPEN = ("a quality loss, but smaller than 10 points",
                           "a quality loss, possibly larger than 10 points")  # fmt: skip
MARGIN = -10.0  # points: the quality rule's line

MAIN, WITHOUT_LIMITS, WITHOUT_RETRIES, PROTOCOL_HELD, REPOSITORIES = (
    "main", "without tasks with a time-out or cap hit", "without retried tasks",
    "side analysis: subagent wrote at least half, no shell-write violation", "repository bootstrap")  # fmt: skip
REASONS = ("no trial", "unrunnable", "unknown", "zero", "no subagent context")  # the order left_out_why lists them
ALL_TASKS = "all tasks"

Keep = Callable[[Row], bool | None]  # whether the trial stays in


def name(pair: tuple[str, str]) -> str:
    return f"{pair[0].upper()} vs {pair[1].upper()}"


def ran(study: Study, pair: tuple[str, str]) -> bool:
    return all(v in study.variants for v in pair)


@dataclass
class Paired:
    """A comparison's tasks with both variants' values, in task order, and the tasks that left."""

    tasks: list[str] = field(default_factory=list)
    a: list[Any] = field(default_factory=list)  # each task's average: a number, or one per place of value()'s tuple
    b: list[Any] = field(default_factory=list)
    left: dict[str, Counter[str]] = field(default_factory=dict)  # variant -> why -> tasks
    removed: int = 0  # tasks the check (keep) left without a trial in a variant
    left_tasks: set[str] = field(default_factory=set)

    @property
    def left_out(self) -> int:
        return len(self.left_tasks)

    @property
    def why(self) -> str:
        parts = [f"{v}: " + ", ".join(f"{c[r]} {r}" for r in REASONS if c[r]) for v, c in self.left.items() if c]
        return "; ".join(parts)


def task_average(trials: list[Row], value: Callable[[Row], Any], *, positive: bool,
                 zero: str = "zero") -> tuple[Any, str]:  # fmt: skip
    """One task's value in one variant, averaged over its trials, or None and why it has none. positive: a ratio's
    value, so the geometric mean, which a trial of 0 leaves (as `zero`); otherwise the ordinary mean."""
    if not trials:
        return None, "no trial"
    counted = [r for r in trials if counts(r)]
    if not counted:
        return None, "unrunnable"
    known = [x for x in map(value, counted) if x is not None]
    if not known:
        return None, "unknown"
    if not positive:
        return stats.average(known), ""
    above = [x for x in known if x > 0]
    return (stats.geometric_mean(above), "") if above else (None, zero)


def task_values(study: Study, variant: str, value: Callable[[Row], Any], *, positive: bool) -> dict[str, Any]:
    """Each of the variant's tasks with its value, as a comparison takes it (task_average()); a task without one is not
    in it. For what describes one variant by its tasks' values: the levels (overview.py) and the plot's points."""
    found = {}
    for task in study.task_names(variant):
        x, _ = task_average(study.every_trial(task, variant), value, positive=positive)
        if x is not None:
            found[task] = x
    return found


def paired(study: Study, pair: tuple[str, str], value: Callable[[Row], Any], *, positive: bool,
           keep: Keep | None = None, zero: str = "zero") -> Paired:  # fmt: skip
    """The tasks both variants have a value for, each with its average over the trials that keep leaves in."""
    p = Paired(left={v: Counter() for v in pair})
    for task in study.task_names(*pair):
        every = [study.every_trial(task, v) for v in pair]
        kept = [rows if keep is None else [r for r in rows if keep(r)] for rows in every]
        if any(rows and not left for rows, left in zip(every, kept, strict=True)):
            p.removed += 1
            continue
        values = []
        for v, rows in zip(pair, kept, strict=True):
            x, why = task_average(rows, value, positive=positive, zero=zero)
            if why:
                p.left[v][why] += 1
                p.left_tasks.add(task)
            values.append(x)
        if task not in p.left_tasks:
            p.tasks.append(task)
            p.a.append(values[0])
            p.b.append(values[1])
    return p


def task_parts[N: (int, float)](trials: list[Row], part: Callable[[Row], tuple[N, int] | None]) -> list[tuple[N, int]]:
    """Per task, what its trials add to a share or mean over all trials: the sum and the count (for a share, how many
    times it holds, and of how many). part gives one trial's two numbers, or None for a trial that isn't in it; a task
    without a trial in it leaves. stats.pooled_interval() draws these, so tasks and not trials."""
    found = []
    for rows in by_task(trials).values():
        known = [x for x in map(part, rows) if x is not None]
        if known:
            found.append((sum(x for x, _ in known), sum(n for _, n in known)))
    return found


def per_trial[N: (int, float)](value: Callable[[Row], N | None]) -> Callable[[Row], tuple[N, int] | None]:
    """A part of task_parts() that counts each trial with a value once: a flag's share, a number's mean."""

    def part(trial: Row) -> tuple[N, int] | None:
        x = value(trial)
        return None if x is None else (x, 1)

    return part


def column(c: str) -> Callable[[Row], Any]:
    return lambda r: r.get(c)


@dataclass
class RatioRow:
    """One comparison of one measure as a ratio: tests.tsv, ratios.tsv, subgroups.tsv."""

    check: Annotated[str, "main, or the sensitivity check, side analysis, robustness line or subgroup it belongs to"]
    comparison: Annotated[str, "first-named variant vs the second: the ratio is the first over the second"]
    measure: Annotated[str, "the measures' column (trials.tsv), or the statistic"]
    tasks: Annotated[int, "tasks in the comparison: a value in both variants, each the average of its trials over the "
                          "repetitions (the geometric mean; for totals and per resolved task the ordinary mean)"]
    left_out: Annotated[int, "tasks that left it, without a trial for their value in a variant: no trial, unrunnable, "
                             "unknown, or 0 where a ratio needs more"]  # fmt: skip
    left_out_why: Annotated[str, "per variant, how many tasks left and why ('no subagent context': no handover)"]
    removed: Annotated[int, "tasks the check left without a trial in one of the variants (it takes out trials: those "
                            "with a time-out or cap hit, a retry, the protocol not held; repetitions.tsv counts "
                            "them), or tasks outside the subgroup"] = 0  # fmt: skip
    estimate: Annotated[float | None, "the geometric mean of the tasks' ratios (or the statistic named in measure)"] = (
        None)  # fmt: skip
    low: Annotated[float | None, "its 95 % interval: paired bootstrap, tasks resampled 10,000 times"] = None
    high: Annotated[float | None, "the interval's upper end"] = None
    p: Annotated[float | None, "the nine tests: two-sided sign-flip p value on the log ratios; else empty"] = None
    p_holm: Annotated[float | None, "p, Holm-adjusted over the nine tests whose variants ran (within this check)"] = (
        None)  # fmt: skip
    p_wilcoxon: Annotated[float | None, "Wilcoxon's signed-rank p value, exact: the robustness check"] = None
    p_wilcoxon_holm: Annotated[float | None, "p_wilcoxon, Holm-adjusted the same way"] = None
    noise: Annotated[str, f"'{NOISE}': a test's p_holm ≥ 0.05, else an interval that holds 1"] = ""


def logs_of(p: Paired) -> list[float]:
    return [math.log(x / y) for x, y in zip(p.a, p.b, strict=True)]


def repo_groups(study: Study, tasks: list[str]) -> list[list[int]]:
    by: dict[str, list[int]] = {}
    for i, t in enumerate(tasks):
        by.setdefault(study.tasks[t].repo or t, []).append(i)
    return list(by.values())


def ratio_row(study: Study, pair: tuple[str, str], measure: str, check: str = MAIN, keep: Keep | None = None,
              test: bool = True, repositories: bool = False,
              weights: dict[str, float] | None = None) -> RatioRow:  # fmt: skip
    """weights: each task's, for the one weighted result (secondary.py, solved in both); else every task counts the
    same."""
    p = paired(study, pair, column(measure), positive=True, keep=keep,
               zero="no subagent context" if measure == SUBAGENT else "zero")  # fmt: skip
    logs = logs_of(p)
    label = f"{check}|{name(pair)}|{measure}"
    row = RatioRow(check=check, comparison=name(pair), measure=measure, tasks=len(p.tasks), left_out=p.left_out,
                   left_out_why=p.why, removed=p.removed)  # fmt: skip
    if logs:
        w = None if weights is None else [weights[t] for t in p.tasks]
        b = stats.ratio_interval(logs, label, repo_groups(study, p.tasks) if repositories else None, w)
        row.estimate, row.low, row.high = stats.geometric_mean_ratio(logs, w), b.low, b.high
    if test and logs:
        row.p = stats.sign_flip_p(logs, label)
        row.p_wilcoxon = stats.wilcoxon_p(logs)
    if not test:
        row.noise = NOISE if holds(row.low, row.high, 1.0) else ""
    return row


def holds(low: float | None, high: float | None, null: float) -> bool:
    """The interval holds the value of no difference (or there is no interval)."""
    return low is None or high is None or low <= null <= high


def nine_tests(study: Study, check: str = MAIN, keep: Keep | None = None) -> list[RatioRow]:
    """The nine tests whose two variants ran, Holm-corrected together. Which tests are in the family depends only on
    which variants ran (the plan: "the results never decide that"), so a test without a p value (no task left) stays
    in it, as a p of 1."""
    rows = [ratio_row(study, pair, m, check, keep) for pair, m in NINE if ran(study, pair)]
    for p_name, adjusted in (("p", "p_holm"), ("p_wilcoxon", "p_wilcoxon_holm")):
        ps = {i: getattr(r, p_name) for i, r in enumerate(rows)}
        for i, q in stats.holm({i: 1.0 if p is None else p for i, p in ps.items()}).items():
            setattr(rows[i], adjusted, None if ps[i] is None else q)
    for r in rows:
        r.noise = NOISE if r.p_holm is None or r.p_holm >= 0.05 else ""
    return rows


def repository_lines(study: Study) -> list[RatioRow]:
    """The robustness line: the nine estimates with intervals from resampling whole repositories."""
    return [ratio_row(study, pair, m, REPOSITORIES, test=False, repositories=True) for pair, m in NINE
            if ran(study, pair)]  # fmt: skip


# ------------------------------------------------------------------------------------------- sensitivity checks


def without_limits(trial: Row) -> bool:
    """Trials with a time-out or cap hit leave (analysis-plan.md, "Tests")."""
    return trial["stop_reason"] not in (TIME_OUT, CAP_HIT)


def without_retries(study: Study) -> Keep:
    """Trials that needed more than one attempt leave."""
    return lambda trial: (study.attempts_of(trial) or 1) == 1


def protocol_held(trial: Row) -> bool:
    """The side analysis: B's trials, and P trials in which the subagent wrote at least half the final code change
    and the frontier agent made no shell-write violation (analysis-plan.md, "Intention-to-treat")."""
    share = trial.get("subagent_share")
    return trial["variant"] == B or (share is not None and share >= 0.5 and trial.get("shell_write_violations") == 0)


def checks(study: Study) -> list[tuple[str, Keep]]:
    """The sensitivity checks and the side analysis, each with the trials it keeps; without attempts.tsv, not the one
    on retries."""
    return [(WITHOUT_LIMITS, without_limits),
            *([(WITHOUT_RETRIES, without_retries(study))] if study.attempts is not None else []),
            (PROTOCOL_HELD, protocol_held)]  # fmt: skip


def subgroups(study: Study) -> list[tuple[str, Callable[[str], bool]]]:
    """The tasks reported apart (analysis-plan.md, "Other measures" and "Contamination"): by interface, in three groups
    (spec, criteria, none) and in two (spec or criteria, the 31 main tasks of the contract tables, against none; your
    choice, 2026-12-06: both), and the tasks newer than Qwen's release and older ones."""
    return [
        *((f"interface: {kind}", lambda t, kind=kind: study.tasks[t].interface == kind)
          for kind in ("spec", "criteria")),
        ("interface: spec or criteria", lambda t: study.tasks[t].names_or_criteria),
        ("interface: none", lambda t: study.tasks[t].interface == "none"),
        (f"created after Qwen's release ({QWEN_RELEASE})", lambda t: study.tasks[t].newer_than_qwen),
        ("created before", lambda t: not study.tasks[t].newer_than_qwen),
    ]  # fmt: skip


# ---------------------------------------------------------------------------------------------- the quality rule


@dataclass
class QualityRow:
    """The quality rule for one pair of variants, over all tasks or a subgroup: quality.tsv."""

    subset: Annotated[str, f"'{ALL_TASKS}', or a subgroup reported apart (by interface, by age)"]
    comparison: Annotated[str, "first-named variant vs the second: the five comparisons, then each P variant vs B"]
    tasks: Annotated[int, "tasks with an outcome in both"]
    left_out: Annotated[int, "tasks that left, without an outcome in a variant: no trial, unrunnable, or not graded"]
    left_out_why: Annotated[str, "per variant, how many and why"]
    solved_a: Annotated[float | None, "the first-named variant's share of solved trials, averaged over those "
                                      "tasks (an ungraded time-out or cap hit counts as not solved)"] = None
    solved_b: Annotated[float | None, "the same, the second"] = None
    difference_points: Annotated[float | None, "solved_a - solved_b, in percentage points: the paired difference"] = (
        None)  # fmt: skip
    low: Annotated[float | None, "its 95 % interval, paired bootstrap"] = None
    high: Annotated[float | None, "the interval's upper end"] = None
    label: Annotated[str, f"'{QUALITY_COST}' (all of it below -10), '{NO_LOSS}' (all above), or "
                          f"'{NOT_RULED_OUT}'; if all of it is below 0, the last two read '{SMALLER_LOSS}' and "
                          f"'{LOSS_OPEN}'"] = ""  # fmt: skip
    noise: Annotated[str, f"'{NOISE}': the interval holds a difference of 0"] = ""
    frontier_estimate: Annotated[float | None, "frontier context processed, the same pair and tasks: the "
                                               "geometric-mean ratio"] = None  # fmt: skip
    frontier_low: Annotated[float | None, "its 95 % interval"] = None
    frontier_high: Annotated[float | None, "the interval's upper end"] = None
    frontier_p_holm: Annotated[float | None, "for the five comparisons over all tasks, the test's Holm-adjusted p"] = (
        None)  # fmt: skip
    frontier_noise: Annotated[str, f"'{NOISE}' if the frontier result can't be told from no difference"] = ""


def quality_label(low: float | None, high: float | None) -> str:
    if low is None or high is None:
        return ""
    if high < MARGIN:
        return QUALITY_COST
    if high < 0:  # the interval excludes "no difference": a loss, whatever its size
        return SMALLER_LOSS if low > MARGIN else LOSS_OPEN
    return NO_LOSS if low > MARGIN else NOT_RULED_OUT


def share_difference(a: list[float], b: list[float], label: str) -> tuple[float, stats.Bootstrap]:
    """The paired difference of two shares (each task's share of solved trials), in points, and its bootstrap
    interval."""
    d = [100 * (x - y) for x, y in zip(a, b, strict=True)]
    return sum(d) / len(d), stats.mean_interval(d, label)


def quality_row(study: Study, pair: tuple[str, str], tests: list[RatioRow], subset: str = ALL_TASKS,
                within: Callable[[str], bool] | None = None) -> QualityRow:  # fmt: skip
    keep = None if within is None else (lambda trial: within(trial["task"]))
    p = paired(study, pair, solved, positive=False, keep=keep)
    q = QualityRow(subset=subset, comparison=name(pair), tasks=len(p.tasks), left_out=p.left_out, left_out_why=p.why)
    if p.tasks:
        q.solved_a, q.solved_b = sum(p.a) / len(p.a), sum(p.b) / len(p.b)
        q.difference_points, b = share_difference(p.a, p.b, f"quality|{subset}|{name(pair)}")
        q.low, q.high, q.label = b.low, b.high, quality_label(b.low, b.high)
        q.noise = NOISE if holds(b.low, b.high, 0.0) else ""
    f = next((t for t in tests if t.comparison == name(pair) and t.measure == FRONTIER), None)
    if f is None or within is not None:
        f = ratio_row(study, pair, FRONTIER, subset, keep, test=False)
    q.frontier_estimate, q.frontier_low, q.frontier_high, q.frontier_p_holm, q.frontier_noise = (
        f.estimate, f.low, f.high, f.p_holm, f.noise)  # fmt: skip
    return q


def quality_rows(study: Study, tests: list[RatioRow]) -> list[QualityRow]:
    """Over all tasks, then over each subgroup (the tasks newer than Qwen's release: memorization favours B)."""
    pairs = [c for c in COMPARISONS + VERSUS_B if ran(study, c)]
    rows = [quality_row(study, pair, tests) for pair in pairs]
    return rows + [quality_row(study, pair, tests, subset, within) for subset, within in subgroups(study)
                   for pair in pairs]  # fmt: skip
