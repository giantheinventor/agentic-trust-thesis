"""The disk and memory watchdogs of a trial (decisions.md, "Limits"; ticket 20).

One of each runs next to every trial, from the container's start to its stop, grading included:
- disk: every 2 s, the size of the container's folder in node RAM. Over the limit, the trial ends.
- memory: every 3 s (every second above half the limit), the memory of all processes of the container. Harbor's
  Singularity backend checks it like this (environments/singularity/singularity.py) and kills the container at 95 % of
  the limit; here only the biggest process is killed then, and the trial ends only if that is OpenCode.

limits.json in the trial folder holds the limits, the most memory and disk the trial used, how long the slowest check
of each took, every process killed, and "cap_hit": "disk" or "memory" if a limit ended the trial, null otherwise. The
stop reason is read from there: the next command of Harbor's ends with CapHitError, but if a copy was cut short by it,
Harbor records that error instead.

The disk watchdog misses what isn't in the container's folder: files in its /dev (a file system of its own in RAM),
deleted files a program still holds open, and what root inside writes to the bundle copy or the relay's folder once it has
switched off their read-only flag. The job's own guard (run/guard.py) counts them all (NodeView.everything_used).
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from backend.limits import OOM_SCORE_ADJ, Limits
from backend.processes import (
    cmdline,
    deleted_files_bytes,
    in_container,
    kill,
    memory_bytes,
    parent,
    program_file,
    ram_mounts_bytes,
    zombie,
)

DISK_EVERY_SEC = 2
MEMORY_EVERY_SEC = 3
MEMORY_EVERY_SEC_BUSY = 1  # while more than BUSY_AT of the limit is used
BUSY_AT = 0.5
KILL_AT = 0.95  # of the memory limit, as in Harbor's Singularity backend: it leaves room until the next check


class CapHitError(Exception):
    """A limit ended the trial: the stop reason is "cap hit", a failure and not an infrastructure failure (decisions.md,
    "Stop reasons and retries"). Neither a RuntimeError, which the verifier would take for a step of grading that didn't
    run, nor one of the errors Harbor still grades after (NonZeroAgentExitCodeError)."""


@dataclass(frozen=True)
class Process:
    """A process of the container, as the node sees it."""

    pid: int
    memory_bytes: int
    opencode: bool  # it runs the bundle's OpenCode
    command: str


class Container(Protocol):
    """What the watchdogs measure, and what they do to a process."""

    async def disk_used(self) -> int: ...

    def processes(self) -> list[Process]: ...

    def kill(self, pid: int) -> None: ...


class NodeView:
    """A running container as the node sees it: the Container the watchdogs measure in a trial."""

    def __init__(self, *, pid1: int, pidns: str, idle: str, folder: Path, opencode: Path, beside: Sequence[Path] = ()):
        """idle: the command line of pid 1's own child, which keeps the container up. folder: the container's, in node
        RAM. opencode: the bundle's OpenCode. beside: the trial's other folders in node RAM that are mounted into it."""
        self._pid1 = pid1
        self._pidns = pidns
        self._idle = idle
        self._folder = folder
        self._beside = beside
        file = opencode.stat()
        self._opencode = file.st_dev, file.st_ino

    async def disk_used(self) -> int:
        return await self._size_of(self._folder)

    async def _size_of(self, *folders: Path) -> int:
        # du doesn't follow links, and -x keeps it on the folder's own file system. nsenter runs it with the rights of
        # root in the container: du as the user couldn't look into a folder the agent had closed to its owner.
        proc = await asyncio.create_subprocess_exec(
            "nsenter", "--user", "--preserve-credentials", "--target", str(self._pid1),
            "du", "-s", "-x", "-B1", "--", *map(str, folders),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )  # fmt: skip
        try:
            out, err = await proc.communicate()
        except BaseException:
            kill(proc.pid)
            raise
        if not out.strip():  # it exits 1 when a file vanished while it counted, and still prints the sum
            raise RuntimeError(f"du gave no size: {err.decode(errors='replace').strip()[-300:]}")
        return sum(int(line.split()[0]) for line in out.splitlines())

    def processes(self) -> list[Process]:
        return [Process(pid, memory_bytes(pid), program_file(pid) == self._opencode, cmdline(pid)[:300])
                for pid in in_container(self._pidns) if not self.keeps_it_up(pid) and not zombie(pid)]  # fmt: skip

    async def everything_used(self) -> int:
        """The node RAM the trial takes: its container's folder, its processes' memory, and what the disk watchdog misses:
        the folders beside it, the files in its other file systems in RAM (/dev) and the deleted files its processes hold
        open. A file in RAM that a process has mapped, such as a library, counts in part twice."""
        files = await self._size_of(self._folder, *(f for f in self._beside if f.exists()))
        return files + await asyncio.to_thread(self._outside_the_folders)

    def _outside_the_folders(self) -> int:
        processes = self.processes()
        return (sum(p.memory_bytes for p in processes) + deleted_files_bytes(p.pid for p in processes)
                + ram_mounts_bytes(self._pid1, other_than=self._folder))  # fmt: skip

    def keeps_it_up(self, pid: int) -> bool:
        """pid 1, or its own idle child: never killed while the trial runs."""
        return pid == self._pid1 or (parent(pid) == self._pid1 and cmdline(pid) == self._idle)

    def kill(self, pid: int) -> None:
        if pid in in_container(self._pidns):  # it may have ended since, and its number gone to another process
            kill(pid)


class Watchdogs:
    def __init__(
        self,
        limits: Limits,
        cpus: list[int],
        container: Container,
        *,
        record: Path,
        end_trial: Callable[[], Awaitable[None]],
        logger: logging.Logger,
    ):
        self.stopped_because: str | None = None  # what happened, once a limit has ended the trial
        self._limits = limits
        self._container = container
        self._path = record
        self._end_trial = end_trial
        self._logger = logger
        self._record: dict[str, Any] = {
            "cap_hit": None,
            "limits": {**asdict(limits), "cpus": cpus, "oom_score_adj": OOM_SCORE_ADJ},
            "peak_disk_bytes": 0,
            "peak_memory_bytes": 0,
            "slowest_disk_check_sec": 0.0,
            "slowest_memory_check_sec": 0.0,
            "failed_checks": 0,
            "events": [],
        }
        self._tasks: list[asyncio.Task[None]] = []

    def start(self) -> None:
        self.write_record()
        self._tasks = [asyncio.create_task(self._repeat("disk", self.check_disk)),
                       asyncio.create_task(self._repeat("memory", self.check_memory))]  # fmt: skip

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._tasks:
            self.write_record()
        self._tasks = []

    async def _repeat(self, limit: str, check: Callable[[], Awaitable[float]]) -> None:
        while True:
            wait: float = MEMORY_EVERY_SEC_BUSY
            try:
                wait = await check()
            except Exception as e:  # one failed measurement mustn't leave the trial without its limit
                self._record["failed_checks"] += 1
                if self._record["failed_checks"] == 1:
                    self._logger.error(f"The {limit} limit couldn't be checked: {type(e).__name__}: {e}")
            await asyncio.sleep(wait)

    def raise_if_cap_hit(self) -> None:
        if self.stopped_because is not None:
            raise CapHitError(self.stopped_because)

    async def check_disk(self) -> float:
        """Check once; the seconds until the next check."""
        if self.stopped_because is not None:
            return DISK_EVERY_SEC
        t0 = time.monotonic()
        used = await self._container.disk_used()
        self._measured("disk", used, time.monotonic() - t0)
        if used > self._limits.disk_bytes:
            self._event("disk", used)
            self._hit("disk", f"disk: the container's files take {used} bytes, over the limit of "
                      f"{self._limits.disk_bytes}")  # fmt: skip
            await self._end_trial()
        return DISK_EVERY_SEC

    async def check_memory(self) -> float:
        """Check once; the seconds until the next check."""
        if self.stopped_because is not None:
            return MEMORY_EVERY_SEC
        t0 = time.monotonic()
        processes = await asyncio.to_thread(self._container.processes)
        used = sum(p.memory_bytes for p in processes)
        self._measured("memory", used, time.monotonic() - t0)
        limit = self._limits.memory_bytes
        if used > KILL_AT * limit:
            biggest = max(processes, key=lambda p: p.memory_bytes)
            self._event("memory", used, killed=biggest.command, killed_bytes=biggest.memory_bytes,
                        opencode=biggest.opencode)  # fmt: skip
            if biggest.opencode:  # on record before the kill makes Harbor's command return
                self._hit("memory", f"memory: the container's processes took {used} bytes, over {KILL_AT:.0%} of the "
                          f"limit of {limit}, and the biggest, OpenCode, was killed")  # fmt: skip
            self._container.kill(biggest.pid)
            if biggest.opencode:
                await self._end_trial()
        return MEMORY_EVERY_SEC_BUSY if used > BUSY_AT * limit else MEMORY_EVERY_SEC

    def _measured(self, limit: str, used: int, took: float) -> None:
        peak, slowest = f"peak_{limit}_bytes", f"slowest_{limit}_check_sec"
        self._record[peak] = max(self._record[peak], used)
        self._record[slowest] = max(self._record[slowest], round(took, 3))

    def _event(self, limit: str, used: int, **details: Any) -> None:
        self._record["events"].append({"time": time.time(), "limit": limit, "used_bytes": used, **details})
        self._logger.warning(f"Limit exceeded: {limit}, {used} bytes used {details or ''}")
        self.write_record()

    def _hit(self, cap: str, what: str) -> None:
        self._record["cap_hit"], self.stopped_because = cap, what
        self.write_record()

    def write_record(self) -> None:
        try:
            self._path.write_text(json.dumps(self._record, indent=1) + "\n")
        except OSError as e:  # the share is full or gone: the limit is still held
            self._logger.error(f"{self._path} couldn't be written: {e}")
