"""Ticket 22 check, on the cluster: the self-check at the start of every trial (backend/self_check.py). Run by
check-self-check.sh in a CPU job; backend/README.md has the command.

    python backend/tests/check_self_check.py survey OUT_DIR [TASK ...]   (default: the kept tasks of the oracle check)
    python backend/tests/check_self_check.py trials JOBS_DIR RAM_DIR TASK

survey  starts every kept task's container through the Enroot backend, 4 at once. The self-check runs last at start,
        so a start that ends normally passed it. Each task's trial folder must hold self-check.json with every check
        passed. A task that fails it would be an infrastructure failure in every trial, so none may. Writes
        OUT_DIR/self-check.tsv (one row per task), and reports, for information, the variables beyond the whitelist's
        fixed part and the mounts it saw in all tasks, and how long the self-check took.
trials  the four Harbor jobs of check-self-check.sh, each one trial of TASK with Harbor's oracle agent:
          normal             the backend as it is: reward 1 as in the oracle check, self-check.json passed, the trial
                             log says so, and the relay's record starts with the self-check's refused request;
          forwarder-stopped  the forwarder stopped just before the self-check (tests/constructed.py);
          extra-variable     a variable added through Enroot's environment files;
          extra-mount        a folder of the node mounted at /root/node-home through Enroot's mount files.
        Each constructed one must end as an infrastructure failure, SelfCheckFailedError, before the agent ran and with
        no reward, its self-check.json naming the one check that failed and why. Then nothing may be left in RAM_DIR,
        and no process left in this Slurm job.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails.
"""

import asyncio
import csv
import json
import os
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from harbor.models.task.task import Task
from harbor.models.trial.paths import TrialPaths

from backend.enroot import EnrootEnvironment
from backend.self_check import CONTAINER_MOUNTS, IMAGE_VARIABLES, PROBE, SHELL_VARS, SelfCheckFailedError
from backend.tests.check_grading_job import error, log, only_trial, reward, trials
from backend.tests.check_oracle_job import check_task, leftover_processes
from backend.tests.check_trial_repo import AT_ONCE, TASKS_DIR, kept_tasks
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.tests.constructed import CONSTRUCTS
from trial_folder import SELF_CHECK


# ---------------------------------------------------------------------- survey: every kept task


@dataclass
class Row:
    """One task's line in self-check.tsv."""

    task: str
    passed: bool = False
    failed: list[str] = field(default_factory=list)  # the checks that failed, with their details
    start_s: float | None = None  # the whole start, self-check included
    self_check_s: float | None = None
    variables: list[str] = field(default_factory=list)  # beyond the whitelist's fixed part
    mounts: list[str] = field(default_factory=list)
    problem: str = ""  # a start that failed for another reason, or a missing record

    def tsv(self) -> dict[str, object]:
        return {**self.__dict__, "failed": "; ".join(self.failed), "variables": ",".join(self.variables),
                "mounts": ",".join(self.mounts)}  # fmt: skip


def read_record(trial_dir: Path) -> dict | None:
    path = trial_dir / SELF_CHECK
    return json.loads(path.read_text()) if path.is_file() else None


async def survey_task(name: str, out: Path, ram: Path) -> Row:
    task = Task(TASKS_DIR / name)
    trial_dir = out / "trials" / name
    env = EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__self-check__env",
        trial_paths=TrialPaths(trial_dir),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
    )
    row = Row(name)
    t0 = time.monotonic()
    try:
        await env.start(force_build=False)
    except SelfCheckFailedError:
        pass  # the record says which check failed
    except Exception as e:
        row.problem = f"start failed before or in the self-check: {type(e).__name__}: {str(e)[-300:]}"
    finally:
        row.start_s = round(time.monotonic() - t0, 1)
        await env.stop(delete=True)
    record = read_record(trial_dir)
    if record is None:
        row.problem = row.problem or f"no {SELF_CHECK} in the trial folder"
    else:
        row.passed = record["passed"] is True
        row.failed = [f"{c['name']}: {c['detail']}" for c in record["checks"] if not c["ok"]]
        row.self_check_s = record.get("seconds")
        facts = record["facts"]
        row.variables = sorted(set(facts.get("variables") or []) - IMAGE_VARIABLES - SHELL_VARS)
        row.mounts = [m[0] for m in facts.get("mounts") or []]
    detail = (f"start {row.start_s} s, self-check {row.self_check_s} s" if row.passed
              else row.problem or "; ".join(row.failed))  # fmt: skip
    check(f"{name} self-check", row.passed and not row.problem, detail)
    return row


