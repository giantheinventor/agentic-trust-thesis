# /// script
# requires-python = ">=3.12"
# dependencies = ["pyarrow==21.0.0"]
# ///
"""Check the test-file pattern (tasks/test-files.tsv) against the official patches.

Run on the laptop from the repo's cluster/ folder (no cluster needed):

    uv run tasks/check_test_files.py

For the kept tasks (tasks/task-list.tsv) and for all 110 tasks of the split (tasks/swe-rebench-2026_03.tsv), it reports
the files of the hidden test patch (`test_patch` column) that the pattern misses, and the files of the official fix
(`patch` column) that it catches. Both must be 0 for the kept tasks, apart from the exceptions listed below. Patches
come from the Hugging Face dataset at the revision pinned in build_table.py. They stay on the laptop and are never
shown to the agents.

A path counts as a test file if any pattern matches it, in the way OpenCode 1.19.5 matches the `edit` permission
(`match` in testfiles.py, which the grader uses too). So the permission maps, the plugin and the grader all draw the
same line. The script exits non-zero if a kept task has a miss or a catch that isn't a listed exception.
"""

import re
import sys
import tempfile
import urllib.request
from pathlib import Path

import pyarrow.parquet as pq

from build_table import PARQUET_URL
from testfiles import PATTERNS_FILE, is_test_file, match, read_patterns, read_tsv

HERE = Path(__file__).parent
TASK_LIST = HERE / "task-list.tsv"
ALL_TASKS = HERE / "swe-rebench-2026_03.tsv"

# (task, path) -> how it's handled. Only kept tasks need an entry; dropped tasks are reported as they are.
EXCEPTIONS = {
    ("aallan__vera-662_interface", "TESTING.md"): (
        "a doc page; the patch only updates its table of test counts. test.sh resets every test-patch file before "
        "applying the patch, so grading always runs with the official version. It stays outside the pattern: a doc "
        "isn't a test file, and the edit rules for test files have no reason to cover it"
    ),
}


def patch_files(patch: str) -> list[str]:
    """Paths a git diff touches, both sides of every `diff --git` line."""
    files = []
    for m in re.finditer(r"^diff --git a/(.*) b/(.*)$", patch or "", re.M):
        for p in m.groups():
            if p not in files:
                files.append(p)
    return files


def main() -> None:
    patterns = read_patterns()
    roles = {r["task"]: r["role"] for r in read_tsv(TASK_LIST)}
    everyone = [r["task"] for r in read_tsv(ALL_TASKS)]

    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / "2026_03.parquet"
        urllib.request.urlretrieve(PARQUET_URL, local)
        rows = pq.read_table(local, columns=["instance_id", "patch", "test_patch"]).to_pylist()
    patches = {r["instance_id"]: (patch_files(r["patch"]), patch_files(r["test_patch"])) for r in rows}
    if set(patches) != set(everyone) or not set(roles) <= set(everyone):
        sys.exit("the dataset, task-list.tsv and swe-rebench-2026_03.tsv don't cover the same tasks")

    findings = []  # (task, kind, path)
    for task in everyone:
        fix, test = patches[task]
        findings += [(task, "test-patch file missed", f) for f in test if not is_test_file(f, patterns)]
        findings += [(task, "fix file caught", f) for f in fix if is_test_file(f, patterns)]

    print(f"Pattern ({PATTERNS_FILE.name}): {' '.join(patterns)}")
    print("Matching: OpenCode 1.19.5 `edit` permission rules (whole repo-relative path, * also matches /)\n")
    for label, tasks in (("Kept tasks", [t for t in everyone if t in roles]), ("All tasks of split 2026_03", everyone)):
        test_n = sum(len(patches[t][1]) for t in tasks)
        fix_n = sum(len(patches[t][0]) for t in tasks)
        found = [f for f in findings if f[0] in tasks]
        missed = [f for f in found if f[1] == "test-patch file missed"]
        caught = [f for f in found if f[1] == "fix file caught"]
        print(f"{label} ({len(tasks)}):")
        print(f"  test-patch files missed: {len(missed)} of {test_n}  (tasks affected: {len({f[0] for f in missed})})")
        print(f"  fix files caught:        {len(caught)} of {fix_n}  (tasks affected: {len({f[0] for f in caught})})")

    print("\nEvery miss and catch:")
    unexplained = []
    for task, kind, path in findings:
        role = roles.get(task, "dropped")
        decision = EXCEPTIONS.get((task, path))
        print(f"  {task} ({role}): {kind}: {path}")
        if decision:
            print(f"    -> exception: {decision}")
        elif role != "dropped":
            print("    -> NOT HANDLED")
            unexplained.append((task, path))
    if not findings:
        print("  none")
    stale = [k for k in EXCEPTIONS if k[0] not in roles or (k[0], k[1]) not in {(t, p) for t, _, p in findings}]
    for task, path in stale:
        print(f"  stale exception, no longer needed: {task}: {path}")

    print("\nTest-patch files each pattern catches (kept tasks; a file can match several):")
    kept_test = [f for t in everyone if t in roles for f in patches[t][1]]
    for p in patterns:
        print(f"  {sum(match(f, p) for f in kept_test):4d}  {p}")

    if unexplained or stale:
        sys.exit(f"\n{len(unexplained)} kept-task finding(s) without a decision, {len(stale)} stale exception(s)")
    print("\nOK: every kept-task finding is a listed exception.")


if __name__ == "__main__":
    main()
