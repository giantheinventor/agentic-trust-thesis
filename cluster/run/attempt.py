"""One attempt at a trial, run as one Harbor trial (ticket 21): it is watched while it runs, can be stopped from outside,
and ends in the ledger with exactly one stop reason.

The study starts Harbor's trials itself rather than through `harbor run`, whose queue throws a failed attempt's folder
away before it retries (trial/queue.py), and with it the tokens it had cost.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable, Coroutine
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from run.ledger import Ledger
from run.queue import Ended, Place
from run.stop_reason import INFRASTRUCTURE, Stop, first_line, is_server_down, server_down, stop_of
from trial_folder import RECORD, TrialFolder


class HarborTrial(Protocol):
    """A Harbor trial with the study's backend (run/study.py)."""

    @property
    def declared_bytes(self) -> int: ...  # the task's declared memory plus storage

    async def run(self) -> None: ...  # returns or raises only once its container is gone

    def on_up(self, call: Callable[[], None]) -> None: ...  # calls it once the container is up and the agent starts

    async def memory_used(self) -> int: ...

    def drop_archive(self) -> None: ...  # its container isn't archived, nor written on if it is being archived


MakeTrial = Callable[[Place, Path], Awaitable[HarborTrial]]  # makes the trial that will run in the folder given


class RunningAttempt:
    """An attempt as the job's guard sees it (run/guard.py)."""

    def __init__(self, name: str, trial: HarborTrial, task: asyncio.Task[None]):
        self.name = name
        self.stopped: Stop | None = None  # what it was stopped for, if it was
        self._trial = trial
        self._task = task

    @property
    def declared_bytes(self) -> int:
        return self._trial.declared_bytes

    async def memory_used(self) -> int:
        return await self._trial.memory_used()

    def stop(self, stop: Stop, *, free_ram: bool = False) -> None:
        """Stop it for that reason, unless it is being stopped already: a second cancellation would cut off what Harbor
        does after the first, copying the logs out and deleting the container. free_ram: the job's guard wants its RAM
        back, so its container isn't archived (the pilot's), also if it is being stopped already and the archive is
        being written: that holds its RAM."""
        if free_ram:
            self._trial.drop_archive()
        if self.stopped is None and not self._task.done():
            self.stopped = stop
            self._task.cancel()


class Attempts:
    """Runs attempts, and knows those that run now."""

    def __init__(self, make: MakeTrial, ledger: Ledger, *, report: Callable[[str], None], watch_every_sec: float = 2):
        self.running: list[RunningAttempt] = []
        self._make = make
        self._ledger = ledger
        self._report = report
        self._watch_every_sec = watch_every_sec
        self._starting: set[str] = set()  # the trials asked for whose containers aren't up yet
        self._stopping: Stop | None = None

    @property
    def starting(self) -> int:
        return len(self._starting)

    def stop_all(self, stop: Stop) -> None:
        """Stop every attempt that runs, and every one that starts from now on."""
        self._stopping = self._stopping or stop
        for attempt in self.running:
            attempt.stop(stop)

    def run(self, place: Place, number: int) -> Coroutine[Any, Any, Ended]:
        """Run an attempt until it has ended. Never raises: what goes wrong is its stop reason. It counts as starting from
        this call on, not from its first step, so the next trial isn't let in as if it weren't there."""
        self._starting.add(place.name)
        return self._attempt(place, number)

    async def _attempt(self, place: Place, number: int) -> Ended:
        try:
            # Read only once the trial has ended, by its stop reason and the ledger: each file once
            files = TrialFolder(self._ledger.begin(place, number, _now()))
            self._report(f"{place.name}, attempt {number}: started")
            stop = await self._stop_reason(place, files)
            agent_ran = await asyncio.to_thread(self._ledger.end, place, number, stop, _now(), files)
        except Exception as e:  # the share is full or gone, say
            stop, agent_ran = Stop(INFRASTRUCTURE, first_line(f"not recorded: {type(e).__name__}: {e}")), False
        finally:
            self._starting.discard(place.name)
        self._report(f"{place.name}, attempt {number}: {stop.reason} ({stop.detail})")
        return Ended(stop, agent_ran)

    async def _stop_reason(self, place: Place, files: TrialFolder) -> Stop:
        """Run the trial to its end; its stop reason."""
        try:
            stopped = await self._run(place, files.path)
        except Exception as e:  # Harbor couldn't make the trial, or failed outside of what it catches itself
            stopped = Stop(INFRASTRUCTURE, first_line(f"{type(e).__name__}: {e}"))
        try:
            return await asyncio.to_thread(stop_of, files, stopped)  # it copies a database of up to 40 MB
        except Exception as e:  # something in the folder has a form nobody thought of
            return Stop(INFRASTRUCTURE, first_line(f"its folder can't be read: {type(e).__name__}: {e}"))

    async def _run(self, place: Place, folder: Path) -> Stop | None:
        """Run the trial; what it was stopped for, if it was."""
        trial = await self._make(place, folder)
        task = asyncio.create_task(trial.run())
        attempt = RunningAttempt(place.name, trial, task)
        self.running.append(attempt)
        trial.on_up(lambda: self._starting.discard(place.name))
        if self._stopping is not None:  # it was being made when the others were stopped
            attempt.stop(self._stopping)
        watch = asyncio.create_task(self._watch_record(attempt, folder / RECORD))
        try:
            await asyncio.wait([task])
        except asyncio.CancelledError:
            # The study itself is broken off: the container mustn't go on without it. The attempt gets no stop reason
            # here; the next start of the study finds it without one (Ledger.sweep).
            attempt.stop(Stop(INFRASTRUCTURE, "the study was broken off"))
            await asyncio.wait([task])
            raise
        finally:
            watch.cancel()
            self.running.remove(attempt)
        if not task.cancelled() and (error := task.exception()) is not None:
            raise error
        return attempt.stopped

    async def _watch_record(self, attempt: RunningAttempt, record: Path) -> None:
        """Stop the attempt as soon as the relay's record has a request that found its model server down: it will be
        retried, so letting it run on would only cost time."""
        read = 0
        while True:
            await asyncio.sleep(self._watch_every_sec)
            lines, read = _new_lines(record, read)
            for line in lines:
                if is_server_down(line):
                    attempt.stop(Stop(INFRASTRUCTURE, server_down(line)))


def _new_lines(file: Path, start: int) -> tuple[list[dict], int]:
    """The JSON lines that were completed after the byte at start, and where to go on."""
    try:
        with file.open("rb") as f:
            f.seek(start)
            data = f.read()
    except OSError:
        return [], start
    whole = data[: data.rfind(b"\n") + 1]
    found = []
    for line in whole.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            found.append(value)
    return found, start + len(whole)


def _now() -> datetime:
    return datetime.now(UTC)
