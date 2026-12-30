"""The pilot's container archive (decisions.md, "One trial", step 12): backend/archive.py, run as the backend runs it,
on a stopped container's folder made by hand; and the backend's stop, which runs it before the container is deleted.
On the laptop, without enroot: the trial keeps its container (stop(delete=False)), and has no cores to pin it to."""

import asyncio
import json
import os
import signal
import subprocess
import sys
import tarfile
import time
from pathlib import Path

from harbor.models.task.config import EnvironmentConfig
from harbor.models.trial.paths import TrialPaths

from backend.archive import ARCHIVE_PROGRAM, ContainerArchive
from backend.enroot import EnrootEnvironment
from backend.tests.test_task_check import DOCKERFILE, TASK
from trial_folder import CONTAINER_ARCHIVE, CONTAINER_ARCHIVE_PART

SESSION = f"{TASK}__AbC1234"


def archive_command(folder: Path, target: Path) -> list[str]:
    """The program as the backend runs it, writing the part file next to the archive."""
    part = target.with_name(CONTAINER_ARCHIVE_PART.name)
    return [sys.executable, "-I", str(ARCHIVE_PROGRAM), str(folder), str(part), str(target)]


def run_archive(folder: Path, target: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(archive_command(folder, target), capture_output=True, text=True, check=False)


def read(tar: tarfile.TarFile, member: str | tarfile.TarInfo) -> bytes:
    file = tar.extractfile(member)
    assert file is not None, f"{member} is no file"
    return file.read()


def container(tmp_path: Path) -> Path:
    """A stopped container's folder: a repo, the agent's logs, and a link the agent pointed out of the container."""
    root = tmp_path / "data/spack__spack-52244__AbC"
    (root / "testbed/lib").mkdir(parents=True)
    (root / "testbed/lib/fix.py").write_text("print('fixed')\n")
    (root / "logs/agent").mkdir(parents=True)
    (root / "logs/agent/opencode.txt").write_text("done\n")
    (tmp_path / "node-secret").write_text("not the container's\n")
    (root / "testbed/escape").symlink_to(tmp_path / "node-secret")
    return root


def test_the_container_is_kept_whole_and_a_link_out_of_it_stays_a_link(tmp_path: Path) -> None:
    target = tmp_path / "trial/container.tar.gz"
    target.parent.mkdir()

    done = run_archive(container(tmp_path), target)

    assert done.returncode == 0, done.stderr
    with tarfile.open(target) as tar:
        members = {m.name: m for m in tar.getmembers()}
        assert read(tar, members["./testbed/lib/fix.py"]) == b"print('fixed')\n"
        assert read(tar, members["./logs/agent/opencode.txt"]) == b"done\n"
        link = members["./testbed/escape"]
        assert link.issym() and link.linkname == str(tmp_path / "node-secret")
        contents = [read(tar, m) for m in members.values() if m.isfile()]
    assert b"not the container's\n" not in contents
    assert {m.uname for m in members.values()} == {""}  # owners as numbers: no name looked up for each file
    assert json.loads(done.stdout)["unreadable"] == []


def test_what_the_agent_closed_to_its_owner_is_opened_saved_whole_and_listed_with_its_mode(tmp_path: Path) -> None:
    root = container(tmp_path)
    (root / "testbed/closed.py").write_text("secret\n")
    (root / "testbed/closed.py").chmod(0)
    (root / "testbed/closed-folder").mkdir()
    (root / "testbed/closed-folder/inside.py").write_text("x = 1\n")
    (root / "testbed/closed-folder").chmod(0o300)  # can't be listed
    target = tmp_path / "container.tar.gz"

    done = run_archive(root, target)

    assert done.returncode == 0, done.stderr
    said = json.loads(done.stdout)
    assert sorted(said["opened"]) == ["./testbed/closed-folder (was 300)", "./testbed/closed.py (was 000)"]
    assert said["unreadable"] == []
    with tarfile.open(target) as tar:
        assert read(tar, "./testbed/closed.py") == b"secret\n"
        assert read(tar, "./testbed/closed-folder/inside.py") == b"x = 1\n"


def test_an_archive_cut_off_midway_never_has_the_final_name(tmp_path: Path) -> None:
    root = container(tmp_path)
    (root / "testbed/data.bin").write_bytes(os.urandom(96 * 1024**2))  # takes a second or two to compress
    target = tmp_path / "container.tar.gz"
    part = tmp_path / CONTAINER_ARCHIVE_PART

    proc = subprocess.Popen(archive_command(root, target), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)  # fmt: skip
    deadline = time.monotonic() + 10
    while not part.exists() and proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.01)
    os.killpg(proc.pid, signal.SIGKILL)  # the program, tar and the compressor, as the backend does
    proc.wait()

    assert part.exists(), "the archive was done before it could be cut off"
    assert not target.exists()


