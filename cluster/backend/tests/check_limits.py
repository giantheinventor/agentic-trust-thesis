"""Ticket 20 check, on the cluster: the limits of the trial containers (backend/limits.py, backend/cores.py,
backend/watchdogs.py). Run in CPU jobs by check-limits.sh and check-limits-oracle.sh; backend/README.md has the
commands.

    python backend/tests/check_limits.py containers OUT_DIR TASK
    python backend/tests/check_limits.py trials JOBS_DIR RAM_DIR TASK
    python backend/tests/check_limits.py oracle JOB_DIR RAM_DIR OUT_DIR TASK...
    python backend/tests/check_limits.py control JOB_DIR

containers  the process test of decisions.md, "Proof of isolation": two containers of TASK with a cap of 100 processes
            each. The first starts 90 and then a few more, until one is refused; the other still starts 90. Then the
            real cap is read in a container that has it. Besides, for each container as the node sees it: every process
            has the trial's CPUs (both hyperthreads of its core, no other trial's) and the highest "kill me first"
            score, and the relay and this program have 0. Root inside can't raise the caps.
trials      the Harbor jobs of check-limits.sh, each one trial of TASK with LimitAgent (tests/limit_agent.py):
              none      reward 1, as in the oracle check; no limit hit
              disk      CapHitError, limits.json's cap_hit "disk", no reward, the agent's logs copied out
              grading   the same, while the hidden tests ran
              file      the write failed at 5 GiB with "File too large"; the trial went on: reward 1, no cap_hit
              processes the next process was refused at the cap; the trial went on: reward 1, no cap_hit
              memory    the program was killed, and nothing else; the trial went on: reward 1, no cap_hit
              opencode  CapHitError, limits.json's cap_hit "memory", no reward, the agent's logs copied out
oracle      the Harbor job of check-limits-oracle.sh, the oracle agent on the tasks given: each got reward 1, no limit
            was hit, and every check of the watchdogs worked. Writes OUT_DIR/limits.tsv (one row per task: its reward,
            times and peaks) and OUT_DIR/failed.txt, the tasks that didn't pass, for the control job.
control     the failed tasks again, without limits (tests/constructed.py, UnlimitedEnvironment): for information.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails.
"""

import asyncio
import csv
import json
import os
import sys
from pathlib import Path
from harbor.models.task.task import Task
from harbor.models.trial.paths import TrialPaths
from harbor.models.trial.result import TimingInfo, TrialResult

from backend.cores import cores_among
from backend.enroot import EnrootEnvironment
from backend.limits import PROCESSES
from backend.processes import cmdline, in_container
from backend.tests.check_grading_job import error, only_trial, reward, trials
from backend.tests.check_oracle_job import leftover_processes
from backend.tests.check_trial_repo import TASKS_DIR
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.tests.constructed import CappedEnvironment
from backend.tests.inside import FORK, python
from backend.tests.limit_agent import BEFORE_FILE, CAP, SEEN_FILE
from trial_folder import LIMITS

GIB = 1024**3
TEST_CAP = 100
STARTED = 90


# ---------------------------------------------------------------------- containers: what the kernel makes of the limits

RAISE = "ulimit -Hu unlimited; ulimit -Hf unlimited; /usr/bin/prlimit --nproc=unlimited:unlimited true; true"
CAPS = "ulimit -Hu; ulimit -Hf; nproc"


def environment(name: str, out: Path, ram: Path, label: str, processes: int) -> CappedEnvironment:
    task = Task(TASKS_DIR / name)
    return CappedEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__limits-{label}__env",
        trial_paths=TrialPaths(out / "containers" / label),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
        processes=processes,
    )


