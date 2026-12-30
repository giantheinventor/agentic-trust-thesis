"""What the job guard does with what it measures (run/guard.py; ticket 21; decisions.md, "Limits", the job's rows). The
job has 100 GB here, so it acts above 90; a kept task declares 8 GB of memory and 16 GB of storage."""

import asyncio
import json
from pathlib import Path

from run.guard import GIB, JobGuard
from run.stop_reason import Stop

DECLARED = 24 * GIB


class FakeNode:
    limit = 100 * GIB

    def __init__(self, used: int = 50, shm_free: int = 200):
        self.used_gib, self.shm_free_gib = used, shm_free

    def used(self) -> int:
        return self.used_gib * GIB

    def shm_free(self) -> int:
        return self.shm_free_gib * GIB


class FakeAttempt:
    declared_bytes = DECLARED

    def __init__(self, name: str, gib: float):
        self.name, self.gib = name, gib
        self.stopped: Stop | None = None
        self.free_ram = False

    async def memory_used(self) -> int:
        if self.gib < 0:
            raise RuntimeError("du gave no size")
        return int(self.gib * GIB)

    def stop(self, stop: Stop, *, free_ram: bool = False) -> None:
        self.stopped, self.free_ram = stop, free_ram


class Job:
    def __init__(self, tmp_path: Path, node: FakeNode, *attempts: FakeAttempt):
        self.node, self.attempts = node, list(attempts)
        self.now = 1000.0
        self.record = tmp_path / "guard.json"
        self.starting = 0
        self.guard = JobGuard(node, lambda: list(self.attempts), starting=lambda: self.starting, record=self.record,
                              clock=lambda: self.now)  # fmt: skip

    def check(self) -> list[str]:
        """Check once; the names of the attempts stopped so far."""
        asyncio.run(self.guard.check())
        return [a.name for a in self.attempts if a.stopped is not None]

    def recorded(self) -> dict:
        return json.loads(self.record.read_text())


def three() -> list[FakeAttempt]:
    return [FakeAttempt("small", 5), FakeAttempt("big", 20), FakeAttempt("middle", 12)]


# ---------------------------------------------------------------------- the job's memory


def test_below_90_percent_of_the_jobs_memory_nothing_is_stopped(tmp_path: Path) -> None:
    assert Job(tmp_path, FakeNode(used=90), *three()).check() == []


def test_above_it_the_trial_using_the_most_memory_is_stopped_as_infrastructure(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(used=91), *three())

    assert job.check() == ["big"]
    assert job.attempts[1].stopped == Stop("infrastructure", "job memory guard")


def test_the_guard_wants_the_stopped_trials_ram_back_at_once(tmp_path: Path) -> None:
    # Nothing may hold it longer than the stop must: in the pilot, its container isn't archived (run/attempt.py).
    memory = Job(tmp_path, FakeNode(used=91), *three())
    shm = Job(tmp_path, FakeNode(shm_free=4), *three())
    memory.check()
    shm.check()

    assert [a.free_ram for a in memory.attempts] == [False, True, False]
    assert [a.free_ram for a in shm.attempts] == [True, True, True]


def test_a_trial_over_its_own_declared_memory_plus_storage_is_a_cap_hit(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(used=91), FakeAttempt("small", 5), FakeAttempt("greedy", 24.5))

    assert job.check() == ["greedy"]
    assert job.attempts[1].stopped == Stop("cap hit", "job memory guard")


def test_exactly_what_it_declared_isnt_over_it(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(used=91), FakeAttempt("full", 24))
    job.check()

    assert job.attempts[0].stopped == Stop("infrastructure", "job memory guard")


def test_while_a_stopped_trial_goes_away_no_other_is_stopped(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(used=95), *three())
    job.check()
    job.now += 20

    assert job.check() == ["big"]


def test_if_the_memory_is_still_short_once_it_is_gone_the_next_biggest_is_stopped(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(used=95), *three())
    job.check()
    del job.attempts[1]
    job.now += 2

    assert job.check() == ["middle"]


