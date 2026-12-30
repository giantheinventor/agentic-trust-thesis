"""The parser's command: every trial below a folder, as tables.

    python -m parser FOLDER OUT_DIR

finds Harbor's trial folders below FOLDER, by the trial-folder module's rule (trial_folder/README.md, "Finding trial
folders"), and writes these tables to OUT_DIR, as tab-separated values:
- trials.tsv, one row per trial: TrialRow's columns (tokens.py), then Delegation's (handovers.py) and Activity's
  (activity.py);
- sessions.tsv, one row per OpenCode session: SessionRow (tokens.py);
- handovers.tsv, one row per handover: HandoverRow (handovers.py);
- steps.tsv, one row per model call: StepRow (steps.py);
- tool_calls.tsv, one row per tool call: ToolCallRow (tool_calls.py);
- compactions.tsv, one row per compaction: CompactionRow (compactions.py);
- columns.tsv, what every column of these tables means.
It prints each trial's tokens per agent from both sides, its manipulation check, what its logs lack and its handovers,
and each result.json it can't read, which may be a trial's. It exits 1 if any trial disagrees with the relay or doesn't
pass the manipulation check, or a result.json can't be read. parser/README.md has it for the trials copied to the
laptop.
"""

import csv
import sys
from pathlib import Path

from parser import activity, handovers, tokens
from parser.columns import meanings
from parser.tables import ROWS, read_tables
from trial_folder import RESULT, TrialFolder, find_trial_folders


def write_table(path: Path, columns: list[str], rows: list[dict]) -> None:
    """A table as tab-separated values, None as an empty cell. A cell with a tab, a line break or a quote is quoted
    (csv's rule), so texts come back whole when read with read_table. Half of a character, which has no UTF-8 form,
    is written as its escape (\\ud83d)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8", errors="backslashreplace") as f:
        out = csv.DictWriter(f, fieldnames=columns, delimiter="\t", lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def read_table(path: Path) -> list[dict[str, str]]:
    """A table's rows, every cell as text. csv's own limit of 131,072 characters per cell is lifted: a tool's output or
    a diff can be longer."""
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def explained() -> list[dict[str, str]]:
    """Every table's columns with their meanings: columns.tsv's rows."""
    return [{"table": table, "column": column, "meaning": meaning}
            for table, rows in ROWS.items() for row in rows for column, meaning in meanings(row).items()]  # fmt: skip


def report_unreadable(results: list[Path]) -> None:
    """Prints each result.json that find_trial_folders couldn't read, and why: if it is a trial's, the trial is left
    out."""
    for result in results:
        print(f"{result} can't be read ({TrialFolder(result.parent).broken(RESULT)}): if it is a trial's, the trial is "
              "left out")  # fmt: skip


def main(folder: Path, out: Path) -> None:
    folders, unreadable = find_trial_folders(folder)
    report_unreadable(unreadable)
    if not folders:
        sys.exit(f"no trial folder (a {RESULT} that names its trial) below {folder}")
    written: dict[str, list[dict]] = {table: [] for table in ROWS}
    disagree = unchecked = 0
    for f in folders:
        t = read_tables(f.path)  # read afresh: each trial's files are let go once its rows are made
        for table, rows in t.rows().items():
            written[table] += rows
        disagree += not t.trial.row.relay_agrees
        unchecked += t.delegation.manipulation_check is not True
        print(f"{f.path.relative_to(folder)}:")
        print("\n".join(tokens.summary(t.trial) + activity.summary(t.activity)
                        + handovers.summary(t.delegation, t.handovers)))  # fmt: skip
    for table, rows in written.items():
        write_table(out / f"{table}.tsv", [c for row in ROWS[table] for c in meanings(row)], rows)
    write_table(out / "columns.tsv", ["table", "column", "meaning"], explained())
    print(f"{len(folders)} trials: {disagree} disagree{'s' if disagree == 1 else ''} with the relay, {unchecked} "
          f"fail{'s' if unchecked == 1 else ''} the manipulation check; tables in {out}"
          + (f"; {len(unreadable)} {RESULT} that can't be read" if unreadable else ""))  # fmt: skip
    sys.exit(1 if disagree or unchecked or unreadable else 0)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python -m parser FOLDER OUT_DIR")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