def trial_backend(tmp_path: Path, archive: bool = False) -> EnrootEnvironment:
    """The backend of a trial whose container is unpacked and has stopped: the container's folder is where enroot left
    it, below the RAM folder's data/, named after the trial."""
    env_dir = tmp_path / TASK / "environment"
    env_dir.mkdir(parents=True)
    (env_dir / "Dockerfile").write_text(DOCKERFILE)
    (tmp_path / "images").mkdir()
    (tmp_path / f"images/{TASK}.sqsh").write_bytes(b"hsqs")
    backend = EnrootEnvironment(
        environment_dir=env_dir, environment_name=TASK, session_id=SESSION, trial_paths=TrialPaths(tmp_path / "trial"),
        task_env_config=EnvironmentConfig(), images_dir=str(tmp_path / "images"), ram_dir=str(tmp_path / "ram"),
        archive=archive,
    )  # fmt: skip
    backend.trial_paths.trial_dir.mkdir(parents=True)
    container(tmp_path / "ram")
    (tmp_path / "ram/data/spack__spack-52244__AbC").rename(tmp_path / "ram/data" / SESSION)
    return backend


def saved(tmp_path: Path) -> list[str]:
    """What of the container is in the trial folder: the archive, or a part of one."""
    return sorted(f.name for f in (tmp_path / "trial").iterdir() if f.name.startswith("container"))


def test_with_archiving_on_the_stopped_container_is_saved_in_the_trial_folder(tmp_path: Path) -> None:
    backend = trial_backend(tmp_path, archive=True)

    asyncio.run(backend.stop(delete=False))

    with tarfile.open(tmp_path / "trial" / CONTAINER_ARCHIVE) as tar:
        assert read(tar, "./testbed/lib/fix.py") == b"print('fixed')\n"
    assert saved(tmp_path) == [CONTAINER_ARCHIVE.name]


def test_without_archiving_on_nothing_is_saved(tmp_path: Path) -> None:
    backend = trial_backend(tmp_path)

    asyncio.run(backend.stop(delete=False))

    assert saved(tmp_path) == []


def test_an_archive_the_guard_drops_before_the_stop_is_never_begun(tmp_path: Path) -> None:
    backend = trial_backend(tmp_path, archive=True)

    backend.drop_archive()
    asyncio.run(backend.stop(delete=False))

    assert saved(tmp_path) == []


def test_an_archive_the_guard_drops_while_it_is_written_leaves_nothing(tmp_path: Path) -> None:
    backend = trial_backend(tmp_path, archive=True)
    (tmp_path / "ram/data" / SESSION / "testbed/data.bin").write_bytes(os.urandom(96 * 1024**2))
    part = tmp_path / "trial" / CONTAINER_ARCHIVE_PART

    async def go() -> None:
        stopping = asyncio.create_task(backend.stop(delete=False))
        while not part.exists() and not stopping.done():
            await asyncio.sleep(0.01)
        assert not stopping.done(), "the archive was done before it could be dropped"
        backend.drop_archive()
        await stopping

    asyncio.run(go())

    assert saved(tmp_path) == []
    assert (tmp_path / "ram/data" / SESSION / "testbed/lib/fix.py").is_file()  # the stop went on: the container is kept


def test_an_archive_that_fails_doesnt_stop_the_container_from_going(tmp_path: Path) -> None:
    backend = trial_backend(tmp_path, archive=True)
    (tmp_path / "trial").rename(tmp_path / "trial-gone")  # the share is gone, say: there's nowhere to write it

    asyncio.run(backend.stop(delete=False))

    assert not (tmp_path / "trial").exists()
    assert (tmp_path / "ram/data" / SESSION / "testbed/lib/fix.py").is_file()  # kept, as delete=False asks


def test_an_archive_whose_part_cant_even_be_cleared_doesnt_stop_the_container_from_going(tmp_path: Path) -> None:
    # The share answers every write and every delete there with an error, say: nothing of it may end the stop.
    backend = trial_backend(tmp_path, archive=True)
    (tmp_path / "trial" / CONTAINER_ARCHIVE_PART / "in-the-way").mkdir(parents=True)

    asyncio.run(backend.stop(delete=False))

    assert not (tmp_path / "trial" / CONTAINER_ARCHIVE).exists()
    assert (tmp_path / "ram/data" / SESSION / "testbed/lib/fix.py").is_file()


def test_an_archive_that_takes_too_long_is_stopped_and_leaves_nothing(tmp_path: Path) -> None:
    root = container(tmp_path)
    (root / "testbed/data.bin").write_bytes(os.urandom(96 * 1024**2))
    archive = ContainerArchive(root, tmp_path / CONTAINER_ARCHIVE_PART, tmp_path / CONTAINER_ARCHIVE, timeout_sec=0.2)

    saved, said = asyncio.run(archive.save([]))

    assert not saved and "0.2 s" in said
    assert not (tmp_path / CONTAINER_ARCHIVE).exists() and not (tmp_path / CONTAINER_ARCHIVE_PART).exists()
