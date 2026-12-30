"""Each variant at a glance: its resolution rate and the level of each agent's tokens. overview.tsv is the table view
of the thesis's Table 5.1 (ticket main-runs/06).

- **A level** is one number for a variant's tokens that goes with the comparisons. Each task's value is taken as a
  comparison takes it (compare.task_values()): the geometric mean of its trials over the repetitions, without an
  unrunnable trial, one whose count is unknown and one with 0 tokens. The level is the geometric mean of the tasks'
  values. There is one for the main agent's tokens (frontier_total) in every variant and one for the subagents'
  (subagent_total) in every P variant; the two are never added (ADR 0006).
- **Two variants' levels divide to their comparison's estimate.** Over the same tasks, the ratio of two geometric
  means is the geometric mean of the tasks' ratios, which is the estimate of tests.tsv and quality.tsv. The ordinary
  means over trials don't (token-means.tsv): the largest tasks weigh most in them. They stay for the token kinds
  figure, whose kinds add up to an ordinary mean and not to a geometric one.
- **A comparison leaves out a task** if either variant has no value for it. Where only one of them has none, the
  other's level has a task the comparison lacks, and its estimate is not the levels' ratio. comparison_notes() names
  each such comparison and its tasks, for report.md.
- **The resolution rate** is over the variant's trials of all repetitions whose outcome is known, not over its tasks'
  shares. A time-out or cap hit that was never graded is not resolved, as everywhere (load.solved()); an unrunnable
  trial and a finished one without a grade have no part.
"""

from dataclasses import dataclass
from typing import Annotated

from analysis import stats
from analysis.compare import FRONTIER, NINE, SUBAGENT, VERSUS_B, B, column, name, task_values
from analysis.load import Study, solved

# the comparisons read beside the levels: the nine tests, and the main agent's tokens of the other P variants against B
COMPARED = NINE + [(pair, FRONTIER) for pair in VERSUS_B]


@dataclass
class Level:
    """One variant's level of one agent's tokens, with the tasks it is over."""

    values: dict[str, float]  # task -> its value in the variant, as a comparison takes it

    @property
    def tasks(self) -> set[str]:
        return set(self.values)

    @property
    def value(self) -> float | None:
        """The geometric mean of the tasks' values; None without a task."""
        return stats.geometric_mean(list(self.values.values())) if self.values else None


def levels(study: Study) -> dict[tuple[str, str], Level]:
    """(variant, measure) -> its level, for each agent's tokens in every variant that ran. B has no subagents."""
    return {(v, m): Level(task_values(study, v, column(m), positive=True))
            for v in study.variants for m in (FRONTIER, SUBAGENT) if (v, m) != (B, SUBAGENT)}  # fmt: skip


@dataclass
class OverviewRow:
    """overview.tsv: one variant."""

    variant: Annotated[str, "the variant"]
    trials: Annotated[int, "its trials of all repetitions whose outcome is known: not unrunnable, and graded or "
                           "stopped by a time-out or cap hit (never graded, such a trial is not resolved). "
                           "counts.tsv's trials also has the unrunnable ones and the others without a "
                           "grade"]  # fmt: skip
    resolved: Annotated[int, "of those, the trials that resolved their task (counts.tsv's resolved)"]
    resolution_rate: Annotated[float | None, "resolved / trials"]
    frontier_tasks: Annotated[int, "tasks in the main agent's level: with a trial that counts and has frontier_total "
                                   "above 0"]  # fmt: skip
    frontier_level: Annotated[float | None, "the main agent's level: the geometric mean over those tasks of each "
                                            "task's frontier_total, itself the geometric mean of its trials (the "
                                            "task's value in tests.tsv). Two variants' levels over the same tasks "
                                            "divide to their comparison's estimate"]  # fmt: skip
    subagent_tasks: Annotated[int | None, "P variants: tasks in the subagents' level. A trial without subagent "
                                          "context (no handover) has no part in its task's value, and a task with no "
                                          "other trial is not in the level"]  # fmt: skip
    subagent_level: Annotated[float | None, "P variants: the subagents' level, the same from subagent_total; never "
                                            "added to the main agent's (ADR 0006)"]  # fmt: skip


def overview_rows(study: Study, levels: dict[tuple[str, str], Level]) -> list[OverviewRow]:
    rows = []
    for v in study.variants:
        outcomes = [x for x in map(solved, study.trials_of(v)) if x is not None]
        frontier, subagent = levels[(v, FRONTIER)], levels.get((v, SUBAGENT))
        rows.append(OverviewRow(
            variant=v, trials=len(outcomes), resolved=sum(outcomes),
            resolution_rate=sum(outcomes) / len(outcomes) if outcomes else None,
            frontier_tasks=len(frontier.tasks), frontier_level=frontier.value,
            subagent_tasks=None if subagent is None else len(subagent.tasks),
            subagent_level=None if subagent is None else subagent.value))  # fmt: skip
    return rows


def comparison_notes(levels: dict[tuple[str, str], Level]) -> list[str]:
    """Whether two variants' levels divide to their comparison's estimate, for report.md. The first line says where
    they do; each one after it names a comparison that leaves out a task one of its levels has, and the task. No line
    without a comparison whose two variants ran."""
    compared = [(pair, measure) for pair, measure in COMPARED if all((v, measure) in levels for v in pair)]
    if not compared:
        return []
    uneven = []
    for pair, measure in compared:
        first, second = (levels[(v, measure)].tasks for v in pair)
        only = [(pair[0], sorted(first - second)), (pair[1], sorted(second - first))]
        if first != second:
            uneven.append(f"{name(pair)}, {measure}: " + "; ".join(
                f"only {v.upper()}'s level has {', '.join(tasks)}" for v, tasks in only if tasks))  # fmt: skip
    divide = ("Two variants' levels divide to their comparison's estimate (the nine tests, `tests.tsv`'s check main; "
              "against B, `quality.tsv`'s frontier_estimate over all tasks)")  # fmt: skip
    if not uneven:
        return [f"{divide}: every comparison is over the tasks of both its levels."]
    return [f"{divide} where the comparison is over the tasks of both its levels. These leave out a task that one of "
            f"their levels has, so their estimate is not the levels' ratio:", *uneven]  # fmt: skip
