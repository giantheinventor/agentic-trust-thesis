"""Each variant described (analysis-plan.md: "Everything else is descriptive, with intervals"), and the numbers to
report per variant. All of it is over the trials of all repetitions, not over the tasks' averages.

- describe.tsv: every number and flag of the measures' trials.tsv, per variant, over its trials that count: how
  many are known, the mean (a flag's share) with its 95 % interval from resampling tasks, each with all its trials,
  and the median.
- repetitions.tsv: how many trials each variant's results are over, per check, and how many each task has.
- counts.tsv: the trials, the unrunnable ones, the stop reasons (decisions.md, "Stop reasons and retries", Reporting),
  the trials whose code kept the hidden tests from being collected (ticket 32), the retried trials and what
  interrupted attempts used (attempts.tsv), trials without subagent context (they leave their task's average in the
  subagent comparisons), trials without an implement handover (they leave the contract tables), and the flags the
  measures raised.
"""

from collections import Counter
from dataclasses import dataclass
from statistics import mean, median
from typing import Annotated, Any

from analysis import stats
from analysis.compare import MAIN, B, checks, per_trial, task_parts
from analysis.load import Row, Study, by_task, column_types, solved
from measures.tables import TRIAL_ROWS
from run.stop_reason import CAP_HIT, FINISHED, INFRASTRUCTURE, TIME_OUT

NOT_DESCRIBED = {"reward"}  # resolved says it


@dataclass
class DescribeRow:
    variant: Annotated[str, "the variant"]
    column: Annotated[str, "the measures' column (trials.tsv; its meaning in the measures' columns.tsv)"]
    trials: Annotated[int, "the variant's trials that count (not unrunnable), of all repetitions"]
    known: Annotated[int, "of those, with a value"]
    mean: Annotated[float | None, "those trials' mean; for a flag, the share where it holds"]
    low: Annotated[float | None, "its 95 % interval: tasks resampled, each with all its trials"]
    high: Annotated[float | None, "the interval's upper end"]
    median: Annotated[float | None, "those trials' median"]


def described(trial: Row, c: str) -> float | None:
    """A trial's value of a column, as a number; an ungraded time-out or cap hit is not solved."""
    value: Any = solved(trial) if c == "resolved" else trial.get(c)
    return None if value is None else float(value)


def describe_rows(study: Study) -> list[DescribeRow]:
    kinds = column_types(*TRIAL_ROWS)
    numeric = [c for c, k in kinds.items() if k in (int, float, bool) and c not in NOT_DESCRIBED]
    rows = []
    for v in study.variants:
        trials = study.trials_of(v)
        for c in numeric:
            known = [x for x in (described(r, c) for r in trials) if x is not None]
            row = DescribeRow(variant=v, column=c, trials=len(trials), known=len(known), mean=None, low=None, high=None,
                              median=None)  # fmt: skip
            if known:
                parts = task_parts(trials, per_trial(lambda r, c=c: described(r, c)))
                b = stats.pooled_interval(parts, f"describe|{v}|{c}")
                row.mean, row.low, row.high, row.median = mean(known), b.low, b.high, median(known)
            rows.append(row)
    return rows


@dataclass
class RepetitionRow:
    """The trials behind one variant's results, for the main results and each check: repetitions.tsv."""

    check: Annotated[str, f"'{MAIN}', or the sensitivity check or side analysis, as in tests.tsv"]
    variant: Annotated[str, "the variant"]
    trials: Annotated[int, "its trials that count (not unrunnable) and that the check leaves in, of all repetitions"]
    removed: Annotated[int, "its trials the check takes out; their task stays if it has another trial"]
    tasks: Annotated[int, "tasks with a trial left"]
    per_task: Annotated[str, "how many of these trials a task has, and how many tasks have that many. One without a "
                             "value for a measure (no subagent context, say) leaves that measure's average"]


def per_task(trials: list[Row]) -> str:
    """ "5 on 90 tasks, 4 on 1 task": how many tasks have how many of these trials."""
    sizes = Counter(len(rows) for rows in by_task(trials).values())
    return ", ".join(f"{n} on {sizes[n]} task{'s' if sizes[n] > 1 else ''}" for n in sorted(sizes, reverse=True))


