"""The forwarder: a port on 127.0.0.1 in, the relay's socket file out (bundle/forwarder.py; ticket 07).

It runs here with the laptop's Python 3.12 and the same flags as in the container (-I -S -B: no site packages, no
environment, no bytecode files), against a stand-in relay on a socket file.
"""

import asyncio
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path


from backend.model_link import LISTENING
from backend.tests.model_fakes import FORWARDER



@contextmanager
def forwarder(socket_file: Path, port: int = 0) -> Generator[tuple[subprocess.Popen, int]]:
    """The forwarder as its own process; port 0 lets it pick a free port, which it names in its first line."""
    proc = subprocess.Popen(
        [sys.executable, "-I", "-S", "-B", str(FORWARDER), "--port", str(port), "--socket", str(socket_file)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )  # fmt: skip
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline()
        assert line.startswith(LISTENING), line + proc.stdout.read()
        yield proc, int(line.split()[1].rsplit(":", 1)[1])
    finally:
        proc.kill()
        proc.wait()


def stand_in_relay(socket_file: Path, handle: Callable) -> "asyncio.Future":
    return asyncio.ensure_future(asyncio.start_unix_server(handle, path=str(socket_file)))


async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()
    writer.close()


async def exchange(port: int, data: bytes) -> bytes:
    """Send data through the forwarder, close the sending side, and return everything that comes back. It reads while
    it sends: with an echo on the far side, sending everything first would fill every buffer on the way and stop."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)

    async def send() -> None:
        writer.write(data)
        await writer.drain()
        writer.write_eof()

    _, reply = await asyncio.gather(send(), reader.read())
    writer.close()
    return reply


def test_bytes_pass_through_unchanged_both_ways(folder):
    data = os.urandom(3_000_000)

    async def go():
        server = await asyncio.start_unix_server(echo, path=str(folder / "relay.sock"))
        with forwarder(folder / "relay.sock") as (_, port):
            reply = await exchange(port, data)
        server.close()
        return reply

    assert asyncio.run(go()) == data


def test_a_streamed_answer_arrives_piece_by_piece(folder):
    async def slow(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(100)
        writer.write(b"first piece")
        await writer.drain()
        await asyncio.sleep(1.5)
        writer.write(b"last piece")
        writer.close()

    async def go():
        server = await asyncio.start_unix_server(slow, path=str(folder / "relay.sock"))
        with forwarder(folder / "relay.sock") as (_, port):
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"request")
            t0 = time.monotonic()
            first = await reader.read(100)
            seconds = time.monotonic() - t0
            rest = await reader.read()
            writer.close()
        server.close()
        return first, seconds, rest

    first, seconds, rest = asyncio.run(go())
    assert first == b"first piece" and seconds < 1
    assert rest == b"last piece"


def test_many_connections_at_once(folder):
    async def go():
        server = await asyncio.start_unix_server(echo, path=str(folder / "relay.sock"))
        with forwarder(folder / "relay.sock") as (_, port):
            replies = await asyncio.gather(*(exchange(port, f"request {i}".encode() * 1000) for i in range(20)))
        server.close()
        return replies

    assert asyncio.run(go()) == [f"request {i}".encode() * 1000 for i in range(20)]


def test_a_taken_port_ends_the_forwarder_with_a_message(folder):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(FORWARDER), "--port", str(port), "--socket", str(folder / "s")],
            capture_output=True, text=True, timeout=10,
        )  # fmt: skip
    assert proc.returncode != 0
    assert f"can't listen on 127.0.0.1:{port}" in proc.stderr


def test_without_the_relay_a_connection_is_closed_and_the_forwarder_keeps_going(folder):
    async def go():
        with forwarder(folder / "relay.sock") as (proc, port):
            t0 = time.monotonic()
            try:
                nothing = await exchange(port, b"request")  # no relay listening yet
            except ConnectionResetError:
                nothing = b""  # closed with the request unread, which the system reports as a reset
            seconds = time.monotonic() - t0
            server = await asyncio.start_unix_server(echo, path=str(folder / "relay.sock"))
            reply = await exchange(port, b"request")
            server.close()
            return nothing, seconds, reply, proc.poll()

    nothing, seconds, reply, still_running = asyncio.run(go())
    assert nothing == b"" and seconds < 1
    assert reply == b"request"
    assert still_running is None
