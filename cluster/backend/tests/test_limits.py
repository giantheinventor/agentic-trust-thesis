"""A trial container's limits (backend/limits.py; decisions.md, "Limits"; ticket 20): their values, and how each program
in the container is started with them.
"""

import pytest

from backend.limits import Limits, limits_for, seen_inside, start_with

GIB = 1024**3


# ---------------------------------------------------------------------- the values


def test_the_limits_of_a_task_declaring_what_the_kept_tasks_declare() -> None:
    # cpus = 1, memory = '8G', storage = '16G' (technical-notes.md, "Declared resources"); decisions.md, "Limits".
    assert limits_for(cpus=1, memory_mb=8192, storage_mb=16384) == Limits(
        disk_bytes=32 * GIB, memory_bytes=16 * GIB, file_bytes=5 * GIB, processes=4096, cores=1
    )


def test_part_of_a_core_counts_as_a_whole_one() -> None:
    assert limits_for(cpus=1.5, memory_mb=8192, storage_mb=16384).cores == 2


@pytest.mark.parametrize("missing", ["cpus", "memory_mb", "storage_mb"])
def test_a_task_that_declares_no_value_is_refused(missing: str) -> None:
    # A trial must never run without a limit because its task didn't declare the value the limit is made from.
    declared = {"cpus": 1, "memory_mb": 8192, "storage_mb": 16384, missing: None}

    with pytest.raises(ValueError, match=missing):
        limits_for(**declared)


# ---------------------------------------------------------------------- the command each program is started with

LIMITS = Limits(disk_bytes=32 * GIB, memory_bytes=16 * GIB, file_bytes=5 * GIB, processes=4096, cores=1)


def test_a_program_starts_with_every_limit() -> None:
    # On the node, before Enroot: "kill me first" and the trial's CPUs. In the container: the process and file-size caps.
    # Set on the node, the process cap would be held against all of the user's processes there (technical-notes.md).
    started = start_with(LIMITS, [3, 67], ["enroot", "exec", "4242"], ["/bin/bash", "-c", "echo hi"])

    assert started == [
        "choom", "-n", "1000", "--", "taskset", "-c", "3,67",
        "enroot", "exec", "4242",
        "/usr/bin/prlimit", "--nproc=4096:4096", "--fsize=5368709120:5368709120", "--", "/bin/bash", "-c", "echo hi",
    ]  # fmt: skip


def test_what_the_self_check_must_find_inside() -> None:
    # Soft and hard value of each cap, as resource.getrlimit gives them.
    assert seen_inside(LIMITS, [3, 67]) == {
        "processes": [4096, 4096], "file_bytes": [5 * GIB, 5 * GIB], "cpus": [3, 67], "oom_score_adj": 1000,
    }  # fmt: skip