async def fork(env: EnrootEnvironment, most: int) -> dict:
    result = await env.exec(python(FORK, str(most)), timeout_sec=120)
    try:
        return json.loads((result.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"exit_code": result.return_code, "stderr": (result.stderr or "")[-300:]}


def is_full(forked: dict, cap: int) -> bool:
    """The next process was refused at the cap. A few that count aren't in the container's process list: Enroot's own
    for the container, for the forwarder and for this command, and the disk watchdog's du while it runs."""
    return forked.get("refused") == "EAGAIN" and cap - 10 <= forked.get("running", 0) <= cap


def oom_score(pid: int) -> int | None:
    try:
        return int(Path(f"/proc/{pid}/oom_score_adj").read_text())
    except OSError:
        return None


def check_as_the_node_sees_it(env: EnrootEnvironment, label: str) -> None:
    pids = in_container(env._pidns or "")  # noqa: SLF001 (a check script may look inside)
    own = set(env._cores.cpus)  # noqa: SLF001
    scores = {pid: oom_score(pid) for pid in pids}
    affinity = {pid: os.sched_getaffinity(pid) for pid in pids}  # ty: ignore[missing-attribute]  (Linux only)
    check(f"{label} kill-me-first", bool(pids) and set(scores.values()) == {1000},
          f"{len(pids)} processes, scores {sorted(set(map(str, scores.values())))}")  # fmt: skip
    found = sorted({str(sorted(cpus)) for cpus in affinity.values()})
    check(f"{label} cpus", bool(pids) and all(cpus == own for cpus in affinity.values()),
          f"the trial's CPUs {sorted(own)}; its processes: {found}")  # fmt: skip
    relay = env.model_link.relay_pid
    check(f"{label} relay-score-0", relay is not None and oom_score(relay) == 0,
          f"relay {oom_score(relay) if relay else 'not running'}, this program {oom_score(os.getpid())}")  # fmt: skip


async def containers(out: Path, name: str) -> None:
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-limits")
    cpus = os.sched_getaffinity(0)  # ty: ignore[missing-attribute]  (Linux only)
    cores = cores_among(cpus)
    check("job-cores", all(len(core) == 2 for core in cores),
          f"{len(cpus)} CPUs in {len(cores)} cores: {' '.join(map(str, cores[:8]))}")  # fmt: skip
    a = environment(name, out, ram, "a", TEST_CAP)
    b = environment(name, out, ram, "b", TEST_CAP)
    real = environment(name, out, ram, "real", PROCESSES)
    started = []
    try:
        for env in (a, b, real):
            started.append(env)
            await env.start(force_build=False)
        taken = [env._cores.cpus for env in (a, b, real)]  # noqa: SLF001
        check("different-cores", len(set().union(*taken)) == sum(map(len, taken)), " ".join(map(str, taken)))
        for env, label in ((a, "a"), (real, "real")):
            check_as_the_node_sees_it(env, label)

        full = await fork(a, TEST_CAP + 10)
        check("a-full-at-the-cap", is_full(full, TEST_CAP), f"cap {TEST_CAP}: {full}")
        other = await fork(b, STARTED)
        check("b-still-starts-90", other.get("started") == STARTED and other.get("refused") is None, f"{other}")
        r = await a.exec("sleep 1 | cat")
        said = (r.stderr or "").strip()
        check("a-refuses-another-process", "fork" in said, f"exit {r.return_code}: {said[:200]}")
        await a.end_agent()
        r = await a.exec("sleep 0.1 | cat && echo works")
        check("a-works-again-once-the-agent-ended", (r.stdout or "").strip() == "works", f"{r.stdout} {r.stderr}")

        r = await real.exec(CAPS)
        check("real-caps-inside", (r.stdout or "").split()[:2] == [str(PROCESSES), str(5 * 1024**2)],
              f"processes, file size (KiB), nproc: {(r.stdout or '').split()}")  # fmt: skip
        r = await real.exec(RAISE)
        said = (r.stderr or "").strip()
        check("root-inside-cant-raise-the-caps", said.count("not permitted") == 3, said[:400])
    finally:
        for env in started:
            await env.stop(delete=True)
    check_nothing_left_in(ram)


# ---------------------------------------------------------------------- trials: the Harbor jobs of check-limits.sh


def limits_record(folder: Path) -> dict:
    return read_json(folder / LIMITS)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text()) if path.is_file() else {}


def peaks(record: dict) -> str:
    return (f"peak memory {record.get('peak_memory_bytes', 0) / GIB:.2f} GiB, "
            f"peak disk {record.get('peak_disk_bytes', 0) / GIB:.2f} GiB")  # fmt: skip


