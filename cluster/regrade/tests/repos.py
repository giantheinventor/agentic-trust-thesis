"""Git repos for the regrade tests: a task repo standing in for /testbed, and diffs saved the way the protocol plugin
saves them (bundle/plugin/protocol.js, createDiffs): an index of its own, `git add -A` plus the git-ignored test files
but for those in caches and third-party installs, then `git diff --cached --binary --no-renames` against the repo as it
was found."""

import os
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path

from backend.tests.laptop_container import git, isolate_git, new_repo
from tasks.testfiles import SKIPPED_FOLDERS, read_patterns

PLUGIN_DIFF = ["diff", "--cached", "--binary", "--no-renames", "--no-color", "--no-ext-diff", "--no-textconv",
               "--src-prefix=a/", "--dst-prefix=b/"]  # fmt: skip


def task_repo(folder: Path, monkeypatch, files: Mapping[str, str | bytes], ignore: str = "") -> Path:
    """A git repo with these files committed as its starting commit; .gitignore holds `ignore`."""
    isolate_git(monkeypatch)
    repo = new_repo(folder)
    for path, text in {**files, **({".gitignore": ignore} if ignore else {})}.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(text if isinstance(text, bytes) else text.encode())
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "start")
    return repo


def plugin_diff(repo: Path, base: str = "HEAD") -> bytes:
    """The repo's change against `base` (a commit or tree), as the plugin saves it."""
    with tempfile.TemporaryDirectory() as own:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(own) / "index")}
        run = lambda *args, stdin=None: subprocess.run(["git", "-C", str(repo), *args], env=env, input=stdin,  # noqa: E731
                                                       capture_output=True, check=True).stdout  # fmt: skip
        run("read-tree", base)
        run("add", "-A")
        listed = run("ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", *read_patterns())
        # Not in a cache or a third-party install, any part of the path, as the plugin checks it; latin1 keeps each
        # byte, and the folder names are ASCII.
        ignored = [p for p in listed.split(b"\0")
                   if p and SKIPPED_FOLDERS.isdisjoint(p.decode("latin1").split("/"))]  # fmt: skip
        if ignored:
            run("update-index", "--add", "-z", "--stdin", stdin=b"\0".join(ignored) + b"\0")
        return run(*PLUGIN_DIFF, base)


def apply(repo: Path, diff: bytes) -> None:
    """`git apply` onto the work tree, as the grader does in a container."""
    if diff:
        subprocess.run(["git", "-C", str(repo), "apply", "-"], input=diff, capture_output=True, check=True)
