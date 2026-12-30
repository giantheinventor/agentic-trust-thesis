"""Every output of the analysis (ticket 27), listed and labelled.

run() computes every table from a study (and the calibration batch's two rounds, if given); write() writes each as
tab-separated values, columns.tsv with what every column means, outputs.tsv with what every file is, report.md with
every table under its label, and the cost–quality plot.
"""

from dataclasses import asdict, dataclass, field
from pathlib import Path

from analysis import compare, describe, noise, plot, secondary, trust, verdicts
from analysis.load import Study
from parser.__main__ import write_table
from parser.columns import meanings

P_COLUMNS = {"p", "p_holm", "p_wilcoxon", "p_wilcoxon_holm", "alpha"}
LONG = {"describe.tsv"}  # in report.md by name only: too long to read there


@dataclass
class Table:
    file: str
    label: str
    what: str
    row: type
    rows: list = field(default_factory=list)


@dataclass
class Results:
    inputs: list[str]
    tables: list[Table]
    svg: str
    notes: list[str]


def run(study: Study, inputs: list[str], calibration: tuple[Study, Study] | None = None) -> Results:
    tests = compare.nine_tests(study)
    checks = [compare.nine_tests(study, compare.WITHOUT_LIMITS, compare.without_limits(study)),
              compare.nine_tests(study, compare.WITHOUT_RETRIES, compare.without_retries(study))
              if study.attempts is not None else [],
              compare.nine_tests(study, compare.PROTOCOL_HELD, compare.protocol_held(study)),
              compare.repository_lines(study)]  # fmt: skip
    quality = compare.quality_rows(study, tests)
    shares = trust.share_comparisons(study)
    points = plot.point_rows(study)
    split = noise.split_rows(*calibration) if calibration else []
    notes = []
    if study.attempts is None:
        notes.append("No attempts.tsv was given: the check without retried tasks and the counts of retries and "
                     "interrupted attempts are missing.")  # fmt: skip
    if calibration is None:
        notes.append("No calibration batch was given: noise.tsv and noise-split.tsv are empty, and detectable.tsv has "
                     "the planning spreads only.")  # fmt: skip
    run_variants = ", ".join(v.upper() for v in study.variants)
    notes.append(f"Variants that ran: {run_variants}. The nine tests' family has the {len(tests)} whose two variants "
                 f"ran.")  # fmt: skip
    tables = [
        Table("predictions.tsv", "Verdicts", "One verdict per predicted part (analysis-plan.md, \"Predictions\"), with "
              "the noise label and, for frontier context processed, the quality label", verdicts.PredictionRow,
              verdicts.predictions(study, tests, quality, shares)),
        Table("tests.tsv", "The nine tests and their checks", "Frontier context processed in the five comparisons and "
              "subagent context processed in the four after P0 vs B: the geometric-mean ratio with its paired "
              "bootstrap interval, the sign-flip p value and Holm's correction, Wilcoxon's as the robustness check; "
              "then the same without tasks with a time-out or cap hit, without retried tasks, in the side analysis "
              "(protocol held), and with the repository-level bootstrap", compare.RatioRow,
              tests + [r for c in checks for r in c]),
        Table("quality.tsv", "The quality rule", "The paired difference in solved tasks, with its interval, its "
              "label and the noise label, for the five comparisons and each P variant against B, over all tasks and "
              "over each subgroup reported apart; frontier context processed beside it",
              compare.QualityRow, quality),
        Table("trust.tsv", "Trust: the four cells", "Per variant, the first correct return's cell and the wrong last "
              "return's cell, counted; under-reliance and over-reliance with intervals", trust.CellRow,
              trust.cell_rows(study)),
        Table("shares.tsv", "Trust and related shares", "Per variant, each share with its interval from resampling "
              "tasks (the shares' meanings are in report.md)", trust.ShareRow, trust.share_rows(study)),
        Table("share-comparisons.tsv", "Shares compared", "Each share's difference between the two variants of each "
              "comparison, over all trials and over the tasks where both had a value", trust.ShareComparison, shares),
        Table("after-correct-return.tsv", "After the first correct return", "Frontier context processed after the "
              "first correct return, by its cell: what checking and keeping it, or changing it, took",
              trust.AfterCorrectRow, trust.after_correct_rows(study)),
        Table("contracts.tsv", "Contract tests", "P3 and P4: validity as a range, from the trial's own correct code or "
              "the official fix and from the official fix alone, for all tasks and for the tasks that define names or "
              "acceptance criteria; weak and strict contracts", trust.ContractRow, trust.contract_rows(study)),
        Table("ratios.tsv", "Secondary measures", "Compute cost, setup, the ratio of totals, frontier context per "
              "resolved task, and the handover measures averaged per task, for the five comparisons and each P "
              "variant against B", compare.RatioRow, secondary.ratios(study)),
        Table("break-even.tsv", "The break-even ratio", "Per P variant against B, with its interval",
              secondary.BreakEvenRow, secondary.break_even(study)),
        Table("solved-in-both.tsv", "Solved in both variants", "Conditioned on outcome: the 2×2 outcome table and the "
              "ratios over the tasks both variants solved", secondary.BothRow, secondary.solved_in_both(study)),
        Table("subgroups.tsv", "Subgroups", "The nine tests' measures by interface, in three groups and in two "
              "(reported apart), and by whether the "
              "task is newer than Qwen's release (contamination), as intervals; their solved tasks are in quality.tsv",
              compare.RatioRow,
              secondary.subgroup_rows(study)),
        Table("counts.tsv", "Counts per variant", "Trials, unrunnable ones, stop reasons, collection errors, retries "
              "and interrupted attempts, tasks without subagent context, trials without an implement handover",
              describe.CountRow, describe.count_rows(study)),
        Table("describe.tsv", "Every measure per variant", "Every number and flag of the measures' trials.tsv, per "
              "variant: known values, mean with its interval, median", describe.DescribeRow,
              describe.describe_rows(study)),
        Table("noise.tsv", "Run-to-run drift", "The calibration batch: each variant's second round over its first, "
              "the spread of the drift, and how often the outcome flips", noise.DriftRow,
              noise.drift_rows(*calibration) if calibration else []),
        Table("noise-split.tsv", "Run noise and the effect differing between tasks", "The calibration batch: each "
              "comparison's spread over tasks, split into run-to-run noise and the effect differing from task to task",
              noise.SplitRow, split),
        Table("detectable.tsv", "Detectable effects", "The smallest decrease and increase a test finds with 80 % "
              "power, for the plan's planning spreads and each comparison's spread in the calibration batch",
              noise.DetectableRow, noise.detectable_rows(study, split)),
        Table("cost-quality.tsv", "The cost–quality plot's points", "Per variant: compute cost per task and the "
              "share of tasks solved, each with its interval (the table view of cost-quality.svg)", plot.PointRow,
              points),
    ]  # fmt: skip
    return Results(inputs, tables, plot.svg(points), notes)


