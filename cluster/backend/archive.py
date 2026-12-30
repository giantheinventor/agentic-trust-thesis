"""Save a stopped container's folder as one compressed file (decisions.md, "One trial", step 12: in the pilot, every
trial's container is saved before it is deleted).

    python -I archive.py FOLDER PART TARGET

The node's tar packs the folder and pigz (or gzip, where the node has no pigz) compresses it at its fastest level, into
PART; once both have ended well, PART is renamed to TARGET, so a file under TARGET is never cut off. Prints one JSON
line: how much it saved, how long it took, and what it had to open or couldn't read. As a program it uses only the
standard library, so it runs with -I. Python's own tarfile was too slow: in job 3719868 the containers' archives held the
study check's outage part past its 20 minutes, where it had taken 5 without them.

Links are kept as links and never followed: the agent made them, and they may point anywhere on the node. Owners are
kept as numbers, without looking up a name for each file (on the cluster that asks the user directory every time): the
container's root is your user on the node. A file or folder the agent closed to its owner is opened for the copy first,
since no process of the container is left to change it meanwhile; the archive has it opened, and the list says the mode
it had. What still can't be read is left out and listed; the rest is saved all the same.

ContainerArchive is how the backend runs it (backend/enroot.py, stop): as a process group of its own on the trial's
cores, which the job's guard can stop.
"""

import asyncio
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ARCHIVE_PROGRAM = Path(__file__).resolve()
TIMEOUT_SEC = 600.0  # a container at the disk limit, 32 GB, takes a few minutes; past this the share hangs, say
TAR_OK = (0, 1)  # 1: a file changed while it was read, which nothing can do here; the archive is still whole


def _needed(mode: int) -> int:
    """The permission bits its owner needs to copy it: a file read, a folder listed and entered."""
    if stat.S_ISDIR(mode):
        return stat.S_IRUSR | stat.S_IXUSR
    return stat.S_IRUSR if stat.S_ISREG(mode) else 0


def _open_closed(folder: Path) -> tuple[int, list[str], list[str]]:
    """Open what the agent closed to its owner. The bytes of its files, what was opened (with the mode it had), and
    what can't even be looked at."""
    opened: list[str] = []
    unreadable: list[str] = []
    size = 0

    def member(path: str) -> str:
        return "./" + os.path.relpath(path, folder) if path != str(folder) else "."

    def left_out(e: OSError) -> None:
        unreadable.append(f"{member(str(e.filename))}: {e.strerror}")

    for top, folders, files in os.walk(folder, onerror=left_out):  # a folder is opened here before it's walked
        for name in folders + files:
            path = os.path.join(top, name)
            try:
                st = os.lstat(path)
                mode = stat.S_IMODE(st.st_mode)
                if (need := _needed(st.st_mode)) and mode & need != need:
                    os.chmod(path, mode | need)  # a file or folder, not a link: lstat says so, and nothing can swap it
                    opened.append(f"{member(path)} (was {mode:03o})")
            except OSError as e:
                left_out(e)
                continue
            if stat.S_ISREG(st.st_mode):
                size += st.st_size
    return size, opened, unreadable


def _compressor() -> list[str]:
    return ["pigz", "-1", "-p", "2"] if shutil.which("pigz") else ["gzip", "-1"]  # 2: a core's two threads


