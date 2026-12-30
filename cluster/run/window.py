"""Whether a restart is too near for a new trial (decisions.md, "Two Slurm jobs"; ticket 21).

No trial starts one maximum trial length before a planned restart of the model servers (the end of their Slurm job) or
before the CPU job's own end: it could run into it, and would be an infrastructure failure. The ends are read from Slurm
each time, since a job's limit can be lowered (serve/server_jobs.py does, before a maintenance).
"""

import subprocess
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta

from harbor.models.task.task import Task

from backend.servers import SQUEUE
from serve.server_jobs import EARLY_SIGNAL

# Slurm signals the server job this long before its limit, and serve.sh then stops its servers.
SERVER_STOPS_EARLY = timedelta(seconds=int(EARLY_SIGNAL.rpartition("@")[2]))
# The study's job is submitted with --signal=B:USR1@600 (run/README.md): what still runs then is stopped, and its logs are
# copied out of node RAM.
JOB_STOPS_EARLY = timedelta(minutes=10)
AGENT_SETUP_SEC = 360  # Harbor's default limit for setting up the agent; with the bundle's OpenCode it's seconds

JobEnd = Callable[[str], "str | None"]  # a job's end as squeue prints it; None if Slurm doesn't answer


def squeue_end(job: str) -> str | None:
    """The end of job, as Slurm plans it (its start plus its time limit)."""
    try:
        done = subprocess.run([SQUEUE, "-h", "-j", job, "-o", "%e"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def parse_end(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text.strip())
    except ValueError:
        return None


def longest_trial(task: Task, agent_timeout_multiplier: float) -> timedelta:
    """The longest a trial of the task can take: its start, the agent's setup and time limit, and grading."""
    config = task.config
    agent = (config.agent.timeout_sec or 0) * agent_timeout_multiplier
    start = config.environment.build_timeout_sec + AGENT_SETUP_SEC
    return timedelta(seconds=start + agent + config.verifier.timeout_sec)


class Window:
    def __init__(self, *, job_end: JobEnd = squeue_end, own_job: str | None):
        """own_job: the CPU job this runs in; None outside Slurm."""
        self._job_end = job_end
        self._own_job = own_job
        self._known: dict[str, datetime] = {}  # what Slurm said last, for when it doesn't answer

    def why_not(self, server_jobs: Iterable[str], now: datetime, longest: timedelta) -> str | None:
        """Why a trial that can take as long as longest may not start now, with the models served by server_jobs; None
        if it may."""
        restarts = [(f"server job {job}", job, SERVER_STOPS_EARLY) for job in dict.fromkeys(server_jobs)]
        if self._own_job is not None:
            restarts.append((f"this CPU job {self._own_job}", self._own_job, JOB_STOPS_EARLY))
        for name, job, early in restarts:
            end = self._end_of(job)
            if end is None:
                return f"Slurm doesn't say when {name} ends"
            if now + longest > end - early:
                minutes = round(longest.total_seconds() / 60)
                return f"{name} stops at {end - early:%Y-%m-%d %H:%M}, and a trial can take {minutes} minutes"
        return None

    def _end_of(self, job: str) -> datetime | None:
        end = parse_end(self._job_end(job) or "")
        if end is not None:
            self._known[job] = end
        return self._known.get(job)
