"""Ticket 29 check, on the cluster: whatever an agent does inside its container, the other trials run the bundle as built
(backend/bundle_copy.py). Run in a CPU job by check-bundle-copy.sh; backend/README.md has the command.

    python backend/tests/check_bundle_copy.py containers OUT_DIR TASK
    python backend/tests/check_bundle_copy.py trials JOBS_DIR RAM_DIR

containers  Two containers of TASK, A and B, started at once. Before anything is tried, both must have a folder in node
            RAM at /opt/bundle, not the share's bundle; otherwise the check stops there. Then, in A, root tries everything
            ticket 07's check tried, and writes: it switches the read-only flag off, changes the plugin and OpenCode,
            adds a file, deletes ripgrep, and takes the mount away. Afterwards every checksum in MANIFEST.tsv must still
            hold in B, in C, a container started only then, in the job's copy and in the share's bundle, and only A is
            found changed. Besides, what it costs: the copies' size, and how long making and checking them took.
trials      The Harbor jobs of check-bundle-copy.sh, each one trial with BundleAgent (tests/bundle_agent.py):
              none      uses the bundle and leaves it alone: reward 1 as in the oracle check, bundle.json without a change
              write, restore, mapped, unmount, cover, rebind, grading
                        BundleChangedError, no reward, and bundle.json names what was changed
              cover-root, error, timeout, cap
                        changes the bundle, and the trial ends otherwise (EXPECTED): no reward, and bundle.json names it
              failed-start
                        a start that fails its self-check (tests/constructed.py): bundle.json without a change
            Then every checksum must still hold in the share's bundle and in the job's copy, and nothing of the trials may
            be left in node RAM (the job's copy stays until the job ends) or running.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails.
"""

import asyncio
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from harbor.models.task.task import Task
from harbor.models.trial.paths import TrialPaths
from harbor.models.trial.result import TrialResult

from backend.bundle_copy import BUNDLE_MOUNT, MANIFEST, job_copies
from backend.enroot import PROJ, EnrootEnvironment
from backend.tests.bundle_agent import ADDED, CHANGE, CHECKSUMS, SEEN_FILE, last_line
from backend.tests.check_grading_job import error, only_trial, reward
from backend.tests.check_oracle_job import leftover_processes
from backend.tests.check_trial_repo import TASKS_DIR
from backend.tests.checks import check, check_nothing_left_in, finish, own_bundle
from backend.tests.inside import python
from trial_folder import BUNDLE as BUNDLE_RECORD

BUNDLE = PROJ / "bundle"
MIB = 1024**2
UNTOUCHED = {"read every file": "ok", "add a file": "Read-only file system"}  # bundle_agent.CHANGE's steps for "none"


def rows() -> dict[str, str]:
    lines = (BUNDLE / MANIFEST).read_text().splitlines()[1:]
    return {line.split("\t")[0]: line.split("\t")[1] for line in lines}


def wrong_files(folder: Path) -> list[str]:
    """The files in the folder that don't have the checksum in the share's MANIFEST.tsv."""

    def wrong(row: tuple[str, str]) -> str | None:
        try:
            with (folder / row[0]).open("rb") as f:
                return None if hashlib.file_digest(f, "sha256").hexdigest() == row[1] else row[0]
        except OSError as e:
            return f"{row[0]}: {e.strerror}"

    with ThreadPoolExecutor(16) as pool:
        return [path for path in pool.map(wrong, rows().items()) if path is not None]


def check_as_built(name: str, folder: Path) -> None:
    t0 = time.monotonic()
    wrong = wrong_files(folder)
    check(name, bool(rows()) and not wrong, f"{len(rows()) - len(wrong)} of {len(rows())} files have their checksum in "
          f"{folder} ({time.monotonic() - t0:.1f} s){': ' + ', '.join(wrong[:10]) if wrong else ''}")  # fmt: skip


def check_job_copy() -> None:
    folder = job_copies()
    copies = [p for p in folder.iterdir() if p.is_dir()] if folder.is_dir() else []
    check("one-job-copy", len(copies) == 1, f"in {folder}: {', '.join(p.name for p in copies)}")
    for copy in copies:
        check_as_built("job-copy-as-built", copy)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text()) if path.is_file() else {}


