"""Ticket 13 check: the study's server jobs across a restart, seen from a CPU job as the study's CPU job sees them.

serve/server_jobs.py --check submits two short server jobs (the second with --dependency=afterany on the first, both
as the study's are submitted) and this check in a CPU job that starts once the first one does
(check-server-jobs.sh). It follows the servers the way the study's CPU job will, by their address files alone:

  1. both servers of the first job answer, asked from this CPU node (/v1/models with the API key);
  2. no time limit reaches into a maintenance in the reservation list: neither check job's, nor those the study's
     jobs would get if submitted now (7 days each, cut before a maintenance);
  3. near its time limit (Slurm's USR1, 5 minutes before), the first job removes its address files itself, and the
     CPU side counts its servers as gone; its end.txt shows the cleanup ran;
  4. the second job, the follow-up, writes new address files, and the CPU side finds its servers answering;
  5. after scancel, the second job removes its address files too (Slurm's TERM, which serve.sh gets as the job's main
     process).

    python -m backend.tests.check_server_jobs FIRST_JOB SECOND_JOB
"""

import asyncio
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import datetime

from backend.enroot import KEY_FILE, PROJ
from backend.relay import read_key
from backend.servers import ServerStatus, slurm_job_runs, watch
from backend.tests.checks import check, finish
from serve.server_jobs import SQUEUE, parse_squeue, plan, reaches_into, read_maintenance, slurm_time

SERVERS = ["glm", "qwen"]
ADDRESS_DIR = PROJ / "serve"
EVERY_SEC = 10
STARTUP_SEC = 30 * 60  # a server job's start: unpacking, loading, compiling, smoke test (about 6 min on the RTX node)
GONE_SEC = 40 * 60  # until the first job's USR1, 20 min after its start (its 25-min limit minus 5)
ENDED_SEC = 10 * 60  # from the address files going to the job's end: 30 s for vLLM to stop, then the rest
FOLLOW_UP_SEC = 45 * 60  # the follow-up's wait for 5 free GPUs, plus its start
SCANCEL_SEC = 3 * 60  # from scancel to the follow-up's end: KillWait (30 s by default) at most, then Slurm's kill


def report(line: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}", flush=True)


def follow(until: Callable[[list[ServerStatus]], bool], give_up_sec: float) -> tuple[bool, list[ServerStatus]]:
    """Watch both servers' address files, as the study's CPU job does, until until holds or give_up_sec passes."""
    return asyncio.run(
        watch(SERVERS, ADDRESS_DIR, read_key(KEY_FILE), until=until, every_sec=EVERY_SEC, give_up_sec=give_up_sec,
              report=report, job_runs=slurm_job_runs)
    )  # fmt: skip


def job_state(job: str) -> str:
    """The job's state as squeue shows it (PENDING, RUNNING, ...), or "" once it has ended."""
    return subprocess.run([SQUEUE, "-h", "-j", job, "-o", "%T"], capture_output=True, text=True).stdout.strip()


def answering_or_ended(job: str) -> Callable[[list[ServerStatus]], bool]:
    """A watch condition: both servers of job answer, or job has ended without them answering (no point waiting)."""
    return lambda statuses: all(s.answers and s.job == job for s in statuses) or not job_state(job)


def wait_until_ended(job: str, give_up_sec: float) -> bool:
    deadline = time.monotonic() + give_up_sec
    while slurm_job_runs(job) is not False:
        if time.monotonic() > deadline:
            return False
        time.sleep(EVERY_SEC)
    return True


def end_lines(job: str) -> str:
    """What serve.sh's cleanup wrote to serve/<job>/end.txt."""
    try:
        return (ADDRESS_DIR / job / "end.txt").read_text()
    except OSError as e:
        return f"(no end.txt: {e})"


def details(statuses: list[ServerStatus]) -> str:
    return "; ".join(f"{s.name}: {s.detail}" for s in statuses)


