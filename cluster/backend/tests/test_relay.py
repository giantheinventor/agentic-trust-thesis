"""The model relay, through its socket file, against a stand-in model server (backend/relay.py; ticket 07)."""

import asyncio
import json
import subprocess
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import aiohttp
import pytest

from backend import relay
from backend.tests.model_fakes import (
    ANSWER,
    METRICS,
    STREAM,
    STREAM_PIECES,
    USAGE,
    FakeModelServer,
    fake_model_server,
    over_socket,
    raw_request,
    sse,
    vllm_stream,
    write_address,
)

KEY = "test-key-7d1f0c"
CHAT = {"model": "test-model", "messages": [{"role": "user", "content": "What is 17 + 25?"}]}


@dataclass
class RunningRelay:
    socket: Path
    record: Path
    log: Path
    address_dir: Path
    server: FakeModelServer

    def records(self) -> list[dict]:
        return [json.loads(line) for line in self.record.read_text().splitlines()] if self.record.exists() else []


@asynccontextmanager
async def running_relay(
    folder: Path, piece_delay: float = 0.0, silent_sec: float = relay.SILENT_SEC
) -> AsyncGenerator[RunningRelay]:
    """The relay as its own process, as the backend starts it, with the stand-in server as qwen and no glm."""
    addresses = folder / "serve"
    addresses.mkdir()
    (folder / "key").write_text(KEY + "\n")
    async with fake_model_server(piece_delay) as server:
        write_address(addresses, "qwen", server.url)
        run = RunningRelay(folder / "relay.sock", folder / "requests.jsonl", folder / "relay.log", addresses, server)
        proc = await relay.spawn(run.socket, addresses, folder / "key", run.record, run.log, silent_sec)
        try:
            yield run
        finally:
            await relay.terminate(proc)


def test_streamed_answer_passes_through_and_its_tokens_are_recorded(folder):
    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                return r.status, await r.read(), run.records()

    status, body, records = asyncio.run(go())
    assert status == 200
    assert body == STREAM
    assert len(records) == 1
    assert records[0]["server"] == "qwen"
    assert records[0]["status"] == 200
    assert records[0]["stream"] is True
    assert records[0]["usage"] == USAGE
    assert records[0]["stream_ended"] is True


# The headers OpenCode 1.19.5 sends with every chat request to a vLLM provider, here from a subagent's session
# (packages/opencode/src/session/llm/request.ts). The ids are the `id` and `parent_id` of opencode.db's session table.
OPENCODE_HEADERS = {
    "x-opencode-session-id": "ses_child",
    "x-opencode-parent-session-id": "ses_frontier",
    "x-session-affinity": "ses_child",
    "X-Session-Id": "ses_child",
    "x-parent-session-id": "ses_frontier",
    "User-Agent": "opencode/1.19.5 ai-sdk/provider-utils/4.0.23 runtime/bun/1.3.4",
}


def test_an_agent_turn_is_recorded_with_its_session_finish_reason_and_server_timings(folder):
    turn = vllm_stream(reasoning="The test file is next.", tool_calls=(("read", {"filePath": "/testbed/t.py"}),),
                       finish_reason="tool_calls")  # fmt: skip
    chat = {**CHAT, "stream": True, "stream_options": {"include_usage": True}}

    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            run.server.stream_pieces = turn
            async with client.post("http://relay/qwen/v1/chat/completions", json=chat, headers=OPENCODE_HEADERS) as r:
                return await r.read(), run.records()

    body, [record] = asyncio.run(go())
    assert body == b"".join(turn)
    assert record["session"] == "ses_child"
    assert record["parent_session"] == "ses_frontier"
    assert record["finish_reason"] == "tool_calls"
    assert record["tool_calls"] == 1
    assert record["metrics"] == METRICS
    assert record["id"] == "chatcmpl-c1"


# Requests the relay must refuse without passing them on: other servers, other vLLM paths (some change the server's
# state for every trial, like resetting its prompt cache), paths that climb out of /v1, and the wrong method.
REFUSED = [
    ("GET", "/other/v1/models"),
    ("GET", "/qwen/metrics"),
    ("POST", "/qwen/reset_prefix_cache"),
    ("POST", "/qwen/v1/completions"),
    ("GET", "/qwen/v1/../metrics"),
    ("GET", "/qwen/v1/%2e%2e/metrics"),
    ("GET", "/qwen//v1/models"),
    ("GET", "/qwen/v1/chat/completions"),
    ("POST", "/qwen/v1/models"),
    ("GET", "/"),
]