def test_if_it_doesnt_go_away_within_30_seconds_the_next_is_stopped_all_the_same(tmp_path: Path) -> None:
    # It may be copying its logs to the share, while another trial fills the rest of the memory.
    job = Job(tmp_path, FakeNode(used=95), *three())
    job.check()
    job.now += 31

    assert job.check() == ["big", "middle"]


def test_the_retry_of_a_stopped_trial_is_a_new_one(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(used=95), FakeAttempt("big", 20))
    job.check()
    job.attempts = [FakeAttempt("big", 20)]  # started again between two checks
    job.now += 2

    assert job.check() == ["big"]


def test_a_trial_that_cant_be_measured_doesnt_keep_the_others_from_being_stopped(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(used=95), FakeAttempt("gone", -1), *three())

    assert job.check() == ["big"]


def test_without_any_trial_there_is_nothing_to_stop(tmp_path: Path) -> None:
    assert Job(tmp_path, FakeNode(used=95)).check() == []


# ---------------------------------------------------------------------- /dev/shm


def test_under_5_gb_free_in_dev_shm_every_running_trial_is_an_infrastructure_failure(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(shm_free=4), *three())

    assert job.check() == ["small", "big", "middle"]
    assert {a.stopped for a in job.attempts} == {Stop("infrastructure", "/dev/shm nearly full")}


def test_at_5_gb_free_nothing_is_stopped(tmp_path: Path) -> None:
    assert Job(tmp_path, FakeNode(shm_free=5), *three()).check() == []


# ---------------------------------------------------------------------- new trials


def test_a_trial_may_start_if_the_most_a_kept_task_takes_still_fits(tmp_path: Path) -> None:
    # 9 GB: the most disk any kept task used was 8.8 (job 3486686).
    assert Job(tmp_path, FakeNode(used=81, shm_free=14)).guard.why_not_start() is None


def test_no_trial_starts_when_it_would_bring_dev_shm_below_its_minimum(tmp_path: Path) -> None:
    why = Job(tmp_path, FakeNode(shm_free=13)).guard.why_not_start()

    assert why is not None and "/dev/shm" in why


def test_no_trial_starts_when_it_would_bring_the_job_near_its_memory_limit(tmp_path: Path) -> None:
    why = Job(tmp_path, FakeNode(used=82)).guard.why_not_start()

    assert why is not None and "memory" in why


def test_room_is_kept_for_every_trial_that_is_still_starting(tmp_path: Path) -> None:
    # Their images are still being unpacked: the memory they will take isn't used yet. With 50 GB free in /dev/shm, the
    # sixth of six trials starting together would bring it below 5.
    job = Job(tmp_path, FakeNode(used=10, shm_free=50))
    allowed = []
    for job.starting in range(6):
        allowed.append(job.guard.why_not_start() is None)

    assert allowed == [True] * 5 + [False]


# ---------------------------------------------------------------------- the record


def test_the_record_has_the_peaks_and_every_stop(tmp_path: Path) -> None:
    job = Job(tmp_path, FakeNode(used=60, shm_free=40), *three())
    job.check()
    job.node.used_gib, job.node.shm_free_gib = 93, 30
    job.check()
    job.node.used_gib, job.node.shm_free_gib = 70, 35
    job.check()

    seen = job.recorded()
    assert seen["limit_bytes"] == 100 * GIB
    assert seen["peak_used_bytes"] == 93 * GIB
    assert seen["least_shm_free_bytes"] == 30 * GIB
    assert [(e["what"], e["stopped"]) for e in seen["events"]] == [("job memory guard", {"big": 20 * GIB})]


def test_the_record_has_the_longest_time_between_two_checks(tmp_path: Path) -> None:
    # A check every 2 s is the rule. Something that held the program up for longer would show here.
    job = Job(tmp_path, FakeNode())
    for wait in (2, 2, 26, 2):
        job.check()
        job.now += wait
    job.node.used_gib = 93
    job.check()

    assert job.recorded()["longest_gap_sec"] == 26