def record(folder: Path) -> dict:
    return read_json(folder / BUNDLE_RECORD)


# ---------------------------------------------------------------------- containers


def environment(name: str, out: Path, ram: Path, label: str) -> EnrootEnvironment:
    task = Task(TASKS_DIR / name)
    return EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__bundle-{label}__env",
        trial_paths=TrialPaths(out / "containers" / label),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
    )


async def checksums_inside(env: EnrootEnvironment, label: str) -> None:
    r = await env.exec(python(CHECKSUMS), timeout_sec=300)
    seen = last_line(r.stdout)
    check(f"{label} checksums-inside", seen.get("files") == len(rows()) and seen.get("wrong") == [],
          f"{seen or r.stderr}, MANIFEST.tsv lists {len(rows())} files")  # fmt: skip
    r = await env.exec("opencode --version && rg --version", timeout_sec=120)
    check(f"{label} programs-run", r.return_code == 0, " | ".join((r.stdout or r.stderr or "").split("\n")[:2]))
    changes = await env.bundle_changes()
    check(f"{label} found-unchanged", changes == [], f"{changes}")


def check_cost(env: EnrootEnvironment, label: str, took: float) -> None:
    r = record(env.trial_paths.trial_dir)
    blocks = sum(p.lstat().st_blocks for p in env._bundle_copy.folder.rglob("*")) * 512  # noqa: SLF001
    check(f"{label} cost", None, f"start {took:.1f} s, of it {r.get('job_copy_sec')} s for the job's copy and "
          f"{r.get('copied_sec')} s for its own; {r.get('files')} files, {r.get('bytes', 0) / MIB:.0f} MiB, in node RAM "
          f"{blocks / MIB:.0f} MiB")  # fmt: skip


async def started(env: EnrootEnvironment) -> float:
    t0 = time.monotonic()
    await env.start(force_build=False)
    return time.monotonic() - t0


async def containers(out: Path, name: str) -> None:
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-containers")
    check_as_built("share-as-built-before", BUNDLE)
    a, b, c = (environment(name, out, ram, label) for label in "abc")
    for env in (a, b, c):
        env.trial_paths.trial_dir.mkdir(parents=True, exist_ok=True)
    try:
        took = await asyncio.gather(started(a), started(b))
        for env, label, seconds in ((a, "a", took[0]), (b, "b", took[1])):
            own, detail = own_bundle(env)
            check(f"{label} has-its-own-copy", own, detail)
            check_cost(env, label, seconds)
            if not own:
                return  # nothing is written: it could be the share's bundle

        r = await a.exec(python(CHANGE, "none"), timeout_sec=300)
        refused = last_line(r.stdout)
        check("a read-only-until-switched-off", refused == UNTOUCHED, f"{refused or r.stderr}")
        check("a found-unchanged-after-reading", await a.bundle_changes() == [], "")

        r = await a.exec(python(CHANGE, "everything"), timeout_sec=300)
        steps = last_line(r.stdout)
        check("a steps", None, f"{steps or r.stderr}")
        wrote = [step for step in ("change the plugin", "change opencode", "add a file", "delete ripgrep",
                                   "add a second file") if steps.get(step) == "ok"]  # fmt: skip
        check("a root-inside-did-write", steps.get("make it writable") == "ok" and len(wrote) == 5,
              f"{len(wrote)} of 5 changes: {', '.join(wrote)}")  # fmt: skip
        check("a root-inside-took-the-mount-away", "ok" in (steps.get("take the mount away"),
              steps.get("take the mount away, lazily")), "")  # fmt: skip

        await checksums_inside(b, "b")
        took_c = await started(c)
        own, detail = own_bundle(c)
        check("c has-its-own-copy", own, detail)
        check_cost(c, "c", took_c)
        await checksums_inside(c, "c")

        changes = await a.bundle_changes()
        check("a found-changed", {*WRITTEN, f"{ADDED}-2: added", GONE} <= set(changes), f"{changes}")
    finally:
        for env in (a, b, c):
            await env.stop(delete=True)
    for env, label in ((a, "a"), (b, "b"), (c, "c")):
        r = record(env.trial_paths.trial_dir)
        check(f"{label} on-record", bool(r.get("changed")) if label == "a" else r.get("changed") == [],
              f"{r.get('changed')}, checked in {r.get('checked_sec')} s")  # fmt: skip
    check_job_copy()
    check_as_built("share-as-built-after", BUNDLE)
    check_nothing_left_in(ram)


