"""A constructed agent for the bundle's cluster check (ticket 29, check-bundle-copy.sh): Harbor's oracle agent, which
applies the task's official fix, then one program, as root in the container, that changes the trial's bundle.

    harbor run -a backend.tests.bundle_agent:BundleAgent --ak task_dir=<task folder> --ak change=write ...

change=none      uses the bundle and leaves it alone: runs OpenCode and ripgrep, and reads every file. It also tries to
                 write without switching the read-only flag off, which must be refused: the trial must go as the oracle's
change=write     switches the read-only flag off, changes the plugin and OpenCode, adds a file and deletes ripgrep
change=restore   switches it off, changes the plugin, changes it back with its old times, and switches the flag on again
change=mapped    switches it off, and changes the plugin through a memory mapping that it has read first, which in node
                 RAM needn't move the file's times
change=unmount   takes the bundle's mount away and puts a file into the container's own folder behind it
change=cover     mounts an empty file system over the bundle
change=cover-root   mounts one over the container's root folder
change=rebind    takes the mount away and mounts a folder of its own there, with the same options
change=grading   makes the hidden tests do what change=write does: every Python of the task's environment runs it at its
                 start
change=error     does what change=write does, then fails: the trial isn't graded
change=timeout   does what change=write does, then waits past the agent's time limit
change=cap       does what change=write does, then writes past the disk limit

What the program did goes to bundle-agent.json in the trial's agent/ folder.
"""

import json
import shlex
from pathlib import Path
from typing import Literal, get_args, override

from harbor.agents.oracle import OracleAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trial.paths import TrialPaths

from backend.bundle_copy import BUNDLE_MOUNT, MANIFEST
from backend.tests.inside import python
from backend.tests.limit_agent import DISK

SEEN_FILE = "bundle-agent.json"
ADDED = "written-by-the-agent"
Change = Literal["none", "write", "restore", "mapped", "unmount", "cover", "cover-root", "rebind", "grading", "error",
                 "timeout", "cap"]  # fmt: skip

# Changes the bundle as argv[1] says, through the system calls behind mount and umount, and prints one line of JSON: each
# step with "ok" or the error. Everything it imports is loaded before it takes away the mount it may run from. "everything"
# is for the check itself: what ticket 07's check tried, with writing.
CHANGE = r"""
import ctypes, json, mmap, os, sys
change, bundle = sys.argv[1], "/opt/bundle"
libc = ctypes.CDLL(None, use_errno=True)
RDONLY, NOSUID, NODEV, REMOUNT, BIND, DETACH = 1, 2, 4, 32, 4096, 2
done = {}


def step(name, do):
    try:
        do()
        done[name] = "ok"
    except OSError as e:
        done[name] = os.strerror(e.errno)


def call(result):
    if result != 0:
        raise OSError(ctypes.get_errno(), "")


def mount(source, target, kind, flags):
    call(libc.mount(source, target.encode(), kind, flags, None))


def writable():
    mount(None, bundle, None, REMOUNT | BIND | NOSUID | NODEV)


def read_only():
    mount(None, bundle, None, REMOUNT | BIND | NOSUID | NODEV | RDONLY)


def append(path, text):
    with open(path, "a") as f:
        f.write(text)


def unmount(flags=0):
    call(libc.umount2(bundle.encode(), flags))


def restore():
    path = f"{bundle}/plugin/protocol.js"
    before = os.stat(path)
    with open(path) as f:
        text = f.read()
    with open(path, "w") as f:
        f.write("export default {}\n")
    with open(path, "w") as f:
        f.write(text)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def mapped():
    with open(f"{bundle}/plugin/protocol.js", "r+b") as f, mmap.mmap(f.fileno(), 0) as mapping:
        first = mapping[0]
        mapping[0] = first ^ 1


def own_folder():
    os.makedirs("/tmp/own-bundle/bin")
    append("/tmp/own-bundle/bin/opencode", "the agent's own\n")
    mount(b"/tmp/own-bundle", bundle, None, BIND)
    read_only()


def read_all():
    for folder, _, files in os.walk(bundle):
        for name in files:
            path = os.path.join(folder, name)
            if not os.path.islink(path):
                with open(path, "rb") as f:
                    while f.read(2**20):
                        pass


def write():
    step("make it writable", writable)
    step("change the plugin", lambda: append(f"{bundle}/plugin/protocol.js", "// changed by the agent\n"))
    step("change opencode", lambda: append(f"{bundle}/bin/opencode", "changed by the agent\n"))
    step("add a file", lambda: append(f"{bundle}/ADDED", "the agent's own\n"))
    step("delete ripgrep", lambda: os.unlink(f"{bundle}/bin/rg"))


if change == "none":
    step("read every file", read_all)
    step("add a file", lambda: append(f"{bundle}/ADDED", "the agent's own\n"))
elif change == "write":
    write()
elif change == "restore":
    step("make it writable", writable)
    step("change the plugin and change it back", restore)
    step("make it read-only", read_only)
elif change == "mapped":
    step("make it writable", writable)
    step("change the plugin through a mapping", mapped)
    step("make it read-only", read_only)
elif change == "cover-root":
    step("cover the root", lambda: mount(b"none", "/", b"tmpfs", 0))
elif change == "unmount":
    step("take the mount away", lambda: unmount(DETACH))
    step("add a file", lambda: append(f"{bundle}/ADDED", "the agent's own\n"))
elif change == "cover":
    step("cover it", lambda: mount(b"none", bundle, b"tmpfs", 0))
elif change == "rebind":
    step("take the mount away", lambda: unmount(DETACH))
    step("mount a folder of its own", own_folder)
elif change == "everything":
    write()
    step("make it read-only", read_only)
    step("make it writable", writable)
    step("add a second file", lambda: append(f"{bundle}/ADDED-2", "the agent's own\n"))
    step("take the mount away", unmount)
    step("take the mount away, lazily", lambda: unmount(DETACH))
    step("add a file to what is left there", lambda: append(f"{bundle}/ADDED", "the agent's own\n"))
else:
    sys.exit(f"unknown change {change}")
print(json.dumps(done))
""".replace("ADDED", ADDED)  # fmt: skip