def test_only_the_two_servers_chat_and_model_list_are_passed_on(folder):
    async def go():
        async with running_relay(folder) as run:
            replies = []
            for method, path in REFUSED:
                request = f"{method} {path} HTTP/1.1\r\nHost: relay\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                replies.append(await raw_request(run.socket, request.encode()))
            absolute = b"GET http://example.com/v1/models HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n"
            replies.append(await raw_request(run.socket, absolute))
            return replies, run.server.requests, run.records()

    replies, passed_on, records = asyncio.run(go())
    assert [reply.split(b"\r\n", 1)[0] for reply in replies] == [b"HTTP/1.1 403 Forbidden"] * (len(REFUSED) + 1)
    assert passed_on == []
    assert len(records) == len(REFUSED) + 1
    assert all(r["status"] == 403 and r["refused"] for r in records)


def test_the_relay_adds_the_key_and_drops_the_containers_own(folder):
    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            headers = {"Authorization": "Bearer from-the-container", "X-Api-Key": "from-the-container"}
            async with client.post("http://relay/qwen/v1/chat/completions", json=CHAT, headers=headers) as r:
                await r.read()
            return run.server.requests[0]["headers"], run.record.read_text() + run.log.read_text()

    headers, record_and_log = asyncio.run(go())
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert "X-Api-Key" not in headers
    assert "from-the-container" not in str(headers)
    assert KEY not in record_and_log


def stuck_flags(folder: Path, answers: list[list[bytes] | dict]) -> list[dict | None]:
    """The stuck flag the relay records for each answer: a stream's pieces, or a plain answer."""

    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            for answer in answers:
                streamed = isinstance(answer, list)
                if streamed:
                    run.server.stream_pieces = answer
                else:
                    run.server.answer = answer
                async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": streamed}) as r:
                    await r.read()
            return [r["stuck"] for r in run.records()]

    return asyncio.run(go())


def test_an_answer_cut_off_at_the_length_limit_without_a_tool_call_is_flagged_stuck(folder):
    cut_off = vllm_stream(reasoning="Let me think about the parser. It reads", finish_reason="length")
    cut_after_a_call = vllm_stream(tool_calls=(("bash", {"command": "pytest"}),), finish_reason="length")
    normal = vllm_stream(reasoning="Run the tests.", tool_calls=(("bash", {"command": "pytest"}),),
                         finish_reason="tool_calls")  # fmt: skip
    assert stuck_flags(folder, [cut_off, cut_after_a_call, normal]) == [{"cut_off_without_tool_call": True}, None, None]


def test_reasoning_that_repeats_a_short_piece_8_times_is_flagged_stuck(folder):
    collapsed = "First the import. Now" + " =" * 500
    message = {"role": "assistant", "content": "", "reasoning": collapsed}
    plain = {**ANSWER, "choices": [{"index": 0, "finish_reason": "stop", "message": message}]}
    flags = stuck_flags(folder, [vllm_stream(reasoning=collapsed, finish_reason="stop"), plain])
    assert flags == [{"repeat": " =", "times": 500}] * 2


