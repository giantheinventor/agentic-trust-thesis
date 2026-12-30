"""Copy-out safety: the host side of every copy out of a task container.

The container sends a tar stream; ``extract`` unpacks it into a folder on the host (a Harbor trial folder). The agent
controls everything in that stream, so a member that would land outside the folder, or a special file, must be skipped
on its own, and the rest of the stream must still arrive.
"""

import io
import stat
import tarfile
from pathlib import Path

from backend.transfer import extract


def tar_stream(*members: tuple[tarfile.TarInfo, bytes | None]) -> io.BytesIO:
    """A tar archive built member by member, as the container's tar would send it."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for info, data in members:
            tar.addfile(info, io.BytesIO(data) if data is not None else None)
    buf.seek(0)
    return buf


def file(name: str, data: bytes, mode: int = 0o644) -> tuple[tarfile.TarInfo, bytes]:
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(data), mode
    return info, data


def entry(name: str, kind: bytes, *, mode: int = 0o755, link: str = "") -> tuple[tarfile.TarInfo, None]:
    info = tarfile.TarInfo(name)
    info.type, info.mode, info.linkname = kind, mode, link
    return info, None


def test_files_and_folders_arrive_with_their_content_and_exec_bits(tmp_path: Path) -> None:
    stream = tar_stream(
        entry(".", tarfile.DIRTYPE),
        file("./reward.txt", b"1\n"),
        entry("./sub", tarfile.DIRTYPE),
        file("./sub/run.sh", b"#!/bin/sh\n", mode=0o755),
    )

    refused = extract(stream, tmp_path / "verifier")

    assert refused == []
    assert (tmp_path / "verifier/reward.txt").read_bytes() == b"1\n"
    assert (tmp_path / "verifier/sub/run.sh").stat().st_mode & stat.S_IXUSR


def test_a_link_to_an_absolute_path_is_skipped_and_the_rest_still_arrives(tmp_path: Path) -> None:
    stream = tar_stream(
        entry("./passwd", tarfile.SYMTYPE, link="/etc/passwd"),
        file("./reward.txt", b"1\n"),
    )

    refused = extract(stream, tmp_path / "out")

    assert not (tmp_path / "out/passwd").is_symlink()
    assert (tmp_path / "out/reward.txt").read_bytes() == b"1\n"
    assert len(refused) == 1 and "passwd" in refused[0]


def test_names_and_links_that_climb_out_of_the_folder_are_skipped(tmp_path: Path) -> None:
    (tmp_path / "secret").write_text("host file")
    stream = tar_stream(
        file("./../evil.txt", b"x"),
        entry("./up", tarfile.SYMTYPE, link="../secret"),
        entry("./hard", tarfile.LNKTYPE, link="../secret"),
        file("./reward.txt", b"1\n"),
    )

    refused = extract(stream, tmp_path / "out")

    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path / "out/up").exists() and not (tmp_path / "out/up").is_symlink()
    assert not (tmp_path / "out/hard").exists()
    assert (tmp_path / "secret").read_text() == "host file"
    assert (tmp_path / "out/reward.txt").read_bytes() == b"1\n"
    assert len(refused) == 3


def test_device_files_and_named_pipes_are_skipped(tmp_path: Path) -> None:
    stream = tar_stream(
        entry("./zero", tarfile.CHRTYPE, mode=0o666),
        entry("./disk", tarfile.BLKTYPE, mode=0o660),
        entry("./pipe", tarfile.FIFOTYPE, mode=0o644),
        file("./reward.txt", b"1\n"),
    )

    refused = extract(stream, tmp_path / "out")

    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["reward.txt"]
    assert len(refused) == 3


def test_a_link_inside_the_folder_arrives_as_a_link(tmp_path: Path) -> None:
    stream = tar_stream(
        file("./opencode.db", b"db"),
        entry("./latest.db", tarfile.SYMTYPE, link="opencode.db"),
    )

    refused = extract(stream, tmp_path / "out")

    assert refused == []
    assert (tmp_path / "out/latest.db").is_symlink()
    assert (tmp_path / "out/latest.db").readlink() == Path("opencode.db")


def test_a_read_only_folder_still_receives_its_files(tmp_path: Path) -> None:
    stream = tar_stream(
        entry("./locked", tarfile.DIRTYPE, mode=0o555),
        file("./locked/log.txt", b"log"),
    )

    refused = extract(stream, tmp_path / "out")

    assert refused == []
    assert (tmp_path / "out/locked/log.txt").read_bytes() == b"log"
