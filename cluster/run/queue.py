"""The queue of trials (decisions.md, "Scheduling" and "Stop reasons and retries"; ticket 21).

One rolling queue: the tasks in their seeded order, each task's variants next to each other in an order shuffled anew
for every task, and a fixed number of trials at once. Whenever one ends, the first trial in the queue takes its place.
An attempt that was an infrastructure failure is retried from scratch, up to RETRIES times, in its old place in the
queue: before any trial that hasn't started yet, so that a task's variants stay together and stopping early leaves
complete task sets.
"""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import dataclass
from typing import Any

from run.stop_reason import INFRASTRUCTURE, Stop

RETRIES = 2
# With the project share gone, say, every start would fail within seconds, and the whole queue would be unrunnable.
FAILED_STARTS = 5  # in a row, without an agent having run in between: nothing more is started


@dataclass(frozen=True)
class Place:
    """A trial's place in the queue."""

    index: int
    task: str
    variant: str

    @property
    def name(self) -> str:
        return f"{self.task}__{self.variant}"


@dataclass(frozen=True)
class Ended:
    """How an attempt ended."""

    stop: Stop
    agent_ran: bool


WhyNotStart = Callable[[Place], Awaitable["str | None"]]  # why the trial may not start now; None if it may
# Runs an attempt (its number: 1, 2 or 3) until it has ended.
RunAttempt = Callable[[Place, int], Coroutine[Any, Any, Ended]]


def places(tasks: Sequence[str], variants: Sequence[str], seed: str) -> list[Place]:
    """The queue's order. As in tasks/select_tasks.py, the shuffling sorts by a hash, so that it doesn't depend on any
    library's random numbers and anyone can recompute it."""

    def rank(task: str, variant: str) -> str:
        return hashlib.sha256(f"{seed}:{task}:{variant}".encode()).hexdigest()

    order = [(task, variant) for task in tasks for variant in sorted(variants, key=lambda v: rank(task, v))]
    return [Place(i, task, variant) for i, (task, variant) in enumerate(order)]


async def _at_any_time(place: Place) -> None:
    return None


class Queue:
    """The trials still to run, and the rules for starting and retrying them.

    earlier: how each trial's attempts in earlier CPU jobs ended. every_sec: how often a held queue asks again whether
    it may start. halted: why it stopped starting trials by itself, if it did. unrunnable: the trials out of retries."""

    def __init__(
        self,
        queue: list[Place],
        run: RunAttempt,
        *,
        at_once: int,
        every_sec: float,
        why_not_start: WhyNotStart = _at_any_time,
        earlier: dict[str, list[Stop]] | None = None,
        report: Callable[[str], None] = lambda line: None,
    ):
        self._run = run
        self._at_once = at_once
        self._every_sec = every_sec
        self._why_not_start = why_not_start
        self._report = report
        self._no_more: str | None = None
        self._held: str | None = None  # what was last reported
        self._failed_starts = 0
        self.halted: str | None = None
        self._failures = {p.name: 0 for p in queue}  # each trial's infrastructure failures so far
        self._order = {p.name: p.index for p in queue}
        self._waiting: list[Place] = []
        for place in queue:
            ended = (earlier or {}).get(place.name, [])
            self._failures[place.name] = sum(stop.reason == INFRASTRUCTURE for stop in ended)
            if self._failures[place.name] == len(ended) <= RETRIES:
                self._waiting.append(place)

    @property
    def unrunnable(self) -> list[str]:
        return [name for name in self._order if self._failures[name] > RETRIES]

    @property
    def done(self) -> bool:
        """Every trial has its result, or is out of retries."""
        return not self._waiting

    def state(self) -> str:
        """Where the queue stands, in one line."""
        left = f"{len(self._waiting)} trials still to run" if self._waiting else "no trial left to run"
        return f"{left}, {len(self.unrunnable)} unrunnable" + (f"; stopped: {self._no_more}" if self._no_more else "")

    def start_no_more(self, why: str) -> None:
        """The running attempts end; nothing new starts."""
        if self._no_more is None:
            self._no_more = why
            self._report(f"no more trials are started: {why}")

    async def run(self) -> None:
        """Run every trial to its result."""
        running: dict[asyncio.Task[Ended], Place] = {}
        try:
            while running or (self._waiting and self._no_more is None):
                held = await self._fill(running)
                if running:
                    done, _ = await asyncio.wait(
                        running, timeout=self._every_sec if held else None, return_when=asyncio.FIRST_COMPLETED
                    )
                    for attempt in sorted(done, key=lambda a: running[a].index):
                        self._ended(running.pop(attempt), attempt.result())
                elif held:
                    await asyncio.sleep(self._every_sec)
        finally:
            for attempt in running:
                attempt.cancel()
            await asyncio.gather(*running, return_exceptions=True)

    async def _fill(self, running: dict[asyncio.Task[Ended], Place]) -> bool:
        """Start trials until every place is taken; whether some is free because the queue is held."""
        while self._waiting and len(running) < self._at_once and self._no_more is None:
            why = await self._why_not_start(self._waiting[0])
            if why != self._held:
                self._report(f"starting waits: {why}" if why else "starting goes on")
                self._held = why
            if why is not None:
                return True
            if self._no_more is None:
                place = self._waiting.pop(0)
                attempt = self._failures[place.name] + 1
                running[asyncio.ensure_future(self._run(place, attempt))] = place
        return False

    def _ended(self, place: Place, ended: Ended) -> None:
        failed = ended.stop.reason == INFRASTRUCTURE
        if failed:
            self._failures[place.name] += 1
            if self._failures[place.name] <= RETRIES:
                self._waiting = sorted([*self._waiting, place], key=lambda p: p.index)
            else:
                self._report(f"{place.name} is unrunnable: {RETRIES} retries, the last {ended.stop.detail}")
        self._failed_starts = self._failed_starts + 1 if failed and not ended.agent_ran else 0
        if self._failed_starts >= FAILED_STARTS and self.halted is None:
            self.halted = f"{self._failed_starts} attempts in a row failed before their agent ran: {ended.stop.detail}"
            self.start_no_more(self.halted)
