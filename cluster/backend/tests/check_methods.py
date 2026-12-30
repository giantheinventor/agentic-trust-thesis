"""Real-container check: drives the Enroot backend's public methods on one real task image, on a cluster CPU node.

Run by check-backend.sh inside a Slurm job (backend/README.md has the command); it needs real Enroot and /dev/shm.

    python backend/tests/check_methods.py TASK OUT_DIR

Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails. Everything it starts
lives in /dev/shm/agentic-trust-<jobid>-check/; OUT_DIR (on the project share) gets the files copied out.
"""

import asyncio
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

from harbor.models.task.task import Task
from harbor.models.trial.paths import TrialPaths

from backend.enroot import PROJ, READY, EnrootEnvironment
from backend.tests.checks import check, check_nothing_left_in, finish, processes_matching

# Counts the processes inside the container whose command line matches the pattern $1 (no pgrep in the images). Write
# patterns like 'sleep 432[3]': that matches "sleep 4323" but not this command's own text.
COUNT = 'n=0; for c in /proc/[0-9]*/cmdline; do tr "\\0" " " < "$c" 2> /dev/null | grep -q -- "$1" && n=$((n + 1)); done; echo $n'


async def commands(env: EnrootEnvironment) -> None:
    r = await env.exec('python -c "import sys; print(sys.prefix)"; printf "%s\\n" "${CONDA_DEFAULT_ENV-unset}"')
    prefix, conda_env = ((r.stdout or "").splitlines() + ["", ""])[:2]
    check(
        "conda-env-active",
        r.return_code == 0 and conda_env not in ("", "unset", "base") and prefix.endswith(f"/envs/{conda_env}"),
        f"python prefix {prefix}, CONDA_DEFAULT_ENV={conda_env}",
    )
    r = await env.exec("pwd")
    check("default-folder-is-testbed", (r.stdout or "").strip() == "/testbed", (r.stdout or "").strip())
    r = await env.exec('printf "[%s]" "${_JAVA_OPTIONS-unset}"')
    check("dockerfile-env-applied", r.stdout == "[]", f"_JAVA_OPTIONS={r.stdout}")
    r = await env.exec('pwd; printf "%s\\n" "$AT_CHECK"', cwd="/tmp", env={"AT_CHECK": "a b 'c'"})
    check("cwd-and-env-per-command", r.stdout == "/tmp\na b 'c'\n", repr(r.stdout))
    r = await env.exec("echo out; echo err >&2; exit 3")
    check("stdout-stderr-exit-code", (r.stdout, r.stderr, r.return_code) == ("out\n", "err\n", 3), repr(r))
    r = await env.exec("env | cut -d= -f1 | sort | xargs")
    names = (r.stdout or "").split()
    leaks = [n for n in names if n.startswith(("SLURM", "ENROOT", "HF_", "VLLM", "XDG_", "SSH_")) or "TOKEN" in n]
    check("no-host-variables", r.return_code == 0 and not leaks, f"leaked: {leaks}" if leaks else "")
    check("variables", None, " ".join(names))
    r = await env.exec("id -u", user="root")
    check("user-root-accepted", r.stdout == "0\n", repr(r.stdout))
    try:
        await env.exec("id -u", user="nobody")
        check("other-user-refused", False, "ran as nobody")
    except ValueError as e:
        check("other-user-refused", True, str(e))


async def background_and_timeouts(env: EnrootEnvironment) -> None:
    # A command that leaves a detached process behind (which keeps its output open) still returns when it ends.
    t0 = time.monotonic()
    r = await env.exec("(sleep 4324 &); echo done")
    check("returns-when-command-ends", r.stdout == "done\n" and time.monotonic() - t0 < 10,
          f"{time.monotonic() - t0:.1f} s")  # fmt: skip

    # A timed-out command dies inside the container, with the processes below it.
    t0 = time.monotonic()
    try:
        await env.exec("sleep 4321 & sleep 4322", timeout_sec=3)
        check("timeout-raises", False, "returned normally")
    except RuntimeError as e:
        check("timeout-raises", time.monotonic() - t0 < 15, f"after {time.monotonic() - t0:.1f} s: {e}")
    await asyncio.sleep(1)
    r = await env.exec(f"set -- 'sleep 432[12]'; {COUNT}")
    check("timeout-kills-inside", r.stdout == "0\n", f"{(r.stdout or '').strip()} of the 2 sleeps left")

    # A time-out also returns when the command had a detached process holding its output.
    t0 = time.monotonic()
    try:
        await env.exec("(sleep 4325 &); sleep 4326", timeout_sec=3)
        check("timeout-returns-despite-detached", False, "returned normally")
    except RuntimeError:
        check("timeout-returns-despite-detached", time.monotonic() - t0 < 15, f"after {time.monotonic() - t0:.1f} s")


