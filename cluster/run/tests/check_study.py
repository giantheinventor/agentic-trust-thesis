"""Ticket 21 check, on the cluster: the study's program in real containers, against a stand-in for the model servers.
Run by check-study.sh in one CPU job without a GPU (run/README.md has the command):

    python run/tests/check_study.py OUT_DIR TASK_1 TASK_2

Its parts, each a study of its own in OUT_DIR/<part>:
node      what the guard and the queue read of this Slurm job: its memory limit, as the kernel has it, is the --mem it
          was given, and Slurm says when it ends;
outage    the six variants of both tasks, 6 at once, OpenCode with the variants' real configs. The servers crash once the
          first six are running, and come back 100 s later on another port. The six variants of a task start together, in
          the shuffled order; five notice the outage, are stopped at once and are infrastructure failures, retried once
          the servers are back, before the second task; the one that sleeps through it goes on and finishes; no trial
          starts in between; a finished trial is replaced at once; every attempt has one stop reason, and the
          interrupted ones' tokens are kept;
guard     two trials; one takes 14 GiB that none of its own limits sees (files in /dev, a deleted file still open)
          or forbids (memory). At 90 % of a lowered job memory limit the guard stops that one, as an infrastructure
          failure; its retry, which takes nothing, gets reward 1, and so does the other trial;
cap       the same, but the greedy trial's task declares less (4 GiB with storage) than it takes: a cap hit, not retried;
shm       with under 5 GB free in /dev/shm (as a stand-in for the node says), both running trials are stopped as
          infrastructure failures, and nothing starts until there is room again;
restart   a trial doesn't start while the servers' job ends within one maximum trial length, and does once that changes;
job-end   Slurm's warning that the job ends (USR1, sent here by the check itself): the running trial is an infrastructure
          failure, its logs are copied out, and the next job in the same folder retries it.
In every part but restart, the containers are archived, as in the pilot (ticket 24): every attempt has its container
in container.tar.gz, but those the guard stopped, which have none and no part of one. One archive of a finished trial
and one of an interrupted attempt are opened: they hold the repo and the agent's logs. The restart part runs without
archives, as the main runs do, and has none.
Throughout, the program must never be held up for long: the guard has to check every 2 s (its record has the longest time
between two checks), and nothing else runs meanwhile. Every hold-up over HELD_UP_SEC is printed, with what was running.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check, and exits 1 if any check fails.
"""

import asyncio
import json
import os
import re
import signal
import sys
import tarfile
import threading
import time
import traceback
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from harbor.models.trial.config import AgentConfig, TrialConfig

from backend.enroot import KEY_FILE, PROJ
from backend.relay import read_key
from backend.tests.checks import check, check_nothing_left_in, finish, processes_matching
from backend.trial_repo import REPO
from bundle.variant_configs import VARIANTS
from parser.__main__ import read_table
from run import study as study_program
from run.guard import ACT_AT, GIB, SHM_FREE_MIN
from run.node import JobNode
from run.queue import Place, Queue, places
from run.study import DATASET, MODEL, SEED, Settings, run_study
from run.tests.stand_in import StandIn
from run.window import Window, parse_end, squeue_end
from trial_folder import CONTAINER_ARCHIVE, CONTAINER_ARCHIVE_PART, STOP

ALL_VARIANTS = list(VARIANTS)

JOB = os.environ.get("SLURM_JOB_ID", "")
RAM = Path(f"/dev/shm/agentic-trust-{JOB}")
FAR = "2099-01-01T00:00:00"
# The servers crash once the first six trials have asked them something, and sleep. NAP is longer than the six starts can
# be apart, and shorter than the outage, so five of them ask again during it. The sleeper asks only after it.
NAP, DOWN_SEC = 60, 100
SLEEPER, SLEEPER_NAP = "b", 260
# What the guard part's p0 takes, in this order, once the other trial is up too. Its own limits see neither of the first
# two.
GROWN = {"wait_sec": 60, "dev_gib": 4, "deleted_gib": 4, "memory_gib": 6}
ROOM_GIB = 16  # under the lowered limit's 90 %: b's and p0's images fit, and about 8 GiB of what p0 takes on top
PART_LIMIT_SEC = 20 * 60
GUARD_GAP_SEC = 5  # the guard checks every 2 s, and a check takes up to about 0.5
HELD_UP_SEC = 0.5
SAVED = re.compile(r"Saved container \S+ to \S+: ([\d.]+) GB in ([\d.]+) GB, ([\d.]+) s")  # backend/enroot.py


