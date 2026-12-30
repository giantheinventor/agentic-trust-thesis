"""Whether the model servers answer (decisions.md, "Two Slurm jobs"; ticket 09).

A server answers when its address file exists (serve/serve.sh writes it once the server has passed its smoke test) and
the server lists the model that file names, asked with the API key. The CPU job starts no trial before then
(backend/tests/check-b-trial.sh):

    python -m backend.servers qwen [glm] [--job SERVER_JOB] [--give-up-min 90]

An address file can outlive its server: serve.sh removes it when it stops, but its cleanup doesn't run when the job
dies without it (a crash, a node failure; and when Slurm ends a job whose main process isn't serve.sh, jobs 3440717
and 3440822). So an address counts only while the Slurm job it names still runs (squeue), and the next server job
removes such a file before its servers start. With --job, only the file that job wrote counts.

The CPU job runs across the weekly restarts (ticket 13), so it can't name the server job: watch() follows whichever
server job's address file is there, and reports when one goes and the next one answers.
"""

import argparse
import asyncio
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import aiohttp

from backend.enroot import KEY_FILE, PROJ
from backend.relay import read_address, read_key

ANSWERING = "AT-SERVERS-ANSWER"  # the last line once every server named answers
ANSWER_TIMEOUT_SEC = 30  # a model list is instant even under load; a server that takes longer isn't ready
SQUEUE = "/usr/bin/squeue"
JobRuns = Callable[[str], "bool | None"]  # whether a Slurm job runs; None when Slurm can't tell


@dataclass
class ServerStatus:
    name: str  # glm or qwen
    answers: bool
    detail: str  # what was found, for the job's output
    job: str | None = None  # the Slurm job its address file names; None without an address file


def slurm_job_runs(job: str) -> bool | None:
    """Whether Slurm job job runs now, from squeue; None when squeue can't tell (Slurm doesn't answer)."""
    try:
        done = subprocess.run([SQUEUE, "-h", "-j", job, "-t", "RUNNING", "-o", "%i"], capture_output=True, text=True,
                              timeout=60)  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode == 0:
        return bool(done.stdout.strip())
    return False if "Invalid job id" in done.stderr else None  # a job ended a while ago is no longer known


async def ask_server(
    name: str, address_dir: Path, key: str, job: str | None = None, job_runs: JobRuns | None = None
) -> ServerStatus:
    """Whether the server called name answers now; given job, the server that Slurm job runs. Given job_runs, an
    address file whose job no longer runs doesn't count."""
    address_file = address_dir / f"{name}.address"
    address = read_address(address_file)
    if address is None:
        return ServerStatus(name, False, f"no address file {address_file}")
    address_job = address.get("JOB")
    if job is not None and address_job != job:
        return ServerStatus(name, False, f"{address_file} is from job {address_job or '?'}, not from job {job}: "
                                         "left by an earlier server job", address_job)  # fmt: skip
    if address_job and job_runs is not None and await asyncio.to_thread(job_runs, address_job) is False:
        return ServerStatus(name, False, f"{address_file} names job {address_job}, which no longer runs: left over",
                            address_job)  # fmt: skip
    url, model = address.get("URL", "").rstrip("/"), address.get("MODEL", "")
    where = f"{url} (job {address_job or '?'} on {address.get('NODE', '?')})"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=ANSWER_TIMEOUT_SEC)) as session:
            async with session.get(f"{url}/models", headers={"Authorization": f"Bearer {key}"}) as r:
                if r.status != 200:
                    return ServerStatus(name, False, f"{where} answers with status {r.status}", address_job)
                listed = [m.get("id") for m in (await r.json()).get("data", [])]
    except (aiohttp.ClientError, OSError, TimeoutError, ValueError) as e:
        return ServerStatus(name, False, f"{where} doesn't answer: {type(e).__name__}: {e}"[:300], address_job)
    if model not in listed:
        return ServerStatus(name, False, f"{where} serves {', '.join(map(str, listed)) or 'no model'}, not {model}",
                            address_job)  # fmt: skip
    return ServerStatus(name, True, f"{where} answers with {model}", address_job)


