"""Helper for oracle-check.sh. Standard library only, so it runs with the compute node's own python3.

    summarize.py run DIR TASK KIND STATUS SOLVE_S TEST_S
        Reads the /logs copied out of one run and prints its line for runs.tsv.
    summarize.py tasks OUT_DIR TABLE_TSV
        Collects every run under OUT_DIR/runs into OUT_DIR/runs.tsv, writes OUT_DIR/tasks.tsv with the keep decision
        per task, and prints a summary.

A task is kept if all 3 runs with the official fix pass and the run without a fix fails (context/decisions.md,
"Task selection"). The flags column lists anything worth a look, whether or not the task is kept.
"""

import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

RUN_COLS = [
    "task", "kind", "status", "reward", "solve_exit", "test_exit",
    "f2p", "f2p_ok", "f2p_not_found", "p2p", "p2p_ok", "p2p_not_found",
    "test_patch", "solve_s", "test_s", "note",
]
TASK_COLS = ["task", "interface", "keep", "fix_passed", "nofix_reward", "test_s_median", "flags"]
PASS = {"PASSED", "XFAIL"}
# Not results but infrastructure failures, which a resubmit retries (oracle-check.sh, the "done" marker).
RETRIED = ("CREATE_FAIL", "START_FAIL", "OOM_KILL")

# Output of test.sh's "git apply ... || patch --fuzz=5 ... || true": a failed test patch doesn't stop the script.
REJECTED = re.compile(r"FAILED -- saving rejects|can't find file to patch|Only garbage was found|malformed patch")
GIT_APPLY_FAILED = re.compile(
    r"^error: (patch failed|corrupt patch|No valid patches|.*does not apply|.*does not exist in index|.*already exists)",
    re.M,
)
NOTE = re.compile(r"^(error:|fatal:|.*FAILED -- saving rejects|.*can't find file to patch|Traceback)", re.M)