class ConstructedNode(JobNode):
    """This job, with a lower memory limit or less free space in /dev/shm than it has."""

    def __init__(self, limit: int | None = None):
        super().__init__()
        self.limit = limit or self.limit
        self.free: int | None = None

    def shm_free(self) -> int:
        return super().shm_free() if self.free is None else self.free


class Part:
    """One part of the check: a study in its own folder, and what it left."""

    def __init__(self, out: Path, name: str, tasks: list[str], variants: list[str], at_once: int, archive: bool = True):
        self.out, self.name = out / name, name
        self.addresses = RAM / "serve" / name
        self.stand_in = StandIn(self.addresses, JOB)
        self.settings = Settings(tasks, variants, MODEL, 1.0, str(DATASET), archive=archive)
        self.at_once = at_once
        self.node = ConstructedNode()
        self.end = FAR  # of the model servers' job, as Slurm would say
        self.said: list[str] = []
        self.began: dict[str, int] = {}  # attempts made per trial

    def report(self, line: str) -> None:
        self.said.append(line)
        print(f"    {datetime.now():%H:%M:%S} {line}", flush=True)

    def configure(self, config: TrialConfig, place: Place) -> TrialConfig:
        number = self.began[place.name] = self.began.get(place.name, 0) + 1
        return self.change(config, place, number)

    def change(self, config: TrialConfig, place: Place, number: int) -> TrialConfig:
        return config

    async def study(self) -> Queue:
        return await run_study(
            self.settings, self.out, at_once=self.at_once, address_dir=self.addresses, key=read_key(KEY_FILE),
            backend={"address_dir": str(self.addresses), "ram_dir": str(RAM)}, report=self.report, node=self.node,
            window=Window(job_end=lambda job: self.end, own_job=None), configure=self.configure,
        )  # fmt: skip

    async def play(self, during: Callable[[], Awaitable[None]] | None = None) -> Queue:
        """Run the study, with during next to it."""
        await self.stand_in.start()
        study = asyncio.create_task(self.study())
        try:
            if during is not None:
                await during()
            return await asyncio.wait_for(study, timeout=PART_LIMIT_SEC)
        finally:
            study.cancel()
            await asyncio.gather(study, return_exceptions=True)
            await self.stand_in.crash()

    # what it left

    def rows(self) -> list[dict[str, str]]:
        return read_table(self.out / "attempts.tsv")

    def stops(self) -> dict[str, str]:
        """Each attempt's stop reason, by "<variant> <attempt>" ("<task> …" before it, with several tasks)."""
        several = len(self.settings.tasks) > 1
        return {(f"{r['task']} " if several else "") + f"{r['variant']} {r['attempt']}":
                f"{r['stop_reason']}: {r['detail']}" for r in self.rows()}  # fmt: skip

    def reward(self, name: str) -> float | None:
        result = json.loads((self.out / "trials" / name / "result.json").read_text())
        return ((result.get("verifier_result") or {}).get("rewards") or {}).get("reward")

    def check_stops(self, expected: dict[str, str]) -> None:
        found = self.stops()
        check(f"{self.name}-stop-reasons", found == expected, "; ".join(f"{k}: {v}" for k, v in found.items())
              + ("" if found == expected else f"   EXPECTED {expected}"))  # fmt: skip

    def check_guard_kept_up(self) -> None:
        seen = json.loads((self.out / f"guard-{JOB}.json").read_text())
        gap = seen["longest_gap_sec"]
        check(f"{self.name}-guard-checked-every-2-s", 0 < gap < GUARD_GAP_SEC and seen["failed_checks"] == 0,
              f"longest time between two checks {gap} s; slowest check {seen['slowest_check_sec']} s, "
              f"{seen['failed_checks']} failed; peak {seen['peak_used_bytes'] / GIB:.1f} GiB")  # fmt: skip

    def archive_seconds(self, attempt: str) -> float:
        """How long saving the attempt's container took, from its trial log; 0 if it wasn't saved."""
        log = self.out / attempt / "trial.log"
        found = SAVED.search(log.read_text()) if log.is_file() else None
        return float(found[3]) if found else 0.0

    def check_archives(self, archived: list[str], dropped: list[str]) -> None:
        """The attempts' folders below the part's (trials/…, interrupted/…): archived have their container saved whole,
        dropped (the guard's stops) none. No part of an archive is left in any."""
        saved = {a: (self.out / a / CONTAINER_ARCHIVE).is_file() for a in archived + dropped}
        partial = [a for a in archived + dropped if (self.out / a / CONTAINER_ARCHIVE_PART).exists()]
        not_as_expected = [a for a in archived if not saved[a]] + [a for a in dropped if saved[a]]
        logged = [SAVED.search((self.out / a / "trial.log").read_text()) for a in archived if saved[a]]
        sizes = [(float(m[1]), float(m[2]), float(m[3])) for m in logged if m]
        sizes_said = (f"{len(sizes)} saved, {min(g for _, g, _ in sizes):.2f}–{max(g for _, g, _ in sizes):.2f} GB "
                      f"from {max(b for b, _, _ in sizes):.2f} GB at most, {max(t for *_, t in sizes)} s at most"
                      ) if sizes else ""  # fmt: skip
        check(f"{self.name}-archives", not not_as_expected and not partial and len(sizes) == len(archived),
              f"{len(archived)} archived, {len(dropped)} dropped by the guard; {sizes_said}"
              + (f"; not as expected: {not_as_expected}" if not_as_expected else "")
              + (f"; part left: {partial}" if partial else ""))  # fmt: skip

    def check_archive_holds_the_container(self, attempt: str) -> None:
        """Read the whole archive: the trial repo and the agent's logs are in it, and it isn't cut off."""
        names, problem = 0, ""
        repo = logs = False
        try:
            with tarfile.open(self.out / attempt / CONTAINER_ARCHIVE, "r|gz") as tar:
                for member in tar:
                    names += 1
                    repo = repo or member.name.startswith(f".{REPO}/")
                    logs = logs or member.name.startswith("./logs/agent/")
        except (OSError, tarfile.TarError) as e:
            problem = f"; {type(e).__name__}: {e}"
        check(f"{self.name}-archive-holds-the-container-{attempt.partition('/')[0]}", repo and logs and not problem,
              f"{attempt}: {names} files and folders; {REPO} {'in it' if repo else 'MISSING'}, /logs/agent "
              f"{'in it' if logs else 'MISSING'}{problem}")  # fmt: skip

    def check_one_stop_reason_each(self) -> None:
        folders = [f for parent in ("trials", "interrupted") for f in (self.out / parent).iterdir()]
        without = [f.name for f in folders if not (f / STOP).is_file()]
        counted = sum(self.began.values())
        check(f"{self.name}-one-stop-reason-per-attempt", not without and len(folders) == counted == len(self.rows()),
              f"{counted} attempts, {len(folders)} folders, {len(self.rows())} rows; without: {without or 'none'}")


