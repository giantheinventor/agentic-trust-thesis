"""Waiting until the model servers answer (backend/servers.py; ticket 09), against a stand-in vLLM server.

The CPU job starts no trial until every model server its variant needs answers: the server's address file exists
(serve/serve.sh writes it once the server passed its smoke test) and the server answers a model list request with the
API key, listing the model the address file names. Given the server job, only that job's address file counts: a file
can outlive the job that wrote it (jobs 3440717 and 3440822).
"""

import asyncio
import json
import time
from pathlib import Path

from backend.servers import ask_server, request_problem, wait_until_answering, watch
from backend.tests.model_fakes import fake_model_server, write_address

KEY = "test-key-5be2a9"


def test_a_running_server_named_in_its_address_file_answers(tmp_path: Path) -> None:
    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "qwen", server.url)
            status = await ask_server("qwen", tmp_path, KEY)
            return status, server.requests

    status, requests = asyncio.run(go())

    assert status.answers, status.detail
    assert [(r["method"], r["path"]) for r in requests] == [("GET", "/v1/models")]
    assert requests[0]["headers"]["Authorization"] == f"Bearer {KEY}"


def test_without_an_address_file_the_server_doesnt_answer(tmp_path: Path) -> None:
    status = asyncio.run(ask_server("qwen", tmp_path, KEY))

    assert not status.answers
    assert "no address file" in status.detail


def test_a_server_that_isnt_listening_doesnt_answer(tmp_path: Path) -> None:
    async def go():
        async with fake_model_server() as server:
            url = server.url
        write_address(tmp_path, "qwen", url)  # the server has stopped since; its port is closed
        return await ask_server("qwen", tmp_path, KEY)

    status = asyncio.run(go())

    assert not status.answers
    assert "doesn't answer" in status.detail


def test_asking_slurm_holds_nothing_else_up(tmp_path: Path) -> None:
    # squeue may take long. The job's guard and the trials' watchdogs run in the same process, and must check every 2 s.
    def slow_squeue(job: str) -> bool:
        time.sleep(0.5)
        return True

    async def go() -> tuple[bool, int]:
        async with fake_model_server() as server:
            write_address(tmp_path, "qwen", server.url)
            asked = asyncio.create_task(ask_server("qwen", tmp_path, KEY, job_runs=slow_squeue))
            ticks = 0
            while not asked.done():
                await asyncio.sleep(0.05)
                ticks += 1
            return (await asked).answers, ticks

    answers, ticks = asyncio.run(go())
    assert answers and ticks >= 5


def test_a_server_answers_a_request_of_one_token(tmp_path: Path) -> None:
    async def go() -> tuple[str | None, dict]:
        async with fake_model_server() as server:
            write_address(tmp_path, "qwen", server.url)
            return await request_problem("qwen", tmp_path, KEY, timeout_sec=1), server.requests[0]

    problem, request = asyncio.run(go())
    assert problem is None
    assert json.loads(request["body"])["max_tokens"] == 1
    assert request["headers"]["Authorization"] == f"Bearer {KEY}"


def test_a_server_whose_engine_hangs_doesnt_answer_a_request_though_it_lists_its_model(tmp_path: Path) -> None:
    async def go() -> tuple[bool, str | None]:
        async with fake_model_server() as server:
            server.hang = True
            write_address(tmp_path, "qwen", server.url)
            listed = await ask_server("qwen", tmp_path, KEY)
            return listed.answers, await request_problem("qwen", tmp_path, KEY, timeout_sec=0.3)

    listed, problem = asyncio.run(go())
    assert listed and problem is not None and "qwen" in problem


def test_an_error_status_isnt_an_answer(tmp_path: Path) -> None:
    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "qwen", server.url.removesuffix("/v1") + "/wrong")
            return await ask_server("qwen", tmp_path, KEY)

    status = asyncio.run(go())

    assert not status.answers
    assert "status 404" in status.detail


def test_a_server_that_lists_another_model_than_its_address_file_doesnt_count(tmp_path: Path) -> None:
    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "qwen", server.url)
            address = tmp_path / "qwen.address"
            address.write_text(address.read_text().replace("MODEL=test-model", "MODEL=Qwen/Qwen3.6-35B-A3B-FP8"))
            return await ask_server("qwen", tmp_path, KEY)

    status = asyncio.run(go())

    assert not status.answers
    assert "test-model" in status.detail and "Qwen/Qwen3.6-35B-A3B-FP8" in status.detail


def test_the_wait_goes_on_until_the_server_answers(tmp_path: Path) -> None:
    lines: list[str] = []

    async def go():
        async with fake_model_server() as server:
            async def server_ready_later():
                await asyncio.sleep(0.3)
                write_address(tmp_path, "qwen", server.url)

            ready = asyncio.create_task(server_ready_later())
            ok = await wait_until_answering(["qwen"], tmp_path, KEY, every_sec=0.05, give_up_sec=10, report=lines.append)
            await ready
            return ok

    assert asyncio.run(go())
    assert "waiting" in lines[0] and "no address file" in lines[0]
    assert "answers" in lines[-1] and "test-model" in lines[-1]