def test_each_chat_request_keeps_its_prompt_and_answer_with_each_piece_stored_once(folder):
    # What the offline measures need (ticket 26): the cached part of a request is the part that repeats the session's
    # previous request, and briefs and returns are counted in tokens, so the relay keeps every prompt and answer.
    tools = [{"type": "function", "function": {"name": "read", "parameters": {"type": "object"}}}]
    system = {"role": "system", "content": "You are the frontier agent."}
    task = {"role": "user", "content": "Fix the failing test."}
    call = {"id": "call_0", "type": "function",
            "function": {"name": "read", "arguments": '{"filePath": "/testbed/a.py"}'}}  # fmt: skip
    said = {"role": "assistant", "content": "Reading.", "reasoning": "I'll read it.", "tool_calls": [call]}
    result = {"role": "tool", "tool_call_id": "call_0", "content": "def f(): ..."}
    first = {**CHAT, "stream": True, "tools": tools, "messages": [system, task]}
    second = {**CHAT, "stream": True, "tools": tools, "messages": [system, task, said, result]}

    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            run.server.stream_pieces = vllm_stream(content="Reading.", reasoning="I'll read it.",
                                                   tool_calls=(("read", {"filePath": "/testbed/a.py"}),),
                                                   finish_reason="tool_calls")  # fmt: skip
            async with client.post("http://relay/qwen/v1/chat/completions", json=first) as r:
                await r.read()
            run.server.stream_pieces = STREAM_PIECES
            async with client.post("http://relay/qwen/v1/chat/completions", json=second) as r:
                await r.read()
            async with client.get("http://relay/qwen/v1/models") as r:
                await r.read()
            return run.records()

    records = asyncio.run(go())
    prompts = [json.loads(line) for line in (folder / "prompts.jsonl").read_text().splitlines()]
    lines = [json.loads(line) for line in (folder / "pieces.jsonl").read_text().splitlines()]
    pieces = {line["hash"]: line["piece"] for line in lines}
    # Each once: 4 messages, the tool list and 2 answers, of which the first came back as the third message
    assert len(lines) == len(pieces) == 6
    assert [p["n"] for p in prompts] == [r["n"] for r in records[:2]]  # the model list has no prompt
    assert [[pieces[h] for h in p["messages"]] for p in prompts] == [first["messages"], second["messages"]]
    assert [pieces[p["tools"]] for p in prompts] == [tools, tools]
    assert [p["params"] for p in prompts] == [{"model": "test-model", "stream": True}] * 2
    assert [pieces[p["answer"]] for p in prompts] == [
        said,
        {"role": "assistant", "content": "42", "reasoning": "17 plus 25 is 42.", "tool_calls": []},
    ]


def test_each_relay_salts_the_prompt_cache_with_its_own_cache_salt(folder):
    # vLLM 0.34.0 mixes a request's cache_salt into its prompt-cache keys, so requests with different salts never share
    # cached prompts. It accepts a non-empty string of at most 128 characters without "@", "/", "\" or NUL
    # (vllm/entrypoints/generate/base/protocol.py, validate_cache_salt), and never sends it back.
    async def go():
        async with running_relay(folder) as run:
            second = folder / "second"
            second.mkdir()
            proc = await relay.spawn(second / "relay.sock", run.address_dir, folder / "key", second / "r.jsonl",
                                     second / "relay.log")  # fmt: skip
            try:
                for socket_file in (run.socket, run.socket, second / "relay.sock"):
                    async with over_socket(socket_file) as client:
                        chat = {**CHAT, "cache_salt": "chosen-by-the-agent"}
                        async with client.post("http://relay/qwen/v1/chat/completions", json=chat) as r:
                            await r.read()
                async with over_socket(run.socket) as client, client.get("http://relay/qwen/v1/models") as r:
                    await r.read()
            finally:
                await relay.terminate(proc)
            second_records = [json.loads(line) for line in (second / "r.jsonl").read_text().splitlines()]
            return run.server.requests, run.records() + second_records

    passed_on, records = asyncio.run(go())
    salts = [json.loads(r["body"])["cache_salt"] for r in passed_on[:3]]
    assert salts[0] == salts[1] != salts[2]
    for salt in salts:
        assert isinstance(salt, str) and 0 < len(salt) <= 128 and not set(salt) & set("@/\\\0")
    assert "chosen-by-the-agent" not in salts
    assert passed_on[3]["body"] == b""  # the model list is a GET, with nothing to salt
    assert [r.get("cache_salt") for r in records] == [salts[0], salts[1], None, salts[2]]


def test_a_chat_request_that_isnt_a_json_object_is_refused_rather_than_passed_on_unsalted(folder):
    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            statuses = []
            for body in (b"not json", b"[1, 2]", b""):
                async with client.post("http://relay/qwen/v1/chat/completions", data=body) as r:
                    statuses.append(r.status)
            return statuses, run.server.requests, run.records()

    statuses, passed_on, records = asyncio.run(go())
    assert statuses == [400, 400, 400]
    assert passed_on == []
    assert [(r["status"], bool(r["refused"])) for r in records] == [(400, True)] * 3


