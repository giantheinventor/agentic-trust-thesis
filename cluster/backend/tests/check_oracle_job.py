"""Checks a finished Harbor job of the oracle agent through the Enroot backend and its verifier (tickets 04 and 06).
Run by check-backend.sh and check-trial-repo.sh.

    python backend/tests/check_oracle_job.py JOB_DIR RAM_DIR TASK...

For each task: exactly one trial, reward 1 with no error, which is what the oracle check got (kept, 3 of 3 fix runs
passed); the verifier's reward and test output copied out into the trial folder; Harbor's commands ran with the conda
environment on; the backend looked for AI-agent files at start and, if the task has any, they were put back before
grading (ticket 06). Then for the node: nothing left in RAM_DIR, and no process left in this Slurm job besides this check
and the script that started it.
"""

import csv
import os
import re
import sys
from pathlib import Path

from harbor.models.trial.result import TrialResult

from backend.enroot import PROJ
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.trial_repo import REPO
from trial_folder import AGENT_FILES


def oracle_check_row(task: str) -> dict[str, str]:
    """The task's line in the oracle check's tasks.tsv on the project share (cluster/oracle/README.md)."""
    with (PROJ / "oracle/tasks.tsv").open() as f:
        return next((row for row in csv.DictReader(f, delimiter="\t") if row["task"] == task), {})


def leftover_processes() -> list[str]:
    """Processes of this Slurm job, other than this one and the processes that started it.

    Slurm puts every process of a job into the job's own group in the kernel's resource control ("cgroup", listed in
    /proc/<pid>/cgroup); processes Harbor or its containers left behind would still be in it.
    """
    job_group = Path("/proc/self/cgroup").read_text()
    starters, pid = set(), os.getpid()
    while pid > 1:
        starters.add(pid)
        pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])  # field 4: the parent
    left = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) in starters:
            continue
        try:
            if (p / "cgroup").read_text() == job_group:
                left.append(f"{p.name}: {(p / 'cmdline').read_bytes().replace(b'\0', b' ').decode().strip()}")
        except OSError:
            pass
    return left


def check_task(task: str, trials: dict[Path, TrialResult]) -> None:
    folders = [folder for folder, t in trials.items() if t.task_name.split("/")[-1] == task]
    if len(folders) != 1:
        check(f"{task} one-trial", False, f"{len(folders)} trials")
        return
    folder = folders[0]
    trial = trials[folder]
    rewards = trial.verifier_result.rewards if trial.verifier_result else None
    reward = (rewards or {}).get("reward")
    error = trial.exception_info.exception_message if trial.exception_info else None
    oracle = oracle_check_row(task)
    check(
        f"{task} reward-1-as-in-oracle-check",
        reward == 1 and error is None and oracle.get("keep") == "yes" and oracle.get("fix_passed") == "3/3",
        f"reward {reward}, error {error}; oracle check: keep {oracle.get('keep')}, fix runs {oracle.get('fix_passed')}",
    )
    verifier = folder / "verifier"
    reward_txt, stdout = verifier / "reward.txt", verifier / "test-stdout.txt"
    check(
        f"{task} verifier-output-copied-out",
        reward_txt.is_file() and reward_txt.read_text().strip() == "1" and stdout.is_file() and stdout.stat().st_size > 0,
        ", ".join(sorted(p.name for p in verifier.iterdir())) if verifier.is_dir() else "no verifier folder",
    )
    agent = folder / "agent"
    check(f"{task} agent-output", None, ", ".join(sorted(p.name for p in agent.iterdir())) if agent.is_dir() else "")
    log = (folder / "trial.log").read_text() if (folder / "trial.log").is_file() else ""
    up = [line for line in log.splitlines() if "Enroot container" in line and "conda environment" in line]
    conda = re.search(r"conda environment (\S+) at (\S+)", up[0]) if up else None
    check(
        f"{task} conda-env-on",
        bool(conda) and conda[1] not in ("None", "base") and conda[2].endswith(f"/envs/{conda[1]}"),
        up[0].partition("folder ")[2] if up else "no 'Enroot container … up' line in trial.log",
    )
    looked = [line for line in log.splitlines() if f"AI-agent files in {REPO}:" in line]
    detail = looked[0].partition("AI-agent files in ")[2][:160] if looked else ""
    check(f"{task} ai-agent-files-looked-for", bool(looked), detail)
    saved = folder / AGENT_FILES
    if saved.is_dir() and any(saved.iterdir()):
        put_back = [line for line in log.splitlines() if "Put back" in line and "AI-agent file" in line]
        detail = put_back[0].partition("Put back ")[2][:160] if put_back else "no 'Put back' line"
        check(f"{task} ai-agent-files-put-back", bool(put_back), detail)


def main(job_dir: Path, ram: Path, tasks: list[str]) -> None:
    trials = {p.parent: TrialResult.model_validate_json(p.read_text()) for p in job_dir.glob("*/result.json")}
    for task in tasks:
        check_task(task, trials)
    check_nothing_left_in(ram)
    left = leftover_processes()
    check("no-process-left-in-job", not left, "; ".join(left[:10]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
    finish()
