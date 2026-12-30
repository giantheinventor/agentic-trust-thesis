"""Small hand-made studies for the analysis' tests: a few tasks per variant, each trial with only the columns a test
needs, the rest left to the defaults below."""

from analysis.load import Study, Task

DEFAULT = {"stop_reason": "finished", "resolved": True, "frontier_total": 1000, "subagent_total": 500}


def row(task: str, variant: str, **values) -> dict:
    return {"trial": f"{task}__{variant}", "task": task, "variant": variant, **DEFAULT, **values}


def study(trials: dict[str, dict[str, dict]], attempts: list[dict] | None = None,
          tasks: dict[str, Task] | None = None) -> Study:  # fmt: skip
    """trials: variant -> task -> that trial's values; tasks: what is known of them (default: a main task)."""
    rows = [row(t, v, **values) for v, by_task in trials.items() for t, values in by_task.items()]
    return Study(rows, tasks=dict(tasks or {}), attempts=attempts)


def same(tasks: list[str], **values) -> dict[str, dict]:
    """These tasks, each trial with the same values."""
    return {t: dict(values) for t in tasks}