async def copies(env: EnrootEnvironment, out: Path) -> None:
    src = Path(tempfile.mkdtemp(prefix="up-", dir=out))
    (src / "sub").mkdir()
    (src / "run.sh").write_text("#!/bin/sh\necho hi\n")
    (src / "run.sh").chmod(0o755)
    (src / "sub/data.txt").write_text("data\n")
    (src / "sub/data.txt").chmod(0o640)
    (src / "link").symlink_to("sub/data.txt")
    await env.upload_dir(src, "/tmp/at-up")
    r = await env.exec("cd /tmp/at-up && ./run.sh && stat -c '%U %a %n' run.sh sub/data.txt && readlink link")
    check("upload-dir", r.stdout == "hi\nroot 755 run.sh\nroot 640 sub/data.txt\nsub/data.txt\n", repr(r.stdout))
    back = out / "down"
    await env.download_dir("/tmp/at-up", back)
    check(
        "download-dir",
        (back / "sub/data.txt").read_text() == "data\n"
        and os.access(back / "run.sh", os.X_OK)
        and os.readlink(back / "link") == "sub/data.txt",
        ", ".join(sorted(str(p.relative_to(back)) for p in back.rglob("*"))),
    )
    await env.upload_file(src / "sub/data.txt", "/tmp/at-file/new/name.txt")
    await env.download_file("/tmp/at-file/new/name.txt", out / "file/name.txt")
    check("file-round-trip", (out / "file/name.txt").read_text() == "data\n")

    # Links the agent made to host paths are never followed.
    secret = out / "host-secret.txt"
    secret.write_text("must stay on the host\n")
    hostdir = Path(tempfile.mkdtemp(prefix="host-dir-", dir=out))
    await env.exec(
        f"mkdir -p /logs/agent && echo ok > /logs/agent/ok.txt && ln -sfn {secret} /logs/agent/secret"
        f" && ln -sfn ../../../../../../../.. /logs/agent/up && ln -sfn {hostdir} /tests"
    )
    linked = out / "linked"
    await env.download_dir("/logs/agent", linked)
    check(
        "download-skips-outside-links",
        (linked / "ok.txt").read_text() == "ok\n" and not (linked / "secret").exists() and not (linked / "up").exists(),
        ", ".join(sorted(p.name for p in linked.iterdir())),
    )
    try:
        await env.download_file("/logs/agent/secret", out / "secret-copy.txt")
        check("download-file-refuses-link", False, "copied")
    except Exception as e:
        check("download-file-refuses-link", not (out / "secret-copy.txt").exists(), f"{type(e).__name__}: {e}")
    try:
        await env.upload_dir(src, "/tests")
        detail = "upload went through"
    except Exception as e:
        detail = f"{type(e).__name__}: {e}"
    check("upload-never-writes-host-path", not any(hostdir.iterdir()), detail)


async def stop(env: EnrootEnvironment, ram: Path) -> None:
    await env.exec("setsid sleep 4323 > /dev/null 2>&1 < /dev/null & exit 0")
    r = await env.exec("set -- 'sleep 432[3]'; " + COUNT)
    check("orphan-running-before-stop", r.stdout == "1\n", (r.stdout or "").strip())
    await env.stop(delete=True)
    left = processes_matching("sleep 432") + processes_matching(READY)  # the test's sleeps, and pid 1
    check("no-process-left", not left, f"still running: {left}" if left else "")
    check_nothing_left_in(ram)
    try:
        await env.exec("true")
        check("exec-after-stop-refused", False, "ran")
    except RuntimeError as e:
        check("exec-after-stop-refused", True, str(e))


async def main(task_name: str, out: Path) -> None:
    task = Task(PROJ / "tasks/swe-rebench-leaderboard" / task_name)
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-check")
    out.mkdir(parents=True, exist_ok=True)
    env = EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__check__env",
        trial_paths=TrialPaths(out / "trial"),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
    )
    try:
        t0 = time.monotonic()
        await env.start(force_build=False)
        check("start", True, f"{time.monotonic() - t0:.1f} s, unpacked into {ram}/data")
        await commands(env)
        await background_and_timeouts(env)
        await copies(env, out)
        await stop(env, ram)
    except Exception:
        check("no-unexpected-error", False, traceback.format_exc().strip().splitlines()[-1])
        traceback.print_exc()
    finally:
        await env.stop(delete=True)  # a no-op after stop(); after a crash, it leaves nothing running for the next part


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], Path(sys.argv[2])))
    finish()
