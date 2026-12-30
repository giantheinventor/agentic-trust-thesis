"""The grader's containers on the cluster (ticket 31): each run in a fresh, sealed Enroot container from the task image,
in node RAM, made and started as the oracle check makes them (oracle/oracle-check.sh): `enroot create` from
images/<task>.sqsh, `enroot start` with the study's config (enroot/sandbox.conf: no network, no home, its own process
list), `enroot remove` afterwards.

Memory, as the oracle check counts it: an unpacked container sits in node RAM, which counts against the job's --mem, so
each run reserves its image's size plus the memory its task declares (task.toml), and starts only while all
reservations fit into --mem less a margin. If the kernel still kills a process of the job for lack of memory (an "OOM
kill"), that may have been any running run's: all of them are marked, and the next grading of the same output folder
runs them again.
"""

import asyncio
import contextlib
import itertools
import os
import re
import shutil
import subprocess
from collections.abc import AsyncGenerator
from pathlib import Path

from backend.conda import SWITCH_ON

MARGIN_MB = 4096  # of --mem kept for everything but the containers and their tests (as the oracle check)
DEFAULT_TASK_MB = 8192  # a task that declares no memory (all 110 declare 8G)
TIMED_OUT_EXITS = {124, 137}  # timeout(1)'s, after TERM and after KILL


class EnrootBox:
    prelude = SWITCH_ON  # the task's conda environment switched on as the backend does at a trial's start

    def __init__(self, name: str, root: Path, conf: str):
        self.name, self.root, self.conf = name, root, conf

    def inside(self, path: str) -> str:
        return path

    async def run(self, script: str, args: list[str], timeout_sec: int) -> tuple[int | None, str]:
        """The script with bash in the sealed container, args as $1, $2, …; its exit code (None at the time limit) and
        output. When `enroot start` ends, its process list ends with it, so nothing of the run is left."""
        command = ["timeout", "-k", "30", str(timeout_sec), "enroot", "start", "--conf", self.conf, self.name,
                   "env", "_JAVA_OPTIONS=", "bash", "-c", script, "bash", *args]  # fmt: skip
        process = await asyncio.create_subprocess_exec(*command, stdin=subprocess.DEVNULL,
                                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)  # fmt: skip
        out, _ = await process.communicate()
        code = process.returncode
        return (None if code in TIMED_OUT_EXITS else code), out.decode(errors="replace")

    async def remove(self) -> None:
        process = await asyncio.create_subprocess_exec("enroot", "remove", "-f", self.name, stdout=subprocess.DEVNULL,
                                                       stderr=subprocess.DEVNULL)  # fmt: skip
        if await process.wait() != 0 or self.root.exists():
            subprocess.run(["chmod", "-R", "u+w", str(self.root)], capture_output=True)
            shutil.rmtree(self.root, ignore_errors=True)


class EnrootBoxes:
    """Makes the containers: ENROOT_DATA_PATH and the other Enroot paths come from the job (regrade/regrade.sh)."""

    def __init__(self, images: Path):
        self.images = images
        self.data = Path(os.environ["ENROOT_DATA_PATH"])
        self.conf = os.environ["AT_ENROOT_CONF"]
        self.count = itertools.count(1)

    async def create(self, task: str, name: str) -> EnrootBox:
        container = f"regrade-{next(self.count)}-{name}"
        process = await asyncio.create_subprocess_exec("enroot", "create", "-n", container,
                                                       str(self.images / f"{task}.sqsh"), stdout=subprocess.PIPE,
                                                       stderr=subprocess.STDOUT)  # fmt: skip
        out, _ = await process.communicate()
        if process.returncode != 0:
            shutil.rmtree(self.data / container, ignore_errors=True)
            raise RuntimeError(f"enroot create ended with {process.returncode}: {out.decode(errors='replace')[-400:]}")
        return EnrootBox(container, self.data / container, self.conf)


def task_memory_mb(task_toml: Path) -> int:
    """The memory a task declares, e.g. memory = '8G' gives 8192 (as oracle-check.sh reads it)."""
    found = re.search(r"""^memory\s*=\s*["'](\d+)([MG])["']""", task_toml.read_text() if task_toml.is_file() else "",
                      re.M)  # fmt: skip
    if not found:
        return DEFAULT_TASK_MB
    return int(found.group(1)) * (1024 if found.group(2) == "G" else 1)


def oom_events() -> Path | None:
    """The job's memory.events, where the kernel counts the job's processes it killed for lack of memory."""
    lines = Path("/proc/self/cgroup").read_text().splitlines() if Path("/proc/self/cgroup").is_file() else []
    group = next((line[3:] for line in lines if line.startswith("0::")), None)
    while group:
        path = Path(f"/sys/fs/cgroup{group}/memory.events")
        if os.access(path, os.R_OK):
            return path
        group = group.rpartition("/")[0]
    return None


class MemoryBudget:
    """At most `workers` runs at once, and only as many as their reservations fit into budget_mb; one may always run."""

    def __init__(self, workers: int, budget_mb: int, images: Path, tasks: Path):
        self.workers, self.budget_mb, self.images, self.tasks = workers, budget_mb, images, tasks
        self.running: list[int] = []
        self.condition = asyncio.Condition()
        self.events = oom_events()

    def need_mb(self, task: str) -> int:
        image = self.images / f"{task}.sqsh"
        size = image.stat().st_size // 1048576 if image.is_file() else 0
        return size + task_memory_mb(self.tasks / task / "task.toml")

    @contextlib.asynccontextmanager
    async def reserve(self, task: str) -> AsyncGenerator[None]:
        need = self.need_mb(task)
        async with self.condition:
            await self.condition.wait_for(lambda: not self.running or (
                len(self.running) < self.workers and sum(self.running) + need <= self.budget_mb))  # fmt: skip
            self.running.append(need)
        try:
            yield
        finally:
            async with self.condition:
                self.running.remove(need)
                self.condition.notify_all()

    def oom_kills(self) -> int:
        if self.events is None:
            return 0
        found = re.search(r"^oom_kill (\d+)$", self.events.read_text(), re.M)
        return int(found.group(1)) if found else 0
