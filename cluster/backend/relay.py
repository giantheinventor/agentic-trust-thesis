"""The model relay: one per trial, on the node, outside the container (decisions.md, "What a container can reach").

It listens on a socket file that is mounted into the trial's container, where the forwarder (bundle/forwarder.py)
passes the agent's requests to it. It passes them on to the model servers named in the address files that
serve/serve.sh writes, adds the API key and the trial's cache_salt, and records every request (ticket 12), one JSON line
each in the record file: what the measures and stop reasons need (Relay._handle), with the stuck flag
(AnswerScanner.stuck) and whether it found the server down. Next to the record, the prompt store (PromptStore) keeps
each chat request's prompt and answer for the offline measures.

The backend starts it as its own process (spawn below), so its timing doesn't depend on Harbor's event loop:

    python -m backend.relay --socket S --address-dir D --key-file K --record R
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import secrets
import signal
import sys
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import aiohttp
from aiohttp import web

from trial_folder import PIECES, PROMPTS

READY = "AT-RELAY-READY"
START_TIMEOUT_SEC = 30
# A server that sends no byte of an answer for this long counts as down: its engine hangs (ticket 21). Below OpenCode's
# own time-outs of 30 minutes (chunkTimeout, headerTimeout; bundle/variants/): if OpenCode hung up first, the record
# would say that. In the 2,591 requests of the trials up to 2026-11-30, the longest wait for a first token was 3.6 s.
SILENT_SEC = 25 * 60
# The longest request body passed on. A full context (262,144 tokens) is a few MB of JSON; aiohttp's default is 1 MiB.
MAX_REQUEST_BYTES = 64 * 2**20

# The only requests passed on: /<server>/v1/<endpoint>, for the two study servers, with the method that endpoint takes.
# The path is matched as it was sent, before any decoding, so "..", "%2e" or "//" can't reach another vLLM path.
ALLOWED_ROUTE = re.compile(r"/(glm|qwen)/v1/(chat/completions|models)")
METHODS = {"chat/completions": "POST", "models": "GET"}
# The session headers OpenCode sends with every chat request (1.16.2 and 1.19.5: packages/opencode/src/session/llm/
# request.ts): the session's id, and in a subagent's session the id of the session that started it. They are the `id`
# and `parent_id` of opencode.db's session table, so each request can be matched to its session and agent.
SESSION_HEADER = "x-session-affinity"
PARENT_HEADER = "x-parent-session-id"


def read_address(address_file: Path) -> dict[str, str] | None:
    """A server's address file (KEY=VALUE lines: JOB, NODE, URL, MODEL, ...), or None while the server doesn't run."""
    try:
        lines = address_file.read_text().splitlines()
    except FileNotFoundError:
        return None
    return dict(line.partition("=")[::2] for line in lines if "=" in line)


def read_url(address_file: Path) -> str | None:
    """The server's base URL (http://<node>:<port>/v1) from its address file, or None while it doesn't run."""
    return (read_address(address_file) or {}).get("URL", "").rstrip("/") or None


class AnswerScanner:
    """Reads an answer as it passes. A streamed answer comes as "server-sent events": lines of the form "data: {...}",
    one JSON chunk each, ending with "data: [DONE]". Each chunk holds a piece of the answer (`delta`); the one that ends
    it has the finish reason, and with stream_options.include_usage vLLM 0.34.0 adds a last chunk with no choices that
    holds the token counts (`usage`) and, with --enable-per-request-metrics, the server's timings (`metrics`). A plain
    answer is one JSON object with all of these, the answer itself under `message`."""

    def __init__(self, streamed: bool):
        self.streamed = streamed
        self.id: str | None = None
        self.finish_reason: str | None = None
        self.usage: dict | None = None
        self.metrics: dict | None = None
        self.server_error: str | None = None  # an error the server reported: an error event, or the error JSON
        self.ended = False  # the stream's closing "data: [DONE]" came
        self._message: dict | None = None  # a plain answer's message, as it came
        self._reasoning: list[str] = []
        self._content: list[str] = []
        self._calls: dict[int, dict] = {}  # the tool calls, by their index in the answer
        self._buffer = b""

    def feed(self, data: bytes) -> None:
        self._buffer += data
        if not self.streamed:
            return
        *lines, self._buffer = self._buffer.split(b"\n")
        for line in lines:
            self._line(line.strip())

    def found(self) -> dict:
        """What the record keeps of it."""
        return {
            "id": self.id,
            "finish_reason": self.finish_reason,
            "tool_calls": len(self._calls),
            "usage": self.usage,
            "metrics": self.metrics,
            "stream_ended": self.ended,
            "server_error": self.server_error,
        }

    def stuck(self) -> dict | None:
        """The stuck flag (decisions.md, "Choosing the frontier model", item 2; vLLM issue #56868): the answer was cut
        off at the length limit without a tool call, or its reasoning repeats a short piece 8 or more times back to
        back (repeated_phrase). None if neither. Takes up to a second on a long reasoning: call it off the event
        loop."""
        found: dict = {}
        if self.finish_reason == "length" and not self._calls:
            found["cut_off_without_tool_call"] = True
        if repeat := repeated_phrase("".join(self._reasoning)):
            found["repeat"], found["times"] = repeat
        return found or None

    def answer(self) -> dict | None:
        """The answer as one message: a plain answer's own, or a stream's pieces put together in the same shape. None
        if no part of an answer came, as with an error instead of an answer."""
        if self._message is not None:
            return self._message
        content, reasoning = "".join(self._content), "".join(self._reasoning)
        if not (content or reasoning or self._calls or self.finish_reason):
            return None
        return {
            "role": "assistant",
            "content": content or None,
            "reasoning": reasoning or None,
            "tool_calls": [self._calls[i] for i in sorted(self._calls)],
        }

    def finish(self) -> None:
        if self.streamed:
            self._line(self._buffer.strip())
        else:
            self._chunk(_json_object(self._buffer))

    def _line(self, line: bytes) -> None:
        if not line.startswith(b"data:"):
            return
        payload = line[5:].strip()
        if payload == b"[DONE]":
            self.ended = True
        else:
            self._chunk(_json_object(payload))

    def _chunk(self, chunk: dict) -> None:
        """One chunk of a stream, or a whole answer. Whatever doesn't have the expected shape is skipped."""
        if isinstance(chunk.get("id"), str):
            self.id = chunk["id"]
        if isinstance(chunk.get("usage"), dict):
            self.usage = chunk["usage"]
        if isinstance(chunk.get("metrics"), dict):
            self.metrics = chunk["metrics"]
        error = chunk.get("error")
        if isinstance(error, dict):
            self.server_error = str(error.get("message"))[:500]
        choices = chunk.get("choices")
        for choice in choices if isinstance(choices, list) else []:
            if not isinstance(choice, dict):
                continue
            if isinstance(choice.get("finish_reason"), str):
                self.finish_reason = choice["finish_reason"]
            if isinstance(choice.get("message"), dict):
                self._message = choice["message"]
            part = choice.get("delta") or choice.get("message")
            if not isinstance(part, dict):
                continue
            reasoning = part.get("reasoning") or part.get("reasoning_content")  # vLLM 0.34.0 sends only "reasoning"
            if isinstance(reasoning, str):
                self._reasoning.append(reasoning)
            if isinstance(part.get("content"), str):
                self._content.append(part["content"])
            calls = part.get("tool_calls")
            for i, call in enumerate(calls if isinstance(calls, list) else []):
                if isinstance(call, dict):
                    self._tool_call(i, call)

    def _tool_call(self, i: int, call: dict) -> None:
        """A stream sends each call in pieces, numbered by `index`: its id and name first, then its arguments bit by
        bit. A plain answer lists whole calls."""
        index = call.get("index")
        empty = {"id": None, "type": "function", "function": {"name": None, "arguments": ""}}
        whole = self._calls.setdefault(index if isinstance(index, int) else i, empty)
        if isinstance(call.get("id"), str):
            whole["id"] = call["id"]
        function = call.get("function")
        if isinstance(function, dict):
            if isinstance(function.get("name"), str):
                whole["function"]["name"] = function["name"]
            if isinstance(function.get("arguments"), str):
                whole["function"]["arguments"] += function["arguments"]


class PromptStore:
    """What the offline measures need of each chat request (ticket 26): its prompt as sent, for the cached part (the
    part that repeats the session's previous request) and for the briefs and returns counted in tokens, and its
    answer. Two files next to the relay's record, by the trial-folder module's names (trial_folder/README.md):
        prompts.jsonl   one line per chat request passed on: its number n (as in the record), its messages and tool
                        list as hashes, its other parameters as sent, and its answer as a hash
        pieces.jsonl    each distinct message, tool list and answer once: {"hash": …, "piece": …}
    Every request repeats the whole conversation so far, so storing each piece once keeps a trial's store about as
    big as its conversation, not as its square. A hash is the first 16 hex digits of the SHA-256 of the piece's JSON
    with sorted keys."""

    def __init__(self, folder: Path):
        self._prompts = (folder / PROMPTS.name).open("a", buffering=1)
        self._pieces = (folder / PIECES.name).open("a", buffering=1)
        self._stored: set[str] = set()

    def store_prompt(self, n: int, chat: dict) -> dict:
        """Store a chat request's messages and tools; returns its prompts.jsonl line, without the answer yet."""
        messages = chat.get("messages")
        return {
            "n": n,
            "messages": [self._piece(m) for m in messages] if isinstance(messages, list) else [self._piece(messages)],
            "tools": self._piece(chat["tools"]) if "tools" in chat else None,
            "params": {key: value for key, value in chat.items() if key not in ("messages", "tools")},
        }

    def write_prompt(self, prompt: dict, answer: dict | None) -> None:
        """The request's prompts.jsonl line, with its answer stored as a piece."""
        line = {**prompt, "answer": self._piece(answer) if answer is not None else None}
        self._prompts.write(json.dumps(line) + "\n")

    def _piece(self, value: object) -> str:
        # ASCII escapes, as everywhere the relay writes JSON: a string may hold half of a character (a lone "\\ud83d"
        # in the JSON the agent sent), which has no UTF-8 form. Escaped, it stays as the agent sent it.
        text = json.dumps(value, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        if digest not in self._stored:
            self._stored.add(digest)
            self._pieces.write(f'{{"hash":"{digest}","piece":{text}}}\n')
        return digest


REPEAT_TIMES = 8
REPEAT_MAX_CHARS = 100
# A piece of 2 to REPEAT_MAX_CHARS characters, then the same piece REPEAT_TIMES - 1 or more times more, back to back.
_REPEAT = re.compile(r"(.{2,%d}?)\1{%d,}" % (REPEAT_MAX_CHARS, REPEAT_TIMES - 1), re.DOTALL)


def repeated_phrase(reasoning: str) -> tuple[str, int] | None:
    """The first piece of text 2 to 100 characters long that comes 8 or more times back to back in the reasoning, with
    how many times, or None (the stuck rule agreed 2026-11-23, after vLLM issue #56868, where GLM-5.3-Flash's reasoning
    collapses into "= = = = …" or ".1.1.1…"). Whitespace runs count as one space."""
    flat = re.sub(r"\s+", " ", reasoning)
    for found in _REPEAT.finditer(flat):
        piece = found[1]
        if len(set(piece)) > 1:  # a run of one character ("=====", "0x0000", indentation) isn't a phrase
            return piece, len(found[0]) // len(piece)
    return None


def _header(request: web.Request, name: str) -> str | None:
    value = request.headers.get(name)
    return value[:200] if value is not None else None


def _parse(data: bytes) -> object:
    """data as JSON, or None if it isn't JSON (or is nested too deeply for Python's parser)."""
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        return None


def _json_object(data: bytes) -> dict:
    """data as a JSON object, or {} if it isn't one."""
    value = _parse(data)
    return value if isinstance(value, dict) else {}


class Relay:
    def __init__(self, address_dir: Path, key: str, record: Path, silent_sec: float = SILENT_SEC):
        self._silent_sec = silent_sec
        self._address_dir = address_dir
        self._key = key
        self._record = record.open("a", buffering=1)
        self._store = PromptStore(record.parent)
        self._count = 0
        self._session: aiohttp.ClientSession | None = None
        # vLLM mixes this into the keys of its prompt cache, so this trial never shares cached prompts with another
        # (decisions.md, "What a container can reach"). New with each relay: a retried trial gets a new one too.
        self.cache_salt = secrets.token_hex(16)

    def app(self) -> web.Application:
        app = web.Application(client_max_size=MAX_REQUEST_BYTES)
        app.router.add_route("*", "/{tail:.*}", self._handle)
        app.on_startup.append(self._open_session)
        app.on_cleanup.append(self._close_session)
        return app

    async def _open_session(self, _app: web.Application) -> None:
        timeout = aiohttp.ClientTimeout(total=None, connect=30, sock_read=self._silent_sec)
        self._session = aiohttp.ClientSession(timeout=timeout)

    async def _close_session(self, _app: web.Application) -> None:
        if self._session is not None:
            await self._session.close()

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        """Pass one request on and record it. A record has the request's number n, its start, its length in seconds,
        and as far as the request got:
            refused          why the relay didn't pass it on (with status 403 or 400)
            server, endpoint, model, stream
            session, parent_session   OpenCode's session headers (SESSION_HEADER, PARENT_HEADER)
            cache_salt       the trial's salt, on chat requests
            status           the server's, or the relay's own when it answered itself (502, 503)
            id, finish_reason, tool_calls (how many), usage, metrics (vLLM's timings), stream_ended, server_error
                             from the answer (AnswerScanner.found)
            stuck            AnswerScanner.stuck: null, or what made it stuck
            last_byte        when the last bytes of the answer came from the server (run/stop_reason.py)
            server_down      no address file, no answer, an answer the server broke off, or SILENT_SEC without a byte
            error            what went wrong on the way: the server, the container hanging up, the end of the trial
            asked_again      why the request was sent once more: the server hung up before answering (_upstream)"""
        assert self._session is not None
        self._count += 1
        started, t0 = datetime.now(UTC), time.monotonic()
        entry: dict = {"n": self._count, "start": started.isoformat(timespec="milliseconds")}
        match = ALLOWED_ROUTE.fullmatch(request.rel_url.raw_path)
        if match is None or METHODS[match[2]] != request.method:
            entry |= {"refused": f"{request.method} {request.rel_url.raw_path}"[:300]}
            return self._reply(entry, t0, 403, "the relay passes on only chat requests and model lists for glm and qwen")
        server, endpoint = match[1], match[2]
        body = await request.read()
        parsed = _parse(body)
        chat = parsed if isinstance(parsed, dict) else {}
        if endpoint == "chat/completions" and not isinstance(parsed, dict):
            entry |= {"server": server, "endpoint": endpoint, "refused": "the body isn't a JSON object"}
            return self._reply(entry, t0, 400, "a chat request's body must be a JSON object")
        entry |= {
            "server": server,
            "endpoint": endpoint,
            "model": chat.get("model"),
            "stream": chat.get("stream") is True,
            "session": _header(request, SESSION_HEADER),
            "parent_session": _header(request, PARENT_HEADER),
            "last_byte": None,
        }
        prompt: dict | None = None
        if endpoint == "chat/completions":
            prompt = self._store.store_prompt(self._count, chat)
            # The trial's own salt for the server's prompt cache, in place of any the container chose.
            body = json.dumps({**chat, "cache_salt": self.cache_salt}, separators=(",", ":")).encode()
            entry["cache_salt"] = self.cache_salt
        url = read_url(self._address_dir / f"{server}.address")
        # server_down: the server's job ended (no address file), it doesn't answer, or it broke off an answer. The
        # trial is then an infrastructure failure (decisions.md, "Stop reasons and retries").
        if url is None:
            entry |= {"server_down": True, "error": "no address file"}
            return self._reply(entry, t0, 503, f"model server {server} isn't running")
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        response: web.StreamResponse | None = None
        scanner: AnswerScanner | None = None
        writing_to_container = False  # a connection error then means the container hung up, not the server
        try:
            async with self._upstream(request.method, f"{url}/{endpoint}", body, headers, entry) as upstream:
                response = web.StreamResponse(status=upstream.status)
                response.content_type = upstream.content_type
                writing_to_container = True
                await response.prepare(request)
                writing_to_container = False
                scanner = AnswerScanner(streamed=upstream.content_type == "text/event-stream")
                async for data in upstream.content.iter_any():
                    entry["last_byte"] = datetime.now(UTC).isoformat(timespec="milliseconds")
                    scanner.feed(data)
                    writing_to_container = True
                    await response.write(data)
                    writing_to_container = False
                scanner.finish()
                entry |= {"status": upstream.status, "server_down": False}
        except asyncio.CancelledError:
            entry |= {"status": response.status if response else None, "server_down": False,
                      "error": "relay stopped (end of the trial)"}  # fmt: skip
            if scanner is not None:
                self._keep_answer(entry, scanner, prompt)
                entry["stuck"] = scanner.stuck()  # right here: the relay is stopping, nothing waits on it any more
            self._write(entry, t0)
            raise
        except (aiohttp.ClientError, OSError) as e:
            if isinstance(e, aiohttp.SocketTimeoutError):  # its own message is only "Timeout on reading data"
                e = TimeoutError(f"{self._silent_sec:g} s without a byte")
            if response is None:
                entry |= {"server_down": True, "error": f"the server didn't answer: {type(e).__name__}: {e}"[:500]}
                return self._reply(entry, t0, 502, f"model server {server} didn't answer")
            side = "the container hung up" if writing_to_container else "the server broke off the answer"
            entry |= {"status": response.status, "server_down": not writing_to_container,
                      "error": f"{side}: {type(e).__name__}: {e}"[:500]}  # fmt: skip
            await self._finish(entry, t0, scanner, prompt)  # nothing more can be sent
            return response
        await self._finish(entry, t0, scanner, prompt)
        await response.write_eof()
        return response

    @asynccontextmanager
    async def _upstream(self, method: str, url: str, body: bytes, headers: dict, entry: dict
                        ) -> AsyncGenerator[aiohttp.ClientResponse]:  # fmt: skip
        """The server's answer. A server that hung up before any byte of it is asked once more, on another connection:
        vLLM closes a connection after 5 s without a request, and aiohttp keeps one for 15 s, so a request sent on one
        just as vLLM closes it never reached the model (ticket 24: two pilot trials were retried as "server down" for
        it, each request 5 s after its session's last). aiohttp says so with ServerDisconnectedError, or with a broken
        pipe while a long request is still being sent (ClientOSError); a server that refuses the connection isn't
        hanging up (ClientConnectorError). Nothing of the first answer came, so the container gets one. A server that
        hangs up again is down."""
        assert self._session is not None
        ask = partial(self._session.request, method, url, data=body or None, headers=headers, allow_redirects=False)
        try:
            response = await ask()
        except (aiohttp.ServerDisconnectedError, aiohttp.ClientOSError) as e:
            if isinstance(e, aiohttp.ClientConnectorError):
                raise
            entry["asked_again"] = f"the server hung up before answering: {type(e).__name__}: {e}"[:500]
            response = await ask()
        async with response:
            yield response

    async def _finish(self, entry: dict, t0: float, scanner: AnswerScanner | None, prompt: dict | None) -> None:
        """Record a request whose answer has been passed on, with the stuck flag. The record is written before the
        answer's end goes to the container, so it's complete once the answer is. The stuck check takes about 2 ms per
        1,000 characters of reasoning, against the minutes a model needs to write that much. It runs in a thread: on
        600,000 characters, the event loop, and so the other trials' answers, never waited more than 1 ms
        (measured 2026-11-23)."""
        entry["seconds"] = round(time.monotonic() - t0, 3)
        try:
            if scanner is not None:
                self._keep_answer(entry, scanner, prompt)
                entry["stuck"] = await asyncio.to_thread(scanner.stuck)
        finally:
            self._write(entry, t0)

    def _keep_answer(self, entry: dict, scanner: AnswerScanner, prompt: dict | None) -> None:
        """What the answer gave the record, and the prompt with its answer to the prompt store."""
        entry |= scanner.found()
        if prompt is not None:
            self._store.write_prompt(prompt, scanner.answer())

    def _reply(self, entry: dict, t0: float, status: int, message: str) -> web.Response:
        """Answer the container itself, in the OpenAI error format, and record it."""
        entry["status"] = status
        self._write(entry, t0)
        return web.json_response({"error": {"message": message, "type": "relay", "code": status}}, status=status)

    def _write(self, entry: dict, t0: float) -> None:
        entry.setdefault("seconds", round(time.monotonic() - t0, 3))
        self._record.write(json.dumps(entry) + "\n")


def read_key(key_file: Path) -> str:
    """The vLLM API key (serve/README.md): one line in a file only you can read. It never goes into the container."""
    try:
        key = key_file.read_text().strip()
    except OSError as e:
        sys.exit(f"relay: no API key: can't read {key_file}: {e.strerror}")
    if not key:
        sys.exit(f"relay: no API key: {key_file} is empty")
    return key


async def serve(
    socket_file: Path, address_dir: Path, key: str, record: Path, silent_sec: float = SILENT_SEC
) -> None:
    # At the end of a trial, answers still running are cut off after 1 s; they are recorded as such.
    runner = web.AppRunner(
        Relay(address_dir, key, record, silent_sec).app(), access_log=None, handle_signals=False, shutdown_timeout=1
    )
    await runner.setup()
    socket_file.unlink(missing_ok=True)
    await web.UnixSite(runner, str(socket_file)).start()
    print(f"{READY} {socket_file}", flush=True)
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    await stop.wait()
    await runner.cleanup()


async def spawn(
    socket_file: Path, address_dir: Path, key_file: Path, record: Path, log: Path, silent_sec: float = SILENT_SEC
) -> asyncio.subprocess.Process:
    """Start the relay as its own process, its output in log, and wait until it listens on socket_file."""
    with log.open("ab") as out:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "backend.relay", "--socket", str(socket_file), "--address-dir", str(address_dir),
            "--key-file", str(key_file), "--record", str(record), "--silent-sec", str(silent_sec),
            stdin=asyncio.subprocess.DEVNULL, stdout=out, stderr=out,
            env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)},
        )  # fmt: skip
    deadline = time.monotonic() + START_TIMEOUT_SEC
    ready = f"{READY} {socket_file}\n"  # this relay's own line: the log may hold earlier ones
    try:
        while ready not in log.read_text(errors="replace"):
            if proc.returncode is not None or time.monotonic() > deadline:
                raise RuntimeError(f"The model relay didn't start:\n{log.read_text(errors='replace')[-2000:]}")
            await asyncio.sleep(0.05)
    except BaseException:  # also when Harbor's time limit for the start cancels the wait
        if proc.returncode is None:
            proc.kill()
        await asyncio.shield(proc.wait())
        raise
    return proc


async def terminate(proc: asyncio.subprocess.Process) -> None:
    """Stop the relay: SIGTERM lets it finish its records; SIGKILL after 10 s."""
    if proc.returncode is None:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=10)
        except TimeoutError:
            proc.kill()
            await proc.wait()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--address-dir", type=Path, required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--silent-sec", type=float, default=SILENT_SEC)
    args = parser.parse_args()
    asyncio.run(serve(args.socket, args.address_dir, read_key(args.key_file), args.record, args.silent_sec))


if __name__ == "__main__":
    main()
