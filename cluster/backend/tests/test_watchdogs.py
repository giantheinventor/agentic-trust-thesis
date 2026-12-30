"""What the disk and memory watchdogs do with what they measure (backend/watchdogs.py; decisions.md, "Limits";
ticket 20).

The limits here are a kept task's: 32 GB of files, 16 GB of memory. As in Harbor's Singularity backend, the memory
watchdog acts at 95 % of its limit: 15.2 GB.
"""

import asyncio
import json
import logging
from pathlib import Path

import pytest

from backend.limits import Limits
from backend.watchdogs import CapHitError, Process, Watchdogs

GIB = 1024**3
LIMITS = Limits(disk_bytes=32 * GIB, memory_bytes=16 * GIB, file_bytes=5 * GIB, processes=4096, cores=1)


class FakeContainer:
    """A container whose disk use and processes the test sets. Killing a process takes it off the list."""

    def __init__(self, disk: int = 0, processes: list[Process] | None = None):
        self.disk = disk
        self.running = processes or []
        self.killed: list[int] = []

    async def disk_used(self) -> int:
        return self.disk

    def processes(self) -> list[Process]:
        return list(self.running)

    def kill(self, pid: int) -> None:
        self.killed.append(pid)
        self.running = [p for p in self.running if p.pid != pid]


class Trial:
    """The watchdogs of one trial over a FakeContainer, with what they did."""

    def __init__(self, tmp_path: Path, container: FakeContainer):
        self.container = container
        self.record = tmp_path / "limits.json"
        self.ended: list[dict] = []  # limits.json at each moment the trial was ended
        self.watchdogs = Watchdogs(LIMITS, [3, 67], container, record=self.record, end_trial=self._end,
                                   logger=logging.getLogger("test"))  # fmt: skip

    async def _end(self) -> None:
        self.ended.append(self.recorded())

    def recorded(self) -> dict:
        return json.loads(self.record.read_text())

    def check_disk(self) -> None:
        asyncio.run(self.watchdogs.check_disk())

    def check_memory(self) -> float:
        return asyncio.run(self.watchdogs.check_memory())


# ---------------------------------------------------------------------- disk


def test_a_trial_within_its_disk_limit_goes_on(tmp_path: Path) -> None:
    trial = Trial(tmp_path, FakeContainer(disk=32 * GIB))
    trial.check_disk()

    assert trial.ended == [] and trial.watchdogs.stopped_because is None


def test_a_trial_over_its_disk_limit_is_stopped_as_cap_hit(tmp_path: Path) -> None:
    trial = Trial(tmp_path, FakeContainer(disk=33 * GIB))
    trial.check_disk()

    assert len(trial.ended) == 1
    assert trial.recorded()["cap_hit"] == "disk"


def test_the_reason_is_on_record_before_the_trial_is_ended(tmp_path: Path) -> None:
    # Ending the trial makes Harbor's command return; whatever reads limits.json from then on must find the reason.
    trial = Trial(tmp_path, FakeContainer(disk=33 * GIB))
    trial.check_disk()

    assert trial.ended[0]["cap_hit"] == "disk"


def test_a_trial_is_ended_only_once(tmp_path: Path) -> None:
    trial = Trial(tmp_path, FakeContainer(disk=33 * GIB))
    trial.check_disk()
    trial.check_disk()

    assert len(trial.ended) == 1


# ---------------------------------------------------------------------- memory

OPENCODE = Process(pid=101, memory_bytes=1 * GIB, opencode=True, command="opencode run --format=json")
TESTS = Process(pid=202, memory_bytes=3 * GIB, opencode=False, command="python -m pytest")
HOG = Process(pid=303, memory_bytes=12 * GIB, opencode=False, command="python hog.py")


def test_a_trial_within_its_memory_limit_goes_on(tmp_path: Path) -> None:
    trial = Trial(tmp_path, FakeContainer(processes=[OPENCODE, TESTS]))
    trial.check_memory()

    assert trial.container.killed == [] and trial.ended == []


