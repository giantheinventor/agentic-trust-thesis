"""The forwarder: inside a trial's container, it passes the agent's model requests to the trial's relay.

OpenCode's providers point at http://127.0.0.1:<port>/<server>/v1. The forwarder listens there and passes every
connection, byte for byte, through the socket file that the backend mounts at /run/at-relay/relay.sock. The relay
outside (backend/relay.py) decides what is passed on and adds the API key; the forwarder knows nothing about either.

The backend starts it from the read-only bundle with the bundle's own Python, standard library only, and starts it again
whenever it ends (context/decisions.md, "One trial", step 5):

    /opt/bundle/python/bin/python3.12 -I -S -B /opt/bundle/forwarder.py --port 18900 --socket /run/at-relay/relay.sock

It prints one line, "AT-FORWARDER-LISTENING 127.0.0.1:<port>", once it listens. --port 0 picks a free port (tests).
"""

import argparse
import asyncio
import sys

LISTENING = "AT-FORWARDER-LISTENING"
PIECE = 65536


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Copy until the reading side ends, then end the writing side too. Ending one side ("half-closing") tells the
    other end that nothing more comes, while answers can still flow back; if that isn't possible, close it."""
    try:
        while data := await reader.read(PIECE):
            writer.write(data)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()
        else:
            writer.close()
    except OSError:
        writer.close()


async def connection(client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter, socket_file: str) -> None:
    try:
        relay_r, relay_w = await asyncio.open_unix_connection(socket_file)
    except OSError as e:
        print(f"no relay at {socket_file}: {e}", file=sys.stderr, flush=True)
        client_w.close()
        return
    try:
        await asyncio.gather(pipe(client_r, relay_w), pipe(relay_r, client_w))
    finally:
        relay_w.close()
        client_w.close()


async def main(port: int, socket_file: str) -> None:
    server = await asyncio.start_server(
        lambda r, w: connection(r, w, socket_file), "127.0.0.1", port, reuse_address=True
    )
    print(f"{LISTENING} 127.0.0.1:{server.sockets[0].getsockname()[1]}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Passes connections on 127.0.0.1:PORT to the relay's socket file.")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--socket", required=True)
    args = parser.parse_args()
    try:
        asyncio.run(main(args.port, args.socket))
    except OSError as e:  # the port is taken, typically
        sys.exit(f"forwarder: can't listen on 127.0.0.1:{args.port}: {e}")
    except KeyboardInterrupt:
        pass
