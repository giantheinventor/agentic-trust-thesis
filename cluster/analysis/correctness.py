"""Changed returns by correctness: whether the main agent changes a wrong return more often than a correct one, and
more of it. Added on 2026-12-29, after the main results were known, at the advisor's request: it describes the trials
and decides nothing, so it has no test, no noise label and no verdict.

- **The returns:** each trial's first correct return and its wrong last return, those trust.tsv counts (first_correct()
  and wrong_last()): the cell known, and for a correct return no time-out or cap hit before the main agent reacted to
  it, for a wrong last return none that ended the trial. A trial can have both.
- **Any change:** the return wasn't kept: the main agent changed lines of it, or sent it back and the next implement
  handover did.
- **A large change:** the main agent itself changed at least half of the return's lines (reactions.half_changed(), the
  rule of reactions.tsv's at_least_half). A return that was only sent back has no line the main agent changed, and one
  without a line of code has none to change: neither is a large change. Both stay in the share, which is over all the
  returns of their kind.
- **Pooled:** the share changed among the wrong returns minus the share among the correct ones, over all trials, per P
  variant and for all of them together. The interval draws tasks, each with all its trials. A task gives more of one
  kind than of the other (an easy one mostly correct returns), so this difference mixes what the main agent does with
  a wrong return and what it does on a hard task.
- **Within a task,** all P variants together: a task's difference in a variant is the same subtraction over its own
  returns there, if it has both kinds in that variant. Its differences are averaged over those variants first, then
  the tasks, each weighing the same, and the interval draws tasks. A task's share can rest on a single wrong return,
  and is then 0 or 100 %: the table says how many tasks do, and how much of the difference they make.
"""

from dataclasses import dataclass
from statistics import mean
from typing import Annotated

from analysis import stats
from analysis.compare import B, per_trial, task_parts
from analysis.load import Row, Study, by_task
from analysis.reactions import ALL_VARIANTS, KINDS, first_correct_row, half_changed
from analysis.trust import CORRECT, WRONG

ANY, LARGE = "any", "large"  # the size of a change
ADDED = ("Added on 2026-12-29, after the main results were known, at the advisor's request: description, without a "
         "verdict")  # fmt: skip

Parts = dict[str, tuple[int, int]]  # task -> how many of its returns were changed, and of how many


def return_row(study: Study, trial: Row, kind: str) -> Row:
    """The trial's first correct or its last return, its row of returns.tsv."""
    row = first_correct_row(study, trial) if kind == CORRECT else next(
        (x for x in study.returns_of(trial) if x["last"]), None)  # fmt: skip
    if row is None:
        raise ValueError(f"no row of returns.tsv for the {kind} of {trial['trial']}, repetition {trial['repetition']}")
    return row


def changed_parts(study: Study, trials: list[Row], kind: str, size: str) -> Parts:
    """Per task with such a return in these trials, how many of them the main agent changed that much."""
    _, has, keeps = KINDS[kind]

    def changed(r: Row) -> bool | None:
        if not has(r):
            return None
        return not keeps(r) if size == ANY else half_changed(return_row(study, r, kind))

    parts = {t: task_parts(rows, per_trial(changed)) for t, rows in by_task(trials).items()}
    return {t: p[0] for t, p in parts.items() if p}


# ------------------------------------------------------------------------------------------- pooled over the trials


@dataclass
class ChangedRow:
    """changed-by-correctness.tsv: one P variant, or all of them."""

    variant: Annotated[str, f"the P variant, or '{ALL_VARIANTS}' (every P variant that ran, together)"]
    correct: Annotated[int, f"trials of all repetitions with a {CORRECT} that trust.tsv counts"]
    correct_changed: Annotated[int, "of those, any change: the return wasn't kept (the main agent changed lines of it, "
                                    "or the next implement handover did)"]  # fmt: skip
    correct_large: Annotated[int, "of those, a large change: the main agent itself changed at least half of the "
                                  "return's lines"]  # fmt: skip
    wrong: Annotated[int, f"trials with a {WRONG} that trust.tsv counts"]
    wrong_changed: Annotated[int, "of those, any change"]
    wrong_large: Annotated[int, "of those, a large change"]
    correct_changed_share: Annotated[float | None, "correct_changed / correct"]
    correct_large_share: Annotated[float | None, "correct_large / correct"]
    wrong_changed_share: Annotated[float | None, "wrong_changed / wrong"]
    wrong_large_share: Annotated[float | None, "wrong_large / wrong"]
    tasks: Annotated[int, "tasks with a return of either kind: what the intervals draw"]
    changed_points: Annotated[float | None, "any change: wrong_changed_share - correct_changed_share, in percentage "
                                            "points"]  # fmt: skip
    changed_low: Annotated[float | None, "its 95 % interval: tasks resampled, each with all its trials"]
    changed_high: Annotated[float | None, "the interval's upper end"]
    large_points: Annotated[float | None, "a large change: wrong_large_share - correct_large_share, in percentage "
                                          "points"]  # fmt: skip
    large_low: Annotated[float | None, "its 95 % interval, likewise"]
    large_high: Annotated[float | None, "the interval's upper end"]


