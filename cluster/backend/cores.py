"""Which CPUs each trial gets (decisions.md, "Limits", the CPU row; ticket 20)."""

import fcntl
import functools
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

SYS_CPUS = Path("/sys/devices/system/cpu")

Core = tuple[int, ...]  # the CPUs that are threads of one core


def cores_among(cpus: set[int], sys: Path = SYS_CPUS) -> list[Core]:
    """The cores the given CPUs belong to, each with those of its threads that are among them."""
    return sorted({tuple(sorted(_listed(sys / f"cpu{cpu}/topology/thread_siblings_list") & cpus)) for cpu in cpus})


def _listed(file: Path) -> set[int]:
    """A CPU list as the kernel writes it: "0,64" or "0-1"."""
    cpus: set[int] = set()
    for part in file.read_text().strip().split(","):
        first, _, last = part.partition("-")
        cpus |= set(range(int(first), int(last or first) + 1))
    return cpus


@dataclass
class TakenCores:
    """The CPUs a trial has to itself, until it gives them back or its Harbor process ends."""

    cpus: list[int]
    locks: list[IO[bytes]] = field(default_factory=list)

    def give_back(self) -> None:
        for lock in self.locks:
            lock.close()
        self.locks = []


class CorePool:
    """A Slurm job's cores, handed out to its trials. The first is never handed out: it's for Harbor, the relays and the
    watchdogs (decisions.md, "Two Slurm jobs").

    A job may run several Harbor processes at once (check-variants.sh does), so a core is taken by locking its file in
    a folder they share. The kernel drops a process's locks when it ends, however it ends."""

    def __init__(self, cores: list[Core], locks: Path):
        self._cores = cores
        self._locks = locks

    @property
    def count(self) -> int:
        """How many cores it can hand out."""
        return len(self._cores) - 1

    def take(self, count: int) -> TakenCores:
        """The CPUs of count free cores. Raises RuntimeError if there aren't as many."""
        self._locks.mkdir(mode=0o700, parents=True, exist_ok=True)
        taken = TakenCores([])
        cores = 0
        for core in self._cores[1:]:
            if cores < count and (lock := self._lock(core)) is not None:
                taken.locks.append(lock)
                taken.cpus = sorted([*taken.cpus, *core])
                cores += 1
        if cores < count:
            taken.give_back()
            raise RuntimeError(
                f"The trial needs {count} core{'s' if count > 1 else ''}, but {cores} are free: the job has "
                f"{len(self._cores)} cores, 1 of them for Harbor, and {len(self._cores) - 1 - cores} are in use by "
                "other trials. Run fewer trials at once, or give the job more CPUs (sbatch -c: 2 per trial and core, "
                "plus 2)"
            )
        return taken

    def _lock(self, core: Core) -> IO[bytes] | None:
        lock = (self._locks / f"core-{core[0]}").open("ab")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            return None
        return lock


@functools.cache
def job_cores() -> CorePool:
    """This Slurm job's cores. Slurm gives a job whole cores and holds its processes to them (sched_getaffinity)."""
    cpus = os.sched_getaffinity(0)  # ty: ignore[missing-attribute]  (Linux only)
    job = os.environ.get("SLURM_JOB_ID", os.getpid())
    return CorePool(cores_among(cpus), Path(f"/dev/shm/agentic-trust-{job}-cores"))
