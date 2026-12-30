"""The job's memory and the node's RAM disk, as the job guard reads them (run/guard.py; ticket 21).

Slurm puts every process of a job into one cgroup: the kernel keeps count of their memory, files in node RAM (/dev/shm)
included, and kills processes when it reaches the job's --mem. Only the job's own cgroup has that limit; the ones inside
it, where this process is, have none (context/cluster.md, "Job cgroup").
"""

import os
from pathlib import Path

CGROUPS, OWN_CGROUP = Path("/sys/fs/cgroup"), Path("/proc/self/cgroup")
SHM = Path("/dev/shm")
# Memory counted for the job that the kernel takes back before it kills anything: files it read or wrote, cached, and
# caches of its own. Files in node RAM aren't in these: they are counted as shared memory.
RECLAIMABLE = ("inactive_file", "active_file", "slab_reclaimable")


class JobNode:
    def __init__(self, *, root: Path = CGROUPS, own: Path = OWN_CGROUP, shm: Path = SHM):
        self._cgroup, self.limit = _limited(root, own.read_text())
        self._shm = shm

    @property
    def cgroup(self) -> Path:
        return self._cgroup

    def used(self) -> int:
        """The job's memory that the kernel can't take back by itself."""
        stat = dict(line.split() for line in (self._cgroup / "memory.stat").read_text().splitlines())
        current = int((self._cgroup / "memory.current").read_text())
        return current - sum(int(stat.get(name, 0)) for name in RECLAIMABLE)

    def shm_free(self) -> int:
        """The free space in /dev/shm, which every job on the node shares."""
        stat = os.statvfs(self._shm)
        return stat.f_bavail * stat.f_frsize


def _limited(root: Path, own: str) -> tuple[Path, int]:
    """The nearest cgroup above (or at) the one named in own that has a memory limit, and the limit."""
    path = next(line.removeprefix("0::") for line in own.splitlines() if line.startswith("0::"))
    folder = root / path.lstrip("/")
    for cgroup in [folder, *folder.parents]:
        try:
            limit = (cgroup / "memory.max").read_text().strip()
        except OSError:
            continue
        if limit.isdigit():
            return cgroup, int(limit)
        if cgroup == root:
            break
    raise RuntimeError(f"No memory limit found at or above {folder}: the job guard can't run")
