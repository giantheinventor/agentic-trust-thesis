"""What the analysis reads (ticket 27): the measures' tables of one study (measures/README.md, "The tables"), the
task tables (tasks/README.md), and the study's attempts.tsv (run/README.md, "What is kept").

- trials.tsv gives one row per trial, read with the types the measures declare for its columns; handovers.tsv one row
  per `task` call. The other measures tables are sums of these and aren't needed.
- One trial per task and variant (analysis-plan.md, "Tests": the first one that counts, retries replacing
  infrastructure failures): run/ keeps exactly that one in trials/<task>__<variant>/, so a second one is an error.
- attempts.tsv says which trials were retried, and what interrupted attempts used.
"""

import sys
import types
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

from measures.handovers import HandoverMeasures
from measures.tables import TRIAL_ROWS
from parser.__main__ import read_table
from run.ledger import AttemptRow
from run.stop_reason import INFRASTRUCTURE

TASKS = Path(__file__).parent.parent / "tasks"
QWEN_RELEASE = "2026-04-15"  # analysis-plan.md, "Contamination": tasks created after it are reported apart

Row = dict[str, Any]


@dataclass
class Task:
    name: str
    role: str = "main"  # pilot, main or dropped (tasks/task-list.tsv)
    interface: str = "none"  # spec, criteria or none
    repo: str = ""
    created_at: str = ""

    @property
    def names_or_criteria(self) -> bool:
        """The task defines names (an interface spec) or acceptance criteria: the 31 main tasks of the contracts'
        subgroup (analysis-plan.md, "Contract tests")."""
        return self.interface in ("spec", "criteria")

    @property
    def newer_than_qwen(self) -> bool:
        return self.created_at[:10] > QWEN_RELEASE


@dataclass
class Study:
    """One trial per task and variant, with what the analysis needs to know about the tasks and attempts."""

    rows: list[Row]
    handovers: list[Row] = field(default_factory=list)
    tasks: dict[str, Task] = field(default_factory=dict)
    attempts: list[Row] | None = None  # attempts.tsv's rows; None: not given

    def __post_init__(self) -> None:
        self.trials: dict[tuple[str, str], Row] = {}
        twice = []
        for r in self.rows:
            key = (r["task"], r["variant"])
            if key in self.trials:
                twice.append(f"{key[0]} in {key[1]}: {self.trials[key]['trial']} and {r['trial']}")
            self.trials[key] = r
        if twice:
            raise ValueError("more than one trial of a task in a variant (the analysis takes one, the one that "
                             "counts):\n  " + "\n  ".join(twice))  # fmt: skip
        for r in self.rows:
            self.tasks.setdefault(r["task"], Task(r["task"]))
        self.by_trial: dict[str, list[Row]] = {}
        for h in self.handovers:
            self.by_trial.setdefault(h["trial"], []).append(h)

    @property
    def variants(self) -> list[str]:
        """The variants that ran: with at least one trial."""
        return sorted({v for _, v in self.trials})

    def task_names(self, *variants: str) -> list[str]:
        """The tasks with a trial in any of these variants."""
        return sorted({t for t, v in self.trials if v in variants})

    def trial(self, task: str, variant: str) -> Row | None:
        return self.trials.get((task, variant))

    def counted(self, task: str, variant: str) -> bool:
        """The variant has a trial of the task that counts: one that isn't an infrastructure failure. An
        infrastructure failure left in trials/ is one whose retries ran out: unrunnable, and the task leaves the
        variant's comparisons (decisions.md, "Stop reasons and retries")."""
        r = self.trial(task, variant)
        return r is not None and r["stop_reason"] != INFRASTRUCTURE

    def trials_of(self, variant: str) -> list[Row]:
        """The variant's trials that count, in task order."""
        return [self.trials[k] for k in sorted(self.trials) if k[1] == variant and self.counted(*k)]

    def attempts_of(self, task: str, variant: str) -> int | None:
        """How many attempts the trial took, from attempts.tsv; None without it."""
        if self.attempts is None:
            return None
        return max((a["attempt"] for a in self.attempts if a["task"] == task and a["variant"] == variant), default=1)


# ---------------------------------------------------------------------------------------------------- reading


def column_types(*row_classes: Any) -> dict[str, type]:
    """Each column's type as the dataclass declares it, without None: int, float, bool or str."""
    found: dict[str, type] = {}
    for cls in row_classes:
        hints = get_type_hints(cls)
        for f in fields(cls):
            t = hints[f.name]
            if get_origin(t) in (Union, types.UnionType):
                t = next(a for a in get_args(t) if a is not type(None))
            found[f.name] = t
    return found


def typed(row: dict[str, str], kinds: dict[str, type]) -> Row:
    """A table's row with its declared types: an empty cell is None (unknown), "True" and "False" are booleans."""
    out: Row = {}
    for column, text in row.items():
        kind = kinds.get(column, str)
        if kind is str:
            out[column] = text
        elif text == "":
            out[column] = None
        elif kind is bool:
            out[column] = text == "True"
        elif kind is int:
            out[column] = int(float(text))
        else:
            out[column] = float(text)
    return out


def read_typed(path: Path, row_classes: tuple[Any, ...]) -> list[Row]:
    kinds = column_types(*row_classes)
    rows = read_table(path)
    missing = [c for c in kinds if rows and c not in rows[0]]
    if missing:
        sys.exit(f"{path} lacks columns of this version of the measures ({', '.join(missing[:8])}"
                 f"{', …' if len(missing) > 8 else ''}): run python -m measures again")  # fmt: skip
    return [typed(r, kinds) for r in rows]


def read_tasks(folder: Path = TASKS) -> dict[str, Task]:
    listed = {r["task"]: r for r in read_table(folder / "task-list.tsv")}
    split = {r["task"]: r for r in read_table(folder / "swe-rebench-2026_03.tsv")}
    return {name: Task(name, r["role"], r["interface"], split[name]["repo"], split[name]["created_at"])
            for name, r in listed.items()}  # fmt: skip


def read_study(measures: list[Path], attempts: list[Path], tasks: Path = TASKS) -> Study:
    """The study from one or more measures output folders (python -m measures) and its attempts.tsv files."""
    rows = [r for m in measures for r in read_typed(m / "trials.tsv", tuple(TRIAL_ROWS))]
    handovers = [r for m in measures for r in read_typed(m / "handovers.tsv", (HandoverMeasures,))]
    known = read_tasks(tasks)
    unknown = sorted({r["task"] for r in rows} - set(known))
    if unknown:
        sys.exit(f"tasks not in {tasks / 'task-list.tsv'}: {', '.join(unknown)}")
    tried = [r for a in attempts for r in read_typed(a, (AttemptRow,))] if attempts else None
    return Study(rows, handovers, {t: known[t] for t in {r["task"] for r in rows}}, tried)
