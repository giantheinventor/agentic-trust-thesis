"""One attempt at a trial from its start to its place in the ledger (run/attempt.py; ticket 21), with a pretend Harbor
trial that ends as Harbor's do: normally, with an error, or stopped from outside (CancelledError)."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path

from run.attempt import Attempts
from run.ledger import Ledger
from run.queue import Ended, Place, places
from run.stop_reason import Stop
from trial_folder import TrialFolder
from trial_folder.tests.made import MadeFolder

QUEUE = places(["spack__spack-52244"], ["b"], "seed")
PLACE = QUEUE[0]
GUARD = Stop("infrastructure", "job memory guard")


class FakeHarborTrial:
    """Runs until the test ends it. Like Harbor's, it leaves result.json also when it is cancelled."""

    declared_bytes = 24 * 1024**3

    def __init__(self, folder: Path):
        self.folder = folder
        self.done = asyncio.Event()
        self.cancelled = 0
        self.dropped = 0  # how often its container's archive was dropped

    async def run(self) -> None:
        (self.folder / "model-link").mkdir(parents=True)
        try:
            await self.done.wait()
        except asyncio.CancelledError:
            self.cancelled += 1
            await asyncio.sleep(0.02)  # it copies the logs out
            self.result(error="CancelledError")
            raise
        self.result(error=None)

    def result(self, error: str | None) -> None:
        trial = MadeFolder(self.folder.parent, name="made-elsewhere")
        trial.session("root")
        trial.text("root", "Done.")
        trial.step("root", 900, 9000, 30, 20, reason="stop")
        trial.error = (error, "") if error else None
        trial.reward = None if error else 1.0
        made = trial.write()
        for name in ("result.json", "agent"):
            (made / name).rename(self.folder / name)

    def on_up(self, call: Callable[[], None]) -> None:
        self.up = call

    def asked(self, **request) -> None:
        """A chat request the relay recorded while the trial runs."""
        with (self.folder / "model-link/requests.jsonl").open("a") as f:
            f.write(json.dumps({"endpoint": "chat/completions", "server": "glm", "session": "root"} | request) + "\n")

    async def memory_used(self) -> int:
        return 7

    def drop_archive(self) -> None:
        self.dropped += 1


def play(tmp_path: Path, test: Callable[[Attempts, list[FakeHarborTrial]], Awaitable[None]],
         make_error: Exception | None = None) -> tuple[Ended, Ledger]:  # fmt: skip
    ledger = Ledger(tmp_path, QUEUE)
    made: list[FakeHarborTrial] = []

    async def make(place: Place, folder: Path) -> FakeHarborTrial:
        if make_error is not None:
            raise make_error
        made.append(FakeHarborTrial(folder))
        return made[-1]

    async def both() -> Ended:
        attempts = Attempts(make, ledger, watch_every_sec=0.005, report=lambda line: None)
        running = asyncio.create_task(attempts.run(PLACE, 1))
        await asyncio.sleep(0.02)
        await test(attempts, made)
        return await asyncio.wait_for(running, timeout=2)

    return asyncio.run(both()), ledger


def test_an_attempt_that_ended_by_itself_stays_with_its_own_stop_reason(tmp_path: Path) -> None:
    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        assert [a.name for a in attempts.running] == [PLACE.name]
        made[0].done.set()

    ended, ledger = play(tmp_path, test)

    assert ended == Ended(Stop("finished", "own end"), agent_ran=True)
    assert (ledger.folder(PLACE) / "stop.json").is_file()


def test_an_attempt_whose_server_goes_down_is_stopped_at_once_and_moved_away(tmp_path: Path) -> None:
    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        made[0].asked(status=200, server_down=False)
        await asyncio.sleep(0.03)
        assert made[0].cancelled == 0
        made[0].asked(server_down=True, error="no address file")

    ended, ledger = play(tmp_path, test)

    assert ended.stop == Stop("infrastructure", "server down: glm, no address file")
    assert not ledger.folder(PLACE).exists()
    assert (tmp_path / "interrupted" / f"{PLACE.name}__1" / "result.json").is_file()


def test_a_line_the_relay_is_still_writing_waits_for_its_end(tmp_path: Path) -> None:
    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        record = made[0].folder / "model-link/requests.jsonl"
        line = json.dumps({"endpoint": "chat/completions", "server": "qwen", "server_down": True, "error": "gone"})
        with record.open("a") as f:
            f.write(line[:30])
        await asyncio.sleep(0.03)
        assert made[0].cancelled == 0
        with record.open("a") as f:
            f.write(line[30:] + "\n")

    ended, _ = play(tmp_path, test)

    assert ended.stop == Stop("infrastructure", "server down: qwen, gone")


def test_the_guards_stop_is_the_attempts_stop_reason(tmp_path: Path) -> None:
    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        [running] = attempts.running
        assert running.declared_bytes == FakeHarborTrial.declared_bytes
        assert await running.memory_used() == 7
        running.stop(GUARD)

    ended, _ = play(tmp_path, test)

    assert ended.stop == GUARD


def test_when_the_guard_wants_its_ram_back_the_containers_archive_is_dropped(tmp_path: Path) -> None:
    trials: list[FakeHarborTrial] = []

    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        attempts.running[0].stop(GUARD, free_ram=True)
        trials.extend(made)

    ended, _ = play(tmp_path, test)

    assert ended.stop == GUARD
    assert trials[0].dropped == 1