def test_a_tool_output_cut_in_the_middle_of_a_character_still_passes_on_and_is_recorded(folder):
    # A JavaScript string can hold half of a character that takes two UTF-16 units (most emoji), for instance when a
    # tool's output is cut at a length limit; JSON then carries it as a lone escape, which Python can't encode as UTF-8.
    body = b'{"model": "test-model", "messages": [{"role": "tool", "content": "cut here: \\ud83d"}]}'

    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            async with client.post("http://relay/qwen/v1/chat/completions", data=body) as r:
                status, _ = r.status, await r.read()
            return status, run.server.requests, run.records(), (folder / "prompts.jsonl").read_text()

    status, passed_on, records, prompts = asyncio.run(go())
    assert status == 200
    assert json.loads(passed_on[0]["body"])["messages"] == json.loads(body)["messages"]
    assert [r["status"] for r in records] == [200]
    assert len(prompts.splitlines()) == 1


def test_three_requests_at_once_are_passed_on_at_once(folder):
    async def go():
        async with running_relay(folder, piece_delay=0.2) as run, over_socket(run.socket) as client:

            async def one() -> bytes:
                async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                    return await r.read()

            bodies = await asyncio.gather(one(), one(), one())
            return bodies, run.server.most_at_once, run.records()

    bodies, most_at_once, records = asyncio.run(go())
    assert bodies == [STREAM] * 3
    assert most_at_once == 3
    assert [r["usage"] for r in records] == [USAGE] * 3


def test_a_long_conversation_passes_on_whole(folder):
    # 262,144 tokens of context is about 1 MB of text, more with JSON escaping; aiohttp's default limit is 1 MiB.
    long = {**CHAT, "messages": [{"role": "user", "content": "x" * 8_000_000}]}

    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            async with client.post("http://relay/qwen/v1/chat/completions", json=long) as r:
                return r.status, run.server.requests

    status, passed_on = asyncio.run(go())
    assert status == 200
    sent_on = json.loads(passed_on[0]["body"])
    del sent_on["cache_salt"]  # the relay's own addition
    assert sent_on == long


def test_a_server_that_isnt_running_or_doesnt_answer_gets_an_error_reply(folder):
    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            async with client.get("http://relay/glm/v1/models") as r:  # no glm.address
                no_address = r.status, await r.json()
            write_address(run.address_dir, "qwen", "http://127.0.0.1:9/v1")  # nothing listens on port 9
            async with client.post("http://relay/qwen/v1/chat/completions", json=CHAT) as r:
                no_answer = r.status, await r.json()
            return no_address, no_answer, run.records()

    (status1, body1), (status2, body2), records = asyncio.run(go())
    assert status1 == 503 and "glm" in body1["error"]["message"]
    assert status2 == 502 and "qwen" in body2["error"]["message"]
    assert [(r["server"], r["status"], bool(r["error"]), r["server_down"]) for r in records] == [
        ("glm", 503, True, True),
        ("qwen", 502, True, True),
    ]


# A long conversation's request is still being sent when the server hangs up: aiohttp then finds the pipe broken.
SHORT, LONG = CHAT, {**CHAT, "messages": [{"role": "user", "content": "x" * 4_000_000}]}


@pytest.mark.parametrize(("chat", "seen"), [(SHORT, "ServerDisconnectedError"), (LONG, "ClientOSError")])
def test_a_server_that_hangs_up_before_answering_is_asked_once_more(folder, chat, seen):
    # vLLM closes a connection after 5 s without a request, and the relay keeps one for longer: a request sent on it
    # just then found the server gone before it answered, and two pilot trials were retried for it (ticket 24).
    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            run.server.hang_ups = 1
            async with client.post("http://relay/qwen/v1/chat/completions", json={**chat, "stream": True}) as r:
                return r.status, await r.read(), run.records(), run.server.requests

    status, body, [record], requests = asyncio.run(go())
    assert status == 200
    assert b"[DONE]" in body
    assert record["server_down"] is False
    assert record["usage"] == USAGE
    assert seen in record["asked_again"]
    assert len(requests) == 2