def read(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except FileNotFoundError:
        return ""


def first_note(*texts: str) -> str:
    for text in texts:
        m = NOTE.search(text)
        if m:
            line = text[m.start():].splitlines()[0]
            return line.replace("\t", " ")[:120]
    return ""


def run(d: Path, task: str, kind: str, status: str, solve_s: str, test_s: str) -> None:
    reward = read(d / "verifier/reward.txt") or "NA"
    solve_exit = "-" if kind == "nofix" else (read(d / "agent/exit-code.txt") or "NA")
    test_exit = read(d / "verifier/exit-code.txt") or "NA"
    try:
        report = json.loads(read(d / "verifier/report.json"))
    except ValueError:
        report = {}

    def counts(key: str) -> list[str]:
        if not report:
            return ["NA"] * 3
        statuses = list((report.get(key) or {}).values())
        return [str(len(statuses)), str(sum(s in PASS for s in statuses)), str(statuses.count("NOT_FOUND"))]

    log = read(d / "verifier/test-stdout.txt")
    if not log:
        test_patch = "NA"
    elif REJECTED.search(log):
        test_patch = "rejected"
    elif GIT_APPLY_FAILED.search(log):
        test_patch = "fuzz"  # git apply refused it, patch --fuzz=5 applied it
    else:
        test_patch = "clean"

    if status == "OK" and reward == "NA":
        status = "NO_REWARD"
    oracle_log = read(d / "agent/oracle.txt") if solve_exit not in ("0", "-") else ""
    note = first_note(oracle_log, log)
    fields = [task, kind, status, reward, solve_exit, test_exit, *counts("fail_to_pass"), *counts("pass_to_pass"),
              test_patch, solve_s, test_s, note]
    print("\t".join(fields))


def tasks(out: Path, table_tsv: Path) -> None:
    lines = sorted(p.read_text().rstrip("\n") for p in out.glob("runs/*/*/run.tsv"))
    (out / "runs.tsv").write_text("\t".join(RUN_COLS) + "\n" + "".join(l + "\n" for l in lines if l))
    by_task: dict[str, dict[str, dict]] = defaultdict(dict)
    for line in lines:
        r = dict(zip(RUN_COLS, line.split("\t")))
        by_task[r["task"]][r["kind"]] = r

    rows = table_tsv.read_text().splitlines()
    header = rows[0].split("\t")
    table = [dict(zip(header, l.split("\t"))) for l in rows[1:]]

    out_rows, reasons, flagged = [], defaultdict(list), []
    for t in table:
        task = t["task"]
        if task not in by_task:
            continue
        k = by_task[task]
        fixes = [k[x] for x in ("fix1", "fix2", "fix3") if x in k]
        nofix = k.get("nofix")
        runs = fixes + ([nofix] if nofix else [])
        fix_passed = sum(r["reward"] == "1" for r in fixes)
        complete = len(fixes) == 3 and nofix is not None and all(r["status"] == "OK" for r in runs)
        keep = complete and fix_passed == 3 and nofix["reward"] == "0"

        flags = []
        for r in runs:
            if r["status"] != "OK":
                flags.append(f"{r['kind']}:{r['status']}")
        finished_fixes = [r for r in fixes if r["status"] == "OK"]
        if any(r["solve_exit"] != "0" for r in finished_fixes):
            flags.append("fix-did-not-apply")
        patches = {r["test_patch"] for r in runs} - {"clean", "NA"}
        flags += [f"test-patch-{p}" for p in sorted(patches)]
        if len(finished_fixes) == 3 and 0 < fix_passed < 3:
            flags.append("flaky-with-fix")
        if any(r["f2p_not_found"] not in ("0", "NA") for r in fixes):
            flags.append("f2p-tests-not-found-with-fix")
        if nofix and nofix["f2p"] not in ("0", "NA") and nofix["f2p_not_found"] == nofix["f2p"]:
            flags.append("nofix-f2p-tests-not-found")  # fails without the fix, but because its tests never ran
        if nofix and nofix["f2p_ok"] not in ("0", "NA"):
            flags.append(f"nofix-{nofix['f2p_ok']}-of-{nofix['f2p']}-f2p-pass")

        if not complete:
            reasons["incomplete (a run is missing or didn't finish)"].append(task)
        elif fix_passed < 3:
            reasons["fails with the official fix (fewer than 3 of 3)"].append(task)
        elif nofix["reward"] != "0":
            reasons["passes without any fix"].append(task)
        if flags:
            flagged.append((task, flags))

        times = [int(r["test_s"]) for r in fixes if r["status"] == "OK" and r["test_s"].isdigit()]
        out_rows.append({
            "task": task, "interface": t.get("interface", ""), "keep": "yes" if keep else "no",
            "fix_passed": f"{fix_passed}/{len(fixes)}", "nofix_reward": nofix["reward"] if nofix else "NA",
            "test_s_median": str(int(statistics.median(times))) if times else "NA", "flags": ",".join(flags),
        })

    with (out / "tasks.tsv").open("w") as f:
        f.write("\t".join(TASK_COLS) + "\n")
        for r in out_rows:
            f.write("\t".join(r[c] for c in TASK_COLS) + "\n")

    kept = [r for r in out_rows if r["keep"] == "yes"]
    print(f"tasks checked: {len(out_rows)} of {len(table)}")
    print(f"kept: {len(kept)}  (interface spec {sum(r['interface'] == 'spec' for r in kept)}, "
          f"acceptance criteria {sum(r['interface'] == 'criteria' for r in kept)}, "
          f"none {sum(r['interface'] == 'none' for r in kept)})")
    for reason, ts in reasons.items():
        print(f"not kept, {reason}: {len(ts)}")
        for t in ts:
            print(f"    {t}")
    retried = [line for line in lines if line.split("\t")[2].endswith(RETRIED)]
    if retried:
        print(f"runs a resubmit will retry (container failed, or a process was killed for lack of memory): {len(retried)}")
    if flagged:
        print("flags:")
        for t, fl in flagged:
            print(f"    {t}: {', '.join(fl)}")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(Path(sys.argv[2]), *sys.argv[3:8])
    elif sys.argv[1] == "tasks":
        tasks(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit(__doc__)