async def request_problem(name: str, address_dir: Path, key: str, *, timeout_sec: float) -> str | None:
    """What keeps the server called name from answering a chat request of one token now; None if it answers. A server
    whose engine hangs still gives its model list (ask_server), but no token."""
    address = read_address(address_dir / f"{name}.address") or {}
    body = {"model": address.get("MODEL"), "messages": [{"role": "user", "content": "Hi."}], "max_tokens": 1}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout_sec)) as session:
            async with session.post(f"{address.get('URL', '').rstrip('/')}/chat/completions", json=body,
                                    headers={"Authorization": f"Bearer {key}"}) as r:  # fmt: skip
                return None if r.status == 200 else f"{name} answers a request with status {r.status}"
    except (aiohttp.ClientError, OSError, TimeoutError, ValueError) as e:
        return f"{name} doesn't answer a request: {type(e).__name__}: {e}"[:300]


async def watch(
    names: list[str],
    address_dir: Path,
    key: str,
    *,
    until: Callable[[list[ServerStatus]], bool],
    every_sec: float,
    give_up_sec: float,
    report: Callable[[str], None],
    job: str | None = None,
    job_runs: JobRuns | None = None,
) -> tuple[bool, list[ServerStatus]]:
    """Ask the named servers every every_sec until what is found meets until (True), or give_up_sec has passed
    (False); either way, with what was found last. report gets one line whenever what is found changes, so a long
    wait doesn't flood the job's output. job and job_runs as in ask_server."""
    started = time.monotonic()
    last: dict[str, str] = {}
    while True:
        statuses = list(await asyncio.gather(*(ask_server(name, address_dir, key, job, job_runs) for name in names)))
        minutes = (time.monotonic() - started) / 60
        for s in statuses:
            if last.get(s.name) != s.detail:
                report(f"{s.name} {'answers' if s.answers else 'waiting'} after {minutes:.1f} min: {s.detail}")
                last[s.name] = s.detail
        if until(statuses):
            return True, statuses
        if time.monotonic() - started >= give_up_sec:
            return False, statuses
        await asyncio.sleep(every_sec)


async def wait_until_answering(
    names: list[str],
    address_dir: Path,
    key: str,
    *,
    job: str | None = None,
    job_runs: JobRuns | None = None,
    every_sec: float,
    give_up_sec: float,
    report: Callable[[str], None],
) -> bool:
    """Ask the named servers every every_sec until all of them answer (True), or give_up_sec has passed (False); given
    job, the servers that Slurm job runs."""
    met, statuses = await watch(
        names, address_dir, key, until=lambda statuses: all(s.answers for s in statuses), every_sec=every_sec,
        give_up_sec=give_up_sec, report=report, job=job, job_runs=job_runs,
    )  # fmt: skip
    if not met:
        silent = [s.name for s in statuses if not s.answers]
        report(f"gave up after {give_up_sec / 60:.1f} min: {', '.join(silent)} still not answering")
    return met


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Wait until the named model servers answer. Exit code 0 once all of them do, 1 if they don't in time."
    )
    parser.add_argument("names", nargs="+", choices=["glm", "qwen"], help="the servers the trials need")
    parser.add_argument("--job", help="the Slurm job serving them: an address file another job wrote doesn't count")
    parser.add_argument("--address-dir", type=Path, default=PROJ / "serve", help="where serve.sh writes address files")
    parser.add_argument("--key-file", type=Path, default=KEY_FILE)
    parser.add_argument("--every-sec", type=float, default=30, help="how often to ask (default 30 s)")
    parser.add_argument("--give-up-min", type=float, default=90, help="how long to wait at most (default 90 min)")
    args = parser.parse_args()

    def report(line: str) -> None:
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}", flush=True)

    ok = asyncio.run(
        wait_until_answering(
            args.names, args.address_dir, read_key(args.key_file), job=args.job, job_runs=slurm_job_runs,
            every_sec=args.every_sec, give_up_sec=args.give_up_min * 60, report=report,
        )
    )  # fmt: skip
    if ok:
        report(f"{ANSWERING} {' '.join(args.names)}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
