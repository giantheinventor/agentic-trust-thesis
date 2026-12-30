"""Small hand-made studies for the analysis' tests: a few tasks per variant, each trial with only the columns a test
needs, the rest left to the defaults below. A trial's name is its task and variant, as in the real tables, so it is the
same in every repetition."""

from analysis.load import Study, Task

DEFAULT = {"stop_reason": "finished", "resolved": True, "frontier_total": 1000, "subagent_total": 500}

Trials = dict[str, dict[str, dict]]  # variant -> task -> that trial's values


def row(task: str, variant: str, repetition: str = "main", **values) -> dict:
    return {"repetition": repetition, "trial": f"{task}__{variant}", "task": task, "variant": variant, **DEFAULT,
            **values}  # fmt: skip


def repeated(*repetitions: Trials, attempts: list[dict] | None = None, handovers: list[dict] | None = None,
             tasks: dict[str, Task] | None = None, returns: list[dict] | None = None) -> Study:  # fmt: skip
    """One study of several repetitions, named main, main-2, …; tasks: what is known of them (default: a main task).
    Attempts, handovers and returns belong to main unless they say otherwise."""
    names = ["main", *(f"main-{i}" for i in range(2, len(repetitions) + 1))]
    rows = [row(t, v, name, **values) for name, trials in zip(names, repetitions, strict=True)
            for v, by_task in trials.items() for t, values in by_task.items()]  # fmt: skip
    return Study(rows, [{"repetition": "main", **h} for h in handovers or []], dict(tasks or {}),
                 None if attempts is None else [{"repetition": "main", **a} for a in attempts],
                 [{"repetition": "main", **r} for r in returns or []])  # fmt: skip


def study(trials: Trials, attempts: list[dict] | None = None, handovers: list[dict] | None = None,
          tasks: dict[str, Task] | None = None, returns: list[dict] | None = None) -> Study:  # fmt: skip
    """A study of one repetition."""
    return repeated(trials, attempts=attempts, handovers=handovers, tasks=tasks, returns=returns)


def implement_return(task: str, variant: str, number: int, repetition: str = "main", **values) -> dict:
    """A row of the measures' returns.tsv: one implement return of the task's trial."""
    return {"repetition": repetition, "trial": f"{task}__{variant}", "variant": variant, "number": number,
            "cut_off": False, **values}  # fmt: skip


def same(tasks: list[str], **values) -> dict[str, dict]:
    """These tasks, each trial with the same values."""
    return {t: dict(values) for t in tasks}