def repetition_rows(study: Study) -> list[RepetitionRow]:
    rows = []
    for check, keep in [(MAIN, lambda trial: True), *checks(study)]:
        for v in study.variants:
            every = study.trials_of(v)
            left = [r for r in every if keep(r)]
            rows.append(RepetitionRow(check=check, variant=v, trials=len(left), removed=len(every) - len(left),
                                      tasks=len(by_task(left)), per_task=per_task(left)))  # fmt: skip
    return rows


@dataclass
class CountRow:
    variant: Annotated[str, "the variant"]
    trials: Annotated[int, "its trials: one per task and repetition (the one that counts); every count is of trials"]
    unrunnable: Annotated[int, "infrastructure failures whose retries ran out: they have no part in a task's average"]
    finished: Annotated[int, "stop reason finished (own end or empty answer)"]
    time_out: Annotated[int, "stop reason time-out"]
    cap_hit: Annotated[int, "stop reason cap hit (step, output, disk or memory cap)"]
    stop_unknown: Annotated[int, "no stop reason recorded"]
    resolved: Annotated[int, "resolved"]
    not_graded: Annotated[int, "trials that count, without a grade (a time-out or cap hit among them counts as not "
                               "solved)"]  # fmt: skip
    collection_errors: Annotated[int, "unresolved because their code kept the hidden tests from being collected"]
    retried: Annotated[int | None, "trials that needed more than one attempt; empty without attempts.tsv"]
    interrupted_attempts: Annotated[int | None, "attempts that ended as infrastructure failures"]
    interrupted_seconds: Annotated[int | None, "their time"]
    interrupted_frontier_total: Annotated[int | None, "their frontier context processed (the relay's record)"]
    interrupted_subagent_total: Annotated[int | None, "their subagent context processed"]
    no_subagent_context: Annotated[int | None, "P variants: trials without subagent context (no handover); they "
                                               "leave their task's average in the subagent comparisons"]  # fmt: skip
    no_implement_handover: Annotated[int | None, "P variants: trials without an implement handover"]
    relay_disagrees: Annotated[int, "trials whose opencode.db disagrees with the relay's record (a time-out's last "
                                    "answer, say): kept, as decided"]  # fmt: skip
    flagged: Annotated[int, "trials with something the measures couldn't read (their flags column)"]


def count_rows(study: Study) -> list[CountRow]:
    rows = []
    for v in study.variants:
        every = [r for r in study.rows if r["variant"] == v]
        counted = study.trials_of(v)
        stops = [r["stop_reason"] or "" for r in counted]
        attempts = None if study.attempts is None else [a for a in study.attempts if a["variant"] == v]
        interrupted = None if attempts is None else [a for a in attempts if a["stop_reason"] == INFRASTRUCTURE]

        def interrupted_sum(c: str, interrupted=interrupted) -> int | None:
            return None if interrupted is None else sum(a.get(c) or 0 for a in interrupted)

        p = v != B
        rows.append(CountRow(
            variant=v, trials=len(every), unrunnable=len(every) - len(counted), finished=stops.count(FINISHED),
            time_out=stops.count(TIME_OUT), cap_hit=stops.count(CAP_HIT), stop_unknown=stops.count(""),
            resolved=sum(bool(r.get("resolved")) for r in counted),
            not_graded=sum(r.get("resolved") is None for r in counted),
            collection_errors=sum(bool(r.get("collection_error")) for r in counted),
            retried=None if attempts is None else len({(a["repetition"], a["task"]) for a in attempts
                                                              if a["attempt"] > 1}),
            interrupted_attempts=None if interrupted is None else len(interrupted),
            interrupted_seconds=interrupted_sum("seconds"),
            interrupted_frontier_total=interrupted_sum("frontier_total"),
            interrupted_subagent_total=interrupted_sum("subagent_total"),
            no_subagent_context=sum(r.get("subagent_total") == 0 for r in counted) if p else None,
            no_implement_handover=sum((r.get("implement_handovers") or 0) == 0 for r in counted) if p else None,
            relay_disagrees=sum(r.get("relay_agrees") is False for r in counted),
            flagged=sum(bool(r.get("flags")) for r in counted),
        ))  # fmt: skip
    return rows
