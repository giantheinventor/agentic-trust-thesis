"""The job's memory as the kernel's accounting of the job (its cgroup) shows it (run/node.py; ticket 21), in a hand-made
folder laid out as on the cluster: a limit only at the job's own level (context/cluster.md, "Job cgroup")."""

from pathlib import Path

import pytest

from run.node import JobNode

GIB = 1024**3
OWN = "/system.slice/cx19_slurmstepd.scope/job_3486685/step_batch/user/task_0"


def cgroups(tmp_path: Path, limit: str = str(100 * GIB), stat: str | None = None) -> Path:
    """A cgroup tree as the job's main process sees it, and /proc/self/cgroup's line."""
    for part in (Path(OWN), *Path(OWN).parents):
        folder = tmp_path / str(part).lstrip("/")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "memory.max").write_text("max\n")
    job = tmp_path / "system.slice/cx19_slurmstepd.scope/job_3486685"
    (job / "memory.max").write_text(limit + "\n")
    (job / "memory.current").write_text(f"{60 * GIB}\n")
    (job / "memory.stat").write_text(stat or f"anon {20 * GIB}\nfile {38 * GIB}\nshmem {30 * GIB}\n"
                                     f"inactive_file {7 * GIB}\nactive_file {1 * GIB}\n"
                                     f"slab_reclaimable {2 * GIB}\nslab_unreclaimable {GIB}\n")  # fmt: skip
    (tmp_path / "self").write_text(f"0::{OWN}\n")
    return tmp_path


def node(tmp_path: Path, **kwargs) -> JobNode:
    return JobNode(root=cgroups(tmp_path, **kwargs), own=tmp_path / "self")


def test_the_limit_is_the_jobs_own_above_the_steps(tmp_path: Path) -> None:
    assert node(tmp_path).limit == 100 * GIB


def test_memory_the_kernel_can_take_back_doesnt_count_as_used(tmp_path: Path) -> None:
    # 60 GiB in all: 8 of cached files and 2 of caches inside the kernel. The files in node RAM (shmem) stay counted.
    assert node(tmp_path).used() == 50 * GIB


def test_the_use_is_read_anew_each_time(tmp_path: Path) -> None:
    n = node(tmp_path)
    (tmp_path / "system.slice/cx19_slurmstepd.scope/job_3486685/memory.current").write_text(f"{95 * GIB}\n")

    assert n.used() == 85 * GIB


def test_without_a_limit_the_guard_cant_run(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="memory limit"):
        node(tmp_path, limit="max")


def test_the_free_space_is_that_of_dev_shm(tmp_path: Path) -> None:
    n = JobNode(root=cgroups(tmp_path), own=tmp_path / "self", shm=tmp_path)

    assert n.shm_free() > 0
