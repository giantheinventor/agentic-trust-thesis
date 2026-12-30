"""What the cluster check scripts share: CHECK lines, the closing summary, waiting for a server's address file, and
looking for leftovers on the node."""

import os
import sys
import time
from pathlib import Path

from backend.bundle_mount import mounts
from backend.enroot import BUNDLE_MOUNT, EnrootEnvironment
from backend.relay import read_address

FAILED: list[str] = []
ADDRESS_WAIT_SEC = 25 * 60


def wait_for_address(address: Path, job: str) -> dict[str, str]:
    """A server's address file, once the Slurm job given has written it (after its smoke test)."""
    deadline = time.monotonic() + ADDRESS_WAIT_SEC
    while time.monotonic() < deadline:
        values = read_address(address)
        if values is not None and values.get("JOB") == job:
            return values
        time.sleep(10)
    raise SystemExit(f"No {address} from job {job} after {ADDRESS_WAIT_SEC // 60} min: is the server job running?")


def check(name: str, ok: bool | None, detail: str = "") -> None:
    """Print one "CHECK <name> PASS|FAIL|INFO <detail>" line, like enroot/tests/sealed-start.sh. ok=None is INFO."""
    status = "INFO" if ok is None else ("PASS" if ok else "FAIL")
    print(f"CHECK {name:<50} {status:<4} {detail}", flush=True)
    if ok is False:
        FAILED.append(name)


def check_nothing_left_in(ram: Path) -> None:
    """The backend's folder in node RAM may keep its empty subfolders, nothing else."""
    files = [str(p.relative_to(ram)) for p in ram.rglob("*") if not p.is_dir()] if ram.exists() else []
    check("nothing-left-in-ram", not files, f"left: {files[:10]}" if files else f"{ram}: only empty folders")


def own_bundle(env: EnrootEnvironment) -> tuple[bool, str]:
    """Whether the container has the trial's own copy of the bundle at /opt/bundle, as the kernel says."""
    folder = env._bundle_copy.folder  # noqa: SLF001 (a check script may look inside)
    device = os.stat(folder).st_dev
    found = [(m.device, m.root, m.kind) for m in mounts(os.fsdecode(env._mountinfo() or b"")).values()  # noqa: SLF001
             if m.point == BUNDLE_MOUNT]  # fmt: skip
    own = (f"{os.major(device)}:{os.minor(device)}", "/" + str(folder.relative_to("/dev/shm")), "tmpfs")
    return found == [own], f"mounted {found}, its own copy is {own}"


def processes_matching(text: str) -> list[int]:
    """Processes on the node, inside containers too, whose command line contains text."""
    found = []
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                if text in (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace"):
                    found.append(int(p.name))
            except OSError:
                pass
    return found


def finish() -> None:
    """Print the summary line and exit 1 if any check failed."""
    print()
    print(f"=== {len(FAILED)} FAILED: {' '.join(FAILED)}" if FAILED else "=== ALL CHECKS PASSED")
    sys.exit(1 if FAILED else 0)
