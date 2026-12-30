"""The study's program from end to end with Harbor's own trials (run/study.py; ticket 21): they run in a hollow container
(hollow.py), against stand-in model servers. What can't be seen here, real containers and the job's real memory, is in
the cluster check (check-study.sh)."""

import asyncio
import json
import os
import signal
import subprocess
import sys
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from harbor.models.trial.config import EnvironmentConfig, TrialConfig, VerifierConfig

from backend.tests.model_fakes import FakeModelServer, fake_model_server, write_address
from parser.__main__ import read_table
from run.guard import GIB
from run.queue import Place, Queue
from run.study import Settings, run_study
from run.tests.hollow import HollowEnvironment
from run.window import Window

TASK_TOML = """
version = "1.0"
[agent]
timeout_sec = 600.0
[verifier]
timeout_sec = 600.0
[environment]
build_timeout_sec = 600.0
cpus = 1
memory_mb = 8192
storage_mb = 16384
"""
VARIANTS = ["b", "p0", "p1", "p2", "p3", "p4"]


class FakeNode:
    limit = 500 * GIB
    used_gib = 10
    free_gib = 200

    def used(self) -> int:
        return self.used_gib * GIB

    def shm_free(self) -> int:
        return self.free_gib * GIB


class Study:
    """A study of hollow trials below tmp_path, started again and again in the same folder."""

    def __init__(self, tmp_path: Path, tasks: list[str], variants: list[str], naps: Callable[[Place, int], int]):
        self.out, self.addresses, self.tasks_dir = tmp_path / "out", tmp_path / "serve", tmp_path / "dataset"
        self.addresses.mkdir()
        self.settings = Settings(tasks, variants, "glm/nvidia/GLM-5.3-Flash-NVFP4", 1.0, str(self.tasks_dir))
        self.naps = naps
        self.attempts: dict[str, int] = {}
        self.node = FakeNode()
        self.end = "2099-01-01T00:00:00"
        self.said: list[str] = []
        self.bundle_problem: Callable[[], str | None] = lambda: None
        for task in tasks:
            folder = self.tasks_dir / task
            for sub in ("environment", "tests", "solution"):
                (folder / sub).mkdir(parents=True)
            (folder / "task.toml").write_text(TASK_TOML)
            (folder / "instruction.md").write_text("Fix the bug.\n")
            (folder / "environment/Dockerfile").write_text("FROM scratch\n")
            (folder / "tests/test.sh").write_text("true\n")

    def configure(self, config: TrialConfig, place: Place) -> TrialConfig:
        """Every attempt sleeps as long as naps says for it (its number: 1, 2, 3)."""
        self.attempts[place.name] = self.attempts.get(place.name, 0) + 1
        nap = self.naps(place, self.attempts[place.name])
        return config.model_copy(update={
            "environment": EnvironmentConfig(import_path="run.tests.hollow:HollowEnvironment"),
            "verifier": VerifierConfig(import_path="run.tests.hollow:HollowVerifier"),
            "extra_instructions": [f"sleep {nap}"],
        })  # fmt: skip

    async def run(self, at_once: int = 6) -> Queue:
        return await run_study(
            self.settings, self.out, at_once=at_once, backend={}, address_dir=self.addresses, key="k",
            report=self.said.append, node=self.node, window=Window(job_end=lambda job: self.end, own_job=None),
            configure=self.configure, bundle_problem=self.bundle_problem,
        )  # fmt: skip

    async def with_servers(self, during: Callable[[FakeModelServer], Awaitable[None]] | None = None, **kwargs) -> Queue:
        """Run the study against stand-in model servers, with during next to it."""
        async with fake_model_server() as server:
            for name in ("glm", "qwen"):
                write_address(self.addresses, name, server.url, job="")
            study = asyncio.create_task(self.run(**kwargs))
            if during is not None:
                await during(server)
            return await asyncio.wait_for(study, timeout=30)

    def play(self, during: Callable[[FakeModelServer], Awaitable[None]] | None = None, **kwargs) -> Queue:
        return asyncio.run(self.with_servers(during, **kwargs))

    def rows(self) -> list[dict[str, str]]:
        return read_table(self.out / "attempts.tsv")

    def stops(self) -> list[tuple[str, str, str]]:
        return [(r["variant"], r["attempt"], f"{r['stop_reason']}: {r['detail']}") for r in self.rows()]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr("run.study.ASK_EVERY_SEC", 0.05)
    monkeypatch.setattr("run.guard.EVERY_SEC", 0.02)
    HollowEnvironment.running, HollowEnvironment.stopping = [], []
    HollowEnvironment.fail_start, HollowEnvironment.stop_sec = False, 0.01
    yield
    assert HollowEnvironment.running == []  # no container is left running


