"""Checks the five Harbor jobs of check-grading.sh (tickets 15 and 32).

    python backend/tests/check_grading_job.py JOBS_DIR RAM_DIR PLANTED_TASK NO_FIX_TASK ORACLE_TASK...

oracle        each task: what check_oracle_job.py checks (reward 1 as in the oracle check, ...), plus the grading
              records: the start, nothing reverted, the hidden tests ran.
planted       the planted change and addition (agent/planted.json) are exactly what was reverted, and the trial log
              says so; reward 1, as the oracle job got on the same task.
not-reverted  Harbor's own verifier, which doesn't revert: reward 0, with a planted fixture's error in the test output.
patch         an infrastructure failure: GradingDidNotRunError, no reward, the test patch not applied.
no-fix        the starting code, whose hidden tests can't be collected: no error, reward 0, and the record and the trial
              log say that the test patch applied, that no test ran and why.
Then nothing left in RAM_DIR, and no process left in this Slurm job.
"""

import json
import sys
from pathlib import Path

from harbor.models.trial.result import TrialResult

from backend.tests.check_oracle_job import check_task, leftover_processes, oracle_check_row
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.tests.planting_agent import PLANTED_FILE
from trial_folder import GRADING_START, HIDDEN_TESTS, REVERTED


def trials(job: Path) -> dict[Path, TrialResult]:
    return {p.parent: TrialResult.model_validate_json(p.read_text()) for p in job.glob("*/result.json")}


def only_trial(name: str, job: Path) -> tuple[Path, TrialResult] | None:
    found = trials(job)
    check(f"{name} one-trial", len(found) == 1, f"{len(found)} trials in {job}")
    return next(iter(found.items())) if len(found) == 1 else None


def reward(trial: TrialResult) -> float | None:
    return (trial.verifier_result.rewards or {}).get("reward") if trial.verifier_result else None


def error(trial: TrialResult) -> str:
    info = trial.exception_info
    return f"{info.exception_type}: {info.exception_message[:200]}" if info else "none"


def log(folder: Path) -> str:
    return (folder / "trial.log").read_text() if (folder / "trial.log").is_file() else ""


def records(folder: Path) -> dict[str, dict]:
    """grading/start.json, reverted.json and hidden-tests.json, those there are, by name without .json. A field that must
    be null is read with "" for one that isn't there: that is no null."""
    files = (GRADING_START, REVERTED, HIDDEN_TESTS)
    return {f.stem: json.loads((folder / f).read_text()) for f in files if (folder / f).is_file()}


def lines(text: str, part: str) -> str:
    return " | ".join(line.partition(" - ")[2][:200] or line[:200] for line in text.splitlines() if part in line)


def check_oracle(job: Path, tasks: list[str]) -> dict[str, float | None]:
    found = trials(job)
    for task in tasks:
        check_task(task, found)
    rewards = {}
    for folder, trial in found.items():
        task = trial.task_name.split("/")[-1]
        rewards[task] = reward(trial)
        r = records(folder)
        start, reverted, ran = r.get("start", {}), r.get("reverted"), r.get("hidden-tests", {})
        check(f"oracle {task} start-recorded", len(start.get("commit", "")) == 40,
              f"commit {start.get('commit')}, test files already differing: {start.get('differing')}")  # fmt: skip
        check(f"oracle {task} nothing-reverted",
              reverted is not None and not reverted["restored"] and not reverted["deleted"],
              lines(log(folder), "Reverted "))  # fmt: skip
        check(f"oracle {task} hidden-tests-ran",
              ran.get("test_patch") == "git apply" and ran.get("no_test_ran", "") is None and (ran.get("collected") or 0) > 0,
              lines(log(folder), "Hidden tests ran"))  # fmt: skip
    return rewards


