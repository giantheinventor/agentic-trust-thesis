"""What the model-link laptop tests share: a stand-in for a vLLM server, helpers to talk over a socket file, and the
model link as the backend runs it with "inside the container" being the laptop."""

import asyncio
import json
import logging
import socket
import sys
import tempfile
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import aiohttp
from aiohttp import web

from backend.model_link import ModelLink

FORWARDER = Path(__file__).resolve().parents[2] / "bundle" / "forwarder.py"

# The token counts in the stand-in's answers, as vLLM reports them in the final chunk of a stream.
USAGE = {"prompt_tokens": 21, "total_tokens": 26, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 16}}
# vLLM's per-request timings (--enable-per-request-metrics), as vLLM 0.34.0 puts them next to the usage.
METRICS = {"time_to_first_token_ms": 459.7, "generation_time_ms": 479.3, "queue_time_ms": 12.5, "mean_itl_ms": 5.1,
           "tokens_per_second": 101.2, "speculative_decoding": None}  # fmt: skip


def sse(event: dict | str) -> bytes:
    return f"data: {event if isinstance(event, str) else json.dumps(event)}\n\n".encode()


def _chunk(delta: dict, finish_reason: str | None = None) -> bytes:
    choice = {"index": 0, "delta": delta, "logprobs": None, "finish_reason": finish_reason}
    return sse({"id": "chatcmpl-c1", "object": "chat.completion.chunk", "choices": [choice]})


def _tokens(text: str) -> list[str]:
    """text in pieces of a few characters, as a model streams it token by token."""
    return [text[i : i + 3] for i in range(0, len(text), 3)]


def vllm_stream(
    content: str = "",
    reasoning: str = "",
    tool_calls: tuple[tuple[str, dict], ...] = (),
    finish_reason: str = "stop",
) -> list[bytes]:
    """A streamed answer, piece by piece, as vLLM 0.34.0 sends it with stream_options.include_usage: the reasoning, the
    text and the tool calls (name first, then the arguments in pieces) as deltas, the finish reason, then a chunk with
    no choices that holds the token counts and the timings, then [DONE]. The last chunk goes out in two halves, as a
    network may split it. tool_calls: (name, arguments) pairs."""
    pieces = [_chunk({"role": "assistant", "content": ""})]
    pieces += [_chunk({"reasoning": piece}) for piece in _tokens(reasoning)]
    pieces += [_chunk({"content": piece}) for piece in _tokens(content)]
    for i, (name, arguments) in enumerate(tool_calls):
        head = {"index": i, "id": f"call_{i}", "type": "function", "function": {"name": name, "arguments": ""}}
        pieces.append(_chunk({"tool_calls": [head]}))
        pieces += [_chunk({"tool_calls": [{"index": i, "function": {"arguments": piece}}]})
                   for piece in _tokens(json.dumps(arguments))]  # fmt: skip
    pieces.append(_chunk({"content": ""}, finish_reason))
    last = sse({"id": "chatcmpl-c1", "object": "chat.completion.chunk", "choices": [], "usage": USAGE,
                "metrics": METRICS})  # fmt: skip
    return [*pieces, last[:30], last[30:], sse("[DONE]")]


STREAM_PIECES = vllm_stream(content="42", reasoning="17 plus 25 is 42.")
STREAM = b"".join(STREAM_PIECES)
ANSWER = {
    "id": "chatcmpl-c2",
    "object": "chat.completion",
    "choices": [{"index": 0, "message": {"role": "assistant", "content": "42", "reasoning": "17 plus 25 is 42."},
                 "finish_reason": "stop"}],
    "usage": USAGE,
    "metrics": METRICS,
}  # fmt: skip
MODELS = {"object": "list", "data": [{"id": "test-model", "object": "model"}]}


