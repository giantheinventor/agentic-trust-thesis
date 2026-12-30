"""The analysis' command (tickets 27, main-runs/02 and main-runs/03): every table and figure analysis-plan.md names,
and every other number and figure of the thesis's results, from the measures of the experiment's repetitions.

    python -m analysis MEASURES [MEASURES …] --out OUT_DIR [--attempts FILE …] [--calibration ROUND1 ROUND2]
                       [--reps N]

MEASURES is an output folder of python -m measures (trials.tsv, handovers.tsv, returns.tsv), one per repetition,
named after the folder it is in (trials/main-2/measures is main-2); each has one trial per task and variant, and the
comparisons average a task's trials over them. --attempts is one repetition's attempts.tsv (retries and interrupted
attempts), in the folder the repetition is named after: one --attempts per repetition, or none. --calibration is the
measures output of the calibration batch's two rounds. --reps lowers the 10,000 resamples and name swaps, for a quick
look only. analysis/README.md lists every output.

The parser's disagreement with the relay and a time-out's missing diffs don't stop it, nor drop a trial (the ticket's
comments of 2026-12-02): such a trial counts as it is, and counts.tsv says how many there are.
"""

import argparse
from pathlib import Path

from analysis import stats
from analysis.load import TASKS, read_study
from analysis.report import run, write


def main(measures: list[Path], out: Path, attempts: list[Path], calibration: list[Path] | None, reps: int | None,
         tasks: Path = TASKS) -> None:  # fmt: skip
    before = stats.REPS
    stats.REPS = reps or before
    try:
        analyse(measures, out, attempts, calibration, tasks)
    finally:
        stats.REPS = before


def analyse(measures: list[Path], out: Path, attempts: list[Path], calibration: list[Path] | None,
            tasks: Path) -> None:  # fmt: skip
    study = read_study(measures, attempts, tasks)
    rounds = None
    if calibration:
        rounds = (read_study([calibration[0]], [], tasks), read_study([calibration[1]], [], tasks))
    inputs = [f"measures: {m}" for m in measures] + [f"attempts: {a}" for a in attempts] + [
        f"calibration round {i}: {c}" for i, c in enumerate(calibration or [], start=1)] + (
        [f"resamples and name swaps: {stats.REPS} (not the plan's 10,000)"] if stats.REPS != 10_000 else [])
    results = run(study, inputs, rounds)
    write(out, results)
    print(f"{len(study.rows)} trials of {len(study.variants)} variants on {len(study.tasks)} tasks in "
          f"{len(study.repetitions)} repetition(s); "
          f"{len(results.tables) + len(results.figures) + 3} outputs in {out} (outputs.tsv lists them, report.md shows "
          f"them)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m analysis", description=__doc__.split("\n\n")[0])
    parser.add_argument("measures", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--attempts", type=Path, action="append", default=[])
    parser.add_argument("--calibration", type=Path, nargs=2)
    parser.add_argument("--reps", type=int)
    a = parser.parse_args()
    main(a.measures, a.out, a.attempts, a.calibration, a.reps)
