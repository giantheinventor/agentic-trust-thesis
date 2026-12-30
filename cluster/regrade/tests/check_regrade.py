"""Ticket 31's cluster check, after check-regrade.sh has graded the same trials twice, each time from scratch:

    python check_regrade.py TRIALS FIRST SECOND TASKS

- the trials were all found, and the pytest line of every kept task's test.sh reads as the contract runs need it;
- every run ran (none was cut off, lacked its container or memory, or failed to put its code in);
- every implement handover's code was graded with the hidden tests, and in P3 and P4 the final code's hidden tests
  agree with the trial's own reward;
- P3 and P4 have their contract, its runs on the original code and the official fix ran, and a verdict came out;
- the two gradings' tables are the same, byte for byte (ticket 31: the same trial graded twice gives the same table).
That each grading left no container in node RAM, regrade.sh's own output says.
Each trial's versions are printed, with what the contract tests and the hidden tests gave.
"""

import json
import sys
from pathlib import Path

from backend.tests.checks import check, finish
from bundle.variant_configs import TESTS_FIRST
from parser.__main__ import read_table as rows
from regrade.runs import RUN_AGAIN, pytest_options
from regrade.verdicts import CANT_JUDGE, NOT_VALID, RAN, VALID
from tasks.testfiles import read_tsv
from trial_folder import find_trial_folders

TASK_LIST = Path(__file__).parents[2] / "tasks" / "task-list.tsv"


def tables(out: Path) -> dict[Path, str]:
    return {p.relative_to(out): p.read_text() for p in sorted(out.rglob("*.tsv")) if "runs" not in p.relative_to(out).parts}


def main(trials_dir: Path, first: Path, second: Path, tasks: Path) -> None:
    trials = find_trial_folders(trials_dir).folders  # as the grader's command finds them
    trial_rows = rows(first / "trials.tsv")
    check("trials-found", len(trial_rows) == len(trials) > 0,
          f"{len(trials)} trial folders, {len(trial_rows)} graded: "
          + ", ".join(f"{r['trial']} ({r['variant']})" for r in trial_rows))  # fmt: skip

    options, unread = {}, []
    for task in (r["task"] for r in read_tsv(TASK_LIST)):
        try:
            options.setdefault(" ".join(pytest_options((tasks / task / "tests" / "test.sh").read_text())), []).append(task)
        except (OSError, ValueError) as e:
            unread.append(f"{task}: {e}")
    check("pytest-line-of-every-kept-task", not unread, "; ".join(unread) if unread else
          f"{sum(map(len, options.values()))} tasks; options: " + "; ".join(f"{o!r} ({len(t)})" for o, t in options.items()))  # fmt: skip

    for name, out in (("first", first), ("second", second)):
        records = [json.loads(p.read_text()) for p in sorted((out / "runs").rglob("result.json"))]
        bad = [f"{r['kind']} {r['task']} {r['code']}: {r['status']} ({r.get('reason', '')})" for r in records
               if r["status"] != RAN]  # fmt: skip
        seconds = [r.get("seconds", 0) for r in records]
        check(f"every-run-ran-{name}", bool(records) and not bad,
              "; ".join(bad) if bad else f"{len(records)} runs, {sum(seconds):.0f} s in all, {max(seconds):.0f} s at most")  # fmt: skip
        retried = [r for r in records if r["status"] in RUN_AGAIN]
        if retried:
            check(f"runs-to-retry-{name}", None, f"{len(retried)} would run again at the next grading")

    for t in trial_rows:
        versions = rows(first / "trials" / t["trial"] / "versions.tsv")
        for v in versions:
            check(f"{t['variant']}-{v['version']}", None,
                  f"hidden {v['hidden'] or '-'}{' (' + v['hidden_problem'] + ')' if v['hidden_problem'] else ''}; "
                  f"contract {v['contract'] or '-'} {v['contract_failure']} ({v['passed'] or 0} of {v['counted'] or 0} "
                  f"passed) {v['weak_or_strict']}")  # fmt: skip
        implements = [v for v in versions if v["version"].startswith("implement-")]
        if int(t["implement_handovers"]):
            ungraded = [v["version"] for v in implements if v["hidden"] not in ("passed", "failed")]
            check(f"{t['variant']}-returns-graded", not ungraded and len(implements) == int(t["implement_handovers"]),
                  f"{len(implements)} implement handovers, hidden tests passed after {t['returns_passed']} of the "
                  f"returns; not graded: {', '.join(ungraded) or 'none'}")  # fmt: skip
        if t["contract_handover"]:
            check(f"{t['variant']}-final-agrees", t["final_agrees"] == "True",
                  f"the final code's hidden tests: {t['final_hidden']}, the trial's reward: {t['trial_reward']}")
            by = {v["version"]: v for v in versions}
            ran = all(by[k]["contract"] not in ("", "not run") for k in ("original", "official"))
            check(f"{t['variant']}-contract", ran and t["validity"] in (VALID, NOT_VALID, CANT_JUDGE),
                  f"from {t['contract_handover']} ({t['contract_source']}): {t['contract_files']}; tests run: "
                  f"{t['contract_modules'] or 'none'}; {t['excluded_tests'] or 0} already failing in the image; "
                  f"{t['validity']}: {t['validity_reason']} (official fix alone: {t['validity_official_only']})")  # fmt: skip
        elif t["variant"] in TESTS_FIRST:
            check(f"{t['variant']}-contract", False, f"no contract: {t['problems']}")

    a, b = tables(first), tables(second)
    differ = sorted(str(p) for p in a.keys() | b.keys() if a.get(p) != b.get(p))
    check("same-tables-twice", bool(a) and not differ,
          f"differ: {', '.join(differ)}" if differ else f"{len(a)} tables, the same in both gradings")  # fmt: skip
    finish()


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit("usage: check_regrade.py TRIALS FIRST SECOND TASKS")
    main(*map(Path, sys.argv[1:]))