def cell(column: str, value) -> str:
    """A value as report.md shows it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        if column in P_COLUMNS:
            return f"{value:.4f}"
        if column == "difference_points":
            return f"{value:.1f}"
        return f"{value:,.0f}" if abs(value) >= 1000 else f"{value:.3g}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value).replace("|", "\\|").replace("\n", " ")


def markdown(table: Table) -> list[str]:
    columns = list(meanings(table.row))
    if not table.rows:
        return ["(no rows)"]
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(cell(c, getattr(r, c)) for c in columns) + " |" for r in table.rows]
    return lines


def write(out: Path, results: Results) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for t in results.tables:
        write_table(out / t.file, list(meanings(t.row)), [asdict(r) for r in t.rows])
    explained = [{"file": t.file, "column": c, "meaning": m} for t in results.tables
                 for c, m in meanings(t.row).items()]  # fmt: skip
    write_table(out / "columns.tsv", ["file", "column", "meaning"], explained)
    (out / "cost-quality.svg").write_text(results.svg)
    listed = [{"file": t.file, "label": t.label, "what": t.what, "rows": len(t.rows)} for t in results.tables] + [
        {"file": "cost-quality.svg", "label": "The cost–quality plot", "what": "One point per variant: compute cost "
         "per task against tasks solved, with 95 % intervals", "rows": None},
        {"file": "columns.tsv", "label": "Columns", "what": "What every column of every table means", "rows": None},
        {"file": "report.md", "label": "Report", "what": "Every table above under its label", "rows": None},
        {"file": "outputs.tsv", "label": "Outputs", "what": "This list", "rows": None},
    ]  # fmt: skip
    write_table(out / "outputs.tsv", ["file", "label", "what", "rows"], listed)
    lines = ["# Analysis", "", "Written by `python -m analysis` (ticket 27) from:", ""]
    lines += [f"- `{i}`" for i in results.inputs] + [""] + [f"- {n}" for n in results.notes] + [""]
    lines += ["Every file, with its label (`outputs.tsv`):", ""]
    lines += [f"- **{x['label']}:** `{x['file']}`. {x['what']}." for x in listed] + [""]
    for t in results.tables:
        lines += [f"## {t.label}", "", f"`{t.file}`: {t.what}.", ""]
        if t.file == "shares.tsv":
            lines += [f"- **{k}:** {share.meaning}" for k, share in trust.SHARES.items()]
            lines += [f"- **{trust.ACCEPTANCE_RATE}:** {trust.ACCEPTANCE_MEANING}", ""]
        lines += ([f"{len(t.rows)} rows; read the file."] if t.file in LONG else markdown(t)) + [""]
    lines += ["## The cost–quality plot", "", "![Compute cost and tasks solved, per variant](cost-quality.svg)", ""]
    (out / "report.md").write_text("\n".join(lines))
