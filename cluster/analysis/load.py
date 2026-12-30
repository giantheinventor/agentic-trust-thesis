"""What the analysis reads (tickets 27 and main-runs/02): per repetition of the experiment, its measures' tables
(measures/README.md, "The tables") and its attempts.tsv (run/README.md, "What is kept"); and the task tables
(tasks/README.md).

- trials.tsv gives one row per trial, read with the types the measures declare for its columns; handovers.tsv one row
  per `task` call; returns.tsv one row per implement return (ticket main-runs/03: what the main agent did with each).
  variants.tsv is sums of these and isn't needed.
- One trial per task and variant in each repetition (analysis-plan.md, the dated note "averages over the repetitions";
  retries replace infrastructure failures): run/ keeps exactly that one in trials/<task>__<variant>/, so a second one
  is an error.
- A trial's name is its task and variant, the same in every repetition. So every row read here gets the column
  `repetition`, and a trial's handovers, returns and attempts are looked up by it too.
- attempts.tsv says which trials were retried, and what interrupted attempts used.
"""

import sys
import types
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

from measures.handovers import HandoverMeasures
from measures.returns import ReturnRow
from measures.tables import TRIAL_ROWS
from parser.__main__ import read_table
from run.ledger import AttemptRow
from run.stop_reason import CAP_HIT, INFRASTRUCTURE, TIME_OUT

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


def counts(trial: Row) -> bool:
    """The trial isn't an infrastructure failure. One left in trials/ is one whose retries ran out: unrunnable, so it
    has no part in any result (decisions.md, "Stop reasons and retries")."""
    return trial["stop_reason"] != INFRASTRUCTURE


def solved(trial: Row) -> bool | None:
    """Whether the trial solved its task; None if that isn't known. A time-out or cap hit that was never graded (the
    disk or memory limit stopped it) counts as not solved, as every time-out and cap hit is a result of its variant
    (decisions.md, "Stop reasons and retries")."""
    resolved = trial.get("resolved")
    return False if resolved is None and trial["stop_reason"] in (TIME_OUT, CAP_HIT) else resolved


def trial_key(row: Row) -> tuple[str, str, str]:
    """What names a trial: its repetition, task and variant. For a row of trials.tsv or attempts.tsv."""
    return row["repetition"], row["task"], row["variant"]


def by_task(trials: list[Row]) -> dict[str, list[Row]]:
    """The trials grouped by their task, in the order they come."""
    groups: dict[str, list[Row]] = {}
    for r in trials:
        groups.setdefault(r["task"], []).append(r)
    return groups


@dataclass
class Study:
    """The trials of one or more repetitions, one per task and variant in each, with what the analysis needs to know
    about the tasks and attempts. Every row of rows, handovers and attempts names its repetition."""

    rows: list[Row]
    handovers: list[Row] = field(default_factory=list)
    tasks: dict[str, Task] = field(default_factory=dict)
    attempts: list[Row] | None = None  # the attempts.tsv files' rows; None: not given
    returns: list[Row] = field(default_factory=list)  # returns.tsv's rows: the implement returns

    def __post_init__(self) -> None:
        self.trials: dict[tuple[str, str], list[Row]] = {}  # (task, variant) -> its trials, in the repetitions' order
        seen: set[tuple[str, str, str]] = set()
        twice = []
        for r in self.rows:
            key = trial_key(r)
            if key in seen:
                twice.append(f"{key[1]} in {key[2]}, repetition {key[0]}")
            seen.add(key)
            self.trials.setdefault(key[1:], []).append(r)
            self.tasks.setdefault(r["task"], Task(r["task"]))
        if twice:
            raise ValueError("more than one trial of a task in a variant within one repetition (the analysis takes "
                             "one, the one that counts):\n  " + "\n  ".join(twice))  # fmt: skip
        self._handovers: dict[tuple[str, str], list[Row]] = {}
        for h in self.handovers:
            self._handovers.setdefault((h["repetition"], h["trial"]), []).append(h)
        self._returns: dict[tuple[str, str], list[Row]] = {}
        for x in self.returns:
            self._returns.setdefault((x["repetition"], x["trial"]), []).append(x)
        self._attempts: dict[tuple[str, str, str], int] = {}
        for a in self.attempts or []:
            self._attempts[trial_key(a)] = max(a["attempt"], self._attempts.get(trial_key(a), 1))

    @property
    def repetitions(self) -> list[str]:
        """The repetitions' names, in the order given."""
        return list(dict.fromkeys(r["repetition"] for r in self.rows))

    @property
    def variants(self) -> list[str]:
        """The variants that ran: with at least one trial."""
        return sorted({v for _, v in self.trials})

    def task_names(self, *variants: str) -> list[str]:
        """The tasks with a trial in any of these variants."""
        return sorted({t for t, v in self.trials if v in variants})

    def every_trial(self, task: str, variant: str) -> list[Row]:
        """The task's trials in the variant, one per repetition that has it, the unrunnable ones included."""
        return self.trials.get((task, variant), [])

    def trials_of(self, variant: str) -> list[Row]:
        """The variant's trials that count, in task order, a task's in the repetitions' order."""
        return [r for k in sorted(self.trials) if k[1] == variant for r in self.trials[k] if counts(r)]

    def handovers_of(self, trial: Row) -> list[Row]:
        return self._handovers.get((trial["repetition"], trial["trial"]), [])

    def returns_of(self, trial: Row) -> list[Row]:
        """The trial's implement returns, in returns.tsv's order (their numbers)."""
        return self._returns.get((trial["repetition"], trial["trial"]), [])

    def attempts_of(self, trial: Row) -> int | None:
        """How many attempts the trial took, from its repetition's attempts.tsv; None without it."""
        if self.attempts is None:
            return None
        return self._attempts.get(trial_key(trial), 1)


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


