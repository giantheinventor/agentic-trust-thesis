"""A constructed agent for the study's cluster check (check_study.py, ticket 21): Harbor's oracle agent, which applies the
task's official fix, then a program that takes memory and sleeps.

dev_gib, deleted_gib, memory_gib: how much it takes of each kind: files in the container's /dev, which is a file system
of its own in node RAM; a file that is deleted while it is still open; memory of the program. None of it counts toward
the container's disk limit, and the first two don't count toward its memory limit either: only the job's guard sees them.
wait_sec: how long it waits first. sleep_sec: how long it then holds them."""

from pathlib import Path
from typing import override

from harbor.agents.oracle import OracleAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trial.paths import TrialPaths

from backend.tests.inside import python

GROW = r"""
import os, sys, time
MIB = 2**20
wait, dev, deleted, memory, seconds = (int(a) for a in sys.argv[1:])
time.sleep(wait)
piece = b"x" * MIB

def fill(path):  # files of 1 GiB: a container's program may write none over 5 (RLIMIT_FSIZE)
    f = open(path, "wb")
    for _ in range(1024):
        f.write(piece)
    f.flush()
    return f

for i in range(dev):
    fill(f"/dev/at-fill-{i}").close()
gone = []
for i in range(deleted):
    gone.append(fill(f"/tmp/at-deleted-{i}"))
    os.unlink(f"/tmp/at-deleted-{i}")
held = [bytearray(piece) for _ in range(memory * 1024)]
print("grown", flush=True)
time.sleep(seconds)
"""


class StudyAgent(OracleAgent):
    def __init__(
        self, logs_dir: Path, task_dir: str, dev_gib: int = 0, deleted_gib: int = 0, memory_gib: int = 0,
        wait_sec: int = 0, sleep_sec: int = 0, **kwargs,
    ):  # fmt: skip
        # Harbor passes task_dir and trial_paths only to the agent it knows as "oracle".
        super().__init__(logs_dir=logs_dir, task_dir=Path(task_dir), trial_paths=TrialPaths(Path(logs_dir).parent),
                         **kwargs)  # fmt: skip
        self._takes = [str(n) for n in (wait_sec, dev_gib, deleted_gib, memory_gib, sleep_sec)]

    @staticmethod
    @override
    def name() -> str:
        return "study-oracle"

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await super().run(instruction, environment, context)
        await environment.exec("echo before > /logs/agent/before.txt; " + python(GROW, *self._takes))
