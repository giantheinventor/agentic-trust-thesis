"""The measures' command: every trial below a folder, measured (ticket 26).

    python -m measures FOLDER OUT_DIR [--regrade DIR …] [--glm-tokenizer FILE] [--qwen-tokenizer FILE]

finds Harbor's trial folders below FOLDER (as the parser does), and writes to OUT_DIR, as tab-separated values:
trials.tsv, returns.tsv, handovers.tsv, variants.tsv (measures/tables.py) and columns.tsv, what every column means.
--regrade is a grader's output folder (regrade/README.md), given once for each grading of some of these trials; a
trial without one has ungraded implement returns. The tokenizer files are each model's tokenizer.json from the cluster's model snapshots: without GLM's, brief
and return lengths and the frontier agent's fixed overhead stay empty; without Qwen's, the subagents' fixed overhead.
It prints a few lines per trial. measures/README.md has the commands for the laptop.
"""

import argparse
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from tokenizers import Tokenizer

from measures.load import load_trial
from measures.measure import Measured, measure
from measures.tables import ROWS, columns_of, trial_row, variant_rows
from parser.__main__ import report_unreadable, write_table
from parser.columns import meanings
from trial_folder import find_trial_folders


def counter(path: Path | None) -> Callable[[str], int] | None:
    """A text's length in a model's tokens, by its tokenizer.json; None without one."""
    if path is None:
        return None
    tokenizer = Tokenizer.from_file(str(path))
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False).ids)


def count(n: int | None) -> str:
    """A count for the summary; ? if it isn't known (a trial without opencode.db)."""
    return "?" if n is None else f"{n:,}"


def summary(m: Measured) -> list[str]:
    o, c, d, r = m.outcome, m.context, m.delegation, m.reliance
    pflop = None if c.compute_pflop is None else round(c.compute_pflop, 1)
    cells = ", ".join(f"{x.handover}: {x.cell or '?'}{'' if not x.hidden else f' ({x.hidden})'}" for x in m.returns)
    lines = [f"{o.trial}: {o.variant or '?'}, {o.stop_reason or 'stop reason ?'}, resolved {o.resolved}",
             f"    tokens frontier {count(c.frontier_total)}, subagent {count(c.subagent_total)}; computed "
             f"{c.frontier_computed} and {c.subagent_computed}, {pflop} PFLOP; "
             f"gaps over 5 min {c.handover_gaps_over_5min + c.own_gaps_over_5min} of {c.gaps}",
             f"    subagent share {d.subagent_share if d.subagent_share is None else round(d.subagent_share, 2)}, "
             f"shell-write violations {d.shell_write_violations}; returns {r.returns}"
             + (f": {cells}" if cells else "")]  # fmt: skip
    if o.flags:
        lines.append(f"    flags: {o.flags}")
    return lines


def main(folder: Path, out: Path, gradings: list[Path], glm: Path | None, qwen: Path | None) -> None:
    folders, unreadable = find_trial_folders(folder)
    report_unreadable(unreadable)
    if not folders:
        sys.exit(f"no trial folder below {folder}")
    glm_count, qwen_count = counter(glm), counter(qwen)
    measured = []
    for f in folders:
        m = measure(load_trial(f.path, gradings), glm_count, qwen_count)  # read afresh, as the parser's command
        measured.append(m)
        print("\n".join(summary(m)))
    tables = {
        "trials": [trial_row(m) for m in measured],
        "returns": [asdict(r) for m in measured for r in m.returns],
        "handovers": [asdict(h) for m in measured for h in m.handovers],
        "variants": [asdict(v) for v in variant_rows(measured)],
    }
    for table, rows in tables.items():
        write_table(out / f"{table}.tsv", columns_of(table), rows)
    explained = [{"table": table, "column": column, "meaning": meaning} for table, rows in ROWS.items()
                 for row in rows for column, meaning in meanings(row).items()]  # fmt: skip
    write_table(out / "columns.tsv", ["table", "column", "meaning"], explained)
    print(f"{len(measured)} trials measured; tables in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m measures", description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--regrade", type=Path, action="append", default=[])
    parser.add_argument("--glm-tokenizer", type=Path)
    parser.add_argument("--qwen-tokenizer", type=Path)
    a = parser.parse_args()
    main(a.folder, a.out, a.regrade, a.glm_tokenizer, a.qwen_tokenizer)