def test_a_server_that_hangs_up_twice_before_answering_is_recorded_as_down(folder):
    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            run.server.hang_ups = 2
            async with client.post("http://relay/qwen/v1/chat/completions", json=CHAT) as r:
                return r.status, run.records(), run.server.requests

    status, [record], requests = asyncio.run(go())
    assert status == 502
    assert record["server_down"] is True
    assert "ServerDisconnectedError" in record["error"]
    assert len(requests) == 2  # asked once more, not again and again


def test_a_server_that_breaks_off_mid_answer_is_recorded_as_down(folder):
    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            run.server.break_after = 3  # the role and two pieces of the answer, then the connection drops
            async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                try:
                    await r.read()
                except aiohttp.ClientPayloadError:
                    pass  # the container gets an answer without its end
            return run.records()

    [record] = asyncio.run(go())
    assert record["status"] == 200
    assert record["stream_ended"] is False
    assert record["usage"] is None
    assert record["server_down"] is True
    assert "server" in record["error"]


def test_a_server_that_goes_silent_mid_answer_is_recorded_as_down(folder):
    # vLLM's engine may hang while its web server still holds the connection: no byte comes, and no error either.
    async def go():
        async with running_relay(folder, silent_sec=0.5) as run, over_socket(run.socket) as client:
            run.server.silent_after = 3
            async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                try:
                    await r.read()
                except aiohttp.ClientPayloadError:
                    pass
            return run.records()

    [record] = asyncio.run(go())
    assert record["server_down"] is True
    assert "0.5 s without a byte" in record["error"]


def test_a_server_that_never_starts_to_answer_is_recorded_as_down(folder):
    async def go():
        async with running_relay(folder, silent_sec=0.5) as run, over_socket(run.socket) as client:
            run.server.silent_after = -1  # not even the answer's headers
            async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                return r.status, run.records()

    status, [record] = asyncio.run(go())
    assert status == 502
    assert record["server_down"] is True
    assert "0.5 s without a byte" in record["error"]


def test_the_record_says_when_the_servers_last_byte_came(folder):
    async def go():
        async with running_relay(folder, silent_sec=1) as run, over_socket(run.socket) as client:
            run.server.silent_after = 3
            async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                try:
                    await r.read()
                except aiohttp.ClientPayloadError:
                    pass
            run.server.silent_after = -1
            async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                await r.read()
            return run.records()

    [answered, never] = asyncio.run(go())
    start, last = (datetime.fromisoformat(answered[key]) for key in ("start", "last_byte"))
    assert timedelta(0) <= last - start < timedelta(seconds=0.8)  # it took 1 s in all, the silence included
    assert never["last_byte"] is None


def test_a_slow_answer_isnt_a_silent_server(folder):
    # 18 pieces, 0.1 s apart: 1.8 s in all, but never 0.5 s without a byte.
    async def go():
        async with running_relay(folder, piece_delay=0.1, silent_sec=0.5) as run, over_socket(run.socket) as client:
            async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                return await r.read(), run.records()

    body, [record] = asyncio.run(go())
    assert body == STREAM
    assert record["server_down"] is False


def test_the_relay_gives_a_server_up_before_opencode_gives_its_request_up():
    # OpenCode's own time-outs are 30 minutes (bundle/variants/*.json, chunkTimeout): if its came first, the container
    # would hang up, and the record would say so instead.
    assert relay.SILENT_SEC == 25 * 60


def test_an_error_the_server_reports_is_recorded(folder):
    # vLLM 0.34.0 ends a stream that fails on its side with an error event and [DONE], under status 200
    # (chat_completion/serving.py); a request it can't take gets its error as JSON, with the status.
    failed_stream = [*vllm_stream(content="4")[:2],
                     sse({"error": {"message": "Internal server error", "type": "InternalServerError", "code": 500}}),
                     sse("[DONE]")]  # fmt: skip
    too_long = {"error": {"message": "This model's maximum context length is 262144 tokens.", "type": "BadRequestError",
                          "param": None, "code": 400}}  # fmt: skip

    async def go():
        async with running_relay(folder) as run, over_socket(run.socket) as client:
            run.server.stream_pieces = failed_stream
            async with client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True}) as r:
                await r.read()
            run.server.answer, run.server.answer_status = too_long, 400
            async with client.post("http://relay/qwen/v1/chat/completions", json=CHAT) as r:
                await r.read()
            return run.records(), [json.loads(line) for line in (folder / "prompts.jsonl").read_text().splitlines()]

    records, prompts = asyncio.run(go())
    assert prompts[1]["answer"] is None  # an error isn't an answer: the offline measures mustn't count it as one
    assert [(r["status"], r["server_error"], r["finish_reason"]) for r in records] == [
        (200, "Internal server error", None),
        (400, "This model's maximum context length is 262144 tokens.", None),
    ]


