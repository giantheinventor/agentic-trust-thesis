"""Processes on the node (Linux /proc): what the backend, the watchdogs and the model link use to find a container's
processes and to kill a process and everything below it, inside a container too."""

import os
import re
import signal
from collections.abc import Iterable
from pathlib import Path
from stat import S_ISREG


def descendants(pid: int) -> list[int]:
    found, todo = [], [pid]
    while todo:
        for task in Path(f"/proc/{todo.pop()}/task").glob("*"):
            try:
                children = [int(c) for c in (task / "children").read_text().split()]
            except OSError:
                continue
            found += children
            todo += children
    return found


def kill(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def kill_tree(pid: int) -> None:
    """SIGKILL pid and every process below it, inside the container too."""
    for p in [pid, *descendants(pid)]:
        kill(p)


def in_container(pidns: str) -> list[int]:
    """The node pids of every process of the container with this process list ("pid namespace"): those in it, and those
    in one that a program inside made for itself (`unshare --pid`), whose parents lead into it."""
    lists = {pid: ns for pid in all_pids() if (ns := pidns_of(pid)) is not None}
    inside = {pid for pid, ns in lists.items() if ns == pidns}
    others = {pid: parent(pid) for pid, ns in lists.items() if ns not in (pidns, lists.get(os.getpid()))}
    while found := {pid for pid, up in others.items() if up in inside} - inside:
        inside |= found
    return sorted(inside)


def all_pids() -> list[int]:
    return [int(p.name) for p in Path("/proc").iterdir() if p.name.isdigit()]


def pidns_of(pid: int) -> str | None:
    try:
        return os.readlink(f"/proc/{pid}/ns/pid")
    except OSError:
        return None


def zombie(pid: int) -> bool:
    """Whether the process has ended and only waits to be cleaned up by its parent; it holds no files any more."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except (OSError, IndexError):
        return True  # gone already


def parent(pid: int) -> int | None:
    """The node pid of the process's parent (/proc/<pid>/stat, field 4)."""
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    except (OSError, IndexError, ValueError):
        return None


def cmdline(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        return "?"


def memory_bytes(pid: int) -> int:
    """The process's memory, what it shares with others counted in part (PSS), as Harbor's Singularity backend counts
    it; all of it (RSS) if the kernel doesn't say, and 0 if the process is gone."""
    try:
        for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            if line.startswith("Pss:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0


def program_file(pid: int) -> tuple[int, int] | None:
    """The program file the process runs, as its device and inode, the same for every path that leads to it."""
    try:
        file = os.stat(f"/proc/{pid}/exe")
    except OSError:
        return None
    return file.st_dev, file.st_ino


def deleted_files_bytes(pids: Iterable[int]) -> int:
    """The space that deleted files take which these processes still hold open: du doesn't see them any more."""
    sizes: dict[tuple[int, int], int] = {}
    for pid in pids:
        try:
            open_files = list(Path(f"/proc/{pid}/fd").iterdir())
        except OSError:  # it has ended
            continue
        for link in open_files:
            try:
                file = link.stat()
            except OSError:
                continue
            if S_ISREG(file.st_mode) and file.st_nlink == 0:
                sizes[file.st_dev, file.st_ino] = file.st_blocks * 512
    return sum(sizes.values())


def ram_mounts_bytes(pid: int, other_than: Path) -> int:
    """The space taken in the file systems in RAM (tmpfs) that the process sees mounted, such as a container's /dev:
    each once, without the one the path other_than lies in."""
    try:
        mounts = Path(f"/proc/{pid}/mountinfo").read_text().splitlines()
    except OSError:
        return 0
    skipped = other_than.stat().st_dev
    sizes: dict[str, int] = {}
    for line in mounts:
        # 26 25 0:22 / /dev/shm rw,nosuid,nodev shared:4 - tmpfs tmpfs rw,size=65536k
        fields, _, kind = line.partition(" - ")
        device, point = fields.split()[2], fields.split()[4]
        major, _, minor = device.partition(":")
        if kind.split()[0] != "tmpfs" or os.makedev(int(major), int(minor)) == skipped:
            continue
        point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), point)  # a space is written as \040
        try:
            seen = os.statvfs(f"/proc/{pid}/root{point}")
        except OSError:
            continue
        sizes[device] = (seen.f_blocks - seen.f_bfree) * seen.f_frsize
    return sum(sizes.values())
