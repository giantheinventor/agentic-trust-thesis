"""The grader over finished trials (ticket 31): each trial folder read through the trial-folder module
(regrade/trial.py), its versions planned (regrade/tables.py), every run they need done once in a fresh container
(regrade/runs.py), then the tables written.

In the output folder:
    trials.tsv                         one row per trial (tables.TrialRow)
    trials/<trial>/versions.tsv        one row per version of the trial's code (tables.VersionRow)
    trials/<trial>/contract-tests.tsv  one row per contract test and version (tables.ContractTestRow)
    columns.tsv                        what every column means
    runs/<task>/<run>/                 each run's record (result.json) and outputs: pytest's or test.sh's, the
                                       plugin's lines, git's
A run whose record is there isn't run again, unless the container couldn't be made or memory ran out meanwhile, so
grading the same folder again after a cancelled job goes on where it stopped.
"""

import asyncio
import json
import shutil
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Protocol

from parser.__main__ import write_table
from parser.columns import meanings
from regrade.runs import INFRASTRUCTURE, LOGS, OOM, RUN_AGAIN, WORK, Box, RunSpec, execute, on_host
from regrade.tables import ROWS, Planned, plan_versions, trial_tables
from regrade.trial import read_trial
from trial_folder import TrialFolder

RECORD = "result.json"
KEPT_OUTPUTS = [f"{WORK}/pytest.txt", f"{WORK}/apply-code.txt", f"{WORK}/apply-tests.txt", f"{WORK}/solve.txt",
                f"{LOGS}/verifier/test-stdout.txt", f"{LOGS}/verifier/reward.txt"]  # fmt: skip


class Boxes(Protocol):
    """Makes the fresh containers (regrade/boxes.py on the cluster)."""

    async def create(self, task: str, name: str) -> Box: ...


class Budget(Protocol):
    """How many runs may go at once (regrade/boxes.py): reserve() waits until one more fits."""

    def reserve(self, task: str): ...

    def oom_kills(self) -> int: ...


class Unlimited:
    """At most `workers` runs at once, and no memory accounting: the laptop's."""

    def __init__(self, workers: int):
        self.semaphore = asyncio.Semaphore(workers)

    def reserve(self, task: str):
        return self.semaphore

    def oom_kills(self) -> int:
        return 0


def run_folder(out: Path, spec: RunSpec) -> Path:
    return out / "runs" / spec.task / spec.name


def load(out: Path, spec: RunSpec) -> dict | None:
    """A run's record; None if there is none, or only part of one."""
    path = run_folder(out, spec) / RECORD
    try:
        return json.loads(path.read_text()) if path.is_file() else None
    except ValueError:
        return None


def not_run(spec: RunSpec, why: str) -> dict:
    """The record of a run that got no further than its container: it runs again at the next grading."""
    return {"kind": spec.kind, "task": spec.task, "code": spec.code_label, "status": INFRASTRUCTURE, "reason": why}


def keep_outputs(box: Box, folder: Path) -> None:
    """The run's outputs, from the container into its folder."""
    for path in KEPT_OUTPUTS:
        if on_host(box, path).is_file():
            shutil.copy2(on_host(box, path), folder / Path(path).name)
    if on_host(box, f"{WORK}/report").is_dir():
        shutil.copytree(on_host(box, f"{WORK}/report"), folder / "report")


async def run_one(spec: RunSpec, out: Path, tasks_dir: Path, boxes: Boxes, budget: Budget, timeout_sec: int,
                  say: Callable[[str], None]) -> dict:  # fmt: skip
    folder = run_folder(out, spec)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    async with budget.reserve(spec.task):
        before = budget.oom_kills()
        try:
            box = await boxes.create(spec.task, spec.name)
        except Exception as e:
            record = not_run(spec, f"no container: {e}")
        else:
            try:
                record = await execute(spec, box, tasks_dir / spec.task, timeout_sec)
                keep_outputs(box, folder)
            except Exception as e:
                record = not_run(spec, f"{type(e).__name__}: {e}")
            finally:
                await box.remove()
        if budget.oom_kills() > before:  # a process killed for lack of memory may have been one of this run's
            record = {**record, "status": OOM, "reason": "the kernel killed a process of the job for lack of memory"}
    part = folder / f"{RECORD}.part"  # so that a job killed while writing leaves no record cut off
    part.write_text(json.dumps(record, indent=1) + "\n")
    part.replace(folder / RECORD)
    say(f"RUN {spec.task} {spec.name}: {record['status']}, {record.get('seconds', 0)} s"
        f"{', ' + str(record['reason']) if record.get('reason') else ''}")  # fmt: skip
    return record


def write_tables(out: Path, planned: list[Planned], records: dict[str, dict]) -> list:
    trial_rows = []
    for p in planned:
        trial, versions, tests = trial_tables(p, records)
        trial_rows.append(trial)
        write_table(out / "trials" / p.plan.name / "versions.tsv", list(meanings(ROWS["versions"])),
                    [asdict(r) for r in versions])  # fmt: skip
        write_table(out / "trials" / p.plan.name / "contract-tests.tsv", list(meanings(ROWS["contract-tests"])),
                    [asdict(r) for r in tests])  # fmt: skip
    write_table(out / "trials.tsv", list(meanings(ROWS["trials"])), [asdict(r) for r in trial_rows])
    write_table(out / "columns.tsv", ["table", "column", "meaning"],
                [{"table": t, "column": c, "meaning": m} for t, row in ROWS.items() for c, m in meanings(row).items()])  # fmt: skip
    return trial_rows


async def grade(trials: list[Path], out: Path, tasks_dir: Path, boxes: Boxes, workers: int = 4,
                timeout_sec: int = 3000, budget: Budget | None = None,
                say: Callable[[str], None] = lambda line: print(line, flush=True)) -> list:  # fmt: skip
    """Grade the trials into out; the trials' rows. trials: their folders, as the trial-folder module finds them
    (find_trial_folders); each is read afresh, and its plan keeps only the diffs it grades."""
    planned = [plan_versions(read_trial(TrialFolder(t))) for t in trials]
    specs = list(dict.fromkeys(s for p in planned for s in p.runs))
    records: dict[str, dict] = {}
    todo = []
    for spec in specs:
        found = load(out, spec)
        if found is not None and found["status"] not in RUN_AGAIN:
            records[spec.name] = found
        else:
            todo.append(spec)
    say(f"{len(planned)} trials, {len(specs)} runs: {len(records)} done already, {len(todo)} to run")
    budget = budget or Unlimited(workers)
    done = await asyncio.gather(*(run_one(s, out, tasks_dir, boxes, budget, timeout_sec, say) for s in todo))
    records.update({s.name: r for s, r in zip(todo, done, strict=True)})
    return write_tables(out, planned, records)


if __name__ == "__main__":
    sys.exit("use python -m regrade")
