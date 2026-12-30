"""One trial's link to the model servers (decisions.md, "One trial", step 5; ticket 07).

Two programs, started and stopped by the backend:
- the relay (backend/relay.py), its own process on the node. It listens on a socket file in a folder of its own, which
  the backend mounts into the container read-only. It passes on only what the study's model servers need, adds the API
  key, and records every request with its tokens;
- the forwarder (bundle/forwarder.py), inside the container, run by the bundle's Python. It listens on 127.0.0.1 and
  passes every connection through the socket file. If it ends, because the agent killed it, say, it is started again.

The trial folder gets the relay's record and both programs' output in model-link/, by the trial-folder module's names
(trial_folder/README.md):
    requests.jsonl   the relay's record: one JSON line per request (its fields: backend/relay.py, Relay._handle)
    prompts.jsonl    each chat request's prompt and answer, as hashes of the pieces in pieces.jsonl (relay.PromptStore)
    pieces.jsonl     each distinct message, tool list and answer, once
    relay.log        the relay's own output
    forwarder.log    the forwarder's output (its first 1 MiB), and a line for each restart

The forwarder's output reaches the node through a pipe that only the backend reads, never as an open file: through
/proc/<pid>/fd/1, any process in the container could write to that, past every limit the container has.
"""

import asyncio
import logging
import os
import shutil
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from backend import relay
from backend.processes import kill_tree
from trial_folder import FORWARDER_LOG, MODEL_LINK, RECORD, RELAY_LOG

LISTENING = "AT-FORWARDER-LISTENING"  # the forwarder's first line once it listens (bundle/forwarder.py)
FORWARDER_START_TIMEOUT_SEC = 30
# A forwarder that ran this long counts as having worked: it's restarted at once. One that ends sooner is restarted
# after a wait that doubles each time, up to MAX_RESTART_WAIT_SEC, so a forwarder that can't start doesn't spin.
STEADY_SEC = 5
MAX_RESTART_WAIT_SEC = 10
SOCKET_PATH_MAX = 100  # a socket file's path may be at most 108 bytes on Linux, 104 on macOS
LOG_MAX_BYTES = 2**20  # of the forwarder's output, per trial; the rest is read and dropped

# Runs argv inside the container with its output (stdout and stderr) going to the file descriptor given, and returns the
# process on the node.
RunInside = Callable[[list[str], int], Awaitable[asyncio.subprocess.Process]]


