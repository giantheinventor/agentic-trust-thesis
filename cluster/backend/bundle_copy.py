"""A trial's own copy of the bundle in node RAM, and what the trial changed in it (decisions.md, "What a container can
reach"; ticket 29).

The bundle on the project share is the same for every trial, and root in a container can switch off the read-only flag
of a mount (technical-notes.md, "The model link"). So no container gets the share's bundle: each gets a copy of its own.
The first trial of a Slurm job copies the bundle into node RAM and holds every file against the checksum in
MANIFEST.tsv; each trial's copy is made from that one, which no container can reach.
"""

import fcntl
import hashlib
import json
import logging
import os
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import islice
from pathlib import Path, PurePosixPath
from stat import S_ISDIR, S_ISLNK, S_ISREG
from typing import Any

from backend.bundle_mount import mount_changes

BUNDLE_MOUNT = "/opt/bundle"  # where a container has its copy
MOST_LISTED = 50  # changes in bundle.json and in the error
MANIFEST = "MANIFEST.tsv"  # in the bundle: every file with its SHA-256 (setup/build-bundle.sh); links aren't listed
COPIES_AT_ONCE = 16  # files read from the share at once: most of the 3,500 are small, so waiting is most of the time
PIECE = 2**20


class BundleChangedError(Exception):
    """The trial's own bundle isn't as it was at the start, so it may have run with other programs, prompts or rules than
    its variant's. The trial is an infrastructure failure (decisions.md, "Stop reasons and retries")."""

    def __init__(self, changes: list[str]):
        super().__init__(f"The trial changed its own copy of the bundle: {'; '.join(changes)}")


class BundleNotAsBuiltError(RuntimeError):
    """A file of the bundle on the share is missing, or isn't the one its manifest lists: no trial starts with it."""


def job_copies() -> Path:
    """The folder with this Slurm job's own copy of the bundle. It isn't in a Harbor run's ram_dir, since the runs of one
    job may each have another (check-variants.sh); as the cores' locks (backend/cores.py), it goes with the job."""
    return Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-bundle")