def test_an_attempt_stopped_for_its_server_keeps_its_archive(tmp_path: Path) -> None:
    trials: list[FakeHarborTrial] = []

    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        made[0].asked(server_down=True, error="no address file")
        trials.extend(made)

    ended, _ = play(tmp_path, test)

    assert ended.stop.detail.startswith("server down")
    assert trials[0].dropped == 0


def test_an_attempt_already_stopped_still_drops_its_archive_when_the_guard_wants_its_ram(tmp_path: Path) -> None:
    # It may be writing its archive just then: that holds the RAM the guard is after.
    trials: list[FakeHarborTrial] = []
    server_down = Stop("infrastructure", "server down: glm, no address file")

    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        [running] = attempts.running
        running.stop(server_down)
        await asyncio.sleep(0.005)
        running.stop(GUARD, free_ram=True)
        trials.extend(made)

    ended, _ = play(tmp_path, test)

    assert ended.stop == server_down
    assert trials[0].dropped == 1


def test_an_attempt_is_stopped_only_once_so_its_logs_are_copied_whole(tmp_path: Path) -> None:
    # A second cancellation would cut off what Harbor does after the first: copying the logs, stopping the container.
    trials: list[FakeHarborTrial] = []

    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        [running] = attempts.running
        running.stop(GUARD)
        await asyncio.sleep(0.005)
        attempts.stop_all(Stop("infrastructure", "the CPU job ended"))
        trials.extend(made)

    ended, _ = play(tmp_path, test)

    assert ended.stop == GUARD
    assert trials[0].cancelled == 1


def test_a_trial_harbor_cant_even_make_is_an_infrastructure_failure(tmp_path: Path) -> None:
    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        pass

    ended, _ = play(tmp_path, test, make_error=FileNotFoundError("No image for task spack__spack-52244"))

    assert ended.stop.reason == "infrastructure"
    assert "No image" in ended.stop.detail
    assert ended.agent_ran is False


def test_an_attempt_begun_while_the_job_ends_is_stopped_too(tmp_path: Path) -> None:
    # It was being made when the others were stopped, so it wasn't among the running ones yet.
    ledger = Ledger(tmp_path, QUEUE)
    ended = Stop("infrastructure", "the CPU job ended")

    async def make(place: Place, folder: Path) -> FakeHarborTrial:
        await asyncio.sleep(0.02)
        return FakeHarborTrial(folder)

    async def go() -> Ended:
        attempts = Attempts(make, ledger, watch_every_sec=0.005, report=lambda line: None)
        running = asyncio.create_task(attempts.run(PLACE, 1))
        await asyncio.sleep(0.01)
        attempts.stop_all(ended)
        return await asyncio.wait_for(running, timeout=2)

    assert asyncio.run(go()).stop == ended


def test_a_trial_folder_that_cant_be_read_doesnt_bring_the_study_down(tmp_path: Path) -> None:
    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        (made[0].folder / "model-link/requests.jsonl").mkdir()  # not even a file
        (made[0].folder / "limits.json").mkdir()
        made[0].done.set()

    ended, _ = play(tmp_path, test)

    assert ended.stop == Stop("finished", "own end")


def test_an_end_that_cant_be_recorded_is_an_infrastructure_failure(tmp_path: Path) -> None:
    # The project share is full, say. The queue goes on, and a retry gets a folder of its own.
    class FullShare(Ledger):
        def end(self, place: Place, attempt: int, stop: Stop, now: datetime, files: TrialFolder | None = None) -> bool:
            raise OSError("No space left on device")

    ledger = FullShare(tmp_path, QUEUE)

    async def make(place: Place, folder: Path) -> FakeHarborTrial:
        trial = FakeHarborTrial(folder)
        trial.done.set()
        return trial

    ended = asyncio.run(Attempts(make, ledger, report=lambda line: None).run(PLACE, 1))

    assert ended.stop.reason == "infrastructure" and "No space left" in ended.stop.detail
    assert ended.agent_ran is False


def test_a_trial_that_cant_even_begin_is_an_infrastructure_failure(tmp_path: Path) -> None:
    class GoneShare(Ledger):
        def begin(self, place: Place, attempt: int, now: datetime) -> Path:
            raise OSError("Stale file handle")

    async def make(place: Place, folder: Path) -> FakeHarborTrial:
        raise AssertionError("it must not be made")

    ended = asyncio.run(Attempts(make, GoneShare(tmp_path, QUEUE), report=lambda line: None).run(PLACE, 1))

    assert ended.stop.reason == "infrastructure" and "Stale file handle" in ended.stop.detail


def test_an_attempt_is_starting_until_its_container_is_up(tmp_path: Path) -> None:
    async def test(attempts: Attempts, made: list[FakeHarborTrial]) -> None:
        assert attempts.starting == 1
        made[0].up()
        assert attempts.starting == 0
        made[0].done.set()

    play(tmp_path, test)


def test_an_attempt_counts_as_starting_from_the_moment_it_is_asked_for(tmp_path: Path) -> None:
    # The queue asks whether the next one may start before this one has done anything.
    async def make(place: Place, folder: Path) -> FakeHarborTrial:
        raise RuntimeError("no container")

    async def go() -> list[int]:
        attempts = Attempts(make, Ledger(tmp_path, QUEUE), report=lambda line: None)
        asked = attempts.run(PLACE, 1)
        seen = [attempts.starting]
        await asked
        return [*seen, attempts.starting]

    assert asyncio.run(go()) == [1, 0]