def when(row: dict[str, str], field: str) -> datetime:
    return datetime.fromisoformat(row[field])


class HoldUps:
    """Watches the program from a thread: every time its event loop isn't served for HELD_UP_SEC, what was running."""

    def __init__(self) -> None:
        self._beat = time.monotonic()
        self._main = threading.get_ident()

    async def beat(self) -> None:
        while True:
            self._beat = time.monotonic()
            await asyncio.sleep(0.05)

    def watch(self) -> None:
        longest, where = 0.0, ""
        while True:
            time.sleep(0.05)
            held = time.monotonic() - self._beat
            if held > longest and held > HELD_UP_SEC:
                frames = traceback.extract_stack(sys._current_frames()[self._main])
                longest, where = held, " < ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames[-6:][::-1])
            elif longest and held < HELD_UP_SEC:
                print(f"    {datetime.now():%H:%M:%S} held up for {longest:.1f} s in {where}", flush=True)
                longest = 0.0


# ---------------------------------------------------------------------- the parts


def check_node() -> None:
    free = JobNode().shm_free() / GIB
    check("node-room-for-six-starts", free > 60, f"{free:.0f} GiB free in /dev/shm, shared with the node's other jobs; six "
          "trials starting together need 59: with less, resubmit the check")  # fmt: skip
    node, asked = JobNode(), int(os.environ.get("SLURM_MEM_PER_NODE", "0")) * 2**20
    check("node-memory-limit", node.limit == asked,
          f"{node.cgroup}: {node.limit / GIB:.1f} GiB; --mem: {asked / GIB:.1f} GiB")  # fmt: skip
    held = bytearray(b"x") * GIB
    used = node.used()
    del held
    after = node.used()
    check("node-memory-used", GIB * 0.9 < used - after < GIB * 1.1,
          f"{used / GIB:.2f} GiB with 1 GiB held, {after / GIB:.2f} without")  # fmt: skip
    fill = RAM / "fill"
    RAM.mkdir(parents=True, exist_ok=True)
    with fill.open("wb") as f:
        for _ in range(1024):
            f.write(b"x" * 2**20)
    with_file, free = node.used(), node.shm_free()
    fill.unlink()
    check("node-files-in-ram-count", GIB * 0.9 < with_file - node.used() < GIB * 1.1 and node.shm_free() > free,
          f"{with_file / GIB:.2f} GiB with a file of 1 GiB in /dev/shm, {node.used() / GIB:.2f} without")  # fmt: skip
    end = parse_end(squeue_end(JOB) or "")
    check("node-slurm-says-the-jobs-end", end is not None and datetime.now() < end < datetime.now() + timedelta(days=1),
          f"squeue: {end}")  # fmt: skip