class BundleCopy:
    """One trial's copy of the bundle: made before its container starts, checked when the trial is graded and when it
    stops, then deleted.

    job_copies: the folder with the Slurm job's own copy, which all Harbor runs of the job share.
    folder: where this trial's copy goes, also in node RAM; the container gets it at BUNDLE_MOUNT.
    record: the trial's bundle.json. Its "changed" lists what the trial changed, [] if nothing. It is null as long as that
        isn't known: before the first check, and if the container was gone before its mounts could be compared.

    make, check and remove block, so the backend runs them in threads. Harbor may give up on one that still runs, so each
    waits for the others, and nothing is made any more once the copy was removed."""

    def __init__(self, bundle: Path, *, job_copies: Path, folder: Path, record: Path, logger: logging.Logger):
        self.folder = folder
        self._bundle = bundle
        self._job_copies = job_copies
        self._path = record
        self._logger = logger
        self._lock = threading.Lock()
        self._removed = False
        self._checksums: dict[str, str] = {}
        self._made: dict[str, Entry] = {}  # the copy as made
        self._mounted: bytes | None = None
        self._compared = False  # the container's mounts with those at its start
        self._changed: dict[str, None] = {}  # in the order found; once seen, a change stays on record
        self._record: dict[str, Any] = {}

    def make(self) -> None:
        """Make the copy. Raises BundleNotAsBuiltError if the share's bundle isn't as built."""
        with self._lock:
            if self._removed:
                raise RuntimeError(f"The trial has ended already: no copy of the bundle in {self.folder}")
            t0 = time.monotonic()
            job_copy = make_job_copy(self._bundle, self._job_copies)
            t1 = time.monotonic()
            delete(self.folder)
            shutil.copytree(job_copy, self.folder, symlinks=True)
            manifest = (job_copy / MANIFEST).read_bytes()
            self._checksums = _checksums(manifest)
            self._made = _entries(self.folder)
            self._record = {
                "changed": None,
                "bundle": str(self._bundle),
                "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
                "files": len(self._checksums),
                "bytes": sum(self._made[path].size for path in self._checksums),
                "job_copy_sec": round(t1 - t0, 2),  # waiting for the job's copy; in its first trial, making it
                "copied_sec": round(time.monotonic() - t1, 2),
                "checked_sec": None,
            }
            self._write_record()

    def mounted(self, mountinfo: bytes) -> None:
        """The container has started: /proc/<pid 1>/mountinfo with the copy mounted as it should be."""
        self._mounted = mountinfo

    def check(self, mountinfo: bytes | None) -> list[str]:
        """Check the copy, and its mount if the container still runs (mountinfo: as in mounted()). Returns, and puts on
        record, what the trial changed up to now; a long list is cut. Nothing in the container may be running but pid 1:
        a program there could put something else in a file's place while it's read."""
        with self._lock:
            if not self._made:  # never made, or removed already
                return self._listed()
            t0 = time.monotonic()
            found = self._changes()
            if self._mounted is not None and mountinfo is not None:
                found += self._mount_changes(self._mounted, mountinfo)
                self._compared = True
            self._changed |= dict.fromkeys(found)
            known = self._compared or self._mounted is None
            self._record |= {
                "changed": self._listed() if known or self._changed else None,
                "checked_sec": round(time.monotonic() - t0, 2),
            }
            self._write_record()
            return self._listed()

    def _listed(self) -> list[str]:
        more = len(self._changed) - MOST_LISTED
        return [*islice(self._changed, MOST_LISTED), *([f"and {more} more"] if more > 0 else [])]

    def _changes(self) -> list[str]:
        """What differs from the copy as made, one line per path. The kernel notes the time of a change (ctime), and root
        in the container can't set it, so a file that was changed and changed back counts too. The exception is a write
        through a mapping that was read first, which moves no time in node RAM: so every file is also held against the
        bundle's checksum. Links in the copy aren't followed."""
        now = _entries(self.folder)
        found = []
        for path in sorted(self._made.keys() | now.keys()):
            if path not in now:
                found.append(f"{path}: deleted")
            elif path not in self._made:
                found.append(f"{path}: added")
            elif now[path] != self._made[path]:
                found.append(f"{path}: changed")
            elif path in self._checksums and _checksum(self.folder / path) != self._checksums[path]:
                found.append(f"{path}: not the bundle's, by its checksum")
        # A name the agent chose needn't be text: as it is, it couldn't be logged.
        return [_printable(change) for change in found]

    def _mount_changes(self, before: bytes, now: bytes) -> list[str]:
        try:
            changes = mount_changes(os.fsdecode(before), os.fsdecode(now), BUNDLE_MOUNT)
        except (ValueError, IndexError) as e:  # counts as a change, and mustn't hide those of the files
            changes = [f"{BUNDLE_MOUNT}: the container's mounts couldn't be compared: {type(e).__name__}: {e}"]
        return [_printable(change) for change in changes]

    def remove(self) -> None:
        with self._lock:
            self._removed = True
            self._made = {}
            delete(self.folder)

    def _write_record(self) -> None:
        try:
            self._path.write_text(json.dumps(self._record, indent=1) + "\n")
        except OSError as e:  # the share is full or gone: the trial still ends with the error
            self._logger.error(f"{self._path} couldn't be written: {e}")


def _printable(text: str) -> str:
    return os.fsencode(text).decode(errors="backslashreplace")


@dataclass(frozen=True)
class Entry:
    """A file, folder or link of a copy as the kernel lists it. Reading or running it changes none of this."""

    mode: int  # its kind and its permissions
    inode: int
    size: int
    modified_ns: int
    changed_ns: int  # ctime: set by the kernel at every change of the content, the name or the permissions
    link: str | None


