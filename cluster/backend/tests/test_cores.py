"""Handing out the job's cores to its trials (backend/cores.py; decisions.md, "Limits", the CPU row; ticket 20)."""

import subprocess
import sys
from pathlib import Path

import pytest

from backend.cores import Core, CorePool, cores_among


def node(root: Path, siblings: dict[int, str]) -> Path:
    """A node's CPU list in /sys: for each CPU, the CPUs that are threads of the same core, as the kernel writes it."""
    for cpu, text in siblings.items():
        topology = root / f"cpu{cpu}/topology"
        topology.mkdir(parents=True)
        (topology / "thread_siblings_list").write_text(text + "\n")
    return root


def test_a_core_is_both_of_its_hyperthreads(tmp_path: Path) -> None:
    # The second thread of a core often has a far higher number; some nodes number them one after the other.
    far = node(tmp_path / "far", {0: "0,64", 1: "1,65", 64: "0,64", 65: "1,65"})
    near = node(tmp_path / "near", {0: "0-1", 1: "0-1", 2: "2-3", 3: "2-3"})

    assert cores_among({0, 1, 64, 65}, far) == [(0, 64), (1, 65)]
    assert cores_among({0, 1, 2, 3}, near) == [(0, 1), (2, 3)]


def test_a_core_holds_only_cpus_the_job_may_use(tmp_path: Path) -> None:
    # A job that got one thread of a core, and a node without hyperthreading.
    sys = node(tmp_path, {0: "0,64", 64: "0,64", 1: "1"})

    assert cores_among({64, 1}, sys) == [(1,), (64,)]


CORES: list[Core] = [(0, 64), (1, 65), (2, 66), (3, 67)]


def test_trials_get_different_cores_and_the_first_stays_free_for_harbor(tmp_path: Path) -> None:
    pool = CorePool(CORES, tmp_path)

    one, two = pool.take(1), pool.take(2)

    assert (one.cpus, two.cpus) == ([1, 65], [2, 3, 66, 67])


def test_harbor_runs_in_the_same_job_get_different_cores(tmp_path: Path) -> None:
    # check-variants.sh starts six Harbor runs at once in one job, each a process with a pool of its own.
    one, two = CorePool(CORES, tmp_path).take(1), CorePool(CORES, tmp_path).take(1)

    assert (one.cpus, two.cpus) == ([1, 65], [2, 66])


def test_a_harbor_run_that_was_killed_doesnt_keep_its_core(tmp_path: Path) -> None:
    take = ("import sys; from pathlib import Path; from backend.cores import CorePool; "
            f"taken = CorePool({CORES}, Path(sys.argv[1])).take(1); print(taken.cpus, flush=True); sys.stdin.read()")  # fmt: skip
    other = subprocess.Popen([sys.executable, "-c", take, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, cwd=Path(__file__).parents[2])  # fmt: skip
    assert other.stdout is not None and other.stdout.readline() == "[1, 65]\n"
    pool = CorePool(CORES, tmp_path)
    assert pool.take(1).cpus == [2, 66]
    other.kill()
    other.communicate()

    assert pool.take(1).cpus == [1, 65]


def test_a_finished_trials_core_goes_to_the_next(tmp_path: Path) -> None:
    pool = CorePool(CORES[:2], tmp_path)
    taken = pool.take(1)
    taken.give_back()

    assert pool.take(1).cpus == [1, 65]


def test_a_trial_without_a_free_core_is_refused(tmp_path: Path) -> None:
    # Too few CPUs for the trials at once: an error that says so, rather than two trials on one core.
    pool = CorePool(CORES[:2], tmp_path)
    taken = pool.take(1)

    with pytest.raises(RuntimeError, match="1 core.*2 cores.*1 of them for Harbor.*sbatch -c"):
        pool.take(1)
    assert taken.cpus == [1, 65]


def test_a_refused_trial_takes_nothing(tmp_path: Path) -> None:
    pool = CorePool(CORES[:2], tmp_path)
    with pytest.raises(RuntimeError):
        pool.take(2)

    assert pool.take(1).cpus == [1, 65]
