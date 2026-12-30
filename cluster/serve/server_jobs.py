"""The study's server jobs (decisions.md, "Two Slurm jobs"; ticket 13). You run it, in a short interactive CPU job,
since Python isn't allowed on the login node:

    srun -A sci-group-swe-bench -p pot-hpi-cpu-interactive -n 1 -c 1 --mem=1G --time=00:10:00 \
        python3 ~/agentic-trust/serve/server_jobs.py [--dry-run]

It keeps one server job (serve.sh: GLM and Qwen on one RTX Pro 6000 node) serving and next week's queued after it
(--dependency=afterany), each with job-end mail. It submits whatever is missing. No time limit reaches into a
maintenance in the reservation list: a new job's limit ends an hour before the next one, and it lowers the limits of
jobs already queued or running when a maintenance has been announced since. Run it once to start the servers, then
again every week (the job-end mail is the reminder) and whenever a maintenance is announced.

    srun … python3 ~/agentic-trust/serve/server_jobs.py --check [--after JOB]

The ticket 13 check instead: two short server jobs one after the other (at-serve-check, 25 minutes each), and a CPU
job that watches the first one's address files disappear and the second one's appear (backend/tests/
check-server-jobs.sh). It refuses while any other GPU job of yours is queued or running: they would share the
address files. With --after JOB, the first job waits until that one has ended (afterany), so the check can be queued
behind another server job; the same works for the study's first job.

Only the standard library, so the node's own python3 runs it.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ACCOUNT = "sci-group-swe-bench"
PARTITION = "pot-hpi-gpu-batch"
GPU_TYPE = "rtx_pro_6000"
# decisions.md, "Hardware": the 4-bit GLM on 4 RTX Pro 6000s and Qwen on a fifth of the same node, serve.sh's defaults.
# Cores and memory as in job 3440367, which served both: the images are unpacked into node RAM, which counts
# against --mem.
RESOURCES = ["-N", "1", f"--gpus={GPU_TYPE}:5", "-c", "12", "--mem=480G"]
MAIL = ["--mail-type=END,FAIL", "--mail-user=you@example.com"]  # no mail without --mail-user (wiki)
# Slurm sends USR1 to the job's main process 5 minutes before the time limit (with exec, serve.sh itself), and serve.sh
# then removes its address files and stops its servers. Without it, the time limit kills the job at once and no
# cleanup runs (cluster.md, "A job's cleanup when Slurm ends it").
EARLY_SIGNAL = "--signal=B:USR1@300"
MAX_LIMIT = timedelta(days=7)  # pot-hpi-gpu-batch's longest time limit (cluster.md, "Time limits")
JOBS_WANTED = 2  # the one serving now, and next week's, queued after it
# Slurm starts no job whose time limit reaches into a maintenance on its node (reservations.html: "only jobs that can
# complete by the reservation time will be initiated"). So each job's limit ends MARGIN before the next maintenance;
# the margin covers a queued job starting a little later than its predecessor's end.
MARGIN = timedelta(hours=1)
# A shorter job isn't worth a restart, and nothing would be queued after it: it waits until the maintenance is over.
MIN_SERVE = timedelta(days=1)


@dataclass(frozen=True)
class Maintenance:
    name: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class ServerJob:
    """One of your server jobs, as squeue shows it."""

    id: str
    state: str  # RUNNING, CONFIGURING (starting) or PENDING
    start: datetime | None  # when it started; None while it waits
    limit: timedelta


@dataclass(frozen=True)
class Step:
    """One server job of the chain, as it should be."""

    job: str | None  # the Slurm job; None for one to submit
    start: datetime  # when it starts; for a queued job, when it's expected to
    limit: timedelta  # the time limit it should have
    current_limit: timedelta | None = None  # the limit it has now; None for one to submit


def parse_limit(text: str) -> timedelta:
    """A Slurm time limit as squeue prints it: [days-]hours:minutes:seconds, or minutes:seconds."""
    days, _, clock = text.rpartition("-")
    parts = [int(p) for p in clock.split(":")]
    if len(parts) == 1:  # days-hours
        parts = [parts[0], 0, 0]
    elif len(parts) == 2 and not days:  # minutes:seconds
        parts = [0, *parts]
    elif len(parts) == 2:  # days-hours:minutes
        parts = [*parts, 0]
    hours, minutes, seconds = parts
    return timedelta(days=int(days or 0), hours=hours, minutes=minutes, seconds=seconds)


def parse_squeue(text: str) -> list[ServerJob]:
    """Your server jobs from `squeue -h -o "%i|%T|%S|%l"`, in the order they were submitted (job id)."""
    jobs = []
    for line in text.splitlines():
        if line.strip():
            job, state, start, limit = line.strip().split("|")
            started = state in ("RUNNING", "CONFIGURING")
            jobs.append(ServerJob(job, state, datetime.fromisoformat(start) if started else None, parse_limit(limit)))
    return sorted(jobs, key=lambda j: int(j.id))


def _whole_minutes(span: timedelta) -> timedelta:
    """span, cut to whole minutes: Slurm's time limits have no seconds."""
    return timedelta(minutes=span // timedelta(minutes=1))


def fit(start: datetime, maintenance: list[Maintenance], max_limit: timedelta) -> tuple[datetime, timedelta]:
    """When a job that can start at start does start, and the longest time limit it can have there: up to max_limit,
    ending MARGIN before the next maintenance. Inside a maintenance, or with less than MIN_SERVE before one, the job
    waits until that maintenance is over."""
    for window in maintenance:  # earliest first
        if window.end <= start:
            continue
        if window.start <= start:
            start = window.end
            continue
        room = window.start - MARGIN - start
        if room >= max_limit:
            break
        if room >= MIN_SERVE:
            return start, _whole_minutes(room)
        start = window.end
    return start, max_limit


def _running_limit(job: ServerJob, maintenance: list[Maintenance], now: datetime) -> timedelta:
    """The limit a running job should have: its own, or one that ends MARGIN before the first maintenance it would
    reach into (right at its start, when that's less than MARGIN away). A maintenance that has already begun is
    past helping."""
    assert job.start is not None
    for window in maintenance:
        if window.start <= now or window.start >= job.start + job.limit:
            continue
        end = window.start - MARGIN if window.start - MARGIN > now else window.start
        return _whole_minutes(end - job.start)
    return job.limit


def plan(
    jobs: list[ServerJob], maintenance: list[Maintenance], now: datetime, max_limit: timedelta = MAX_LIMIT
) -> list[Step]:
    """The chain of server jobs as it should be: one serving, one queued after it, and no time limit reaching into a
    maintenance. jobs are yours as they are now (parse_squeue), maintenance the windows on the nodes they can get
    (maintenance_on). A job's limit is only ever lowered: Slurm lets you lower your jobs' limits, not raise them."""
    steps: list[Step] = []
    start = now
    for job in jobs:
        if job.start is not None:
            begin, limit = job.start, _running_limit(job, maintenance, now)
        else:  # queued: it starts once the job before it ends
            begin, limit = fit(start, maintenance, job.limit)
        steps.append(Step(job.id, begin, limit, job.limit))
        start = begin + limit
    while len(steps) < JOBS_WANTED:
        start, limit = fit(start, maintenance, max_limit)
        steps.append(Step(None, start, limit))
        start += limit
    return steps


def expand_hostlist(hosts: str) -> set[str]:
    """Slurm's short form of a node list, written out: "gx[31-33,35],ga01" is gx31, gx32, gx33, gx35 and ga01."""
    names: set[str] = set()
    for item in re.findall(r"(?:[^,\[]|\[[^\]]*\])+", hosts):
        bracket = item.find("[")
        if bracket < 0:
            names.add(item)
            continue
        close = item.index("]", bracket)
        prefix, ranges, rest = item[:bracket], item[bracket + 1 : close], item[close + 1 :]
        for part in ranges.split(","):
            low, _, high = part.partition("-")
            for n in range(int(low), int(high or low) + 1):
                names |= {f"{prefix}{n:0{len(low)}d}{tail}" for tail in expand_hostlist(rest) or {""}}
    return names


def gpu_nodes(sinfo: str, gpu_type: str) -> set[str]:
    """The nodes with GPUs of gpu_type, from `sinfo -h -N -p <partition> -o "%N %G"`."""
    return {line.split()[0] for line in sinfo.splitlines() if f"gpu:{gpu_type}:" in line}


def maintenance_on(reservations: str, nodes: set[str]) -> tuple[list[Maintenance], dict[str, str]]:
    """The maintenance windows that touch any of nodes, earliest first, from `scontrol show reservation --oneliner`;
    and every other reservation with the reason it doesn't count. A reservation counts as maintenance when it has
    Slurm's MAINT flag or "maint" in its name."""
    windows: list[Maintenance] = []
    ignored: dict[str, str] = {}
    for line in reservations.splitlines():
        fields = dict(re.findall(r"(\w+)=(\S*)", line))
        name = fields.get("ReservationName")
        if not name:
            continue  # "No reservations in the system"
        flags = fields.get("Flags", "").split(",")
        if "MAINT" not in flags and "maint" not in name.lower():
            ignored[name] = f"not maintenance (flags {fields.get('Flags', 'none')})"
            continue
        listed = fields.get("Nodes", "")
        if listed != "ALL" and "ALL_NODES" not in flags and not expand_hostlist(listed) & nodes:
            ignored[name] = f"maintenance on {listed}, none of them an RTX Pro 6000 node"
            continue
        windows.append(Maintenance(name, datetime.fromisoformat(fields["StartTime"]),
                                   datetime.fromisoformat(fields["EndTime"])))  # fmt: skip
    return sorted(windows, key=lambda w: w.start), ignored


def slurm_time(limit: timedelta) -> str:
    """A time limit as Slurm takes it: days-hours:minutes:seconds."""
    minutes = limit // timedelta(minutes=1)
    return f"{minutes // 1440}-{minutes // 60 % 24:02d}:{minutes % 60:02d}:00"


def sbatch_command(limit: timedelta, after: str | None, *, name: str, serve_sh: Path, output_dir: Path) -> list[str]:
    """The sbatch command for one server job, queued after job after (afterany: whether that one ends by its time
    limit, a crash or scancel). exec makes serve.sh the job's main process, which Slurm's USR1 reaches."""
    return [
        "sbatch", "--parsable", "-A", ACCOUNT, "-p", PARTITION, *RESOURCES, f"--time={slurm_time(limit)}",
        "-J", name, "-o", str(output_dir / f"{name}-%j.txt"), *MAIL, EARLY_SIGNAL,
        *([f"--dependency=afterany:{after}"] if after else []), "--wrap", f"exec bash {serve_sh}",
    ]  # fmt: skip


def lower_command(job: str, limit: timedelta) -> list[str]:
    """The command that lowers a job's time limit, queued or running (you may lower your own jobs' limits)."""
    return ["scontrol", "update", f"JobId={job}", f"TimeLimit={slurm_time(limit)}"]


def reaches_into(start: datetime, end: datetime, maintenance: list[Maintenance]) -> Maintenance | None:
    """The first maintenance a job running from start to end would reach into, or None."""
    return next((w for w in maintenance if w.start < end and w.end > start), None)


# --- what follows talks to Slurm: the tests above cover the decisions, the ticket 13 check covers this part

PROJ = Path("/sc/projects/sci-group/swe-bench/agentic-trust")
HERE = Path(__file__).resolve().parent
NAME, CHECK_NAME = "at-serve", "at-serve-check"
CHECK_LIMIT = timedelta(minutes=25)  # startup (about 6 min) + serving until the USR1, 5 min before the end
# The CPU job of the check: it waits for both servers of the first job, its end, and both servers of the second one.
CHECK_JOB = ["-A", ACCOUNT, "-p", "pot-hpi-cpu-batch", "-c", "1", "--mem=4G", "--time=02:15:00", "-J",
             "server-jobs-check"]  # fmt: skip
SQUEUE, SINFO = "/usr/bin/squeue", "/usr/bin/sinfo"  # not the login node's wrappers, which take only a few flags


# The interactive job this runs in sets SLURM_* variables, and sbatch hands its whole environment to the jobs it
# submits. Without them, the server jobs get the same environment as when submitted from the login node.
CLEAN_ENV = {k: v for k, v in os.environ.items() if not k.startswith("SLURM_") or k == "SLURM_CONF"}


def _run(command: list[str]) -> str:
    """command's output; exits with its error if it fails."""
    done = subprocess.run(command, capture_output=True, text=True, env=CLEAN_ENV)
    if done.returncode != 0:
        sys.exit(f"{' '.join(command)} failed ({done.returncode}): {done.stderr.strip()}")
    return done.stdout


def _carry_out(command: list[str], dry_run: bool, placeholder: str = "") -> str:
    """Run command, or in a dry run only show it. Returns the job id sbatch --parsable prints (placeholder in a dry
    run), or scontrol's empty output."""
    if dry_run:
        print(f"    would run: {' '.join(command)}")
        return placeholder
    return _run(command).strip().split(";")[0]  # sbatch --parsable: "<job>" or "<job>;<cluster>"


def my_server_jobs(name: str) -> list[ServerJob]:
    user = os.environ.get("USER", "")
    return parse_squeue(_run([SQUEUE, "-h", "-u", user, "-n", name, "-t", "PENDING,RUNNING,CONFIGURING",
                              "-o", "%i|%T|%S|%l"]))  # fmt: skip


def my_gpu_jobs() -> dict[str, str]:
    """Job id → name, for each of your jobs queued or running in the GPU partition: in this study, server jobs."""
    out = _run([SQUEUE, "-h", "-u", os.environ.get("USER", ""), "-p", PARTITION, "-t", "PENDING,RUNNING,CONFIGURING",
                "-o", "%i|%j"])  # fmt: skip
    return dict(line.strip().split("|", 1) for line in out.splitlines() if "|" in line)


def read_maintenance() -> tuple[set[str], list[Maintenance], dict[str, str]]:
    """The RTX Pro 6000 nodes of the GPU partition, the maintenance windows on them, and the reservations ignored."""
    nodes = gpu_nodes(_run([SINFO, "-h", "-N", "-p", PARTITION, "-o", "%N %G"]), GPU_TYPE)
    windows, ignored = maintenance_on(_run(["scontrol", "show", "reservation", "--oneliner"]), nodes)
    return nodes, windows, ignored


def job_runs(job: str) -> bool:
    return bool(subprocess.run([SQUEUE, "-h", "-j", job, "-t", "RUNNING", "-o", "%i"], capture_output=True,
                               text=True).stdout.strip())  # fmt: skip


def serving_jobs() -> dict[str, str]:
    """Server name → running job, for each address file on the share whose job still runs."""
    found = {}
    for name in ("glm", "qwen"):
        try:
            text = (PROJ / "serve" / f"{name}.address").read_text()
        except OSError:
            continue
        job = dict(line.split("=", 1) for line in text.splitlines() if "=" in line).get("JOB", "")
        if job and job_runs(job):
            found[name] = job
    return found


def _end_of(job: str) -> datetime:
    """When job is expected to end, from squeue (for a queued job: its expected start plus its limit), or now if
    squeue doesn't know."""
    out = subprocess.run([SQUEUE, "-h", "-j", job, "-o", "%e"], capture_output=True, text=True).stdout.strip()
    try:
        return datetime.fromisoformat(out)
    except ValueError:
        return datetime.now().replace(second=0, microsecond=0)


def _when(t: datetime) -> str:
    return f"{t:%a %Y-%m-%d %H:%M}"


def main() -> None:
    # Under srun, only the first task acts. Without -n 1, srun started one task per CPU of the core it got (2), and two
    # copies of this script each submitted a check (2026-11-24, jobs 3455377-3455382).
    if os.environ.get("SLURM_PROCID", "0") != "0":
        return
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="show what it would do, change nothing")
    parser.add_argument("--check", action="store_true", help="the ticket 13 check: two short server jobs and a CPU job")
    parser.add_argument("--after", metavar="JOB", help="the first job waits until this Slurm job has ended (afterany)")
    args = parser.parse_args()
    if args.after is not None and not args.after.isdigit():
        sys.exit(f"--after takes a Slurm job id, not '{args.after}'")
    name, max_limit = (CHECK_NAME, CHECK_LIMIT) if args.check else (NAME, MAX_LIMIT)
    now = datetime.now().replace(second=0, microsecond=0)

    nodes, maintenance, ignored = read_maintenance()
    print(f"Maintenance on the {GPU_TYPE} nodes ({', '.join(sorted(nodes))}), from scontrol show reservation:")
    for w in maintenance:
        print(f"    {w.name}: {_when(w.start)} to {_when(w.end)}")
    if not maintenance:
        print("    none announced")
    for reservation, why in sorted(ignored.items()):
        print(f"    ignored: {reservation}, {why}")

    # Every server job writes the same address files (serve/glm.address, qwen.address), and the last one to pass its
    # smoke test takes them over. So two server jobs serving at once break each other's trials. A job counts from
    # the moment it's queued: a server job of another check that is still starting has no address file yet.
    jobs = my_server_jobs(name)
    if args.after and jobs:
        sys.exit(f"--after is for a chain's first job, and {name} has jobs already: {', '.join(j.id for j in jobs)}")
    mine = {j.id for j in jobs} | {args.after}  # the job given with --after ends before the first one starts
    others = {job: job_name for job, job_name in my_gpu_jobs().items() if job not in mine}
    others.update({job: "serving" for job in serving_jobs().values() if job not in mine})
    listed = ", ".join(f"{job} ({job_name})" for job, job_name in sorted(others.items()))
    if args.check and (jobs or others):
        sys.exit(f"Not now: {', '.join(j.id for j in jobs) or listed} queued or running would share the address files "
                 "with the check's servers. Let them end first.")  # fmt: skip
    if others:
        print(f"\nNote: your other GPU jobs {listed} would share the address files with this chain's servers: the "
              "last server to start takes them over. Let them end before this chain's first job serves.")  # fmt: skip

    start = max(now, _end_of(args.after)) if args.after else now
    steps = plan(jobs, maintenance, start, max_limit)
    state = {j.id: j.state for j in jobs}
    job_output = Path.home() / "job-output"
    if not args.dry_run:
        job_output.mkdir(exist_ok=True)
    print(f"\nServer jobs ({name}), as they should be:")
    ids: list[str] = []
    for step in steps:
        after = ids[-1] if ids else (args.after if step.job is None else None)
        if step.job is None:
            command = sbatch_command(step.limit, after, name=name, serve_sh=HERE / "serve.sh", output_dir=job_output)
            job = _carry_out(command, args.dry_run, placeholder=f"new{len(ids) + 1}")
            what = "would be submitted" if args.dry_run else "submitted"
            what += f", after {after}" if after else ", to start now"
        else:
            job = step.job
            what = (state[job].lower() if state[job] != "PENDING"
                    else f"queued after {after}" if after else "queued, waiting for GPUs")  # fmt: skip
            if step.current_limit is not None and step.limit < step.current_limit:
                _carry_out(lower_command(job, step.limit), args.dry_run)
                what += f", limit lowered from {slurm_time(step.current_limit)}"
        ids.append(job)
        end = step.start + step.limit
        clash = reaches_into(step.start, end, maintenance)
        print(f"    {job}: {what}; limit {slurm_time(step.limit)}, {_when(step.start)} to {_when(end)}"
              f"{f'  REACHES INTO {clash.name}' if clash else ''}")  # fmt: skip
    if len(jobs) > JOBS_WANTED:
        print(f"    (more than {JOBS_WANTED} server jobs: none is submitted, and each one's limit is planned as above)")

    if args.check:
        check_sh = HERE.parent / "backend" / "tests" / "check-server-jobs.sh"
        command = ["sbatch", "--parsable", *CHECK_JOB, "-o", str(job_output / "server-jobs-check-%j.txt"),
                   f"--dependency=after:{ids[0]}", "--wrap", f"bash {check_sh} {ids[0]} {ids[1]}"]  # fmt: skip
        check_job = _carry_out(command, args.dry_run, placeholder="new3")
        print(f"\ncheck job {check_job}: starts once job {ids[0]} does; its output is "
              f"~/job-output/server-jobs-check-{check_job}.txt")  # fmt: skip
    else:
        print(f"\nThe CPU job: submit it with --dependency=after:{ids[0]}, so it starts once job {ids[0]} does.")


if __name__ == "__main__":
    main()