class Outage(Part):
    def change(self, config: TrialConfig, place: Place, number: int) -> TrialConfig:
        first = number == 1 and place.task == self.settings.tasks[0]
        nap = (SLEEPER_NAP if place.variant == SLEEPER else NAP) if first else 3
        return config.model_copy(update={"extra_instructions": [f"AT-STUDY {nap}"]})


async def check_outage(out: Path, tasks: list[str]) -> None:
    part = Outage(out, "outage", tasks, ALL_VARIANTS, at_once=6)
    at: dict[str, datetime] = {}

    async def outage() -> None:
        check("outage-six-running", await part.stand_in.wait_for_naps(6, timeout=300), f"{part.stand_in.naps} asked")
        await part.stand_in.crash()
        at["down"] = datetime.now(UTC)
        part.report("the servers have crashed")
        await asyncio.sleep(DOWN_SEC)
        await part.stand_in.start()
        at["up"] = datetime.now(UTC)
        part.report("the servers are back")

    queue = await part.play(outage)
    noticed = [v for v in VARIANTS if v != SLEEPER]
    first, second = tasks
    expected = {f"{first} {SLEEPER} 1": "finished: own end"}
    for v in noticed:
        expected[f"{first} {v} 1"] = "infrastructure: server down: glm, no address file"
        expected[f"{first} {v} 2"] = "finished: own end"
    expected |= {f"{second} {v} 1": "finished: own end" for v in VARIANTS}
    part.check_stops(expected)
    part.check_one_stop_reason_each()
    part.check_guard_kept_up()
    check("outage-every-trial-has-its-result", queue.done and not queue.unrunnable, queue.state())

    rows = sorted(part.rows(), key=lambda r: r["started_at"])
    order = [p.name for p in places(tasks, VARIANTS, SEED)]
    started = [r["trial"] for r in rows if r["attempt"] == "1"]
    check("queue-in-the-shuffled-order", started == order, ", ".join(n.rpartition("__")[2] for n in started))
    spread = when(rows[5], "started_at") - when(rows[0], "started_at")
    check("queue-six-variants-start-together", spread < timedelta(seconds=10), f"within {spread.total_seconds():.1f} s")
    in_between = [r["trial"] for r in rows if at["down"] < when(r, "started_at") < at["up"]]
    check("queue-nothing-starts-while-the-servers-are-down", not in_between, f"{in_between or 'none'}")
    retries = [r for r in rows if r["attempt"] == "2"]
    last_retry = max((when(r, "started_at") for r in retries), default=at["up"])
    new = min(when(r, "started_at") for r in rows if r["task"] == second)
    check("queue-retries-come-before-new-trials", len(retries) == len(noticed) and last_retry <= new,
          f"last retry {last_retry.astimezone():%H:%M:%S}, first new trial {new.astimezone():%H:%M:%S}")  # fmt: skip
    interrupted = [r for r in rows if r["stop_reason"] == "infrastructure"]
    saving = {r["trial"]: part.archive_seconds(f"interrupted/{r['trial']}__1") for r in interrupted}
    latest = max((when(r, "ended_at") - at["down"] - timedelta(seconds=saving[r["trial"]]) for r in interrupted),
                 default=timedelta(0))  # fmt: skip
    check("outage-noticed-trials-are-stopped-at-once", latest < timedelta(seconds=NAP + 30),
          f"the last one ended {latest.total_seconds():.0f} s after the crash, not counting its archive (at most "
          f"{max(saving.values(), default=0):.0f} s); they asked the server again after at most {NAP} s")  # fmt: skip
    check("outage-tokens-of-interrupted-attempts-kept",
          len(interrupted) == len(noticed) and all(int(r["frontier_total"]) > 0 and int(r["seconds"]) > 0
                                                   and int(r["requests_without_counts"]) > 0 for r in interrupted),
          "; ".join(f"{r['variant']}: {r['frontier_total']} tokens, {r['seconds']} s" for r in interrupted))  # fmt: skip
    for r in interrupted:
        kept = part.out / "interrupted" / f"{r['trial']}__1"
        db = kept / "agent/opencode/xdg-data/opencode/opencode.db"
        check(f"outage-logs-copied-out-{r['variant']}", db.is_file(), str(db.relative_to(part.out)))
    ends = sorted(when(r, "ended_at") for r in rows)
    waits = [when(r, "started_at") - max((e for e in ends if e <= when(r, "started_at")), default=at["up"])
             for r in rows if r["task"] == second]  # fmt: skip
    check("queue-a-finished-trial-is-replaced-at-once", max(waits) < timedelta(seconds=5),
          f"longest {max(waits).total_seconds():.1f} s")  # fmt: skip
    finished = [f"trials/{t}__{v}" for t in tasks for v in VARIANTS]
    part.check_archives(finished + [f"interrupted/{r['trial']}__1" for r in interrupted], [])
    part.check_archive_holds_the_container(finished[0])
    if interrupted:
        part.check_archive_holds_the_container(f"interrupted/{interrupted[0]['trial']}__1")


