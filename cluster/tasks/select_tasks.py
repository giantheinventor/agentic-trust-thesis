# /// script
# requires-python = ">=3.12"
# dependencies = ["pyarrow==21.0.0"]
# ///
"""Build tasks/task-list.tsv: the 5 pilot and the main tasks, drawn from the tasks the oracle check kept.

Run on the laptop from the repo's cluster/ folder (no cluster needed):

    uv run tasks/select_tasks.py

Inputs: tasks/swe-rebench-2026_03.tsv, the oracle check's tasks.tsv (copied to context/evidence/oracle/), and the
official fixes from the Hugging Face dataset at the revision pinned in build_table.py. That `patch` column is exactly
what each task's solution/solve.sh applies.

The draw (context/decisions.md, "Task selection"): the kept tasks are put in a fixed random order, the first 5 are
the pilot and the rest are the main tasks (100 at most). The order sorts tasks by sha256("<SEED>:<task>"), so it
doesn't depend on any library's random number generator and anyone can recompute it. A main task listed in
tasks/model-tags.tsv is `dropped` instead (ticket 14, your choice on 2026-11-30): its text or official fix holds the
<think> or tool-call tags the models use as switches, which they can't write as text. The pilot keeps its 5.

Fix size is a stand-in for difficulty. It's reported twice: for all files the official fix changes, and for source
files only, leaving out docs and changelogs (see is_doc). Lines changed = lines added + lines removed.
"""

import hashlib
import re
import statistics
import sys
import tempfile
import urllib.request
from pathlib import Path

import pyarrow.parquet as pq

from build_table import PARQUET_URL

SEED = "agentic-trust-2026-11-20"
PILOT = 5
MAIN_MAX = 100

HERE = Path(__file__).parent
TABLE = HERE / "swe-rebench-2026_03.tsv"
ORACLE = HERE.parents[1] / "context/evidence/oracle/tasks.tsv"
TAGGED = HERE / "model-tags.tsv"
OUT = HERE / "task-list.tsv"
COLS = ["task", "role", "interface", "fix_files", "fix_lines", "src_files", "src_lines", "oracle_test_s"]

DOC_DIRS = {"doc", "docs", "documentation", "changelog", "changelog.d", "changes", "news", "newsfragments"}
DOC_EXTS = {".md", ".rst", ".adoc"}
DOC_NAMES = re.compile(r"^(changelog|changes|history|news|release[-_]?notes|whatsnew)\b", re.I)


def is_doc(path: str) -> bool:
    """Docs or changelog: in a docs or changelog folder, a Markdown/reST/AsciiDoc file, or a CHANGELOG-like name."""
    *dirs, name = path.lower().split("/")
    return any(d in DOC_DIRS for d in dirs) or Path(name).suffix in DOC_EXTS or bool(DOC_NAMES.match(name))


def changed_lines(patch: str) -> dict[str, int]:
    """Lines added + removed per file of a git diff. A binary file counts with 0 lines."""
    files: dict[str, int] = {}
    path, in_hunk = None, False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            path = re.match(r"diff --git a/.* b/(.*)$", line).group(1)
            files[path], in_hunk = 0, False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line[:1] in ("+", "-"):
            files[path] += 1
    return files


def rank(task: str) -> str:
    return hashlib.sha256(f"{SEED}:{task}".encode()).hexdigest()


def read_tsv(path: Path) -> list[dict[str, str]]:
    header, *rows = path.read_text().splitlines()
    return [dict(zip(header.split("\t"), r.split("\t"))) for r in rows]


def roles(kept: list[str], tagged: set[str]) -> dict[str, str]:
    """Each kept task's role, in the fixed order: the first PILOT are the pilot, whatever their text; after that a
    tagged task is dropped, and the rest are main up to MAIN_MAX, then spare."""
    out, main = {}, 0
    for i, task in enumerate(kept):
        if i < PILOT:
            out[task] = "pilot"
        elif task in tagged:
            out[task] = "dropped"
        else:
            out[task] = "main" if main < MAIN_MAX else "spare"
            main += 1
    return out


def main() -> None:
    table = {r["task"]: r for r in read_tsv(TABLE)}
    oracle = {r["task"]: r for r in read_tsv(ORACLE)}
    if set(oracle) != set(table):
        sys.exit(f"{ORACLE} doesn't cover exactly the {len(table)} tasks of {TABLE.name}")
    kept = sorted((t for t, r in oracle.items() if r["keep"] == "yes"), key=rank)
    role = roles(kept, {r["task"] for r in read_tsv(TAGGED)})

    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / "2026_03.parquet"
        urllib.request.urlretrieve(PARQUET_URL, local)
        patches = {r["instance_id"]: r["patch"] for r in pq.read_table(local, columns=["instance_id", "patch"]).to_pylist()}

    rows = []
    for task in kept:
        files = changed_lines(patches[task])
        src = {f: n for f, n in files.items() if not is_doc(f)}
        rows.append({
            "task": task,
            "role": role[task],
            "interface": table[task]["interface"],
            "fix_files": str(len(files)), "fix_lines": str(sum(files.values())),
            "src_files": str(len(src)), "src_lines": str(sum(src.values())),
            "oracle_test_s": oracle[task]["test_s_median"],
        })

    with OUT.open("w") as f:
        f.write("\t".join(COLS) + "\n")
        for r in rows:
            f.write("\t".join(r[c] for c in COLS) + "\n")

    print(f"kept by the oracle check: {len(kept)} of {len(table)}; written to {OUT}")
    for kind in ("pilot", "main", "spare", "dropped"):
        rs = [r for r in rows if r["role"] == kind]
        if not rs:
            continue
        kinds = {k: sum(r["interface"] == k for r in rs) for k in ("spec", "criteria", "none")}
        print(f"{kind}: {len(rs)} tasks  (interface spec {kinds['spec']}, acceptance criteria {kinds['criteria']}, "
              f"none {kinds['none']})  median fix: {statistics.median(int(r['fix_lines']) for r in rs)} lines in "
              f"{statistics.median(int(r['fix_files']) for r in rs)} files, source only "
              f"{statistics.median(int(r['src_lines']) for r in rs)} lines in "
              f"{statistics.median(int(r['src_files']) for r in rs)} files")
    print("pilot tasks:", ", ".join(r["task"] for r in rows if r["role"] == "pilot"))


if __name__ == "__main__":
    main()
