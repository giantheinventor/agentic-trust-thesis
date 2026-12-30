"""The grader's command, on a CPU node of the cluster (ticket 31; regrade/regrade.sh runs it in a Slurm job):

    python -m regrade TRIALS_FOLDER OUT_FOLDER [--workers N] [--timeout SECONDS]

grades every trial folder below TRIALS_FOLDER (regrade/grade.py) and writes the tables to OUT_FOLDER. The trial folders
are found by the trial-folder module's rule (trial_folder/README.md, "Finding trial folders"): the study's interrupted/
attempts are left out, and a result.json that can't be read is printed, since it may be a trial's. It prints one line
per run and per trial, and ends with ALL RUNS RAN, or PROBLEM if a run didn't run (its line says why) or a result.json
couldn't be read; a run that didn't run because of the container or memory is run again when the same command is given
again.
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

from parser.__main__ import report_unreadable
from regrade.boxes import MARGIN_MB, EnrootBoxes, MemoryBudget
from regrade.grade import grade
from trial_folder import RESULT, find_trial_folders

PROJ = Path("/sc/projects/sci-group/swe-bench/agentic-trust")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m regrade", description=__doc__.split("\n\n")[0])
    parser.add_argument("trials", type=Path, help="a folder with Harbor trial folders below it")
    parser.add_argument("out", type=Path, help="where the tables and the runs' records go")
    parser.add_argument("--tasks", type=Path, default=PROJ / "tasks" / "swe-rebench-leaderboard")
    parser.add_argument("--images", type=Path, default=PROJ / "images")
    parser.add_argument("--workers", type=int, default=8, help="runs at once, at most (default 8)")
    parser.add_argument("--timeout", type=int, default=3000, help="seconds per run (default 3000, the tasks' own)")
    parser.add_argument("--mem-mb", type=int, default=int(os.environ.get("SLURM_MEM_PER_NODE", "0")),
                      help="the job's memory (default: Slurm's --mem)")  # fmt: skip
    args = parser.parse_args()
    if args.mem_mb <= MARGIN_MB:
        sys.exit("Unknown job memory: submit with --mem, or give --mem-mb")
    folders, unreadable = find_trial_folders(args.trials)
    report_unreadable(unreadable)
    if not folders:
        sys.exit(f"No trial folder (a {RESULT} naming its trial) below {args.trials}")
    trials = [f.path for f in folders]  # grade() reads each afresh
    budget = MemoryBudget(args.workers, args.mem_mb - MARGIN_MB, args.images, args.tasks)
    print(f"{len(trials)} trial folders below {args.trials}; up to {args.workers} runs at once in {args.mem_mb - MARGIN_MB} MB; "
          f"OOM kills {'counted in ' + str(budget.events) if budget.events else 'NOT detectable'}", flush=True)  # fmt: skip
    rows = asyncio.run(grade(trials, args.out, args.tasks, EnrootBoxes(args.images), args.workers, args.timeout, budget))
    print()
    for r in rows:
        print(f"TRIAL {r.trial} ({r.variant}): {r.implement_handovers} implement handovers, {r.returns_passed} returns "
              f"passed the hidden tests, first correct: {r.first_correct_return or 'none'}"
              + (f"; contract {r.validity} ({r.validity_reason})" if r.validity else "")
              + (f"; PROBLEMS: {r.problems}" if r.problems else ""))  # fmt: skip
    problems = [r for r in rows if r.problems]
    data = Path(os.environ["ENROOT_DATA_PATH"])
    left = sorted(p.name for p in data.iterdir()) if data.is_dir() else []  # every run removes its container
    print(f"\nTables in {args.out}")
    print(f"Containers left in node RAM: {', '.join(left[:10]) if left else 'none'}")
    if unreadable:
        print(f"{len(unreadable)} {RESULT} that can't be read, named at the start: a trial of each may be left out")
    failed = bool(problems or left or unreadable)
    print("PROBLEM" if failed else "ALL RUNS RAN")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