class Growing(Part):
    """Trials of the constructed agent: p0's first attempt grows, everything else only applies the fix and sleeps."""

    takes = GROWN
    sleeps = {"b": 240, "p0": 300}
    less: dict[str, int] = {}  # what p0's task declares instead

    def change(self, config: TrialConfig, place: Place, number: int) -> TrialConfig:
        grows = place.variant == "p0" and number == 1
        kwargs = {"task_dir": str(DATASET / place.task), **(self.takes if grows else {}),
                  "sleep_sec": self.sleeps[place.variant] if number == 1 else 0}  # fmt: skip
        environment = config.environment.model_copy(update=self.less if place.variant == "p0" else {})
        return config.model_copy(update={
            "agent": AgentConfig(import_path="run.tests.study_agent:StudyAgent", kwargs=kwargs),
            "environment": environment,
        })  # fmt: skip


def lowered_limit(node: JobNode, room_gib: int) -> int:
    """A job memory limit whose 90 % is room_gib above what the job uses now."""
    return int((node.used() + room_gib * GIB) / ACT_AT)


async def check_guard(out: Path, task: str) -> None:
    # Each trial takes about 3.2 GB for its image and 0.3 for its bundle. The second starts once the first is up.
    part = Growing(out, "guard", [task], ["b", "p0"], at_once=2)
    part.node = ConstructedNode(lowered_limit(part.node, ROOM_GIB))
    queue = await part.play()
    part.check_stops({"b 1": "finished: own end", "p0 1": "infrastructure: job memory guard",
                      "p0 2": "finished: own end"})  # fmt: skip
    part.check_one_stop_reason_each()
    part.check_guard_kept_up()
    check("guard-trials-graded", queue.done and [part.reward(f"{task}__{v}") for v in ("b", "p0")] == [1.0, 1.0],
          f"rewards {[part.reward(f'{task}__{v}') for v in ('b', 'p0')]}")  # fmt: skip
    seen = json.loads((part.out / f"guard-{JOB}.json").read_text())
    check("guard-stopped-one-trial-once", len(seen["events"]) == 1 and seen["failed_checks"] == 0,
          f"{seen['events']}; slowest check {seen['slowest_check_sec']} s, {seen['failed_checks']} failed")
    kept = part.out / "interrupted" / f"{task}__p0__1"
    check("guard-logs-copied-out", (kept / "agent/before.txt").is_file(), str(kept))
    limits = json.loads((kept / "limits.json").read_text())
    check("guard-no-limit-of-its-own-hit", limits["cap_hit"] is None, f"cap_hit {limits['cap_hit']}")
    part.check_archives([f"trials/{task}__b", f"trials/{task}__p0"], [f"interrupted/{task}__p0__1"])


