"""A trial container's limits (decisions.md, "Limits"; ticket 20): their values, and how the programs in the container
are started with them. backend/watchdogs.py checks the disk and memory ones while the trial runs, backend/cores.py hands
out the cores.

There are no per-container cgroups and no RLIMIT_AS (technical-notes.md, "Limits without per-container cgroups").
"""

import math
from dataclasses import dataclass

MIB = 1024**2
FILE_BYTES = 5 * 1024 * MIB  # the biggest file a program in the container may write (RLIMIT_FSIZE)
PROCESSES = 4096  # processes and threads in the container at once (RLIMIT_NPROC counts both)


@dataclass(frozen=True)
class Limits:
    disk_bytes: int  # the container's folder in node RAM: 2x the declared storage
    memory_bytes: int  # all processes of the container together: 2x the declared memory
    file_bytes: int
    processes: int
    cores: int  # whole cores, both hyperthreads of each


def limits_for(cpus: float | None, memory_mb: int | None, storage_mb: int | None) -> Limits:
    """The limits of a task that declares these resources (task.toml, with Harbor's overrides applied)."""
    if not cpus or not memory_mb or not storage_mb:
        missing = [n for n, v in (("cpus", cpus), ("memory_mb", memory_mb), ("storage_mb", storage_mb)) if not v]
        raise ValueError(f"The task declares no {', '.join(missing)}: no limit can be set from it")
    return Limits(
        disk_bytes=2 * storage_mb * MIB,
        memory_bytes=2 * memory_mb * MIB,
        file_bytes=FILE_BYTES,
        processes=PROCESSES,
        cores=math.ceil(cpus),
    )


# The node's and the image's programs that set the limits. The image's is in its base layer, and called by its full path:
# an agent may put another one first on its PATH.
NODE_PROGRAMS = ("choom", "taskset")
PRLIMIT = "/usr/bin/prlimit"
OOM_SCORE_ADJ = 1000  # "kill me first": the highest score, so the kernel takes the container before Harbor and the relays


def pinned(cpus: list[int]) -> list[str]:
    """The start of a command that runs on these CPUs only."""
    return ["taskset", "-c", ",".join(map(str, cpus))]


def start_with(limits: Limits, cpus: list[int], enroot: list[str], argv: list[str]) -> list[str]:
    """The command that runs argv in the container through the enroot command given, with the limits.

    Every program in the container inherits them from the one it was started by, pid 1 included. The score and the
    CPUs are set on the node, so they don't depend on the image. The process cap has to be set inside: the kernel
    counts it per user namespace there, so it caps this container only. Set on the node, it would be compared with the
    number of processes the user has on the whole node. Root inside can't raise either cap again, but can give a
    process other CPUs of the job, and a score of 0."""
    caps = [f"--nproc={limits.processes}:{limits.processes}", f"--fsize={limits.file_bytes}:{limits.file_bytes}"]
    return [
        "choom", "-n", str(OOM_SCORE_ADJ), "--", *pinned(cpus),
        *enroot, PRLIMIT, *caps, "--", *argv,
    ]  # fmt: skip


def seen_inside(limits: Limits, cpus: list[int]) -> dict[str, object]:
    """What a program started with start_with has, as the self-check sees it inside (backend/self_check.py)."""
    return {
        "processes": [limits.processes, limits.processes],
        "file_bytes": [limits.file_bytes, limits.file_bytes],
        "cpus": cpus,
        "oom_score_adj": OOM_SCORE_ADJ,
    }
