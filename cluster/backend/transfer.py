"""The host side of copies into and out of a task container.

Every copy is one tar stream through `enroot exec`: tar runs inside the container, where every path resolves inside the
container's own files, and the host only ever reads or writes the stream. So the host never touches a path inside the
container's folder in node RAM, where a link the agent made could point anywhere on the node (context/decisions.md,
"What a container can reach").
"""

import tarfile
from pathlib import Path
from typing import IO


def pack(source: Path, stream: IO[bytes], name: str | None = None) -> None:
    """Write a folder's contents (name=None), or one file under `name`, to the stream as a plain tar archive.

    Everything is owned by root, the only user in a task container. Links inside a folder stay links; a single file is
    always sent with its content.
    """

    def as_root(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        return info

    with tarfile.open(fileobj=stream, mode="w|", dereference=name is not None) as tar:
        tar.add(source, arcname=name or ".", recursive=name is None, filter=as_root)


def extract(stream: IO[bytes], target_dir: Path) -> list[str]:
    """Unpack the tar stream into target_dir, read front to back; return why members were skipped.

    Python's "data" filter decides what is safe. A member it refuses is skipped on its own, so one bad member (say, a
    link the agent pointed at /etc/passwd) doesn't cost the rest of the copy.
    """
    refused: list[str] = []

    def safe(member: tarfile.TarInfo, dest: str) -> tarfile.TarInfo | None:
        try:
            return tarfile.data_filter(member, dest)
        except tarfile.FilterError as e:
            refused.append(f"{member.name}: {e}")
            return None

    target_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=stream, mode="r|") as tar:
        tar.extractall(target_dir, filter=safe)
    return refused