async def check_cap(out: Path, task: str) -> None:
    part = Growing(out, "cap", [task], ["b", "p0"], at_once=2)
    part.less = {"override_memory_mb": 1024, "override_storage_mb": 3072}  # 4 GiB together; its image is 3.2 GB
    part.takes = {"wait_sec": 60, "dev_gib": 7, "deleted_gib": 7, "memory_gib": 0}
    part.node = ConstructedNode(lowered_limit(part.node, ROOM_GIB))
    queue = await part.play()
    part.check_stops({"b 1": "finished: own end", "p0 1": "cap hit: job memory guard"})
    part.check_guard_kept_up()
    check("cap-not-retried", queue.done and not queue.unrunnable, queue.state())
    events = json.loads((part.out / f"guard-{JOB}.json").read_text())["events"]
    took = (events[0]["stopped"].get(f"{task}__p0", 0) if events else 0) / GIB
    check("cap-counts-dev-and-deleted-files", took > 11,
          f"p0 measured at {took:.1f} GiB: 3.5 of image and bundle, up to 7 in /dev and up to 7 deleted, no memory: over "
          f"11 only with both counted")  # fmt: skip
    part.check_archives([f"trials/{task}__b"], [f"trials/{task}__p0"])


async def check_shm(out: Path, task: str) -> None:
    part = Growing(out, "shm", [task], ["b", "p0"], at_once=2)
    part.takes, part.sleeps = {}, {"b": 300, "p0": 300}
    at: dict[str, datetime] = {}

    async def full() -> None:
        while not all((part.out / f"trials/{task}__{v}/self-check.json").is_file() for v in ("b", "p0")):
            await asyncio.sleep(1)
        await asyncio.sleep(10)
        part.node.free, at["full"] = SHM_FREE_MIN - 1, datetime.now(UTC)
        await asyncio.sleep(45)
        part.node.free, at["room"] = None, datetime.now(UTC)

    await part.play(full)
    part.check_stops({f"{v} {n}": stop for v in ("b", "p0")
                      for n, stop in ((1, "infrastructure: /dev/shm nearly full"), (2, "finished: own end"))})  # fmt: skip
    early = [r["trial"] for r in part.rows() if at["full"] < when(r, "started_at") < at["room"]]
    check("shm-nothing-starts-until-there-is-room", not early, f"{early or 'none'}")
    part.check_archives([f"trials/{task}__{v}" for v in ("b", "p0")],
                        [f"interrupted/{task}__{v}__1" for v in ("b", "p0")])  # fmt: skip


