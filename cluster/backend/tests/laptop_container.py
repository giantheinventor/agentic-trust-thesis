"""What the laptop tests of the trial repo share: a stand-in for a task container, and small git helpers."""

import io
import subprocess
from pathlib import Path

from harbor.environments.base import ExecResult

from backend.transfer import extract, pack


class LaptopContainer:
    """Stands in for a task container: runs commands with bash on the laptop, and copies folders in and out through the
    Enroot backend's own tar stream (`transfer.pack` and `transfer.extract`), so links are treated as in a real copy."""

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        p = subprocess.run(["bash", "-c", command], cwd=cwd, capture_output=True, timeout=timeout_sec)
        out, err = p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace")
        return ExecResult(stdout=out or None, stderr=err or None, return_code=p.returncode)

    async def upload_dir(self, source_dir: Path | str, target_dir: str) -> None:
        self._copy(Path(source_dir), Path(target_dir))

    async def download_dir(self, source_dir: str, target_dir: Path | str) -> None:
        self._copy(Path(source_dir), Path(target_dir))

    @staticmethod
    def _copy(source: Path, target: Path) -> None:
        if not source.is_dir():
            raise RuntimeError(f"{source} is not a folder")
        stream = io.BytesIO()
        pack(source, stream)
        stream.seek(0)
        extract(stream, target)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def commit(repo: Path, path: str, text: str) -> str:
    """Write text to path, commit it, and return the new commit."""
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text)
    git(repo, "add", "--", path)
    git(repo, "commit", "-q", "-m", f"change {path}")
    return git(repo, "rev-parse", "HEAD")


def new_repo(folder: Path) -> Path:
    folder.mkdir(parents=True)
    git(folder, "init", "-q", "-b", "main")
    return folder


def isolate_git(monkeypatch) -> None:
    """Keep the laptop's own git config (signing, hooks, aliases) out of the tests, and give commits a fixed author."""
    for key, value in {
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }.items():
        monkeypatch.setenv(key, value)