def test_the_wait_needs_every_server_and_gives_up_in_the_end(tmp_path: Path) -> None:
    lines: list[str] = []

    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "qwen", server.url)
            return await wait_until_answering(
                ["glm", "qwen"], tmp_path, KEY, every_sec=0.05, give_up_sec=0.3, report=lines.append
            )

    assert not asyncio.run(go())
    assert "gave up" in lines[-1] and "glm" in lines[-1] and "qwen" not in lines[-1]


def test_an_address_file_left_by_another_server_job_doesnt_count_even_if_its_url_answers(tmp_path: Path) -> None:
    # Slurm ended job 3440717 without serve.sh's cleanup, its address file stayed, and the next server job came up on
    # the same node and port: that URL answered before the new server had passed its smoke test.
    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "glm", server.url, job="3440717")
            return await ask_server("glm", tmp_path, KEY, job="3440822"), server.requests

    status, requests = asyncio.run(go())

    assert not status.answers
    assert "3440717" in status.detail and "3440822" in status.detail
    assert requests == []  # the left-over address isn't even asked


def test_the_wait_goes_on_until_the_server_jobs_own_address_file_is_there(tmp_path: Path) -> None:
    lines: list[str] = []

    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "glm", server.url, job="3440717")

            async def server_ready_later():
                await asyncio.sleep(0.3)
                write_address(tmp_path, "glm", server.url, job="3440822")

            ready = asyncio.create_task(server_ready_later())
            ok = await wait_until_answering(
                ["glm"], tmp_path, KEY, job="3440822", every_sec=0.05, give_up_sec=10, report=lines.append
            )
            await ready
            return ok

    assert asyncio.run(go())
    assert "waiting" in lines[0] and "3440717" in lines[0]
    assert "answers" in lines[-1] and "job 3440822" in lines[-1]


# The weekly restart (ticket 13): the CPU job runs across server jobs, so it can't name the one to wait for. It takes
# whichever server job's address file is there, as long as that job still runs: a file can outlive its job when the
# job's cleanup doesn't run (a crash, a node failure, SIGKILL).


def test_an_address_whose_job_no_longer_runs_is_gone_even_if_its_url_answers(tmp_path: Path) -> None:
    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "glm", server.url, job="3451900")
            status = await ask_server("glm", tmp_path, KEY, job_runs=lambda job: job != "3451900")
            return status, server.requests

    status, requests = asyncio.run(go())

    assert not status.answers
    assert "3451900" in status.detail and "no longer runs" in status.detail
    assert status.job == "3451900"
    assert requests == []


def test_when_slurm_cant_tell_whether_the_job_runs_the_server_itself_decides(tmp_path: Path) -> None:
    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "glm", server.url, job="3451900")
            return await ask_server("glm", tmp_path, KEY, job_runs=lambda job: None)

    status = asyncio.run(go())

    assert status.answers, status.detail
    assert status.job == "3451900"


def test_the_watch_notices_a_server_job_going_and_the_next_one_answering(tmp_path: Path) -> None:
    lines: list[str] = []

    async def go():
        async with fake_model_server() as server:
            write_address(tmp_path, "glm", server.url, job="3451900")

            async def weekly_restart():
                await asyncio.sleep(0.3)
                (tmp_path / "glm.address").unlink()  # the old job's cleanup
                await asyncio.sleep(0.3)
                write_address(tmp_path, "glm", server.url, job="3451901")  # the next one passed its smoke test

            restart = asyncio.create_task(weekly_restart())
            found = await watch(
                ["glm"], tmp_path, KEY, until=lambda statuses: all(s.answers and s.job == "3451901" for s in statuses),
                every_sec=0.05, give_up_sec=10, report=lines.append,
            )  # fmt: skip
            await restart
            return found

    met, found = asyncio.run(go())

    assert met and [(s.answers, s.job) for s in found] == [(True, "3451901")]
    assert "answers" in lines[0] and "job 3451900" in lines[0]
    assert "waiting" in lines[1] and "no address file" in lines[1]
    assert "answers" in lines[2] and "job 3451901" in lines[2]
    assert len(lines) == 3  # one line per change, not per look


def test_the_watch_gives_up_in_the_end_with_what_it_found_last(tmp_path: Path) -> None:
    met, found = asyncio.run(
        watch(["glm"], tmp_path, KEY, until=lambda statuses: all(s.answers for s in statuses), every_sec=0.05,
              give_up_sec=0.2, report=lambda line: None)
    )  # fmt: skip

    assert not met
    assert [(s.answers, s.job) for s in found] == [(False, None)]