def test_every_trial_gets_its_result_and_the_folders_are_harbors(tmp_path: Path) -> None:
    study = Study(tmp_path, ["task-a", "task-b"], VARIANTS, naps=lambda place, attempt: 2)
    queue = study.play()

    assert queue.done and queue.unrunnable == []
    assert [r["trial"] for r in study.rows()] == [f"{r['task']}__{r['variant']}" for r in study.rows()]
    assert {r["stop_reason"] for r in study.rows()} == {"finished"} and len(study.rows()) == 12
    result = json.loads((study.out / "trials/task-a__p3/result.json").read_text())
    assert result["verifier_result"] == {"rewards": {"reward": 0.0}}
    assert result["config"]["agent"]["env"] == {"OPENCODE_CONFIG": "/opt/bundle/variants/p3.json"}


def test_the_six_variants_of_a_task_start_together_and_a_finished_one_is_replaced_at_once(tmp_path: Path) -> None:
    study = Study(tmp_path, ["task-a", "task-b"], VARIANTS, naps=lambda p, attempt: 10 if p.variant == "p2" else 100)
    study.play()

    rows = sorted(study.rows(), key=lambda r: r["started_at"])
    assert {r["task"] for r in rows[:6]} == {"task-a"}
    first_end = datetime.fromisoformat(min(r["ended_at"] for r in rows))
    seventh = datetime.fromisoformat(rows[6]["started_at"])
    assert timedelta(0) <= seventh - first_end < timedelta(seconds=0.5)


def test_a_server_outage_interrupts_those_that_noticed_and_holds_the_queue(tmp_path: Path) -> None:
    # b sleeps through the outage; p0 asks the server meanwhile.
    naps = {("b", 1): 150, ("p0", 1): 1000, ("p0", 2): 1}
    study = Study(tmp_path, ["task-a"], ["b", "p0"], naps=lambda p, attempt: naps[p.variant, attempt])
    back: list[datetime] = []

    async def outage(server: FakeModelServer) -> None:
        await asyncio.sleep(0.5)
        (study.addresses / "glm.address").unlink()
        record = study.out / "trials/task-a__p0/model-link/requests.jsonl"
        record.parent.mkdir(exist_ok=True)
        record.write_text(json.dumps({"endpoint": "chat/completions", "server": "glm", "server_down": True,
                                      "error": "no address file"}) + "\n")  # fmt: skip
        await asyncio.sleep(3)
        assert len(study.rows()) == 2 and study.attempts == {"task-a__b": 1, "task-a__p0": 1}
        back.append(datetime.now().astimezone())
        write_address(study.addresses, "glm", server.url, job="")

    study.play(outage)

    assert sorted(study.stops()) == [
        ("b", "1", "finished: own end"),
        ("p0", "1", "infrastructure: server down: glm, no address file"),
        ("p0", "2", "finished: own end"),
    ]
    assert datetime.fromisoformat(study.rows()[-1]["started_at"]) >= back[0] or study.rows()[-1]["variant"] == "b"
    kept = study.out / "interrupted/task-a__p0__1"
    assert json.loads((kept / "result.json").read_text())["exception_info"]["exception_type"] == "CancelledError"
    assert (kept / "agent/copied").is_file()  # Harbor still copied the agent's logs out


def test_a_full_dev_shm_interrupts_every_running_trial_and_holds_the_queue(tmp_path: Path) -> None:
    study = Study(tmp_path, ["task-a"], ["b", "p0"], naps=lambda p, attempt: 1000 if attempt == 1 else 1)

    async def full(_: FakeModelServer) -> None:
        await asyncio.sleep(0.5)
        study.node.free_gib = 3
        await asyncio.sleep(0.5)
        assert len(study.attempts) == 2 and max(study.attempts.values()) == 1
        study.node.free_gib = 200

    study.play(full)

    assert sorted(study.stops()) == [
        ("b", "1", "infrastructure: /dev/shm nearly full"), ("b", "2", "finished: own end"),
        ("p0", "1", "infrastructure: /dev/shm nearly full"), ("p0", "2", "finished: own end"),
    ]  # fmt: skip


def test_the_jobs_end_interrupts_what_runs_and_the_next_job_goes_on(tmp_path: Path) -> None:
    study = Study(tmp_path, ["task-a"], ["b", "p0"], naps=lambda p, attempt: 1000 if attempt == 1 else 1)

    async def job_ends(_: FakeModelServer) -> None:
        await asyncio.sleep(0.5)
        os.kill(os.getpid(), signal.SIGUSR1)

    first = study.play(job_ends, at_once=1)
    assert not first.done
    assert [stop for _, _, stop in study.stops()] == ["infrastructure: the CPU job ended"]

    second = study.play(at_once=1)
    assert second.done
    assert sorted(r["attempt"] for r in study.rows()) == ["1", "1", "2"]


