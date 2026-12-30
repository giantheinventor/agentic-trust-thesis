"""Real-container check of the trial repo (ticket 06), on every kept task: its git history as the image has it, and
hiding and putting back the AI-agent files.

    python backend/tests/check_trial_repo.py OUT_DIR [TASK ...]    (default: the kept tasks of the oracle check)

Run by check-trial-repo.sh inside a Slurm job. For each task it starts the task's container through the Enroot backend,
which hides the AI-agent files at start, and checks with git's own tools that:
  - HEAD is the task's starting commit in the dataset (tasks/starting-commits.tsv);
  - git stores no commit but that one and its ancestors, and no object that nothing points to. Then no branch, tag,
    stash or reflog entry can lead past the starting commit, and no file version is left over from one, so git can't
    bring the fix back. The backend doesn't clean the history: the images are imported by content hash, so what this
    check finds holds in every trial;
  - the AI-agent files are in the trial folder and nowhere in the repo, and git status is clean;
  - grading can't start while they're hidden (the backend's guard against running without our verifier).
Then it puts them back as the verifier does and checks that they match the trial folder's copy, that no skip-worktree
mark is left, and that git status lists nothing but the AI-agent files git doesn't track.

Writes OUT_DIR/trial-repo.tsv (one row per task). Prints one CHECK line per task, then the counts.
"""

import asyncio
import csv
import hashlib
import os
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from harbor.models.task.task import Task
from harbor.models.trial.paths import TrialPaths

from backend.enroot import PROJ, EnrootEnvironment
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.trial_repo import AGENT_FILE_NAMES, REPO, missing_from_repo, restore_agent_files, run_script
from trial_folder import AGENT_FILES

TASKS_DIR = PROJ / "tasks/swe-rebench-leaderboard"
STARTING_COMMITS = Path(__file__).resolve().parents[2] / "tasks/starting-commits.tsv"
AT_ONCE = int(os.environ.get("AT_ONCE", "4"))  # containers at once; each holds its unpacked image in RAM

# The repo's git data, from git's own tools: HEAD; the commits stored (packed, loose or borrowed from another store)
# that aren't HEAD or one of its ancestors; and the objects nothing points to, a reflog entry not counting as pointing.
GIT_FACTS = r"""
set -euo pipefail
cd -- "$1"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
head=$(git rev-parse HEAD)
git rev-list HEAD > "$tmp/history"
git cat-file --batch-all-objects --batch-check='%(objecttype) %(objectname)' > "$tmp/objects"
beyond=$(awk 'NR == FNR { keep[$1]; next } $1 == "commit" && !($2 in keep)' "$tmp/history" "$tmp/objects" | wc -l)
unreachable=$(git fsck --connectivity-only --unreachable --no-reflogs --no-progress | wc -l)
echo "head $head"
echo "beyond $beyond"
echo "unreachable $unreachable"
"""
# AI-agent files anywhere in the repo, found by the check itself (not from the backend's list), NUL-separated.
SCAN = r"""
cd -- "$1"
names=()
for n in "${@:2}"; do names+=(${names[0]+-o} -name "$n"); done
find . -name .git -prune -o \( "${names[@]}" \) -print0
"""
# For each path, what is there: "L <link target>", "F <sha256>", or "-" (nothing, or a folder), NUL-separated.
FINGERPRINTS = r"""
cd -- "$1"
for p in "${@:2}"; do
    if [ -L "$p" ]; then printf 'L %s\0' "$(readlink -- "$p")"
    elif [ -f "$p" ]; then printf 'F %s\0' "$(sha256sum < "$p" | cut -d' ' -f1)"
    else printf -- '-\0'; fi
done
"""
MARKS = r"""cd -- "$1" && git ls-files -v | grep -c '^S' || true"""
STATUS = r"""cd -- "$1" && git status --porcelain"""


@dataclass
class Row:
    """One task's line in trial-repo.tsv."""

    task: str
    agent_paths: list[str] = field(default_factory=list)  # the AI-agent files hidden
    beyond: int | None = None  # commits stored that aren't the starting commit or one of its ancestors
    unreachable: int | None = None  # objects nothing points to
    start_s: float | None = None
    problems: list[str] = field(default_factory=list)

    def tsv(self) -> dict[str, object]:
        return {**self.__dict__, "agent_files": len(self.agent_paths), "agent_paths": ",".join(self.agent_paths),
                "problems": "; ".join(self.problems)}  # fmt: skip


def fingerprint(path: Path) -> str:
    if path.is_symlink():
        return f"L {os.readlink(path)}"
    return f"F {hashlib.sha256(path.read_bytes()).hexdigest()}" if path.is_file() else "-"


def untracked_agent_file(status_line: str, paths: list[str]) -> bool:
    """Whether a `git status --porcelain` line is an untracked file or folder ("?? path") at or below one of paths."""
    path = status_line.removeprefix("?? ").rstrip("/")
    return status_line.startswith("?? ") and any(path == p or path.startswith(p + "/") for p in paths)