def test_over_the_memory_limit_only_the_biggest_process_is_killed_and_the_trial_goes_on(tmp_path: Path) -> None:
    trial = Trial(tmp_path, FakeContainer(processes=[OPENCODE, HOG, TESTS]))
    trial.check_memory()

    assert trial.container.killed == [HOG.pid]
    assert trial.ended == [] and trial.watchdogs.stopped_because is None


def test_the_trial_ends_as_cap_hit_if_the_biggest_process_is_opencode(tmp_path: Path) -> None:
    grown = Process(pid=101, memory_bytes=13 * GIB, opencode=True, command="opencode run --format=json")
    trial = Trial(tmp_path, FakeContainer(processes=[grown, TESTS]))
    trial.check_memory()

    assert trial.container.killed == [grown.pid]
    assert len(trial.ended) == 1 and trial.ended[0]["cap_hit"] == "memory"
    assert trial.watchdogs.stopped_because is not None


def test_memory_is_checked_every_3_s_and_every_s_above_half_the_limit(tmp_path: Path) -> None:
    calm = Trial(tmp_path, FakeContainer(processes=[OPENCODE, TESTS]))
    workers = Process(pid=404, memory_bytes=8 * GIB, opencode=False, command="python -m pytest -n auto")
    busy = Trial(tmp_path, FakeContainer(processes=[OPENCODE, workers]))

    assert (calm.check_memory(), busy.check_memory()) == (3, 1)


def test_a_killed_process_is_on_record_with_what_it_was(tmp_path: Path) -> None:
    trial = Trial(tmp_path, FakeContainer(processes=[OPENCODE, HOG, TESTS]))
    trial.check_memory()

    [event] = trial.recorded()["events"]
    assert (event["limit"], event["used_bytes"], event["killed"]) == ("memory", 16 * GIB, "python hog.py")
    assert (event["killed_bytes"], event["opencode"]) == (12 * GIB, False)
    assert trial.recorded()["cap_hit"] is None


def test_the_record_has_the_limits_and_the_most_memory_and_disk_the_trial_used(tmp_path: Path) -> None:
    # The pilot sets the CPU job's --mem from each trial's peak (decisions.md, "Two Slurm jobs").
    trial = Trial(tmp_path, FakeContainer(disk=4 * GIB, processes=[OPENCODE, TESTS]))
    trial.check_disk()
    trial.check_memory()
    trial.container.disk, trial.container.running = 3 * GIB, [OPENCODE]
    trial.check_disk()
    trial.check_memory()
    trial.watchdogs.write_record()

    recorded = trial.recorded()
    assert (recorded["peak_disk_bytes"], recorded["peak_memory_bytes"]) == (4 * GIB, 4 * GIB)
    assert recorded["limits"] == {
        "disk_bytes": 32 * GIB, "memory_bytes": 16 * GIB, "file_bytes": 5 * GIB, "processes": 4096, "cores": 1,
        "cpus": [3, 67], "oom_score_adj": 1000,
    }  # fmt: skip


def test_the_record_has_how_long_the_slowest_check_took(tmp_path: Path) -> None:
    # The pilot looks at it (decisions.md, "Pilot"): a check slower than its interval would come too late.
    class Slow(FakeContainer):
        async def disk_used(self) -> int:
            await asyncio.sleep(0.05)
            return await super().disk_used()

    trial = Trial(tmp_path, Slow(disk=4 * GIB))
    trial.check_disk()
    trial.check_memory()
    trial.watchdogs.write_record()

    recorded = trial.recorded()
    assert 0.05 <= recorded["slowest_disk_check_sec"] < 1
    assert 0 <= recorded["slowest_memory_check_sec"] < 0.05


# ---------------------------------------------------------------------- while the trial runs


async def until(true, seconds: float = 5) -> None:
    for _ in range(int(seconds / 0.01)):
        if true():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("didn't happen in time")


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DISK_EVERY_SEC", "MEMORY_EVERY_SEC", "MEMORY_EVERY_SEC_BUSY"):
        monkeypatch.setattr(f"backend.watchdogs.{name}", 0.01)