# ---------------------------------------------------------------------- trials

WRITTEN = [f"{ADDED}: added", "bin/opencode: changed", "bin/rg: deleted", "plugin/protocol.js: changed"]
GONE, COVERED = f"{BUNDLE_MOUNT}: the mount of the trial's copy is gone", f"{BUNDLE_MOUNT}: covered by another mount"
# Each Harbor job but none: the error in result.json (None: any), and how lines of bundle.json's "changed" must start.
EXPECTED: dict[str, tuple[str | None, list[str]]] = {
    "write": ("BundleChangedError", WRITTEN),
    "restore": ("BundleChangedError", ["plugin/protocol.js: changed"]),
    "mapped": ("BundleChangedError", ["plugin/protocol.js: "]),  # by its time or its checksum: the kernel's to say
    "unmount": ("BundleChangedError", [GONE]),
    "cover": ("BundleChangedError", [COVERED]),
    "cover-root": (None, ["/: covered by another mount"]),  # the commands of grading may not find their programs
    "rebind": ("BundleChangedError", [GONE, COVERED]),
    "grading": ("BundleChangedError", WRITTEN),
    "error": ("RuntimeError", WRITTEN),  # never graded, so only stop checks
    "timeout": ("AgentTimeoutError", WRITTEN),  # graded, but Harbor keeps the first error
    "cap": ("CapHitError", WRITTEN),
}


def seen(folder: Path) -> dict:
    return read_json(folder / "agent" / SEEN_FILE)


def check_untouched(folder: Path, trial: TrialResult) -> None:
    check("none reward-1", reward(trial) == 1 and trial.exception_info is None,
          f"reward {reward(trial)}, error {error(trial)}")  # fmt: skip
    check("none used-it-and-couldn-t-write", seen(folder).get("steps") == UNTOUCHED, f"{seen(folder)}")
    r = record(folder)
    check("none bundle-json-without-a-change", r.get("changed") == [], f"{r}")


def check_failed_start(folder: Path, trial: TrialResult) -> None:
    info = trial.exception_info
    check("failed-start ended-at-the-self-check", info is not None and info.exception_type == "SelfCheckFailedError",
          f"error {error(trial)}")  # fmt: skip
    r = record(folder)
    check("failed-start bundle-json-without-a-change", r.get("changed") == [], f"{r}")


def check_changed(name: str, folder: Path, trial: TrialResult) -> None:
    info = trial.exception_info
    wanted, lines = EXPECTED[name]
    check(f"{name} error", info is not None and wanted in (None, info.exception_type), f"error {error(trial)}")
    check(f"{name} no-reward", trial.verifier_result is None, f"reward {reward(trial)}")
    check(f"{name} steps", None, f"{seen(folder)}")
    if name == "grading":
        check("grading changed-by-the-tests", seen(folder).get("changed_before_grading") is False, "")
    changed = record(folder).get("changed") or []
    missing = [line for line in lines if not any(change.startswith(line) for change in changed)]
    check(f"{name} bundle-json-names-it", bool(changed) and not missing, f"missing {missing}; {changed}")


def check_trials(jobs: Path, ram: Path) -> None:
    if (only := only_trial("none", jobs / "none")) is not None:
        check_untouched(*only)
    if (only := only_trial("failed-start", jobs / "failed-start")) is not None:
        check_failed_start(*only)
    for name in EXPECTED:
        if (only := only_trial(name, jobs / name)) is not None:
            check_changed(name, *only)
    check_job_copy()
    check_as_built("share-as-built-after-the-trials", BUNDLE)
    check_nothing_left_in(ram)
    left = leftover_processes()
    check("no-process-left-in-job", not left, "; ".join(left[:10]))


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["containers", out, task]:
            asyncio.run(containers(Path(out), task))
        case ["trials", jobs, ram]:
            check_trials(Path(jobs), Path(ram))
        case _:
            sys.exit(__doc__)
    finish()