def check_goes_on(name: str, folder: Path, trial: TrialResult) -> dict:
    """The trial ended normally: graded, with reward 1 and no error, and no limit ended it."""
    record = limits_record(folder)
    check(f"{name} reward-1", reward(trial) == 1 and trial.exception_info is None,
          f"reward {reward(trial)}, error {error(trial)}")  # fmt: skip
    check(f"{name} no-cap-hit", "cap_hit" in record and record["cap_hit"] is None and record["failed_checks"] == 0,
          f"cap_hit {record.get('cap_hit')}, failed checks {record.get('failed_checks')}, {peaks(record)}")  # fmt: skip
    return record


def check_cap_hit(name: str, cap: str, folder: Path, trial: TrialResult) -> dict:
    """The limit ended the trial: the error, the record, no grading, and the agent's logs copied out all the same."""
    record = limits_record(folder)
    info = trial.exception_info
    check(f"{name} cap-hit-error", info is not None and info.exception_type == "CapHitError", f"error {error(trial)}")
    check(f"{name} on-record", record.get("cap_hit") == cap and record.get("failed_checks") == 0,
          f"cap_hit {record.get('cap_hit')}, failed checks {record.get('failed_checks')}, {peaks(record)}")  # fmt: skip
    check(f"{name} not-graded", trial.verifier_result is None, f"reward {reward(trial)}")
    before = folder / "agent" / BEFORE_FILE
    copied = sorted(p.name for p in before.parent.iterdir()) if before.parent.is_dir() else []
    check(f"{name} logs-copied-out", before.is_file() and before.read_text() == "before\n", ", ".join(copied))
    return record


def seen(folder: Path) -> dict:
    return read_json(folder / "agent" / SEEN_FILE)


def check_trials(jobs: Path, ram: Path, task: str) -> None:
    if (only := only_trial("none", jobs / "none")) is not None:
        record = check_goes_on("none", *only)
        check("none no-event", record.get("events") == [], f"{record.get('events')}")
    if (only := only_trial("disk", jobs / "disk")) is not None:
        record = check_cap_hit("disk", "disk", *only)
        over = record.get("peak_disk_bytes", 0) / record["limits"]["disk_bytes"] if "limits" in record else 0
        check("disk stopped-soon", 1 < over < 1.5, f"stopped at {over:.2f} times the limit")
    if (only := only_trial("file", jobs / "file")) is not None:
        check_goes_on("file", *only)
        saw = seen(only[0])
        wrote = json.loads(saw["stdout"]) if saw.get("stdout", "").startswith("{") else {}
        too_large = "File too large" in (wrote.get("error") or "")
        check("file write-refused-at-5-gib", wrote.get("size") == 5 * GIB and too_large, f"{saw}")
    if (only := only_trial("grading", jobs / "grading")) is not None:
        check_cap_hit("grading", "disk", *only)
        check("grading while-the-tests-ran", only[1].verifier is not None and seen(only[0]).get("stdout") == "planted\n",
              f"verifier {seconds(only[1].verifier)} s, {seen(only[0])}")  # fmt: skip
    if (only := only_trial("processes", jobs / "processes")) is not None:
        check_goes_on("processes", *only)
        stdout = seen(only[0]).get("stdout", "")
        forked = json.loads(stdout) if stdout.startswith("{") else {}
        check("processes refused-at-the-cap", is_full(forked, CAP), f"cap {CAP}: {seen(only[0])}")
    if (only := only_trial("memory", jobs / "memory")) is not None:
        record = check_goes_on("memory", *only)
        events = record.get("events", [])
        check("memory only-the-program-killed", len(events) == 1 and events[0]["opencode"] is False
              and "bytearray" in events[0]["killed"], f"{events}")  # fmt: skip
        check("memory program-saw-it", seen(only[0]).get("exit_code") in (137, -9), f"{seen(only[0])}")
    if (only := only_trial("opencode", jobs / "opencode")) is not None:
        record = check_cap_hit("opencode", "memory", *only)
        events = record.get("events", [])
        check("opencode killed", len(events) == 1 and events[0]["opencode"] is True
              and "/opt/bundle/bin/opencode serve" in events[0]["killed"], f"{events}")  # fmt: skip
    check_nothing_left_in(ram)
    left = leftover_processes()
    check("no-process-left-in-job", not left, "; ".join(left[:10]))


# ---------------------------------------------------------------------- oracle: every kept task, with limits


def seconds(timing: TimingInfo | None) -> float | None:
    if timing is None or timing.started_at is None or timing.finished_at is None:
        return None
    return round((timing.finished_at - timing.started_at).total_seconds(), 1)


