"""The job's own guard (decisions.md, "Limits", the job's two rows; ticket 21). Every 2 s, one watchdog:

- at 90 % of the job's memory (--mem), the trial using the most memory, its files and processes together, is stopped, so
  that the kernel doesn't kill processes all over the job. The trial is an infrastructure failure, or a cap hit if it
  took more than its task declares, memory plus storage;
- with under 5 GB free in /dev/shm, which the node's other jobs share, every running trial is stopped as an
  infrastructure failure: in any of them, a write may have failed (your choice, 2026-11-30).

No trial starts that would bring either one about.
"""

import asyncio
import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from run.stop_reason import CAP_HIT, INFRASTRUCTURE, Stop

GIB = 1024**3
EVERY_SEC = 2
ACT_AT = 0.9  # of the job's memory
SHM_FREE_MIN = 5 * GIB
START_ROOM = 9 * GIB  # what a new trial may take: the most any kept task had in RAM was 8.8 GiB (job 3486686)
# A stopped trial's processes are killed at once, but its files stay in RAM until its logs are copied out. After this
# long, the next trial may be stopped although it hasn't gone.
GOING_SEC = 30
MEMORY_GUARD, SHM_GUARD = "job memory guard", "/dev/shm nearly full"


class Node(Protocol):
    """The job's memory, and /dev/shm (run/node.py)."""

    @property
    def limit(self) -> int: ...

    def used(self) -> int: ...

    def shm_free(self) -> int: ...


class Attempt(Protocol):
    """A running attempt at a trial (run/attempt.py)."""

    @property
    def name(self) -> str: ...

    @property
    def declared_bytes(self) -> int: ...  # the task's declared memory plus storage

    async def memory_used(self) -> int: ...  # its files in RAM and its processes' memory

    # Asks for it and returns at once. free_ram: nothing may hold its RAM longer than the stop must (no archive).
    def stop(self, stop: Stop, *, free_ram: bool = False) -> None: ...


class JobGuard:
    def __init__(
        self,
        node: Node,
        running: Callable[[], list[Attempt]],
        *,
        starting: Callable[[], int],
        record: Path,
        clock: Callable[[], float] = time.monotonic,
        report: Callable[[str], None] = logging.getLogger(__name__).warning,
    ):
        """running: the attempts that run now. starting: how many of them, or about to be, have no container up yet."""
        self._starting = starting
        self._node = node
        self._running = running
        self._path = record
        self._clock = clock
        self._report = report
        self._checked_at: float | None = None
        self._going: dict[Attempt, float] = {}  # the attempts stopped and not gone yet, and when they were stopped
        self._record: dict[str, Any] = {
            "limit_bytes": node.limit,
            "peak_used_bytes": 0,
            "least_shm_free_bytes": None,
            "slowest_check_sec": 0.0,
            "longest_gap_sec": 0.0,
            "failed_checks": 0,
            "events": [],
        }

    async def watch(self) -> None:
        """Check every 2 s, until cancelled."""
        while True:
            try:
                await self.check()
            except Exception as e:  # one failed measurement mustn't leave the job without its guard
                self._record["failed_checks"] += 1
                if self._record["failed_checks"] == 1:
                    self._report(f"the job guard's check failed: {type(e).__name__}: {e}")
            await asyncio.sleep(EVERY_SEC)

    async def check(self) -> None:
        t0 = time.monotonic()
        now, before = self._clock(), self._checked_at
        self._checked_at = now
        # Anything that held the whole program up shows here: the guard's own checks are quick.
        gap = round(now - before, 3) if before is not None else 0.0
        longer = gap > self._record["longest_gap_sec"]
        if longer:
            self._record["longest_gap_sec"] = gap
        used, free = self._node.used(), self._node.shm_free()
        least = self._record["least_shm_free_bytes"]
        peak = used > self._record["peak_used_bytes"] or least is None or free < least
        self._record["peak_used_bytes"] = max(self._record["peak_used_bytes"], used)
        self._record["least_shm_free_bytes"] = free if least is None else min(least, free)
        there = self._running()
        self._going = {attempt: at for attempt, at in self._going.items() if attempt in there}
        running = [a for a in there if a not in self._going]
        if free < SHM_FREE_MIN:
            self._stop(SHM_GUARD, {a: 0 for a in running}, used, free, INFRASTRUCTURE)
        elif used > ACT_AT * self._node.limit and running and not self._one_is_going():
            took = {a: await self._measure(a) for a in running}
            biggest = max(took, key=lambda a: took[a])
            over = took[biggest] > biggest.declared_bytes
            self._stop(MEMORY_GUARD, {biggest: took[biggest]}, used, free, CAP_HIT if over else INFRASTRUCTURE)
        self._record["slowest_check_sec"] = max(self._record["slowest_check_sec"], round(time.monotonic() - t0, 3))
        if peak or longer:
            self._write()

    def _one_is_going(self) -> bool:
        return any(self._clock() - at < GOING_SEC for at in self._going.values())

    async def _measure(self, attempt: Attempt) -> int:
        try:
            return await attempt.memory_used()
        except Exception as e:  # e.g. its container has just gone
            self._report(f"{attempt.name} couldn't be measured: {type(e).__name__}: {e}")
            return 0

    def _stop(self, what: str, attempts: dict[Attempt, int], used: int, free: int, reason: str) -> None:
        for attempt in attempts:
            attempt.stop(Stop(reason, what), free_ram=True)
            self._going[attempt] = self._clock()
        if attempts:
            stopped = {a.name: took for a, took in attempts.items()}
            self._record["events"].append({"time": time.time(), "what": what, "stopped": stopped, "used_bytes": used,
                                           "shm_free_bytes": free})  # fmt: skip
            self._report(f"{what}: stopped {', '.join(stopped)} (the job uses {used / GIB:.1f} GiB of "
                         f"{self._node.limit / GIB:.0f}, {free / GIB:.1f} GiB free in /dev/shm)")  # fmt: skip
            self._write()

    def why_not_start(self) -> str | None:
        """Why no new trial may start now; None if it may. Trials whose images are still being unpacked don't use the
        memory yet that they will take."""
        free, used = self._node.shm_free(), self._node.used()
        room = START_ROOM * (1 + self._starting())
        if free - room < SHM_FREE_MIN:
            return f"only {free / GIB:.0f} GiB free in /dev/shm, and {room / GIB:.0f} needed for the trials that start"
        if used + room > ACT_AT * self._node.limit:
            return (f"the job uses {used / GIB:.0f} GiB of its {self._node.limit / GIB:.0f} GiB of memory, and the "
                    f"trials that start need {room / GIB:.0f}")  # fmt: skip
        return None

    def _write(self) -> None:
        try:
            self._path.write_text(json.dumps(self._record, indent=1) + "\n")
        except OSError as e:  # the share is full or gone: the guard still holds
            self._report(f"{self._path} couldn't be written: {e}")
