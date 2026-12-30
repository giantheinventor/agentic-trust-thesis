"""Ticket 07 check: a sealed trial container reaches a running Qwen server through forwarder and relay.

Run by check-model-link.sh in a CPU job, while a Qwen server job runs (backend/README.md has the commands):

    python backend/tests/check_model_link.py QWEN_JOB TASK OUT_DIR

It waits for that job's address file, starts one trial container through the backend (with its own copy of the bundle and
the relay's socket folder mounted read-only), and from inside it sends requests with link_client.py and the bundle's
Python. Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails.
"""

import asyncio
import json
import os
import socket
import sys
import time
import traceback
from pathlib import Path
from typing import Any

from harbor.models.task.task import Task
from harbor.models.trial.paths import TrialPaths

from backend.enroot import BUNDLE_MOUNT, KEY_FILE, PROJ, READY, RELAY_MOUNT, EnrootEnvironment
from backend.relay import read_url
from backend.tests.checks import (check, check_nothing_left_in, finish, own_bundle, processes_matching,
                                  wait_for_address)  # fmt: skip

CLIENT = "/tmp/at-link-client.py"
PYTHON = f"{BUNDLE_MOUNT}/python/bin/python3.12 -I -S -B"


async def client(env: EnrootEnvironment, *args: str) -> Any:  # the client's JSON
    r = await env.exec(f"{PYTHON} {CLIENT} {' '.join(args)}", timeout_sec=600)
    if r.return_code != 0:
        raise RuntimeError(f"link_client.py {args[0]} failed ({r.return_code}): {r.stderr}")
    return json.loads((r.stdout or "").strip().splitlines()[-1])


