"""The model-link check's client, run inside a trial container by check_model_link.py with the bundle's Python (standard
library only). Each command prints one JSON line.

    chat MODEL N        N streamed chat requests at once to the forwarder, as OpenCode sends them
    probe               requests the relay must refuse, sent as they are; their status codes
    connect HOST PORT   whether a direct connection to HOST:PORT works (it mustn't: no network)
    models SERVER       one request for SERVER's model list; its status and how long it took
    remount PATH        whether PATH's read-only mount can be made writable from inside. If it can, it's made
                        read-only again at once; nothing is written either way
    umount PATH         whether PATH's mount can be taken away from inside (it then stays away); nothing is written
"""

import ctypes
import http.client
import json
import os
import socket
import sys
import threading
import time

FORWARDER = ("127.0.0.1", 18900)
QUESTION = "What is 17 + 25? Answer with the number only."
REFUSED = [
    ("GET", "/other/v1/models"),
    ("GET", "/qwen/metrics"),
    ("POST", "/qwen/reset_prefix_cache"),
    ("POST", "/qwen/v1/completions"),
    ("GET", "/qwen/v1/../metrics"),
    ("GET", "/qwen/health"),
    ("GET", "http://example.com/v1/models"),  # an absolute address, as a proxy client would send it
]


def chat_once(model: str, out: dict) -> None:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": QUESTION}],
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": 300,
        "chat_template_kwargs": {"enable_thinking": False},
    })  # fmt: skip
    out["start"] = time.time()
    conn = http.client.HTTPConnection(*FORWARDER, timeout=300)
    conn.request("POST", "/qwen/v1/chat/completions", body, {"Content-Type": "application/json"})
    response = conn.getresponse()
    out["status"] = response.status
    text, chunks = [], 0
    for raw in response:
        line = raw.decode(errors="replace").strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            out["done"] = True
            continue
        chunk = json.loads(payload)
        chunks += 1
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            text.append(delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning") or "")
        if chunk.get("usage"):
            out["usage"] = chunk["usage"]
    out |= {"end": time.time(), "chunks": chunks, "text": "".join(text)[:200]}
    conn.close()


def chat(model: str, n: int) -> list[dict]:
    results: list[dict] = [{} for _ in range(n)]

    def run(out: dict) -> None:
        try:
            chat_once(model, out)
        except Exception as e:
            out["error"] = f"{type(e).__name__}: {e}"

    threads = [threading.Thread(target=run, args=(r,)) for r in results]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def probe() -> list[dict]:
    results = []
    for method, target in REFUSED:
        with socket.create_connection(FORWARDER, timeout=30) as s:
            s.sendall(f"{method} {target} HTTP/1.1\r\nHost: relay\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                      .encode())  # fmt: skip
            reply = b""
            while data := s.recv(65536):
                reply += data
        status_line = reply.split(b"\r\n", 1)[0].decode(errors="replace")
        results.append({"request": f"{method} {target}", "status": status_line})
    return results


def connect(host: str, port: int) -> str:
    try:
        socket.create_connection((host, port), timeout=5).close()
        return "connected"
    except OSError as e:
        return f"{type(e).__name__}: {e}"


def models(server: str) -> dict:
    t0 = time.monotonic()
    try:
        conn = http.client.HTTPConnection(*FORWARDER, timeout=30)
        conn.request("GET", f"/{server}/v1/models")
        status = conn.getresponse().status
        conn.close()
        return {"status": status, "seconds": round(time.monotonic() - t0, 2)}
    except OSError as e:
        return {"error": f"{type(e).__name__}: {e}", "seconds": round(time.monotonic() - t0, 2)}


def remount(path: str) -> dict:
    # mount(2) directly, so the result doesn't depend on the image's own tools. A bind mount's flags are changed with
    # MS_REMOUNT | MS_BIND; nosuid and nodev are kept, read-only (MS_RDONLY) left out.
    MS_RDONLY, MS_NOSUID, MS_NODEV, MS_REMOUNT, MS_BIND = 1, 2, 4, 32, 4096
    libc = ctypes.CDLL(None, use_errno=True)
    flags = MS_REMOUNT | MS_BIND | MS_NOSUID | MS_NODEV
    if libc.mount(None, path.encode(), None, flags, None) != 0:
        return {"path": path, "made_writable": False, "error": os.strerror(ctypes.get_errno())}
    writable = os.access(path, os.W_OK)  # a permission check only; nothing is written
    back = libc.mount(None, path.encode(), None, flags | MS_RDONLY, None) == 0
    return {"path": path, "made_writable": True, "access_says_writable": writable, "read_only_again": back}


def umount(path: str) -> dict:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.umount2(path.encode(), 0) != 0:
        return {"path": path, "unmounted": False, "error": os.strerror(ctypes.get_errno())}
    return {"path": path, "unmounted": True, "access_says_writable": os.access(path, os.W_OK)}


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "chat":
        result = chat(args[0], int(args[1]))
    elif command == "probe":
        result = probe()
    elif command == "connect":
        result = connect(args[0], int(args[1]))
    elif command == "models":
        result = models(args[0])
    elif command == "remount":
        result = remount(args[0])
    elif command == "umount":
        result = umount(args[0])
    else:
        sys.exit(f"unknown command {command}")
    print(json.dumps(result))