def _entries(folder: Path) -> dict[str, Entry]:
    """Everything in the folder, and the folder itself as ".", by path. A folder that can't be read counts as empty."""
    found: dict[str, Entry] = {}
    todo = ["."]
    while todo:
        path = todo.pop()
        try:
            stat = os.lstat(folder / path)
        except OSError:  # gone, or in a folder that is closed
            continue
        link, children = None, []
        try:
            if S_ISLNK(stat.st_mode):
                link = os.readlink(folder / path)
            elif S_ISDIR(stat.st_mode):
                children = os.listdir(folder / path)
        except OSError:
            pass
        found[path] = Entry(stat.st_mode, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, link)
        todo += [os.path.normpath(os.path.join(path, child)) for child in children]
    return found


def _checksum(file: Path) -> str | None:
    """The file's SHA-256, or None if what is there isn't a file."""
    try:
        opened = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)  # a pipe in its place holds nothing up
    except OSError:
        return None
    with os.fdopen(opened, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() if S_ISREG(os.fstat(opened).st_mode) else None


def delete(folder: Path) -> None:
    """Delete the folder, the folders in it that are closed to their owner too, without following links."""
    if os.path.lexists(folder):
        subprocess.run(["chmod", "-R", "u+rwX", str(folder)], check=False, capture_output=True)
        subprocess.run(["rm", "-rf", "--", str(folder)], check=False, capture_output=True)


def _checksums(manifest: bytes) -> dict[str, str]:
    """Every file in the manifest with its SHA-256."""
    rows = (line.split("\t") for line in manifest.decode().splitlines()[1:])
    return {row[0]: row[1] for row in rows}


def make_job_copy(bundle: Path, copies: Path) -> Path:
    """The Slurm job's copy of the bundle, made by the first trial that needs it, or by the study before any starts
    (run/study.py). It's named after the manifest, so a bundle built anew while the job runs gets a copy of its own.
    Trials starting meanwhile, in this Harbor run or another of the job's, wait for it. Raises BundleNotAsBuiltError."""
    manifest = (bundle / MANIFEST).read_bytes()
    copy = copies / hashlib.sha256(manifest).hexdigest()[:12]
    copies.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (copies / "lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # dropped when the file is closed, or with the process
        if not copy.is_dir():
            partial = copy.with_name(copy.name + ".partial")
            delete(partial)
            _copy_as_built(bundle, partial, _checksums(manifest))
            (partial / MANIFEST).write_bytes(manifest)
            partial.rename(copy)
    return copy


def _copy_as_built(bundle: Path, target: Path, checksums: dict[str, str]) -> None:
    """Copy the files the manifest lists, and the links next to them. Raises BundleNotAsBuiltError."""
    folders = {PurePosixPath(path).parent for path in checksums}
    for folder in folders:
        (target / folder).mkdir(parents=True, exist_ok=True)
        if not (bundle / folder).is_dir():
            continue  # its files are found missing below
        for file in (bundle / folder).iterdir():
            if file.is_symlink():
                (target / folder / file.name).symlink_to(file.readlink())

    def problem_copying(path: str) -> str | None:
        try:
            return None if _copy_file(bundle / path, target / path) == checksums[path] else path
        except FileNotFoundError:
            return f"{path} (missing)"

    with ThreadPoolExecutor(COPIES_AT_ONCE) as pool:
        problems = [problem for problem in pool.map(problem_copying, checksums) if problem is not None]
    if problems:
        raise BundleNotAsBuiltError(
            f"{len(problems)} file(s) of the bundle {bundle} aren't as its {MANIFEST} says: "
            f"{', '.join(problems[:10])}. Run setup/build-bundle.sh"
        )


def _copy_file(source: Path, target: Path) -> str:
    """Copy the file with its permissions; the SHA-256 of what was copied."""
    digest = hashlib.sha256()
    with source.open("rb") as read, target.open("xb") as write:
        while piece := read.read(PIECE):
            digest.update(piece)
            write.write(piece)
        os.fchmod(write.fileno(), os.fstat(read.fileno()).st_mode & 0o777)
    return digest.hexdigest()