def row(task: str, folder: Path, trial: TrialResult) -> dict:
    record = limits_record(folder)
    events = [e for e in record.get("events", []) if "killed" in e]
    killed = [f"{e['killed'][:60]} ({e['killed_bytes'] / GIB:.1f} GiB)" for e in events]
    return {
        "task": task, "reward": reward(trial), "error": error(trial), "cap_hit": record.get("cap_hit", "no record"),
        "killed": "; ".join(killed), "failed_checks": record.get("failed_checks"),
        "agent_s": seconds(trial.agent_execution), "verifier_s": seconds(trial.verifier),
        "peak_memory_gib": round(record.get("peak_memory_bytes", 0) / GIB, 2),
        "peak_disk_gib": round(record.get("peak_disk_bytes", 0) / GIB, 2),
        "disk_check_s": record.get("slowest_disk_check_sec"), "memory_check_s": record.get("slowest_memory_check_sec"),
        **{k: record.get("limits", {}).get(k) for k in ("disk_bytes", "memory_bytes", "processes", "cores", "cpus")},
    }  # fmt: skip


def check_oracle(job: Path, ram: Path, out: Path, tasks: list[str]) -> None:
    found = {t.task_name.split("/")[-1]: (folder, t) for folder, t in trials(job).items()}
    rows = [row(task, *found[task]) for task in tasks if task in found]
    if rows:
        with (out / "limits.tsv").open("w", newline="") as f:
            writer = csv.DictWriter(f, list(rows[0]), delimiter="\t")
            writer.writeheader()
            writer.writerows(rows)
    check("every-task-ran", len(rows) == len(tasks), f"{len(rows)} of {len(tasks)}")
    failed = [r for r in rows if r["reward"] != 1]
    for r in failed:
        check(f"{r['task']}", False, json.dumps({k: v for k, v in r.items() if k != "task"})[:500])
    passed = sum(r["reward"] == 1 for r in rows)
    check("every-task-passes", not failed, f"{passed} of {len(rows)} have reward 1")
    (out / "failed.txt").write_text("".join(f"{r['task']}\n" for r in failed))

    hit = [r["task"] for r in rows if r["cap_hit"] is not None]
    check("no-cap-hit", not hit, f"{hit}")
    killed = [f"{r['task']}: {r['killed']}" for r in rows if r["killed"]]
    check("nothing-killed-for-memory", not killed, "; ".join(killed)[:600])
    broken = [r["task"] for r in rows if r["failed_checks"] != 0]
    check("every-watchdog-check-worked", not broken, f"{broken}")
    for what in ("cores", "memory_bytes", "disk_bytes", "processes"):
        values = {r[what] for r in rows}
        check(f"limit-{what}", len(values) == 1, f"{values}")
    for what, unit in (("peak_memory_gib", "GiB"), ("peak_disk_gib", "GiB"), ("verifier_s", "s"),
                       ("disk_check_s", "s"), ("memory_check_s", "s")):  # fmt: skip
        ranked = sorted(((r[what] or 0, r["task"]) for r in rows), reverse=True)
        if ranked:
            check(f"{what}", None, f"median {ranked[len(ranked) // 2][0]} {unit}; most: "
                  + ", ".join(f"{task} {value}" for value, task in ranked[:5]))  # fmt: skip
    check_nothing_left_in(ram)
    left = leftover_processes()
    check("no-process-left-in-job", not left, "; ".join(left[:10]))


def check_control(job: Path) -> None:
    for folder, trial in sorted(trials(job).items()):
        task = trial.task_name.split("/")[-1]
        check(f"{task} without-limits", None, f"reward {reward(trial)}, error {error(trial)}, verifier "
              f"{seconds(trial.verifier)} s, {peaks(limits_record(folder))}")  # fmt: skip


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["containers", out, task]:
            asyncio.run(containers(Path(out), task))
        case ["trials", jobs, ram, task]:
            check_trials(Path(jobs), Path(ram), task)
        case ["oracle", job, ram, out, *tasks]:
            check_oracle(Path(job), Path(ram), Path(out), tasks)
        case ["control", job]:
            check_control(Path(job))
        case _:
            sys.exit(__doc__)
    finish()
