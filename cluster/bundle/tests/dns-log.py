#!/usr/bin/env python3
"""A stand-in DNS server for the sealed test container: it writes down every name lookup and answers "no such name".

Why this shows download attempts: a program that wants to reach models.dev, GitHub or the npm registry first has to
look up the name. The sealed container's /etc/resolv.conf lists no DNS server, and then both the C library and Bun ask
127.0.0.1, port 53. This script listens there. Every lookup is one log line, and the "no such name" answer makes the
program give up at once, just as it would without this script.

Usage: dns-log.py LOGFILE READYFILE
  LOGFILE    one line per lookup: time, udp/tcp, record type, name (tab-separated)
  READYFILE  written once it is listening; it lists the addresses
It runs until it is killed. Standard library only, Python 3.6 or newer.
"""
import socket
import struct
import sys
import threading
import time

LOG, READY = sys.argv[1], sys.argv[2]
TYPES = {1: "A", 5: "CNAME", 12: "PTR", 15: "MX", 16: "TXT", 28: "AAAA", 33: "SRV", 64: "SVCB", 65: "HTTPS"}
lock = threading.Lock()


def record(proto, name, qtype):
    with lock, open(LOG, "a") as f:
        f.write("%.3f\t%s\t%s\t%s\n" % (time.time(), proto, TYPES.get(qtype, qtype), name))


def reply(msg):
    """Return (name, type, answer) for a DNS query: the same ID and question, flagged as an answer, code 3 (no such
    name), no records."""
    i, labels = 12, []
    while msg[i] != 0:
        n = msg[i]
        labels.append(msg[i + 1:i + 1 + n].decode("ascii", "replace"))
        i += 1 + n
    end = i + 5  # the 0 byte, then type and class (2 bytes each)
    qtype = struct.unpack("!H", msg[i + 1:i + 3])[0]
    flags = struct.unpack("!H", msg[2:4])[0]
    # answer bit; keep the opcode and "recursion desired" bits; "recursion available"; code 3
    out_flags = 0x8000 | (flags & 0x7900) | 0x0080 | 3
    return ".".join(labels), qtype, msg[:2] + struct.pack("!HHHHH", out_flags, 1, 0, 0, 0) + msg[12:end]


def serve_udp(sock):
    while True:
        msg, addr = sock.recvfrom(4096)
        try:
            name, qtype, answer = reply(msg)
        except Exception:
            record("udp", "<unreadable query>", 0)
            continue
        record("udp", name, qtype)
        sock.sendto(answer, addr)


def recv_exact(conn, n):
    data = b""
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            raise EOFError
        data += chunk
    return data


def serve_tcp_one(conn):
    with conn:
        conn.settimeout(5)
        try:
            msg = recv_exact(conn, struct.unpack("!H", recv_exact(conn, 2))[0])
            name, qtype, answer = reply(msg)
            record("tcp", name, qtype)
            conn.sendall(struct.pack("!H", len(answer)) + answer)
        except Exception:
            pass


def serve_tcp(sock):
    while True:
        conn, _ = sock.accept()
        threading.Thread(target=serve_tcp_one, args=(conn,), daemon=True).start()


listening = []
for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
    for kind, proto, serve in ((socket.SOCK_DGRAM, "udp", serve_udp), (socket.SOCK_STREAM, "tcp", serve_tcp)):
        try:
            s = socket.socket(family, kind)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, 53))
            if kind == socket.SOCK_STREAM:
                s.listen(16)
        except OSError as e:
            print("dns-log: can't listen on %s %s port 53: %s" % (proto, host, e), file=sys.stderr)
            continue
        threading.Thread(target=serve, args=(s,), daemon=True).start()
        listening.append("%s %s:53" % (proto, host))

if "udp 127.0.0.1:53" not in listening:
    sys.exit("dns-log: not listening on udp 127.0.0.1:53, so lookups can't be seen")
open(LOG, "a").close()
with open(READY, "w") as f:
    f.write(", ".join(listening) + "\n")
while True:
    time.sleep(3600)