def test_a_container_that_hangs_up_mid_answer_ends_the_request_at_the_server(folder):
    async def go():
        async with running_relay(folder, piece_delay=0.2) as run:
            async with over_socket(run.socket) as client:
                r = await client.post("http://relay/qwen/v1/chat/completions", json={**CHAT, "stream": True})
                await r.content.readany()  # the first piece, then hang up
                r.close()
            for _ in range(50):
                if run.server.cut_off and run.records():
                    break
                await asyncio.sleep(0.1)
            return run.server.cut_off, run.records()

    cut_off, records = asyncio.run(go())
    assert cut_off == 1
    assert records[0]["status"] == 200 and "container" in records[0]["error"]
    assert records[0]["stream_ended"] is False
    assert records[0]["server_down"] is False


def test_each_request_goes_where_the_address_file_points_now(folder):
    async def go():
        async with running_relay(folder) as run, fake_model_server() as moved, over_socket(run.socket) as client:
            async with client.get("http://relay/qwen/v1/models") as r:
                await r.read()
            write_address(run.address_dir, "qwen", moved.url)  # the server was restarted on another node
            async with client.post("http://relay/qwen/v1/chat/completions", json=CHAT) as r:
                answer = await r.json()
            return len(run.server.requests), len(moved.requests), answer, run.records()

    first, second, answer, records = asyncio.run(go())
    assert (first, second) == (1, 1)
    assert answer["choices"][0]["message"]["content"] == "42"
    assert [(r["endpoint"], r["stream"], r["usage"]) for r in records] == [("models", False, None),
                                                                         ("chat/completions", False, USAGE)]


def test_without_its_key_file_the_relay_doesnt_start(folder):
    async def go():
        with pytest.raises(RuntimeError, match="didn't start") as e:
            await relay.spawn(folder / "relay.sock", folder, folder / "no-such-key", folder / "r.jsonl", folder / "log")
        return str(e.value)

    message = asyncio.run(go())
    assert "no-such-key" in message


def test_stopping_the_relay_mid_answer_still_records_the_request(folder):
    async def go():
        async with running_relay(folder, piece_delay=5) as run:
            # A second relay of its own, to stop while it passes on an answer that takes 30 s.
            record = folder / "second.jsonl"
            proc = await relay.spawn(folder / "second.sock", run.address_dir, folder / "key", record, run.log)
            async with over_socket(folder / "second.sock") as client:
                request = asyncio.create_task(client.post("http://relay/qwen/v1/chat/completions",
                                                          json={**CHAT, "stream": True}))  # fmt: skip
                await asyncio.sleep(0.5)
                t0 = time.monotonic()
                await relay.terminate(proc)
                seconds = time.monotonic() - t0
                request.cancel()
            lines = record.read_text().splitlines()
            return seconds, [json.loads(line) for line in lines]

    seconds, records = asyncio.run(go())
    assert seconds < 5
    assert len(records) == 1 and "relay stopped" in records[0]["error"]
    assert records[0]["stuck"] is None  # checked, and not stuck: the answer so far is the first two pieces


def test_a_start_cancelled_halfway_leaves_no_relay_running(folder):
    (folder / "key").write_text(KEY + "\n")

    async def go():
        start = asyncio.create_task(relay.spawn(folder / "relay.sock", folder, folder / "key", folder / "r.jsonl",
                                                folder / "relay.log"))  # fmt: skip
        await asyncio.sleep(0.05)  # the relay process exists, but doesn't listen yet
        start.cancel()  # as Harbor's time limit for starting a trial would
        with pytest.raises(asyncio.CancelledError):
            await start
        await asyncio.sleep(0.5)

    asyncio.run(go())
    found = subprocess.run(["pgrep", "-f", str(folder / "relay.sock")], capture_output=True, text=True).stdout
    assert found == ""
