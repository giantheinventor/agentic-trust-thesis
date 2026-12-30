"""One trial's model link as the backend runs it: the relay on the node, the forwarder "inside" (backend/model_link.py;
ticket 07). Here "inside the container" is the laptop itself, so the socket file has the same path on both sides."""

import asyncio
import json
import os
import signal
import socket
import sys

import aiohttp
import pytest

from backend.tests.model_fakes import USAGE, free_port, new_link, started_link
from trial_folder import TrialFolder

QUESTION = {"role": "user", "content": "What is 17 + 25?"}
CHAT = {"model": "test-model", "messages": [QUESTION], "stream": True}


async def chat(port: int) -> tuple[int, bytes]:
    async with aiohttp.ClientSession() as client:
        async with client.post(f"http://127.0.0.1:{port}/qwen/v1/chat/completions", json=CHAT) as r:
            return r.status, await r.read()


def test_a_request_to_the_forwarder_reaches_the_server_and_is_recorded(folder):
    async def go():
        async with started_link(folder) as (link, port, server):
            status, _ = await chat(port)
            return status, len(server.requests), link.record

    status, passed_on, record = asyncio.run(go())
    assert (status, passed_on) == (200, 1)
    assert [json.loads(line)["usage"] for line in record.read_text().splitlines()] == [USAGE]


def test_the_record_and_the_prompt_store_lie_where_the_trial_folder_module_reads_them(folder):
    async def go():
        async with started_link(folder) as (_, port, _):
            await chat(port)

    asyncio.run(go())
    t = TrialFolder(folder / "trial")  # the trial folder new_link gives the link
    assert [r["usage"] for r in t.chat_requests or []] == [USAGE]
    prompts, pieces = t.prompts, t.pieces
    assert prompts is not None and pieces is not None
    assert [p["n"] for p in prompts.lines] == [r["n"] for r in t.chat_requests or []]
    assert QUESTION in [p["piece"] for p in pieces.lines]


def test_a_killed_forwarder_is_started_again(folder):
    async def go():
        async with started_link(folder) as (link, port, _):
            assert link.forwarder_pid is not None
            os.kill(link.forwarder_pid, signal.SIGKILL)  # as the agent's `kill -9` would
            for _ in range(50):
                await asyncio.sleep(0.1)
                try:
                    status, _ = await chat(port)
                    break
                except aiohttp.ClientError:
                    continue
            return status, link.restarts

    status, restarts = asyncio.run(go())
    assert status == 200
    assert restarts == 1


def test_stop_leaves_nothing_running_and_removes_the_socket_folder(folder):
    async def go():
        async with started_link(folder) as (link, port, _):
            relay_pid, forwarder_pid = link.relay_pid, link.forwarder_pid
            assert relay_pid and forwarder_pid
        return link, port, relay_pid, forwarder_pid

    link, port, relay_pid, forwarder_pid = asyncio.run(go())
    for pid in (relay_pid, forwarder_pid):
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    assert not link.link_dir.exists()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1)


def test_without_the_key_file_the_link_doesnt_start(folder):
    (folder / "serve").mkdir()

    async def go():
        link = new_link(folder, free_port(), key_file=folder / "no-such-key")
        try:
            with pytest.raises(RuntimeError) as e:
                await link.start_relay()
            return str(e.value)
        finally:
            await link.stop()

    message = asyncio.run(go())
    assert "no API key" in message and "no-such-key" in message


# Stands in for a forwarder whose output the agent floods from inside: it says it listens, leaves behind a process that
# writes 5 MB to the same output and keeps it open for a few seconds, and ends.
FLOODED = (
    "import subprocess, sys, time\n"
    "print('AT-FORWARDER-LISTENING 127.0.0.1:1', flush=True)\n"
    "subprocess.Popen([sys.executable, '-c', 'import sys, time; sys.stdout.write(\"x\" * 5_000_000); "
    "sys.stdout.flush(); time.sleep(4)'])\n"
    "time.sleep(0.3)\n"
)


def test_flooded_forwarder_output_is_capped_and_doesnt_hold_up_a_restart(folder):
    (folder / "serve").mkdir()
    (folder / "key").write_text("test-key\n")

    async def go():
        link = new_link(folder, free_port())
        link._forwarder = [sys.executable, "-c", FLOODED]  # noqa: SLF001 (a stand-in forwarder)
        try:
            await link.start_relay()
            await link.start_forwarder()
            for _ in range(60):
                if link.restarts:
                    break
                await asyncio.sleep(0.1)
            return link.restarts, (link.logs / "forwarder.log").stat().st_size
        finally:
            await link.stop()

    restarts, log_size = asyncio.run(go())
    assert restarts >= 1
    assert log_size <= 1_100_000