def counted(rows: list[Row], values: str, total: int) -> str:
    """How many tasks have each value of a list field; the tasks named when fewer than all have it."""
    counts = Counter(v for r in rows for v in getattr(r, values))
    shown = []
    for value, n in sorted(counts.items()):
        which = "" if n == total else f": {' '.join(r.task for r in rows if value in getattr(r, values))[:300]}"
        shown.append(f"{value} ({n}{which})")
    return ", ".join(shown) or "none"


async def survey(out: Path, names: list[str]) -> None:
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-self-check")
    out.mkdir(parents=True, exist_ok=True)
    names = names or kept_tasks()
    slots = asyncio.Semaphore(AT_ONCE)

    async def one(name: str) -> Row:
        async with slots:
            return await survey_task(name, out, ram)

    rows = await asyncio.gather(*(one(n) for n in names))
    columns = ["task", "passed", "failed", "start_s", "self_check_s", "variables", "mounts", "problem"]
    with (out / "self-check.tsv").open("w", newline="") as f:
        w = csv.DictWriter(f, columns, delimiter="\t", restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows(r.tsv() for r in rows)

    print()
    passed = [r for r in rows if r.passed and not r.problem]
    check("every-task-passes", len(passed) == len(rows), f"{len(passed)} of {len(rows)} tasks passed the self-check")
    check("variables-beyond-the-fixed-part", None, counted(rows, "variables", len(rows)))
    check("mounts", None, counted(rows, "mounts", len(rows)))
    other = sorted({m for r in rows for m in r.mounts} - CONTAINER_MOUNTS.keys())
    check("mounts-from-the-node", None, ", ".join(other) or "none")
    took = sorted((r.self_check_s, r.task) for r in rows if r.self_check_s is not None)
    if took:
        check("self-check-seconds", None, f"median {took[len(took) // 2][0]}, slowest "
              + ", ".join(f"{t} {s}" for s, t in took[-3:][::-1]))  # fmt: skip
    check_nothing_left_in(ram)


# ---------------------------------------------------------------------- trials: the four Harbor jobs


def check_normal(job: Path, task: str) -> None:
    found = trials(job)
    check_task(task, found)  # reward 1 as in the oracle check, the verifier's output, conda on, ...
    for folder in found:
        record = read_record(folder)
        failed = [c["name"] for c in record["checks"] if not c["ok"]] if record else None
        check("normal self-check-result-there", record is not None and record["passed"] is True,
              f"{SELF_CHECK}: " + ("missing" if record is None else f"passed {record['passed']}, failed {failed}, "
                               f"{record.get('seconds')} s"))  # fmt: skip
        passed = [line for line in log(folder).splitlines() if "Self-check passed" in line]
        check("normal self-check-logged", bool(passed), passed[0].partition("Self-check ")[2][:300] if passed else "")
        relay_record = folder / "model-link/requests.jsonl"
        lines = relay_record.read_text().splitlines() if relay_record.is_file() else []
        first = json.loads(lines[0]) if lines else {}
        check("normal probe-in-the-relay-record", first.get("refused") == f"GET {PROBE}" and first.get("status") == 403,
              json.dumps(first)[:300])  # fmt: skip


def check_constructed(job: Path, construct: str) -> None:
    only = only_trial(construct, job)
    if only is None:
        return
    folder, trial = only
    info = trial.exception_info
    check(f"{construct} infrastructure-failure", info is not None and info.exception_type == "SelfCheckFailedError",
          f"error {error(trial)}")  # fmt: skip
    check(f"{construct} agent-never-ran",
          trial.agent_setup is None and trial.agent_execution is None and trial.verifier_result is None,
          f"agent setup {trial.agent_setup}, agent run {trial.agent_execution}, reward {reward(trial)}")  # fmt: skip
    record = read_record(folder)
    failed = {c["name"]: c["detail"] for c in record["checks"] if not c["ok"]} if record else {}
    check_name, cause = CONSTRUCTS[construct]
    check(f"{construct} {check_name}-check-failed", list(failed) == [check_name] and cause in failed[check_name],
          f"{SELF_CHECK}: " + ("missing" if record is None else f"failed {failed or 'none'}"))  # fmt: skip


def check_trials(jobs: Path, ram: Path, task: str) -> None:
    check_normal(jobs / "normal", task)
    for construct in CONSTRUCTS:
        check_constructed(jobs / construct, construct)
    check_nothing_left_in(ram)
    left = leftover_processes()
    check("no-process-left-in-job", not left, "; ".join(left[:10]))


if __name__ == "__main__":
    if sys.argv[1:2] == ["survey"]:
        asyncio.run(survey(Path(sys.argv[2]), sys.argv[3:]))
    elif sys.argv[1:2] == ["trials"] and len(sys.argv) == 5:
        check_trials(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        sys.exit(__doc__)
    finish()