def pooled_difference(correct: Parts, wrong: Parts, label: str) -> tuple[float | None, stats.Bootstrap]:
    """The share of the wrong returns that was changed minus the share of the correct ones, in percentage points, with
    its interval: tasks drawn, each with all its returns of both kinds."""
    tasks = sorted(set(correct) | set(wrong))

    def points(idx: list[int]) -> float | None:
        c, w = (stats.pooled([parts[tasks[i]] for i in idx if tasks[i] in parts]) for parts in (correct, wrong))
        return None if c is None or w is None else 100 * (w - c)

    estimate = points(list(range(len(tasks))))
    if estimate is None:
        return None, stats.Bootstrap(None, None, 0)
    return estimate, stats.bootstrap(len(tasks), points, label)


def changed_row(study: Study, variant: str, trials: list[Row]) -> ChangedRow:
    correct, wrong = ({size: changed_parts(study, trials, kind, size) for size in (ANY, LARGE)}
                      for kind in (CORRECT, WRONG))  # fmt: skip
    (any_points, any_b), (large_points, large_b) = (
        pooled_difference(correct[size], wrong[size], f"changed by correctness|pooled|{variant}|{size}")
        for size in (ANY, LARGE))  # fmt: skip

    def count(parts: Parts) -> int:
        return sum(x for x, _ in parts.values())

    return ChangedRow(
        variant=variant, correct=sum(n for _, n in correct[ANY].values()), correct_changed=count(correct[ANY]),
        correct_large=count(correct[LARGE]), wrong=sum(n for _, n in wrong[ANY].values()),
        wrong_changed=count(wrong[ANY]), wrong_large=count(wrong[LARGE]),
        correct_changed_share=stats.pooled(list(correct[ANY].values())),
        correct_large_share=stats.pooled(list(correct[LARGE].values())),
        wrong_changed_share=stats.pooled(list(wrong[ANY].values())),
        wrong_large_share=stats.pooled(list(wrong[LARGE].values())), tasks=len(set(correct[ANY]) | set(wrong[ANY])),
        changed_points=any_points, changed_low=any_b.low, changed_high=any_b.high,
        large_points=large_points, large_low=large_b.low, large_high=large_b.high,
    )  # fmt: skip


def changed_rows(study: Study) -> list[ChangedRow]:
    variants = [v for v in study.variants if v != B]
    if not variants:
        return []
    rows = [changed_row(study, v, study.trials_of(v)) for v in variants]
    return rows + [changed_row(study, ALL_VARIANTS, [r for v in variants for r in study.trials_of(v)])]


# ---------------------------------------------------------------------------------------------------- within a task


@dataclass
class WithinTaskRow:
    """changed-within-task.tsv: one size of change, every P variant together."""

    change: Annotated[str, f"'{ANY}' (the return wasn't kept) or '{LARGE}' (the main agent itself changed at least "
                           f"half of its lines), as in changed-by-correctness.tsv"]  # fmt: skip
    tasks: Annotated[int, "tasks with a correct and a wrong return in the same variant, in at least one: the ones "
                          "compared"]  # fmt: skip
    difference_points: Annotated[float | None, "the mean over those tasks, each weighing the same, of the share of the "
                                               "task's wrong returns that was changed minus the share of its correct "
                                               "ones, in percentage points; a task's value is itself the mean of its "
                                               "differences in the variants where it has both"]  # fmt: skip
    low: Annotated[float | None, "its 95 % interval: tasks resampled"]
    high: Annotated[float | None, "the interval's upper end"]
    single_wrong_tasks: Annotated[int, "of those tasks, the ones with one wrong return only, over the variants where "
                                       "the task has both kinds"]  # fmt: skip
    single_wrong_points: Annotated[float | None, "what these tasks contribute to difference_points: the sum of their "
                                                 "differences over the number of all tasks compared"]  # fmt: skip


def within_task_row(study: Study, variants: list[str], size: str) -> WithinTaskRow:
    differences: dict[str, list[float]] = {}  # task -> its difference in each variant where it has both kinds
    wrong_returns: dict[str, int] = {}  # task -> its wrong returns in those variants
    for v in variants:
        correct, wrong = (changed_parts(study, study.trials_of(v), kind, size) for kind in (CORRECT, WRONG))
        for t in sorted(set(correct) & set(wrong)):
            (c, of_correct), (w, of_wrong) = correct[t], wrong[t]
            differences.setdefault(t, []).append(100 * (w / of_wrong - c / of_correct))
            wrong_returns[t] = wrong_returns.get(t, 0) + of_wrong
    values = {t: mean(differences[t]) for t in sorted(differences)}
    single = [x for t, x in values.items() if wrong_returns[t] == 1]
    b = stats.mean_interval(list(values.values()), f"changed by correctness|within task|{ALL_VARIANTS}|{size}")
    return WithinTaskRow(change=size, tasks=len(values), difference_points=mean(values.values()) if values else None,
                         low=b.low, high=b.high, single_wrong_tasks=len(single),
                         single_wrong_points=sum(single) / len(values) if values else None)  # fmt: skip


def within_task_rows(study: Study) -> list[WithinTaskRow]:
    variants = [v for v in study.variants if v != B]
    return [within_task_row(study, variants, size) for size in (ANY, LARGE)] if variants else []