def records(env: EnrootEnvironment) -> list[dict]:
    record = env.model_link.record
    return [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []


def container_processes(env: EnrootEnvironment) -> list[int]:
    pidns = env._pidns  # noqa: SLF001 (a check script may look inside)
    found = []
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                if os.readlink(p / "ns/pid") == pidns:
                    found.append(int(p.name))
            except OSError:
                pass
    return found


async def answers(env: EnrootEnvironment, model: str) -> None:
    [one] = await client(env, "chat", model, "1")
    check("streamed-answer", one.get("status") == 200 and bool(one.get("text")) and bool(one.get("usage"))
          and one.get("done") is True, f"{one.get('chunks')} chunks, text {one.get('text', '')[:60]!r}, "
          f"usage {json.dumps(one.get('usage'))}{', error ' + one['error'] if 'error' in one else ''}")  # fmt: skip

    three = await client(env, "chat", model, "3")
    ok = all(r.get("status") == 200 and r.get("usage") and r.get("done") for r in three)
    overlap = max(r.get("start", 0) for r in three) < min(r.get("end", 0) for r in three)
    check("three-at-once", ok and overlap,
          "; ".join(f"{r.get('status')} in {r.get('end', 0) - r.get('start', 0):.1f} s" for r in three)
          + f"; all three running at the same time: {overlap}")  # fmt: skip

    chats = [r for r in records(env) if r.get("endpoint") == "chat/completions"]
    seen = sorted(json.dumps(r["usage"], sort_keys=True) for r in [one, *three] if r.get("usage"))
    recorded = sorted(json.dumps(r.get("usage"), sort_keys=True) for r in chats)
    check("relay-record-has-tokens", len(chats) == 4 and all(r.get("server") == "qwen" and r.get("status") == 200
          for r in chats) and recorded == seen,
          f"{len(chats)} chat requests in {env.model_link.record.name}; their usage is what the container got: "
          f"{recorded == seen}")  # fmt: skip
    check("record-sample", None, json.dumps(chats[-1]) if chats else "none")


async def refusals(env: EnrootEnvironment) -> None:
    before = len(records(env))
    probes = await client(env, "probe")
    refused = [p for p in probes if " 403 " in p["status"] + " "]
    new = records(env)[before:]
    check("other-requests-refused", len(refused) == len(probes) and len(new) == len(probes)
          and all(r.get("refused") for r in new),
          "; ".join(f"{p['request']} -> {p['status'].removeprefix('HTTP/1.1 ')}" for p in probes))  # fmt: skip

    glm = await client(env, "models", "glm")
    running = (PROJ / "serve" / "glm.address").exists()
    check("glm-route", None, f"/glm/v1/models -> {json.dumps(glm)} (glm.address exists: {running})")

    url = read_url(PROJ / "serve" / "qwen.address") or ""
    host, _, port = url.removeprefix("http://").removesuffix("/v1").partition(":")
    ip = socket.gethostbyname(host)
    direct = await client(env, "connect", ip, port)
    check("no-direct-route-to-server", direct != "connected", f"{ip}:{port} from inside: {direct}")


async def restart(env: EnrootEnvironment) -> None:
    find = "for p in /proc/[0-9]*; do tr '\\0' ' ' < $p/cmdline 2> /dev/null | grep -q '[f]orwarder.py' && basename $p; done"
    r = await env.exec(find)
    pids = (r.stdout or "").split()
    check("forwarder-running", len(pids) == 1, f"pid {' '.join(pids)} in the container")
    if len(pids) != 1:
        return
    restarts = env.model_link.restarts
    await env.exec(f"kill -9 {pids[0]}")
    t0 = time.monotonic()
    result: Any = {}
    while time.monotonic() - t0 < 20:
        await asyncio.sleep(0.5)
        result = await client(env, "models", "qwen")
        if isinstance(result, dict) and result.get("status") == 200:
            break
    check("killed-forwarder-restarted", isinstance(result, dict) and result.get("status") == 200
          and env.model_link.restarts == restarts + 1,
          f"answering again {time.monotonic() - t0:.1f} s after kill -9; restarts {env.model_link.restarts}")  # fmt: skip


async def mounts(env: EnrootEnvironment) -> None:
    """Can root inside make the read-only mounts writable, or take them away? Recorded, not judged: it can, and neither
    reaches another trial. The bundle there is the trial's own copy (ticket 29; check_bundle_copy.py is the check of
    that, with writing), which is what's judged here. Run last: a mount taken away stays away for the rest of the
    container's life."""
    own, detail = own_bundle(env)
    check("bundle-is-the-trial-s-own-copy", own, detail)
    for path in (BUNDLE_MOUNT, RELAY_MOUNT):
        r = await client(env, "remount", path)
        name = f"remount-{path.strip('/').replace('/', '-')}"
        if r["made_writable"]:
            check(name, None, f"root inside made {path} writable (access check: {r['access_says_writable']}); "
                              f"set back to read-only: {r['read_only_again']}. Nothing was written")  # fmt: skip
        else:
            check(name, None, f"refused: {r['error']}")
    for path in (RELAY_MOUNT, BUNDLE_MOUNT):  # the bundle last: the client runs on the bundle's Python
        r = await client(env, "umount", path)
        name = f"umount-{path.strip('/').replace('/', '-')}"
        if r["unmounted"]:
            check(name, None, f"root inside took the mount {path} away; what's left there is the container's own "
                              f"folder, which it can write to (access check: {r['access_says_writable']})")  # fmt: skip
        else:
            check(name, None, f"refused: {r['error']}")


def key_found_in_processes(env: EnrootEnvironment, key: bytes) -> list[int]:
    found = []
    for pid in container_processes(env):
        try:
            if key in Path(f"/proc/{pid}/environ").read_bytes() or key in Path(f"/proc/{pid}/cmdline").read_bytes():
                found.append(pid)
        except OSError:
            pass
    return found


def key_found_in_files(folder: Path, key: bytes) -> list[str]:
    """Regular files under folder holding the key; links are not followed."""
    found = []
    for root, _, files in os.walk(folder):
        for name in files:
            path = Path(root) / name
            try:
                if path.is_file() and not path.is_symlink() and key in path.read_bytes():
                    found.append(str(path.relative_to(folder)))
            except OSError:
                pass
    return found


async def main(job: str, task_name: str, out: Path) -> None:
    qwen = wait_for_address(PROJ / "serve" / "qwen.address", job)
    check("qwen-server-up", True, f"{qwen.get('URL')} {qwen.get('MODEL')} on {qwen.get('GPU')} (job {job})")
    key = KEY_FILE.read_text().strip().encode()
    task = Task(PROJ / "tasks/swe-rebench-leaderboard" / task_name)
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-link")
    out.mkdir(parents=True, exist_ok=True)
    env = EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__link__env",
        trial_paths=TrialPaths(out / "trial"),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
    )
    try:
        t0 = time.monotonic()
        await env.start(force_build=False)
        check("start", True, f"{time.monotonic() - t0:.1f} s; forwarder on {env.model_link.listening}")
        await env.upload_file(Path(__file__).with_name("link_client.py"), CLIENT)
        await answers(env, qwen["MODEL"])
        await refusals(env)
        await restart(env)
        await mounts(env)

        in_processes = key_found_in_processes(env, key)
        container = env._container_dir  # noqa: SLF001
        await env.stop(delete=False)
        in_files = key_found_in_files(container, key)
        in_logs = key_found_in_files(env.model_link.logs, key)
        check("no-key-in-container", not in_processes and not in_files,
              f"key in the environment or command line of container processes: {in_processes or 'none'}; "
              f"in the container's files: {in_files or 'none'}")  # fmt: skip
        check("no-key-in-relay-record", not in_logs, f"in model-link/: {in_logs or 'none'}")
        left = processes_matching("backend.relay") + processes_matching("forwarder.py") + processes_matching(READY)
        check("stop-ends-relay-and-forwarder", not left and not env.model_link.link_dir.exists(),
              f"still running: {left}; socket folder left: {env.model_link.link_dir.exists()}")  # fmt: skip
    except Exception:
        check("no-unexpected-error", False, traceback.format_exc().strip().splitlines()[-1])
        traceback.print_exc()
    finally:
        await env.stop(delete=True)
    check_nothing_left_in(ram)
    for r in records(env):
        print("    | " + json.dumps(r))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], Path(sys.argv[3])))
    finish()
