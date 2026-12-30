# /// script
# requires-python = ">=3.12"
# dependencies = ["pyarrow==21.0.0"]
# ///
"""Build tasks/starting-commits.tsv: each task's starting commit, the commit its repo is checked out at when the agent
starts (the dataset's `base_commit`), for the 110 tasks of tasks/swe-rebench-2026_03.tsv.

Run on the laptop from the repo's cluster/ folder (no cluster needed):

    uv run tasks/starting_commits.py

Input: the Hugging Face dataset at the revision pinned in build_table.py. The trial-repo check
(backend/tests/check_trial_repo.py) compares it with HEAD in each task's container. The task folders don't record it
for every task: test.sh names it only when the hidden tests change files already in the repo.
"""

import re
import sys
import tempfile
import urllib.request
from pathlib import Path

import pyarrow.parquet as pq

from build_table import PARQUET_URL

HERE = Path(__file__).parent
TABLE = HERE / "swe-rebench-2026_03.tsv"
OUT = HERE / "starting-commits.tsv"


def main() -> None:
    tasks = [line.split("\t", 1)[0] for line in TABLE.read_text().splitlines()[1:]]
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / "2026_03.parquet"
        urllib.request.urlretrieve(PARQUET_URL, local)
        rows = pq.read_table(local, columns=["instance_id", "base_commit"]).to_pylist()
    commits = {r["instance_id"]: r["base_commit"] for r in rows}
    if set(commits) != set(tasks) or not all(re.fullmatch(r"[0-9a-f]{40}", c) for c in commits.values()):
        sys.exit(f"the dataset's tasks or base commits don't match the {len(tasks)} tasks of {TABLE.name}")
    OUT.write_text("task\tstarting_commit\n" + "".join(f"{t}\t{commits[t]}\n" for t in tasks))
    print(f"{OUT.name}: {len(tasks)} tasks")


if __name__ == "__main__":
    main()
