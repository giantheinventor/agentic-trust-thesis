"""Whether a trial may start now (decisions.md, "Two Slurm jobs" and "Limits"; ticket 21)."""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from backend.servers import JobRuns, ask_server, request_problem, slurm_job_runs
from run.queue import Place
from run.window import Window

SERVERS = ("glm", "qwen")  # no trial starts before both answer, in every variant
REQUEST_TIMEOUT_SEC = 120  # a request of one token, at a server under load


class Guard(Protocol):
    def why_not_start(self) -> str | None: ...


class Gate:
    """Whether a trial may start now: there is memory for it, the bundle is as built, both servers answer a request, and
    no restart is near."""

    def __init__(
        self,
        *,
        address_dir: Path,
        key: str,
        guard: Guard,
        window: Window,
        longest: dict[str, timedelta],
        bundle_problem: Callable[[], str | None],
        job_runs: JobRuns = slurm_job_runs,
        probe_timeout_sec: float = REQUEST_TIMEOUT_SEC,
    ):
        """longest: how long a trial of each task can take. bundle_problem: what is wrong with the bundle, or None; it may
        block."""
        self._address_dir = address_dir
        self._key = key
        self._guard = guard
        self._window = window
        self._longest = longest
        self._bundle_problem = bundle_problem
        self._job_runs = job_runs
        self._probe_timeout_sec = probe_timeout_sec

    async def why_not_start(self, place: Place) -> str | None:
        """Why the trial may not start now; None if it may."""
        if (why := self._guard.why_not_start() or await asyncio.to_thread(self._bundle_problem)) is not None:
            return why
        statuses = await asyncio.gather(
            *(ask_server(name, self._address_dir, self._key, job_runs=self._job_runs) for name in SERVERS)
        )
        for status in statuses:
            if not status.answers:
                return f"{status.name}: {status.detail}"
        timeout = self._probe_timeout_sec
        problems = await asyncio.gather(
            *(request_problem(name, self._address_dir, self._key, timeout_sec=timeout) for name in SERVERS)
        )
        for problem in problems:
            if problem is not None:
                return problem
        jobs = [status.job for status in statuses if status.job is not None]
        return await asyncio.to_thread(self._window.why_not, jobs, datetime.now(), self._longest[place.task])