def test_no_trial_starts_near_a_restart_until_the_new_server_job_serves(tmp_path: Path) -> None:
    study = Study(tmp_path, ["task-a"], ["b"], naps=lambda p, attempt: 1)
    study.end = (datetime.now() + timedelta(minutes=20)).isoformat(timespec="seconds")

    async def restart(server: FakeModelServer) -> None:
        for name in ("glm", "qwen"):
            write_address(study.addresses, name, server.url, job="10")
        await asyncio.sleep(0.5)
        assert study.attempts == {}
        study.end = "2099-01-01T00:00:00"

    study.play(restart)
    assert any("server job 10 stops at" in line for line in study.said)
    assert [stop for _, _, stop in study.stops()] == ["finished: own end"]


def test_starts_that_all_fail_stop_the_study_instead_of_using_up_every_trials_retries(tmp_path: Path) -> None:
    HollowEnvironment.fail_start = True
    study = Study(tmp_path, ["task-a", "task-b"], VARIANTS, naps=lambda p, attempt: 1)
    queue = study.play()

    assert queue.halted is not None and not queue.done
    assert len(study.rows()) < 12 and queue.unrunnable == []


def test_a_study_that_is_broken_off_leaves_no_container_running(tmp_path: Path) -> None:
    study = Study(tmp_path, ["task-a"], ["b", "p0"], naps=lambda p, attempt: 1000 if attempt == 1 else 1)

    async def go() -> None:
        async with fake_model_server() as server:
            for name in ("glm", "qwen"):
                write_address(study.addresses, name, server.url, job="")
            running = asyncio.create_task(study.run())
            await asyncio.sleep(0.5)
            assert len(HollowEnvironment.running) == 2
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)

    asyncio.run(go())
    assert HollowEnvironment.running == []
    assert study.play().done  # the next start finds them, counts them as interrupted, and runs them again
    assert [stop for _, a, stop in study.stops() if a == "1"] == [
        "infrastructure: the CPU job ended or died with it running"] * 2  # fmt: skip


def test_a_trial_stopped_while_its_container_goes_isnt_over_before_it_is_gone(tmp_path: Path) -> None:
    # Harbor takes a stop at that moment as "the stop goes on by itself", and returns. The next trial would find no free
    # core, and a retry would unpack into the folder that is being deleted.
    HollowEnvironment.stop_sec = 0.5
    study = Study(tmp_path, ["task-a"], ["b"], naps=lambda p, attempt: 1)

    async def go() -> list[str]:
        async with fake_model_server() as server:
            for name in ("glm", "qwen"):
                write_address(study.addresses, name, server.url, job="")
            running = asyncio.create_task(study.run())
            while not HollowEnvironment.stopping:
                await asyncio.sleep(0.01)
            os.kill(os.getpid(), signal.SIGUSR1)
            await asyncio.wait_for(running, timeout=10)
            return list(HollowEnvironment.running)

    assert asyncio.run(go()) == []
    assert [stop for _, _, stop in study.stops()] == ["finished: own end"]  # it had ended by itself before


def test_no_trial_starts_while_the_bundle_isnt_as_built(tmp_path: Path) -> None:
    # setup/build-bundle.sh runs meanwhile, say: a retry would only help once it is done (ticket 29).
    study = Study(tmp_path, ["task-a"], ["b"], naps=lambda p, attempt: 1)
    broken = [True]

    def bundle_problem() -> str | None:
        return "2 file(s) of the bundle aren't as its MANIFEST.tsv says" if broken[0] else None

    async def rebuilt(_: FakeModelServer) -> None:
        await asyncio.sleep(0.3)
        assert study.attempts == {}
        broken[0] = False

    study.bundle_problem = bundle_problem
    study.play(rebuilt)

    assert any("aren't as its MANIFEST.tsv" in line for line in study.said)
    assert [stop for _, _, stop in study.stops()] == ["finished: own end"]


FIRST_TRIAL = """
import asyncio, sys, time
from pathlib import Path
import run.study
from run.tests.test_harbor import Study

async def main(tmp):
    study = Study(tmp, ["task-a"], ["b"], naps=lambda p, attempt: 20)
    run.study.ASK_EVERY_SEC, longest, last = 0.05, 0.0, time.monotonic()
    playing = asyncio.create_task(study.with_servers())
    while not playing.done():
        await asyncio.sleep(0.01)
        longest, last = max(longest, time.monotonic() - last), time.monotonic()
    playing.result()
    print(longest)

asyncio.run(main(Path(sys.argv[1])))
"""


def test_the_first_trial_of_a_job_doesnt_hold_the_program_up(tmp_path: Path) -> None:
    # Harbor loads some 2,700 Python modules when it first reads a model's name. From the project share that took 25 s
    # (job 3487679), and meanwhile no other trial started and the guard checked nothing. A new process, as a job's.
    done = subprocess.run([sys.executable, "-c", FIRST_TRIAL, str(tmp_path)], capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2])})  # fmt: skip

    assert done.returncode == 0, done.stderr[-2000:]
    assert float(done.stdout.split()[-1]) < 1