class FakeModelServer:
    """Stands in for vLLM's OpenAI-compatible server on 127.0.0.1. It answers chat requests, streamed or not, and the
    model list, and keeps every request it got. Any other path is a 404, as with vLLM's own unknown paths. A test can
    change what it answers: stream_pieces for streamed answers, answer (with answer_status) for the others; with
    break_after, it drops the connection after that many pieces of a stream, as a server that crashes mid-answer
    would; with silent_after, it sends nothing more after that many (-1: not even the answer's headers), as a hanging
    one would; with hang_ups, it closes the connection on that many chat requests before any byte of an answer, as
    vLLM does when it closes an idle connection just as a request comes on it (ticket 24)."""

    def __init__(self, piece_delay: float = 0.0):
        self.piece_delay = piece_delay
        self.stream_pieces = STREAM_PIECES
        self.answer: dict = ANSWER
        self.answer_status = 200
        self.break_after: int | None = None
        self.silent_after: int | None = None
        self.hang = False  # chat requests that aren't streamed get no answer; the model list still does
        self.hang_ups = 0
        self.requests: list[dict] = []
        self.most_at_once = 0
        self.cut_off = 0  # streamed answers the relay hung up on before their end
        self._at_once = 0
        self._stopping = asyncio.Event()  # a silent answer ends when the stand-in does
        self._runner: web.AppRunner | None = None
        self.url = ""

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        if request.path == "/v1/chat/completions" and self.hang_ups > 0 and request.transport is not None:
            self.hang_ups -= 1  # before reading the request, as vLLM closing an idle connection does
            self.requests.append({"method": request.method, "path": request.path, "hung_up": True})
            request.transport.close()
            return web.Response()
        body = await request.read()
        self.requests.append({"method": request.method, "path": request.path, "headers": dict(request.headers),
                              "body": body})  # fmt: skip
        if (request.method, request.path) == ("GET", "/v1/models"):
            return web.json_response(MODELS)
        if (request.method, request.path) != ("POST", "/v1/chat/completions"):
            return web.json_response({"error": "not found"}, status=404)
        if not json.loads(body).get("stream"):
            if self.hang:
                await self._stopping.wait()
            return web.json_response(self.answer, status=self.answer_status)
        self._at_once += 1
        self.most_at_once = max(self.most_at_once, self._at_once)
        try:
            if self.silent_after == -1:
                await self._stopping.wait()
            response = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8"})
            await response.prepare(request)
            for i, piece in enumerate(self.stream_pieces):
                if i == self.break_after and request.transport is not None:
                    request.transport.abort()
                    return response
                if i == self.silent_after:
                    await self._stopping.wait()
                await asyncio.sleep(self.piece_delay)
                try:
                    await response.write(piece)
                except ConnectionResetError:
                    self.cut_off += 1  # the relay hung up: vLLM would stop generating here
                    raise
            await response.write_eof()
            return response
        finally:
            self._at_once -= 1

    async def start(self) -> None:
        app = web.Application(client_max_size=64 * 2**20)
        app.router.add_route("*", "/{tail:.*}", self._handle)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        port = self._runner.addresses[0][1]
        self.url = f"http://127.0.0.1:{port}/v1"

    async def stop(self) -> None:
        self._stopping.set()
        if self._runner is not None:
            await self._runner.cleanup()


@asynccontextmanager
async def fake_model_server(piece_delay: float = 0.0) -> AsyncGenerator[FakeModelServer]:
    server = FakeModelServer(piece_delay)
    await server.start()
    try:
        yield server
    finally:
        await server.stop()


def write_address(address_dir: Path, name: str, url: str, job: str = "1") -> None:
    """An address file as serve/serve.sh writes it for a running server, in Slurm job job."""
    lines = [f"JOB={job}", "NODE=localhost", f"URL={url}", "MODEL=test-model", "SMOKE_TEST=pass"]
    (address_dir / f"{name}.address").write_text("\n".join(lines) + "\n")


def short_dir() -> Path:
    """A folder with a short path for socket files: their path may be at most 104 bytes on macOS (108 on Linux), and
    pytest's own temp folders are longer than that."""
    return Path(tempfile.mkdtemp(prefix="at-", dir="/tmp"))


def over_socket(socket_file: Path) -> aiohttp.ClientSession:
    """An HTTP client that talks over the socket file; the host name in its URLs doesn't matter."""
    return aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=str(socket_file)))


async def raw_request(socket_file: Path, request: bytes) -> bytes:
    """Send request as it is (for request lines a normal client never sends) and return the whole reply."""
    reader, writer = await asyncio.open_unix_connection(str(socket_file))
    writer.write(request)
    await writer.drain()
    reply = await reader.read()
    writer.close()
    return reply


# ---------------------------------------------------------------------- the model link, on the laptop


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def on_the_laptop(argv: list[str], out: int) -> asyncio.subprocess.Process:
    return await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.DEVNULL, stdout=out, stderr=out)


def new_link(folder: Path, port: int, key_file: Path | None = None) -> ModelLink:
    link_dir = folder / "link"
    return ModelLink(
        link_dir=link_dir,
        folder=folder / "trial",
        address_dir=folder / "serve",
        key_file=key_file or folder / "key",
        run_inside=on_the_laptop,
        forwarder=[sys.executable, "-I", "-S", "-B", str(FORWARDER), "--port", str(port),
                   "--socket", str(link_dir / "relay.sock")],
        logger=logging.getLogger("test"),
    )  # fmt: skip


@asynccontextmanager
async def started_link(folder: Path) -> AsyncGenerator[tuple[ModelLink, int, FakeModelServer]]:
    (folder / "serve").mkdir()
    (folder / "key").write_text("test-key\n")
    port = free_port()
    async with fake_model_server() as server:
        write_address(folder / "serve", "qwen", server.url)
        link = new_link(folder, port)
        try:
            await link.start_relay()
            await link.start_forwarder()
            yield link, port, server
        finally:
            await link.stop()