def archive(folder: Path, part: Path, target: Path) -> dict:
    """Save folder into part, then rename it to target; what was saved. Raises if tar or the compressor failed."""
    t0 = time.monotonic()
    size, opened, unreadable = _open_closed(folder)
    packer = _compressor()
    try:
        with part.open("wb") as out, tempfile.TemporaryFile() as tar_said, tempfile.TemporaryFile() as packer_said:
            tar = subprocess.Popen(["tar", "-c", "-f", "-", "--numeric-owner", "-C", str(folder), "."],
                                   stdout=subprocess.PIPE, stderr=tar_said)  # fmt: skip
            assert tar.stdout is not None  # a pipe
            pack = subprocess.Popen(packer, stdin=tar.stdout, stdout=out, stderr=packer_said)
            tar.stdout.close()  # the compressor has it now: tar gets SIGPIPE if the compressor dies
            tar_rc, pack_rc = tar.wait(), pack.wait()
            tar_said.seek(0)
            packer_said.seek(0)
            said = [line.strip() for line in tar_said.read().decode(errors="replace").splitlines() if line.strip()]
            if tar_rc not in TAR_OK or pack_rc != 0:
                why = (said + packer_said.read().decode(errors="replace").splitlines() or ["no message"])[-1]
                raise RuntimeError(f"tar ended with {tar_rc}, {packer[0]} with {pack_rc}: {why}")
        part.replace(target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return {"bytes": size, "archive_bytes": target.stat().st_size, "seconds": round(time.monotonic() - t0, 1),
            "compressor": packer[0], "opened": opened, "unreadable": unreadable + said}  # fmt: skip


class ContainerArchive:
    """One trial's container archive, as the backend saves it: this program, as a process of its own. Never raises
    but for its own cancellation: an archive that fails, takes longer than timeout_sec or is dropped leaves nothing
    behind, and the trial ends as it would without it."""

    def __init__(self, folder: Path, part: Path, target: Path, timeout_sec: float = TIMEOUT_SEC):
        self.wanted = True  # until the job's guard drops it
        self._folder, self._part, self._target = folder, part, target
        self._timeout_sec = timeout_sec
        self._proc: asyncio.subprocess.Process | None = None

    def drop(self) -> None:
        """No archive: the job's guard needs the trial's RAM back. Stops one that is being written."""
        self.wanted = False
        self._kill()

    async def save(self, pinned: list[str]) -> tuple[bool, str]:
        """Save it, with the program's command after pinned (taskset and the trial's cores). Whether it was saved,
        and what to say about it in the trial log."""
        if not self.wanted:
            return False, "dropped, the job needed its RAM back"
        command = [*pinned, sys.executable, "-I", str(ARCHIVE_PROGRAM), str(self._folder), str(self._part),
                   str(self._target)]  # fmt: skip
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *command, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, start_new_session=True,
            )  # fmt: skip
        except OSError as e:
            return False, f"it couldn't be started: {e}"
        if not self.wanted:  # dropped while it was being started
            self._kill()
        try:
            out, err = await asyncio.wait_for(self._proc.communicate(), timeout=self._timeout_sec)
        except TimeoutError:
            await self._end()
            return False, f"it took longer than {self._timeout_sec:g} s"
        except BaseException:
            await self._end()
            raise
        if self._proc.returncode == 0:
            try:
                said = json.loads(out)
            except ValueError:
                said = None
            if said is not None:
                return True, _summary(said)
        self._clear_part()
        if not self.wanted:
            return False, "dropped, the job needed its RAM back"
        return False, (err.decode(errors="replace").strip().splitlines() or [f"exit code {self._proc.returncode}"])[-1]

    def _kill(self) -> None:
        """Kill the program with its tar and compressor: its own process group (taskset runs it in its own place)."""
        if self._proc is not None and self._proc.returncode is None:
            try:
                os.killpg(self._proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    async def _end(self) -> None:
        self._kill()
        if self._proc is not None:
            await self._proc.wait()
        self._clear_part()

    def _clear_part(self) -> None:
        try:
            self._part.unlink(missing_ok=True)
        except OSError:
            pass  # the share is failing: the trial must end all the same


def _summary(said: dict) -> str:
    """The archive's line in the trial log (run/tests/check_study.py reads its sizes and time)."""
    line = (f"{said['bytes'] / 1e9:.2f} GB in {said['archive_bytes'] / 1e9:.2f} GB, {said['seconds']} s "
            f"({said['compressor']})")  # fmt: skip
    if said["opened"]:
        line += f"; opened for the copy, closed to their owner: {'; '.join(said['opened'][:20])}"
    if said["unreadable"]:
        line += f"; left out, unreadable: {'; '.join(said['unreadable'][:20])}"
    return line


def main() -> None:
    folder, part, target = (Path(arg) for arg in sys.argv[1:4])
    print(json.dumps(archive(folder, part, target)), flush=True)


if __name__ == "__main__":
    main()
