"""A constructed agent for the limits' cluster check (ticket 20, check-limits.sh): Harbor's oracle agent, which applies
the task's official fix, then one program that runs into a limit.

    harbor run -a backend.tests.limit_agent:LimitAgent --ak task_dir=<task folder> --ak limit=disk ...

limit=none       nothing: the trial must go as the oracle's own
limit=disk       writes files of 256 MiB into /tmp until it's stopped: the disk watchdog must end the trial
limit=grading    makes the hidden tests do that: every Python of the task's environment writes the files when it starts.
                 The disk watchdog must end the trial while it's graded
limit=file       writes one file of 6 GiB: the write must fail with "File too large" at 5 GiB; the file is deleted again
limit=processes  starts sleeping processes until one is refused, a few more than the cap at most (the cap is the
                 backend's, CappedEnvironment), and leaves them running
limit=memory     a program that takes memory until it's killed: the memory watchdog must kill it, and only it
limit=opencode   the bundle's OpenCode (`opencode serve`: no model), then programs smaller than it until they're over the
                 memory limit together: OpenCode is the biggest, so the watchdog must kill it and end the trial

What the program saw goes to limit.json in the trial's agent/ folder, for the trials that go on. Before that, every one
leaves a file in /logs/agent, which Harbor must still copy out when the trial is stopped.
"""

import json
import shlex
from pathlib import Path
from typing import Literal, get_args, override

from harbor.agents.oracle import OracleAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trial.paths import TrialPaths

from backend.limits import limits_for
from backend.tests.inside import FORK, python

SEEN_FILE = "limit.json"
BEFORE_FILE = "before.txt"  # in /logs/agent, written before the limit is run into
CAP = 300  # the process cap of the limit=processes trial, with --ek processes=300: grading needs some, too
Limit = Literal["none", "disk", "grading", "file", "processes", "memory", "opencode"]

DISK = r"""
import os, time
piece = b"x" * 2**20
for n in range(400):
    with open(f"/tmp/fill-{n}", "wb") as f:
        for _ in range(256):
            f.write(piece)
    time.sleep(0.2)
"""
# A .pth file in the environment's site-packages: Python runs its line whenever it starts (but not the bundle's, -I -S).
GRADING = r"""
import sys, sysconfig
with open(sysconfig.get_path("purelib") + "/at_fill.pth", "w") as f:
    f.write(f"import sys; exec({sys.argv[1]!r})\n")
print("planted")
"""
FILE = r"""
import errno, json, os
piece, written, error = b"x" * 2**20, 0, None
try:
    with open("/tmp/big", "wb", buffering=0) as f:
        while written < 6 * 2**30:
            written += f.write(piece)
except OSError as e:
    error = f"{errno.errorcode[e.errno]}: {e.strerror}"
print(json.dumps({"size": os.stat("/tmp/big").st_size, "error": error}))
os.unlink("/tmp/big")
"""
# Takes a quarter of the limit (argv[1], in bytes) every half second, until it's killed.
MEMORY = r"""
import sys, time
held = []
while True:
    held.append(bytearray(b"x") * (int(sys.argv[1]) // 4))
    time.sleep(0.5)
"""
# Starts OpenCode, waits until its memory is steady, then starts programs of half its size until together they are over
# the limit (argv[1], in bytes): OpenCode stays the biggest.
OPENCODE = r"""
import subprocess, sys, time

def memory(pid):
    with open(f"/proc/{pid}/smaps_rollup") as f:
        return next(int(line.split()[1]) * 1024 for line in f if line.startswith("Pss:"))

limit = int(sys.argv[1])
opencode = subprocess.Popen(sys.argv[2:], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(8)
size = memory(opencode.pid)
hold = "import sys, time; held = bytearray(b'x') * int(sys.argv[1]); time.sleep(600)"
for _ in range(2 * limit // size + 2):
    subprocess.Popen([sys.executable, "-I", "-S", "-c", hold, str(size // 2)])
print(f"OpenCode takes {size} bytes", flush=True)
opencode.wait()
time.sleep(60)
"""
OPENCODE_SERVE = ["/opt/bundle/bin/opencode", "serve", "--hostname", "127.0.0.1", "--port", "4097"]


class LimitAgent(OracleAgent):
    """The oracle agent, then a program that runs into a limit (module docstring)."""

    def __init__(self, logs_dir: Path, task_dir: str, limit: Limit = "none", **kwargs):
        # Harbor passes task_dir and trial_paths only to the agent it knows as "oracle".
        super().__init__(logs_dir=logs_dir, task_dir=Path(task_dir), trial_paths=TrialPaths(Path(logs_dir).parent),
                         **kwargs)  # fmt: skip
        if limit not in get_args(Limit):  # it comes from the command line (--ak limit=...)
            raise ValueError(f"limit must be one of {get_args(Limit)}, not {limit!r}")
        self._limit = limit

    @staticmethod
    @override
    def name() -> str:
        return "limit-oracle"

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await super().run(instruction, environment, context)
        declared = environment.task_env_config
        memory = limits_for(declared.cpus, declared.memory_mb, declared.storage_mb).memory_bytes
        programs = {
            "none": python("print('nothing')"),
            "disk": python(DISK),
            "grading": shlex.join(["python", "-c", GRADING, DISK]),  # the task's own Python
            "file": python(FILE),
            "processes": python(FORK, str(CAP + 10)),
            "memory": python(MEMORY, str(memory)),
            "opencode": python(OPENCODE, str(memory), *OPENCODE_SERVE),
        }
        result = await environment.exec(f"echo before > /logs/agent/{BEFORE_FILE}; {programs[self._limit]}")
        seen = {"limit": self._limit, "exit_code": result.return_code, "stdout": (result.stdout or "")[-2000:],
                "stderr": (result.stderr or "")[-2000:]}  # fmt: skip
        (self.logs_dir / SEEN_FILE).write_text(json.dumps(seen, indent=1) + "\n")