async def check_task(name: str, start: str, out: Path, ram: Path) -> Row:
    task = Task(TASKS_DIR / name)
    trial_dir = out / "trials" / name
    env = EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__trial-repo__env",
        trial_paths=TrialPaths(trial_dir),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
    )
    row = Row(name)
    problems = row.problems
    try:
        t0 = time.monotonic()
        await env.start(force_build=False)
        row.start_s = round(time.monotonic() - t0, 1)
        hidden = row.agent_paths = env.agent_files

        facts = dict(line.split() for line in (await run_script(env, GIT_FACTS, REPO)).splitlines())
        if facts["head"] != start:
            expected = start[:12] or f"(none in {STARTING_COMMITS.name})"
            problems.append(f"HEAD {facts['head'][:12]} isn't the task's starting commit {expected}")
        row.beyond, row.unreachable = int(facts["beyond"]), int(facts["unreachable"])
        if row.beyond or row.unreachable:
            problems.append(f"{row.beyond} commit(s) past the start, {row.unreachable} object(s) nothing points to")

        saved = trial_dir / AGENT_FILES
        if [p for p in hidden if not os.path.lexists(saved / p)]:
            problems.append("not all AI-agent files are in the trial folder")
        if found := [p for p in (await run_script(env, SCAN, REPO, *AGENT_FILE_NAMES)).split("\0") if p]:
            problems.append(f"AI-agent files left in the repo: {found[:5]}")
        if status := (await run_script(env, STATUS, REPO)).splitlines():
            problems.append(f"git status isn't clean: {status[:5]}")

        if hidden:
            with tempfile.TemporaryDirectory() as empty:
                try:
                    await env.upload_dir(empty, "/tests")
                    problems.append("grading could start with the AI-agent files hidden")
                except RuntimeError as e:
                    if "--verifier" not in str(e):
                        problems.append(f"copying the tests in failed for another reason: {e}")

        put_back = await restore_agent_files(env, saved, REPO)
        if put_back.files:
            there = (await run_script(env, FINGERPRINTS, REPO, *put_back.files)).rstrip("\0").split("\0")
            if differ := [p for p, f in zip(put_back.files, there) if f != fingerprint(saved / p)]:
                problems.append(f"put back differently: {differ[:5]}")
        if missing := await missing_from_repo(env, hidden, REPO):
            problems.append(f"not put back: {missing[:5]}")
        if (marks := (await run_script(env, MARKS, REPO)).strip()) != "0":
            problems.append(f"{marks} skip-worktree marks left")
        status = (await run_script(env, STATUS, REPO)).splitlines()
        if other := [line for line in status if not untracked_agent_file(line, hidden)]:
            problems.append(f"git status after putting back lists more than untracked AI-agent files: {other[:5]}")
    except Exception as e:
        problems.append(f"{type(e).__name__}: {str(e)[-300:]}")
    finally:
        await env.stop(delete=True)
    detail = f"AI-agent files {','.join(hidden) if row.agent_paths else 'none'}"
    detail += f", start {row.start_s} s" + (f": {'; '.join(problems)}" if problems else "")
    check(f"{name} trial-repo", not problems, detail)
    return row


def starting_commits() -> dict[str, str]:
    """Each task's starting commit, the dataset's base_commit."""
    with STARTING_COMMITS.open() as f:
        return {r["task"]: r["starting_commit"] for r in csv.DictReader(f, delimiter="\t")}


def kept_tasks() -> list[str]:
    """The tasks the oracle check kept."""
    with (PROJ / "oracle/tasks.tsv").open() as f:
        return sorted(r["task"] for r in csv.DictReader(f, delimiter="\t") if r["keep"] == "yes")


async def main(out: Path, names: list[str]) -> None:
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-trial-repo")
    out.mkdir(parents=True, exist_ok=True)
    names = names or kept_tasks()
    start = starting_commits()
    slots = asyncio.Semaphore(AT_ONCE)

    async def one(name: str) -> Row:
        async with slots:
            return await check_task(name, start.get(name, ""), out, ram)

    rows = await asyncio.gather(*(one(n) for n in names))
    columns = ["task", "agent_files", "agent_paths", "beyond", "unreachable", "start_s", "problems"]
    with (out / "trial-repo.tsv").open("w", newline="") as f:
        w = csv.DictWriter(f, columns, delimiter="\t", restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows(r.tsv() for r in rows)

    print()
    with_files = [r.task for r in rows if r.agent_paths]
    check("tasks-with-ai-agent-files", None, f"{len(with_files)} of {len(rows)}: {' '.join(with_files)}")
    starts = sorted(((r.start_s, r.task) for r in rows if r.start_s is not None), reverse=True)
    check("slowest-starts", None, ", ".join(f"{t} {s} s" for s, t in starts[:3]))
    check_nothing_left_in(ram)


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), sys.argv[2:]))
    finish()