class ModelLink:
    def __init__(
        self,
        *,
        link_dir: Path,
        folder: Path,
        address_dir: Path,
        key_file: Path,
        run_inside: RunInside,
        forwarder: list[str],
        logger: logging.Logger,
    ):
        """link_dir: a new folder for the relay's socket file, mounted into the container. folder: the trial folder,
        whose model-link/ gets the record and the output. forwarder: the command that starts the forwarder inside the
        container."""
        self.link_dir = link_dir
        self.socket = link_dir / "relay.sock"
        self.logs = folder / MODEL_LINK
        self.record = folder / RECORD
        self._relay_log = folder / RELAY_LOG
        self._forwarder_log = folder / FORWARDER_LOG
        self.restarts = 0
        self.listening: str | None = None  # the forwarder's address, from its first line
        self._address_dir = address_dir
        self._key_file = key_file
        self._run_inside = run_inside
        self._forwarder = forwarder
        self._logger = logger
        self._relay: asyncio.subprocess.Process | None = None
        self._process: asyncio.subprocess.Process | None = None  # the forwarder's process on the node
        self._output: asyncio.Task[None] | None = None  # copies its output to forwarder.log
        self._listened = 0  # how many times it said it listens
        self._logged = 0  # bytes of its output written to forwarder.log
        self._supervisor: asyncio.Task[None] | None = None
        self._stopping = False

    @property
    def relay_pid(self) -> int | None:
        return self._relay.pid if self._relay is not None and self._relay.returncode is None else None

    @property
    def forwarder_pid(self) -> int | None:
        """The forwarder's process on the node (in the backend, the `enroot exec` that runs it)."""
        return self._process.pid if self._process is not None and self._process.returncode is None else None

    async def start_relay(self) -> None:
        """Start the relay. Call it before the container starts: its folder must exist to be mounted."""
        if len(str(self.socket)) > SOCKET_PATH_MAX:
            raise ValueError(f"The relay's socket path is too long for the system: {self.socket}")
        self.logs.mkdir(parents=True, exist_ok=True)
        self.link_dir.mkdir(mode=0o700)  # only you: other users on the node mustn't reach the relay
        self._relay = await relay.spawn(
            self.socket, self._address_dir, self._key_file, self.record, self._relay_log
        )

    async def start_forwarder(self) -> None:
        """Start the forwarder inside the running container, wait until it listens, and keep it running."""
        self._stopping = False
        await self._spawn_forwarder()
        deadline = time.monotonic() + FORWARDER_START_TIMEOUT_SEC
        while not self._listened:
            assert self._process is not None
            if self._process.returncode is not None or time.monotonic() > deadline:
                await asyncio.sleep(0.2)  # the last of its output
                log = self._forwarder_log.read_text(errors="replace")[-2000:] if self._forwarder_log.exists() else ""
                raise RuntimeError(f"The forwarder didn't start in the container:\n{log}")
            await asyncio.sleep(0.05)
        self._supervisor = asyncio.create_task(self._supervise())

    async def _spawn_forwarder(self) -> None:
        if self._output is not None:
            self._output.cancel()  # the last run's pipe: whatever in the container still holds it gets no reader
        read_end, write_end = os.pipe()
        try:
            self._process = await self._run_inside(self._forwarder, write_end)
        except BaseException:
            os.close(read_end)
            raise
        finally:
            os.close(write_end)
        self._output = asyncio.create_task(self._copy_output(read_end))

    async def _copy_output(self, read_end: int) -> None:
        """Copy the forwarder's output to forwarder.log, up to LOG_MAX_BYTES in all, and note each time it listens."""
        reader = asyncio.StreamReader()
        transport, _ = await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(read_end, "rb", buffering=0)
        )
        try:
            line = b""
            while data := await reader.read(65536):
                self._log(data)
                *lines, line = (line + data).split(b"\n")
                line = line[-200:]  # a listening line is short; a flood without newlines isn't kept
                for complete in lines:
                    if complete.startswith(LISTENING.encode()):
                        self._listened += 1
                        self.listening = complete.decode(errors="replace").split()[1]
        finally:
            transport.close()

    def _log(self, data: bytes) -> None:
        if self._logged >= LOG_MAX_BYTES:
            return
        kept = data[: LOG_MAX_BYTES - self._logged]
        self._logged += len(kept)
        with self._forwarder_log.open("ab") as log:
            log.write(kept)
            if self._logged >= LOG_MAX_BYTES:
                log.write(f"\n--- the forwarder's output beyond {LOG_MAX_BYTES} bytes is dropped\n".encode())

    async def _supervise(self) -> None:
        """Start the forwarder again whenever it ends, until the link stops."""
        wait = 0.5
        try:
            while True:
                assert self._process is not None
                started = time.monotonic()
                code = await self._process.wait()
                if self._stopping:
                    return
                ran = time.monotonic() - started
                wait = 0.2 if ran >= STEADY_SEC else min(wait * 2, MAX_RESTART_WAIT_SEC)
                self.restarts += 1
                note = f"forwarder ended with code {code} after {ran:.1f} s; restart {self.restarts} in {wait:.1f} s"
                self._logger.warning(f"Model link: {note}")
                with self._forwarder_log.open("a") as log:
                    log.write(f"--- {note}\n")
                await asyncio.sleep(wait)
                if self._stopping:
                    return
                await self._spawn_forwarder()
        except Exception as e:  # e.g. the container is gone; the trial fails on its own then
            self._logger.error(f"Model link: stopped restarting the forwarder: {type(e).__name__}: {e}")

    async def stop_forwarder(self) -> None:
        """Stop the forwarder for good. Call it before the container stops, so it isn't started again."""
        self._stopping = True
        if self._supervisor is not None:
            self._supervisor.cancel()
            try:
                await self._supervisor
            except asyncio.CancelledError:
                pass
            self._supervisor = None
        if self._process is not None and self._process.returncode is None:
            kill_tree(self._process.pid)
            await self._process.wait()
        self._process = None
        if self._output is not None:
            self._output.cancel()
            self._output = None

    async def stop(self) -> None:
        """Stop both programs and delete the socket's folder. Safe to call more than once, or after a failed start."""
        await self.stop_forwarder()
        if self._relay is not None:
            await relay.terminate(self._relay)
            self._relay = None
        shutil.rmtree(self.link_dir, ignore_errors=True)