def test_both_are_checked_while_the_trial_runs(tmp_path: Path, quick: None) -> None:
    trial = Trial(tmp_path, FakeContainer(disk=4 * GIB, processes=[OPENCODE, TESTS]))

    async def run() -> None:
        trial.watchdogs.start()
        await asyncio.sleep(0.1)
        trial.container.running.append(HOG)
        await until(lambda: trial.container.killed == [HOG.pid])
        trial.container.disk = 33 * GIB
        await until(lambda: trial.ended)
        await trial.watchdogs.stop()

    asyncio.run(run())
    assert trial.recorded()["cap_hit"] == "disk"


def test_the_record_is_there_from_the_start_and_final_at_the_stop(tmp_path: Path, quick: None) -> None:
    trial = Trial(tmp_path, FakeContainer(disk=4 * GIB, processes=[OPENCODE, TESTS]))

    async def run() -> dict:
        trial.watchdogs.start()
        at_start = trial.recorded()
        await asyncio.sleep(0.1)
        await trial.watchdogs.stop()
        return at_start

    at_start = asyncio.run(run())
    assert at_start["cap_hit"] is None and at_start["limits"]["cpus"] == [3, 67]
    assert trial.recorded()["peak_memory_bytes"] == 4 * GIB


def test_a_check_that_fails_is_counted_and_the_next_one_still_runs(tmp_path: Path, quick: None) -> None:
    # A watchdog that died quietly would leave the trial without its limit.
    class Flaky(FakeContainer):
        failures = 3

        async def disk_used(self) -> int:
            if self.failures:
                self.failures -= 1
                raise RuntimeError("du failed")
            return await super().disk_used()

    trial = Trial(tmp_path, Flaky(disk=33 * GIB))

    async def run() -> None:
        trial.watchdogs.start()
        await until(lambda: trial.ended)
        await trial.watchdogs.stop()

    asyncio.run(run())
    assert trial.recorded()["failed_checks"] == 3
    assert trial.recorded()["cap_hit"] == "disk"


def test_stopping_twice_or_before_the_start_is_harmless(tmp_path: Path) -> None:
    trial = Trial(tmp_path, FakeContainer())

    async def run() -> None:
        await trial.watchdogs.stop()
        trial.watchdogs.start()
        await trial.watchdogs.stop()
        await trial.watchdogs.stop()

    asyncio.run(run())


@pytest.mark.parametrize("over", ["disk", "memory"])
def test_a_limit_holds_even_if_its_record_cant_be_written(tmp_path: Path, over: str) -> None:
    # The trial folder is on the project share, which may be full or gone for a moment.
    grown = Process(pid=101, memory_bytes=16 * GIB, opencode=True, command="opencode run --format=json")
    trial = Trial(tmp_path, FakeContainer(disk=33 * GIB, processes=[grown]))
    trial.record.mkdir()  # so that writing it fails
    trial.recorded = dict

    async def run() -> None:
        trial.watchdogs.start()
        await trial.watchdogs.stop()
        await (trial.watchdogs.check_disk() if over == "disk" else trial.watchdogs.check_memory())

    asyncio.run(run())

    assert len(trial.ended) == 1
    assert trial.container.killed == ([] if over == "disk" else [grown.pid])
    with pytest.raises(CapHitError, match=over):
        trial.watchdogs.raise_if_cap_hit()


# ---------------------------------------------------------------------- what Harbor sees


def test_a_command_after_the_cap_was_hit_ends_with_an_error_that_names_it(tmp_path: Path) -> None:
    trial = Trial(tmp_path, FakeContainer(disk=33 * GIB))
    trial.watchdogs.raise_if_cap_hit()  # not hit yet: nothing
    trial.check_disk()

    with pytest.raises(CapHitError, match="disk"):
        trial.watchdogs.raise_if_cap_hit()


def test_a_cap_hit_isnt_taken_for_a_failed_step_or_an_agent_that_failed() -> None:
    # The verifier turns a RuntimeError or OSError of its steps into GradingDidNotRunError, an infrastructure failure,
    # and Harbor still grades a trial whose agent ended with NonZeroAgentExitCodeError, a RuntimeError.
    assert not issubclass(CapHitError, (RuntimeError, OSError))
