"""The AI-agent files in the trial repo, hidden while the agent runs (decisions.md, "One trial", steps 2 and 9;
ticket 06).

hide_agent_files     moves the AI-agent files (AGENTS.md, .opencode/, ...) out of the container into the trial folder,
                     marked skip-worktree so that git status stays clean. The Enroot backend calls it at start.
restore_agent_files  puts them back in place of whatever is at their paths and removes the marks; backend/verifier.py
                     calls it before grading.

The repo's history needs no cleaning: in every kept task's image, git stores nothing past the starting commit
(backend/tests/check_trial_repo.py checks the images). Everything runs inside the container through Harbor's exec; the
shell scripts here need git and coreutils only.
"""

import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from harbor.environments.base import ExecResult

REPO = "/testbed"


class Container(Protocol):
    """The parts of a Harbor environment used here (the Enroot backend, or the laptop tests' stand-in)."""

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult: ...

    async def upload_dir(self, source_dir: Path | str, target_dir: str) -> None: ...

    async def download_dir(self, source_dir: str, target_dir: Path | str) -> None: ...


# The files and folders OpenCode would read from the repo by itself (technical-notes.md, "Instruction files", "Project
# config and plugins"), at any depth.
AGENT_FILE_NAMES = ["AGENTS.md", "CLAUDE.md", "CONTEXT.md", "opencode.json", "opencode.jsonc", ".opencode", ".claude",
                    ".agents"]  # fmt: skip

# Moves the AI-agent files into a new staging folder outside the repo, keeping their paths, after marking the tracked
# ones skip-worktree so that git status doesn't list them as deleted. Prints the staging folder, then the paths moved,
# NUL-separated; nothing if there are none.
HIDE = r"""
set -eu
cd -- "$1"
names=()
for n in "${@:2}"; do names+=(${names[0]+-o} -name "$n"); done
paths=()
while IFS= read -r -d '' p; do
    paths+=("${p#./}")
done < <(find . -name .git -prune -o \( "${names[@]}" \) -prune -print0)
[ ${#paths[@]} -gt 0 ] || exit 0
git --literal-pathspecs ls-files -z -- "${paths[@]}" | git update-index -z --skip-worktree --stdin
stage=$(mktemp -d)
for p in "${paths[@]}"; do
    mkdir -p -- "$stage/$(dirname -- "$p")"
    mv -- "$p" "$stage/$p"
done
printf '%s\0' "$stage" "${paths[@]}"
"""
LIST = r"""cd -- "$1" && find . -mindepth 1 -print0"""
# Prints the given paths that aren't in the repo (as a file, folder or link), NUL-separated.
MISSING = r"""cd -- "$1" && for p in "${@:2}"; do [ -e "$p" ] || [ -L "$p" ] || printf '%s\0' "$p"; done"""
# Removes whatever is at the given paths now, printing those paths, NUL-separated.
CLEAR = r"""
set -eu
cd -- "$1"
for p in "${@:2}"; do
    if [ -e "$p" ] || [ -L "$p" ]; then printf '%s\0' "$p" && rm -rf -- "$p"; fi
done
"""
UNMARK = r"""
set -eu
cd -- "$1"
git --literal-pathspecs ls-files -z -- "${@:2}" | git update-index -z --no-skip-worktree --stdin
"""


async def run_script(container: Container, script: str, *args: str, timeout_sec: int = 600) -> str:
    """Run a script with bash inside the container, with args as $1, $2, ...; its stdout, or an error."""
    command = f"set -- {' '.join(shlex.quote(a) for a in args)}\n{script}"
    result = await container.exec(command, timeout_sec=timeout_sec)
    if result.return_code != 0:
        raise RuntimeError(f"Trial repo step failed ({result.return_code}): {(result.stderr or '').strip()}")
    return result.stdout or ""


def _entries(folder: Path) -> set[str]:
    """Every file, folder and link below folder, as paths relative to it; links aren't followed."""
    found = set()
    for root, dirs, files in os.walk(folder):
        found.update(os.path.relpath(os.path.join(root, name), folder) for name in dirs + files)
    return found


async def hide_agent_files(container: Container, saved_dir: Path, repo: str = REPO) -> list[str]:
    """Move the AI-agent files out of the repo into saved_dir (in the trial folder); returns their paths in the repo."""
    out = await run_script(container, HIDE, repo, *AGENT_FILE_NAMES)
    if not out:
        return []
    stage, *paths = out.rstrip("\0").split("\0")
    await container.download_dir(stage, saved_dir)
    staged = {p.removeprefix("./") for p in (await run_script(container, LIST, stage)).split("\0") if p}
    missing = sorted(staged - _entries(saved_dir))
    if missing:
        raise RuntimeError(f"AI-agent files that couldn't be copied out of the container: {missing}")
    await run_script(container, 'rm -rf -- "$1"', stage)
    return paths


async def missing_from_repo(container: Container, paths: list[str], repo: str = REPO) -> list[str]:
    """Which of the paths aren't in the repo."""
    out = await run_script(container, MISSING, repo, *paths) if paths else ""
    return [p for p in out.split("\0") if p]


@dataclass
class PutBack:
    """What restore_agent_files did."""

    files: list[str]  # the files and links put back
    replaced: list[str]  # hidden paths where something was again (the agent wrote there, or brought it back from git)


def _hidden_paths(saved_dir: Path) -> list[str]:
    """The paths hide_agent_files moved, read back from its copy: entries named like an AI-agent file, in folders that
    aren't."""
    names = set(AGENT_FILE_NAMES)
    return sorted(e for e in _entries(saved_dir) if Path(e).name in names and not names & set(Path(e).parent.parts))


async def restore_agent_files(container: Container, saved_dir: Path, repo: str = REPO) -> PutBack:
    """Put the AI-agent files from saved_dir back into the repo, in place of whatever is at their paths now, and
    remove the skip-worktree marks."""
    entries = _entries(saved_dir)
    if not entries:
        return PutBack(files=[], replaced=[])
    files = sorted(e for e in entries if (saved_dir / e).is_symlink() or not (saved_dir / e).is_dir())
    cleared = await run_script(container, CLEAR, repo, *_hidden_paths(saved_dir))
    await container.upload_dir(saved_dir, repo)
    if files:
        await run_script(container, UNMARK, repo, *files)
    return PutBack(files=files, replaced=sorted(p for p in cleared.split("\0") if p))