def repetition_name(measures: Path) -> str:
    """A repetition is named after the folder its measures are in: trials/main-2/measures is main-2. A folder with
    another name than measures gives its own."""
    folder = measures.resolve()
    return folder.parent.name if folder.name == "measures" else folder.name


def attempts_by_repetition(attempts: list[Path], names: list[str]) -> list[Path]:
    """The repetitions' attempts.tsv files in the order of names. A file belongs to the repetition whose folder it is
    in (trials/main-2/attempts.tsv), so the order they are given in can't mark the wrong trials as retried."""
    files = {path.resolve().parent.name: path for path in attempts}
    missing, unknown = [n for n in names if n not in files], [n for n in files if n not in names]
    if missing:
        sys.exit(f"no attempts.tsv for {', '.join(missing)}: give each repetition's own, or none")
    if unknown:
        sys.exit(f"attempts.tsv of no repetition given: {', '.join(unknown)}")
    return [files[n] for n in names]


def stop_at_partial(rows: list[Row], names: list[str]) -> None:
    """Stops if a repetition lacks a trial another one has: only repetitions that ran to their end are used
    (analysis-plan.md, the dated note "averages over the repetitions"). An unrunnable trial has its row, so it is no
    gap."""
    held = {name: {trial_key(r)[1:] for r in rows if r["repetition"] == name} for name in names}
    every = set().union(*held.values())
    partial = [f"{name} has {len(trials)} of {len(every)} trials" for name, trials in held.items()
               if len(trials) < len(every)]  # fmt: skip
    if partial:
        sys.exit(f"{'; '.join(partial)}: a repetition that stopped partway isn't used (analysis-plan.md), and one that "
                 f"ran to its end has them all. Leave it out, or complete its measures.")  # fmt: skip


def read_study(measures: list[Path], attempts: list[Path], tasks: Path = TASKS) -> Study:
    """The study from one measures output folder (python -m measures) per repetition, and each one's attempts.tsv, or
    none."""
    names = [repetition_name(m) for m in measures]
    if len(set(names)) < len(names):
        sys.exit(f"two repetitions have the same name ({', '.join(names)}): give each repetition's measures once")

    def read(paths: list[Path], row_classes: tuple[Any, ...]) -> list[Row]:
        return [{"repetition": name, **r} for name, path in zip(names, paths, strict=True)
                for r in read_typed(path, row_classes)]  # fmt: skip

    rows = read([m / "trials.tsv" for m in measures], tuple(TRIAL_ROWS))
    stop_at_partial(rows, names)
    handovers = read([m / "handovers.tsv" for m in measures], (HandoverMeasures,))
    returns = read([m / "returns.tsv" for m in measures], (ReturnRow,))
    known = read_tasks(tasks)
    unknown = sorted({r["task"] for r in rows} - set(known))
    if unknown:
        sys.exit(f"tasks not in {tasks / 'task-list.tsv'}: {', '.join(unknown)}")
    tried = read(attempts_by_repetition(attempts, names), (AttemptRow,)) if attempts else None
    return Study(rows, handovers, {t: known[t] for t in {r["task"] for r in rows}}, tried, returns)