def check_limits(first: str, second: str) -> None:
    out = subprocess.run([SQUEUE, "-h", "-j", f"{first},{second}", "-o", "%i|%T|%S|%l"], capture_output=True,
                         text=True).stdout  # fmt: skip
    jobs = {j.id: j for j in parse_squeue(out)}
    try:
        _, maintenance, _ = read_maintenance()
    except SystemExit as e:  # sinfo or scontrol failed on this node
        check("limits-before-maintenance", False, f"couldn't read the reservation list: {e}")
        return
    if first not in jobs or jobs[first].start is None or second not in jobs:
        check("limits-before-maintenance", False, f"squeue doesn't show job {first} running and {second}: {out!r}")
        return
    a, b = jobs[first], jobs[second]
    assert a.start is not None
    windows = {first: (a.start, a.start + a.limit), second: (a.start + a.limit, a.start + a.limit + b.limit)}
    hits = {job: reaches_into(start, end, maintenance) for job, (start, end) in windows.items()}
    planned = ", ".join(f"{job} {start:%m-%d %H:%M} to {end:%m-%d %H:%M}" for job, (start, end) in windows.items())
    announced = ", ".join(f"{w.name} {w.start:%m-%d %H:%M}" for w in maintenance) or "none announced"
    check("limits-before-maintenance", not any(hits.values()),
          f"{planned}; maintenance on the RTX nodes: {announced}"
          + "".join(f"; {job} REACHES INTO {w.name}" for job, w in hits.items() if w))  # fmt: skip
    # The study's own jobs last 7 days, so only they meet a maintenance announced for next week: the plan
    # server_jobs.py would carry out if run now, against the same reservation list.
    steps = plan([], maintenance, datetime.now().replace(second=0, microsecond=0))
    study = [(s.start, s.start + s.limit) for s in steps]
    check("study-limits-before-maintenance", not any(reaches_into(start, end, maintenance) for start, end in study),
          "if submitted now: " + ", ".join(f"{start:%m-%d %H:%M} to {end:%m-%d %H:%M} ({slurm_time(end - start)})"
                                           for start, end in study))  # fmt: skip


def run_checks(first: str, second: str) -> None:
    print(f"\n=== 1. Until job {first}'s servers answer (up to {STARTUP_SEC // 60} min)", flush=True)
    met, found = follow(answering_or_ended(first), STARTUP_SEC)
    met = met and all(s.answers for s in found)
    check("reached-from-a-cpu-node", met, f"from {socket.gethostname()}: {details(found)}"
          + ("" if met or job_state(first) else f"; job {first} ended without its servers answering"))  # fmt: skip
    if not met:
        return

    print("\n=== 2. The time limits against the reservation list", flush=True)
    check_limits(first, second)

    print(f"\n=== 3. Until job {first}'s servers are gone (Slurm's USR1 comes 5 min before its time limit)", flush=True)
    met, found = follow(lambda st: all(s.job != first for s in st) or slurm_job_runs(first) is False, GONE_SEC)
    check("first-job-removed-its-address-files", met and all(s.job is None for s in found), details(found))
    check("cpu-side-counts-them-gone", met and not any(s.answers for s in found), details(found))
    ended = wait_until_ended(first, ENDED_SEC)
    lines = end_lines(first)
    check("first-job-cleanup-at-its-time-limit", ended and "USR1" in lines and "servers stopped" in lines,
          " | ".join(lines.splitlines()))  # fmt: skip

    print(f"\n=== 4. Until the follow-up {second}'s servers answer (up to {FOLLOW_UP_SEC // 60} min)", flush=True)
    met, found = follow(answering_or_ended(second), FOLLOW_UP_SEC)
    met = met and all(s.answers for s in found)
    check("follow-up-wrote-new-address-files-and-answers", met, details(found)
          + ("" if met or job_state(second) else f"; job {second} ended without its servers answering"))  # fmt: skip
    if not met:
        return

    print(f"\n=== 5. scancel {second}: its address files go too", flush=True)
    subprocess.run(["scancel", second])
    met, found = follow(lambda st: all(s.job != second for s in st), SCANCEL_SEC)
    check("follow-up-removed-its-address-files-on-scancel", met and all(s.job is None for s in found), details(found))
    ended = wait_until_ended(second, SCANCEL_SEC)
    lines = end_lines(second)
    check("follow-up-cleanup-on-scancel", ended and "TERM" in lines, " | ".join(lines.splitlines()))
    finished = "yes" if "servers stopped" in lines else "no"
    check("follow-up-cleanup-got-to-its-end", None, f"{finished}: before Slurm's SIGKILL, KillWait seconds after TERM")


def main() -> None:
    first, second = sys.argv[1], sys.argv[2]
    print(f"CPU node {socket.gethostname()}: following server job {first}, then its follow-up {second}", flush=True)
    try:
        run_checks(first, second)
    finally:
        # The follow-up holds 5 GPUs, or waits for them: once the check is over, nothing needs it.
        if job_state(second):
            subprocess.run(["scancel", second])
            print(f"scancel {second}: the check doesn't need it any more", flush=True)
    finish()


if __name__ == "__main__":
    main()