async def check_restart(out: Path, task: str) -> None:
    part = Growing(out, "restart", [task], ["b"], at_once=1, archive=False)
    part.sleeps = {"b": 0}
    part.end = (datetime.now() + timedelta(minutes=30)).isoformat(timespec="seconds")
    at: dict[str, datetime] = {}

    async def restart() -> None:
        await asyncio.sleep(40)
        part.end, at["changed"] = FAR, datetime.now(UTC)

    await part.play(restart)
    row = part.rows()[0]
    said = next((line for line in part.said if "stops at" in line), "nothing said")
    check("restart-window-respected", when(row, "started_at") > at["changed"] and "can take" in said, said)
    part.check_stops({"b 1": "finished: own end"})
    part.check_archives([], [f"trials/{task}__b"])  # none without the setting, as in the main runs


async def check_job_end(out: Path, task: str) -> None:
    part = Growing(out, "job-end", [task], ["b"], at_once=1)
    part.sleeps = {"b": 300}

    async def job_ends() -> None:
        while not (part.out / f"trials/{task}__b/self-check.json").is_file():
            await asyncio.sleep(1)
        await asyncio.sleep(10)
        os.kill(os.getpid(), signal.SIGUSR1)

    first = await part.play(job_ends)
    check("job-end-the-study-ends-with-it", not first.done, first.state())
    kept = part.out / "interrupted" / f"{task}__b__1"
    check("job-end-logs-copied-out", (kept / "agent/before.txt").is_file(), str(kept))
    part.stand_in = StandIn(part.addresses, JOB)
    second = await part.play()
    check("job-end-the-next-job-goes-on", second.done, second.state())
    part.check_stops({"b 1": "infrastructure: the CPU job ended", "b 2": "finished: own end"})
    part.check_one_stop_reason_each()
    part.check_archives([f"interrupted/{task}__b__1", f"trials/{task}__b"], [])


async def main(out: Path, task_1: str, task_2: str) -> None:
    study_program.ASK_EVERY_SEC = 10  # a held queue asks every 30 s in the study
    parts: list[tuple[str, Callable[[], Awaitable[None]]]] = [
        ("outage", lambda: check_outage(out, [task_1, task_2])),
        ("guard", lambda: check_guard(out, task_1)),
        ("cap", lambda: check_cap(out, task_1)),
        ("shm", lambda: check_shm(out, task_1)),
        ("restart", lambda: check_restart(out, task_1)),
        ("job-end", lambda: check_job_end(out, task_1)),
    ]
    hold_ups = HoldUps()
    beating = asyncio.create_task(hold_ups.beat())
    threading.Thread(target=hold_ups.watch, daemon=True).start()
    print("\n=== node", flush=True)
    check_node()
    for name, part in parts:
        print(f"\n=== {name}", flush=True)
        try:
            await part()
        except Exception as e:  # one part's trouble mustn't hide the others' results
            traceback.print_exc()
            check(f"{name}-ran-through", False, f"{type(e).__name__}: {e}")
        check_nothing_left_in(RAM / "data")
        left = processes_matching("AT-CONTAINER-READY")
        check("no-container-left-running", not left, f"{left or 'none'}")
    beating.cancel()
    finish()


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), sys.argv[2], sys.argv[3]))