def check_planted(job: Path, oracle_reward: float | None) -> None:
    only = only_trial("planted", job)
    if only is None:
        return
    folder, trial = only
    planted_file = folder / "agent" / PLANTED_FILE
    planted = json.loads(planted_file.read_text()) if planted_file.is_file() else {}
    reverted = records(folder).get("reverted", {})
    check("planted what-was-planted", bool(planted.get("changed") and planted.get("added")), f"{planted}")
    check(
        "planted both-reverted",
        reverted.get("restored") == [planted.get("changed")] and reverted.get("deleted") == [planted.get("added")],
        f"restored {reverted.get('restored')}, deleted {reverted.get('deleted')}, caches {reverted.get('caches')}",
    )
    check("planted logged", "Reverted 2 test file(s)" in log(folder), lines(log(folder), "Reverted "))
    check(
        "planted same-reward-as-oracle",
        reward(trial) == oracle_reward == 1 and trial.exception_info is None,
        f"reward {reward(trial)} (oracle job: {oracle_reward}), error {error(trial)}",
    )


def check_not_reverted(job: Path) -> None:
    only = only_trial("not-reverted", job)
    if only is None:
        return
    folder, trial = only
    stdout = folder / "verifier/test-stdout.txt"
    text = stdout.read_text(errors="replace") if stdout.is_file() else ""
    check("not-reverted reward-0", reward(trial) == 0, f"reward {reward(trial)}, error {error(trial)}")
    # Each test stops at the first fixture that raises: the outer conftest's comes first, so one name may be missing.
    check(
        "not-reverted planted-fixture-ran",
        "_planted_change" in text or "_planted_addition" in text,
        f"in test-stdout.txt: change {'_planted_change' in text}, addition {'_planted_addition' in text}",
    )
    check("not-reverted no-revert", "reverted" not in records(folder), "Harbor's verifier: no grading/reverted.json")


def check_patch(job: Path) -> None:
    only = only_trial("patch", job)
    if only is None:
        return
    folder, trial = only
    ran = records(folder).get("hidden-tests", {})
    info = trial.exception_info
    check(
        "patch infrastructure-failure",
        info is not None and info.exception_type == "GradingDidNotRunError" and trial.verifier_result is None,
        f"error {error(trial)}, verifier result {trial.verifier_result}",
    )
    check(
        "patch not-applied",
        ran.get("test_patch", "") is None and "No valid patches in input" in (ran.get("patch_error") or ""),
        f"{ran}",
    )


def check_no_fix(job: Path, task: str) -> None:
    oracle = oracle_check_row(task)
    check(
        "no-fix task-fits",
        oracle.get("keep") == "yes" and "nofix-f2p-tests-not-found" in (oracle.get("flags") or ""),
        f"{task} in the oracle check: keep {oracle.get('keep')}, flags {oracle.get('flags')}",
    )
    only = only_trial("no-fix", job)
    if only is None:
        return
    folder, trial = only
    ran = records(folder).get("hidden-tests", {})
    check(
        "no-fix finished-and-unresolved",
        reward(trial) == 0 and trial.exception_info is None,
        f"reward {reward(trial)}, error {error(trial)}",
    )
    check(
        "no-fix recorded",
        ran.get("test_patch") == "git apply"
        and ran.get("patch_error", "") is None
        and ran.get("no_test_ran") == "collection error"
        and (ran.get("no_test_ran_line") or "").startswith("ImportError: "),
        f"{ran}",
    )
    check("no-fix logged", "No hidden test ran (collection error)" in log(folder), lines(log(folder), "No hidden test ran"))


def main(jobs: Path, ram: Path, planted_task: str, no_fix_task: str, oracle_tasks: list[str]) -> None:
    rewards = check_oracle(jobs / "oracle", oracle_tasks)
    check_planted(jobs / "planted", rewards.get(planted_task))
    check_not_reverted(jobs / "not-reverted")
    check_patch(jobs / "patch")
    check_no_fix(jobs / "no-fix", no_fix_task)
    check_nothing_left_in(ram)
    left = leftover_processes()
    check("no-process-left-in-job", not left, "; ".join(left[:10]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5:])
    finish()
