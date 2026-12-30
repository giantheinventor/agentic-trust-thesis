"""The study's CPU job, as far as it runs without a cluster (run/study.py; ticket 21): which trials it plans, how it sets
each one up, and when it lets one start, with pretend model servers and Slurm."""

import asyncio
import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.tests.model_fakes import FakeModelServer, fake_model_server, write_address
from run.gate import Gate
from run.queue import Place
from run.study import Settings, pick_tasks, settings_for, settle_settings, trial_config
from run.window import Window

PLACE = Place(0, "spack__spack-52244", "p4")
KEY = "test-key-4c1e"


# ---------------------------------------------------------------------- the plan


def test_the_pilot_is_its_five_tasks_in_the_task_lists_order() -> None:
    assert pick_tasks("pilot", None) == ["vprusso__toqito-1538", "raullenchai__rapid-mlx-227", "spack__spack-52244",
                                         "stanfordnlp__dspy-9478_interface", "pypa__build-1027"]  # fmt: skip


def test_the_main_runs_are_the_91_main_tasks_and_the_calibration_batch_their_first_20() -> None:
    main = pick_tasks("main", None)

    assert len(main) == 91
    assert pick_tasks("main", 20) == main[:20]
    assert "raullenchai__rapid-mlx-228" not in main  # dropped: it needs the models' tags


# ---------------------------------------------------------------------- the trial's setup


def test_a_trial_is_set_up_as_harbor_set_up_the_six_variants_trials() -> None:
    # The config of ticket 16's P4 trial, as Harbor's own command made it (job 3486021, result.json), but for the trial's
    # name and folders, and the time limit.
    config = trial_config(
        PLACE, Path("/share/study/trials"),
        Settings(tasks=[PLACE.task], variants=["p4"], model="glm/nvidia/GLM-5.3-Flash-NVFP4", multiplier=3.0,
                 tasks_dir="/sc/projects/sci-group/swe-bench/agentic-trust/tasks/swe-rebench-leaderboard"),
        backend={"ram_dir": "/dev/shm/agentic-trust-3486021-p4"},
    )  # fmt: skip
    made = json.loads(config.model_dump_json())

    assert made["task"]["path"].endswith("/tasks/swe-rebench-leaderboard/spack__spack-52244")
    assert made["task"]["source"] == "swe-rebench-leaderboard"
    assert (made["trial_name"], made["trials_dir"]) == ("spack__spack-52244__p4", "/share/study/trials")
    assert made["agent"]["name"] == "opencode"
    assert made["agent"]["model_name"] == "glm/nvidia/GLM-5.3-Flash-NVFP4"
    assert made["agent"]["kwargs"] == {"version": "1.19.5", "skip_install": True}
    assert made["agent"]["env"] == {"OPENCODE_CONFIG": "/opt/bundle/variants/p4.json"}
    assert made["environment"]["import_path"] == "backend.enroot:EnrootEnvironment"
    assert made["environment"]["kwargs"] == {"ram_dir": "/dev/shm/agentic-trust-3486021-p4"}
    assert made["environment"]["delete"] is True
    assert made["verifier"]["import_path"] == "backend.verifier:TrialVerifier"
    assert made["agent_timeout_multiplier"] == 3.0
    assert made["timeout_multiplier"] == 1.0
    assert made["verifier_timeout_multiplier"] is None


@pytest.mark.parametrize(("role", "archived"), [("pilot", True), ("main", False)])
def test_only_the_pilot_saves_every_container_before_it_is_deleted(role: str, archived: bool) -> None:
    settings = settings_for(role, first=None, variants=["p4"], model="glm/nvidia/GLM-5.3-Flash-NVFP4", multiplier=3.0)

    made = json.loads(trial_config(PLACE, Path("/share/study/trials"), settings, backend={}).model_dump_json())

    assert made["environment"]["kwargs"].get("archive", False) is archived
    assert len(settings.tasks) == (5 if role == "pilot" else 91)


# ---------------------------------------------------------------------- going on in a later CPU job


def settings(**changes) -> Settings:
    given = Settings(tasks=["a", "b"], variants=["b", "p0"], model="glm/m", multiplier=3.0, tasks_dir="/t")
    return replace(given, **changes)


def test_a_later_job_with_the_same_settings_goes_on(tmp_path: Path) -> None:
    settle_settings(tmp_path, settings())
    settle_settings(tmp_path, settings())


@pytest.mark.parametrize("changed", [{"tasks": ["a"]}, {"variants": ["b"]}, {"model": "qwen/m"}, {"multiplier": 1.0}])
def test_a_later_job_with_other_settings_is_refused(tmp_path: Path, changed: dict) -> None:
    settle_settings(tmp_path, settings())

    with pytest.raises(SystemExit, match="other settings"):
        settle_settings(tmp_path, settings(**changed))


# ---------------------------------------------------------------------- when a trial may start


class FakeGuard:
    why: str | None = None

    def why_not_start(self) -> str | None:
        return self.why


async def asked(
    tmp_path: Path, server: FakeModelServer, *, end: str = "2099-01-01T00:00:00", guard: FakeGuard | None = None,
    job_runs: bool | None = True, names: tuple[str, ...] = ("glm", "qwen"),
) -> str | None:  # fmt: skip
    for name in names:
        write_address(tmp_path, name, server.url, job="10")
    window = Window(job_end=lambda job: end, own_job=None)
    gate = Gate(address_dir=tmp_path, key=KEY, guard=guard or FakeGuard(), window=window,
                longest={PLACE.task: timedelta(hours=3)}, job_runs=lambda job: job_runs, probe_timeout_sec=0.3,
                bundle_problem=lambda: None)  # fmt: skip
    return await gate.why_not_start(PLACE)


def ask(tmp_path: Path, **kwargs) -> str | None:
    async def go() -> str | None:
        async with fake_model_server() as server:
            server.answer_status = kwargs.pop("answer_status", 200)
            if kwargs.pop("hangs", False):
                server.hang = True
            return await asked(tmp_path, server, **kwargs)

    return asyncio.run(go())


def test_a_trial_may_start_while_both_servers_answer_and_no_restart_is_near(tmp_path: Path) -> None:
    assert ask(tmp_path) is None


def test_no_trial_starts_while_a_server_has_no_address(tmp_path: Path) -> None:
    why = ask(tmp_path, names=("glm",))

    assert why is not None and "qwen" in why


def test_no_trial_starts_on_an_address_left_by_a_job_that_no_longer_runs(tmp_path: Path) -> None:
    assert "left over" in (ask(tmp_path, job_runs=False) or "")


def test_no_trial_starts_while_a_server_lists_its_model_but_doesnt_answer_a_request(tmp_path: Path) -> None:
    # A hanging engine: the server's web part still answers.
    why = ask(tmp_path, hangs=True)

    assert why is not None and "glm" in why


def test_no_trial_starts_while_a_server_answers_requests_with_an_error(tmp_path: Path) -> None:
    assert "500" in (ask(tmp_path, answer_status=500) or "")


def test_no_trial_starts_near_a_restart(tmp_path: Path) -> None:
    soon = (datetime.now() + timedelta(hours=1)).isoformat(timespec="seconds")

    assert "server job 10" in (ask(tmp_path, end=soon) or "")


def test_no_trial_starts_while_the_guard_says_no(tmp_path: Path) -> None:
    guard = FakeGuard()
    guard.why = "only 3.0 GiB free in /dev/shm"

    assert ask(tmp_path, guard=guard) == "only 3.0 GiB free in /dev/shm"