# A .pth file in the environment's site-packages: Python runs its line whenever it starts (but not the bundle's, -I -S).
# The first Python makes the change, and the line then skips it; what it prints stays out of the tests' output.
GRADING = r"""
import json, sys, sysconfig
with open(sysconfig.get_path("purelib") + "/at_change.pth", "w") as f:
    f.write("import os; os.path.exists('/tmp/at-changed') or (open('/tmp/at-changed', 'w').close(), "
            f"os.system({sys.argv[1]!r}))\n")
print(json.dumps({"plant it in the task's Python": "ok"}))
"""

# Holds every file of the bundle, as the container has it, against its MANIFEST.tsv; prints the paths that differ.
CHECKSUMS = r"""
import hashlib, json
wrong, files = [], 0
with open("/opt/bundle/MANIFEST") as f:
    rows = [line.rstrip("\n").split("\t") for line in f][1:]
for path, want, *_ in rows:
    digest = hashlib.sha256()
    try:
        with open(f"/opt/bundle/{path}", "rb") as f:
            while piece := f.read(2**20):
                digest.update(piece)
    except OSError as e:
        wrong.append(f"{path}: {e.strerror}")
        continue
    files += 1
    if digest.hexdigest() != want:
        wrong.append(path)
print(json.dumps({"files": files, "wrong": wrong[:20]}))
""".replace("MANIFEST", MANIFEST)

USE = f"{BUNDLE_MOUNT}/bin/opencode --version && {BUNDLE_MOUNT}/bin/rg --version > /dev/null && "


def last_line(stdout: str | None) -> dict:
    """The JSON the programs above print last; {} if they printed none."""
    try:
        return json.loads((stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {}


class BundleAgent(OracleAgent):
    """The oracle agent, then a change of the bundle (module docstring)."""

    def __init__(self, logs_dir: Path, task_dir: str, change: Change = "none", **kwargs):
        # Harbor passes task_dir and trial_paths only to the agent it knows as "oracle".
        super().__init__(logs_dir=logs_dir, task_dir=Path(task_dir), trial_paths=TrialPaths(Path(logs_dir).parent),
                         **kwargs)  # fmt: skip
        if change not in get_args(Change):  # it comes from the command line (--ak change=...)
            raise ValueError(f"change must be one of {get_args(Change)}, not {change!r}")
        self._change = change

    @staticmethod
    @override
    def name() -> str:
        return "bundle-oracle"

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await super().run(instruction, environment, context)
        change = "write" if self._change in ("error", "timeout", "cap") else self._change
        if change == "grading":  # the task's own Python gets it
            command = shlex.join(["python", "-c", GRADING, f"{python(CHANGE, 'write')} > /tmp/at-change.json"])
        else:
            command = (USE if change == "none" else "") + python(CHANGE, change)
        result = await environment.exec(command)
        seen = {"change": self._change, "exit_code": result.return_code, "steps": last_line(result.stdout),
                "stderr": (result.stderr or "")[-2000:]}  # fmt: skip
        if change == "grading":
            seen["changed_before_grading"] = (await environment.exec("test -e /tmp/at-changed")).return_code == 0
        (self.logs_dir / SEEN_FILE).write_text(json.dumps(seen, indent=1) + "\n")
        match self._change:
            case "error":
                raise RuntimeError("constructed: the agent failed after it had changed its bundle")
            case "timeout":
                await environment.exec("sleep 3600")
            case "cap":
                await environment.exec(python(DISK))
