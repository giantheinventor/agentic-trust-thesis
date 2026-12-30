"""Every output of the analysis (tickets 27 and main-runs/02), listed and labelled.

run() computes every table from a study of one or more repetitions (and the calibration batch's two rounds, if given);
write() writes each as tab-separated values, columns.tsv with what every column means, outputs.tsv with what every file
is, report.md with every table under its label, and the figures: the cost–quality plot and the thesis's five (tickets
main-runs/03 and 05).
"""

from dataclasses import asdict, dataclass, field
from pathlib import Path

from analysis import (
    compare,
    correctness,
    describe,
    figures,
    noise,
    overview,
    plot,
    reactions,
    secondary,
    trust,
    verdicts,
)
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
    notes: list[str] = field(default_factory=list)  # what report.md says above its rows, a line each


@dataclass
class Figure:
    file: str
    label: str
    what: str
    svg: str


@dataclass
class Results:
    inputs: list[str]
    tables: list[Table]
    figures: list[Figure]
    notes: list[str]


def run(study: Study, inputs: list[str], calibration: tuple[Study, Study] | None = None) -> Results:
    tests = compare.nine_tests(study)
    checks = [compare.nine_tests(study, check, keep) for check, keep in compare.checks(study)]
    checks.append(compare.repository_lines(study))
    quality = compare.quality_rows(study, tests)
    shares = trust.share_comparisons(study)
    ratios = secondary.ratios(study)
    points = plot.point_rows(study)
    levels = overview.levels(study)
    comparisons = figures.comparison_rows(tests, quality)
    token_means = figures.token_mean_rows(study)
    described = describe.describe_rows(study)
    work_shares = figures.work_share_rows(described)
    cells, by_b, costs = trust.cell_rows(study), reactions.over_reliance_by_b(study), reactions.cost_of_changing(study)
    reliance = figures.reliance_rows(cells, by_b)
    split = noise.split_rows(*calibration) if calibration else []
    names = study.repetitions
    notes = [f"Repetitions: {len(names)} ({', '.join(names)}). A task's value in a variant is the average of its "
             f"trials over them; repetitions.tsv says how many each task has."]  # fmt: skip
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
              "the noise label and, for frontier context processed, the quality label and the ratio per solved task",
              verdicts.PredictionRow, verdicts.predictions(study, tests, quality, shares, ratios)),
        Table("tests.tsv", "The nine tests and their checks", "Frontier context processed in the five comparisons and "
              "subagent context processed in the four after P0 vs B: the geometric-mean ratio with its paired "
              "bootstrap interval, the sign-flip p value and Holm's correction, Wilcoxon's as the robustness check; "
              "then the same without the trials with a time-out or cap hit, without retried trials, in the side "
              "analysis (protocol held), and with the repository-level bootstrap. A task leaves a check only if a "
              "variant has no trial of it left (repetitions.tsv counts the trials)", compare.RatioRow,
              tests + [r for c in checks for r in c]),
        Table("quality.tsv", "The quality rule", "The paired difference in solved tasks, with its interval, its "
              "label and the noise label, for the five comparisons and each P variant against B, over all tasks and "
              "over each subgroup reported apart; frontier context processed beside it",
              compare.QualityRow, quality),
        Table("overview.tsv", "Resolution rate and token levels per variant", "Per variant, the share of its trials "
              "over all repetitions that resolved their task, and each agent's level of tokens: the geometric mean "
              "over the tasks of each task's value, itself the geometric mean of its trials, as the comparisons take "
              "it, so that two variants' levels divide to their comparison's estimate (the table view of the thesis's "
              "Table 5.1); the two agents are never added together", overview.OverviewRow,
              overview.overview_rows(study, levels), notes=overview.comparison_notes(levels)),
        Table("comparisons.tsv", "The comparisons figure's points", "Each comparison's estimate and 95 % interval in "
              "the three panels of comparisons.svg: the main agent's and the subagents' token ratios (tests.tsv, and "
              "quality.tsv's frontier columns against B) and the difference in resolved tasks (quality.tsv, all "
              "tasks); the nine tests say clear or no clear (the table view of comparisons.svg)",
              figures.ComparisonPoint, comparisons),
        Table("trust.tsv", "Trust: the four cells", "Per variant, the first correct return's cell and the wrong last "
              "return's cell, counted over the trials of all repetitions; under-reliance and over-reliance with "
              "intervals from resampling tasks", trust.CellRow, cells),
        Table("shares.tsv", "Trust and related shares", "Per variant, each share over the trials of all repetitions, "
              "with its interval from resampling tasks (the shares' meanings are in report.md)", trust.ShareRow,
              trust.share_rows(study),
              notes=[*(f"**{k}:** {share.meaning}" for k, share in trust.SHARES.items()),
                     f"**{trust.ACCEPTANCE_RATE}:** {trust.ACCEPTANCE_MEANING}"]),
        Table("share-comparisons.tsv", "Shares compared", "Each share's difference between the two variants of each "
              "comparison: pooled over the trials of all repetitions, and as each task's share over the tasks where "
              "both had a value", trust.ShareComparison, shares),
        Table("after-correct-return.tsv", "After the first correct return", "Frontier context processed after the "
              "first correct return, by its cell, over the trials of all repetitions: what checking and keeping it, or "
              "changing it, took",
              trust.AfterCorrectRow, trust.after_correct_rows(study)),
        Table("reactions.tsv", "Reactions to returns", "Per P variant and all together, over the trials of all "
              "repetitions: first briefs that only unlocked the editing tools, returns kept without a check, the "
              "changes behind under-reliance, and what came of a changed or kept wrong last return",
              reactions.ReactionRow, reactions.reaction_rows(study)),
        Table("changed-by-correctness.tsv", "Changed returns by correctness", "Per P variant and all together, over "
              "the trials of all repetitions: how many first correct returns and wrong last returns weren't kept (the "
              "main agent changed lines of them or sent them back), and of how many it changed at least half of the "
              "lines itself; and the wrong returns' share minus the correct ones', with its interval from resampling "
              "tasks", correctness.ChangedRow, correctness.changed_rows(study), notes=[correctness.ADDED]),
        Table("changed-within-task.tsv", "Changed returns by correctness, within a task", "All P variants together: "
              "the same difference over the tasks that have both kinds of return in a variant, each task weighing the "
              "same, with its interval; and how many of those tasks have a single wrong return, and what they "
              "contribute to it", correctness.WithinTaskRow, correctness.within_task_rows(study),
              notes=[correctness.ADDED]),
        Table("over-reliance-by-b.tsv", "Over-reliance by how often B resolved the task", "Per P variant, "
              "over-reliance on the tasks B resolved in at least half its trials over all repetitions, on the others, "
              "and on those B never resolved", reactions.OverRelianceRow, by_b),
        Table("reliance.tsv", "The reliance figure's points", "Per P variant, under-reliance and over-reliance "
              "(trust.tsv) and over-reliance on the tasks B resolved in at least half its trials "
              "(over-reliance-by-b.tsv), each with its cases over the trials that could have it and its interval "
              "(the table view of reliance.svg)", figures.ReliancePoint, reliance),
        Table("cost-of-changing.tsv", "What changing a return costs", "Per P variant, within a task: the main agent's "
              "tokens after the return in the trials that changed it over those that kept it, for the first correct "
              "return and the wrong last return; and the medians over all trials (the table view of "
              "cost-of-changing.svg)", reactions.CostRow, costs),
        Table("contracts.tsv", "Contract tests", "P3 and P4, over the trials of all repetitions: validity as a range, "
              "from the trial's own correct code or the official fix and from the official fix alone, for all tasks "
              "and for the tasks that define names or acceptance criteria; weak and strict contracts",
              trust.ContractRow, trust.contract_rows(study)),
        Table("contract-changes.tsv", "Contract tests the implementer changed", "P3 and P4, over the trials of all "
              "repetitions: the trials whose implement handovers changed a contract file, the tests they removed or "
              "altered, whether those were back by the end, and the git commands the implementer ran",
              trust.ContractChangeRow, trust.contract_change_rows(study)),
        Table("ratios.tsv", "Secondary measures", "Compute cost, setup, the ratio of totals, frontier context per "
              "resolved task, and the handover measures averaged per task, for the five comparisons and each P "
              "variant against B", compare.RatioRow, ratios),
        Table("token-types.tsv", "Token types", "Each agent's cached input, uncached input, output and reasoning, "
              "and the last three together, compared task by task like the totals, for the five comparisons and each P "
              "variant against B; and each type's share of a variant's tokens", secondary.TokenTypeRow,
              secondary.token_types(study)),
        Table("token-means.tsv", "Mean tokens per trial, by kind", "Per variant and agent, over the trials of all "
              "repetitions: the mean cached input, uncached input, output and reasoning, the new tokens and all "
              "together (the table view of token-means.svg); the two agents are never added together",
              figures.TokenMeanRow, token_means),
        Table("work-shares.tsv", "The main agent's tokens by type of work", "Per variant, each type of work's mean "
              "tokens per trial over the mean of the main agent's tokens, from describe.tsv (the table view of "
              "work-shares.svg)", figures.WorkShareRow, work_shares),
        Table("setup-share.tsv", "The setup's share", "Per P variant, over the trials of all repetitions: the mean "
              "setup tokens over the mean of the main agent's tokens", secondary.SetupShareRow,
              secondary.setup_share_rows(study)),
        Table("break-even.tsv", "The break-even ratio", "Per P variant against B, with its interval",
              secondary.BreakEvenRow, secondary.break_even(study)),
        Table("solved-in-both.tsv", "Solved in both variants", "Conditioned on outcome: the 2×2 outcome table and the "
              "ratios over the trials that solved their task, each task weighted by how often both variants solved it",
              secondary.BothRow, secondary.solved_in_both(study)),
        Table("subgroups.tsv", "Subgroups", "The nine tests' measures by interface, in three groups and in two "
              "(reported apart), and by whether the "
              "task is newer than Qwen's release (contamination), as intervals; their solved tasks are in quality.tsv",
              compare.RatioRow,
              secondary.subgroup_rows(study)),
        Table("repetitions.tsv", "Trials behind the results", "Per variant, for the main results and each check: the "
              "trials used, those the check takes out, and how many trials each task has", describe.RepetitionRow,
              describe.repetition_rows(study)),
        Table("counts.tsv", "Counts per variant", "Over the trials of all repetitions: unrunnable ones, stop reasons, "
              "collection errors, retries and interrupted attempts, trials without subagent context or without an "
              "implement handover",
              describe.CountRow, describe.count_rows(study)),
        Table("describe.tsv", "Every measure per variant", "Every number and flag of the measures' trials.tsv, per "
              "variant, over the trials of all repetitions: known values, mean with its interval, median",
              describe.DescribeRow, described),
        Table("noise.tsv", "Run-to-run drift", "The calibration batch: each variant's second round over its first, "
              "the spread of the drift, and how often the outcome flips", noise.DriftRow,
              noise.drift_rows(*calibration) if calibration else []),
        Table("noise-split.tsv", "Run noise and the effect differing between tasks", "The calibration batch: each "
              "comparison's spread over tasks, split into run-to-run noise and the effect differing from task to task",
              noise.SplitRow, split),
        Table("detectable.tsv", "Detectable effects", "The smallest decrease and increase a test finds with 80 % "
              "power, for the plan's planning spreads and each comparison's spread in the calibration batch, for one "
              "repetition and for the number used",
              noise.DetectableRow, noise.detectable_rows(study, split)),
        Table("cost-quality.tsv", "The cost–quality plot's points", "Per variant, from its tasks' averages: compute "
              "cost per task and the share solved, each with its interval (the table view of cost-quality.svg)",
              plot.PointRow, points),
    ]  # fmt: skip
    pictures = [
        Figure("comparisons.svg", "The comparisons figure", "Every comparison as a dot with its 95 % interval: the "
               "main agent's and the subagents' token ratios and the difference in resolved tasks, the nine tests "
               "marked clear or no clear", figures.comparisons_svg(comparisons)),
        Figure("token-means.svg", "The token kinds figure", "Each variant's mean tokens per trial, split into "
               "cached input, uncached input, output and reasoning, the main agent's (M) and the subagents' (S) bars "
               "side by side; a second panel excludes cached input", figures.token_means_svg(token_means)),
        Figure("work-shares.svg", "The types of work figure", "One bar per variant: the main agent's tokens split by "
               "type of work, each type's share printed where it fits", figures.work_shares_svg(work_shares)),
        Figure("reliance.svg", "The reliance figure", "Per P variant, under-reliance, over-reliance, and "
               "over-reliance on the tasks B resolved in at least half its trials, as dots with their 95 % intervals; "
               "each one's share and cases over trials beside it", figures.reliance_svg(reliance)),
        Figure("cost-of-changing.svg", "The cost of changing figure", "Per P variant, within a task, the main "
               "agent's tokens after a changed return over a kept one, for the first correct return and the wrong "
               "last return, with 95 % intervals on a log scale; the ratio and the tasks with both beside it",
               figures.cost_of_changing_svg(costs)),
        Figure("cost-quality.svg", "The cost–quality plot", "One point per variant: compute cost per task against "
               "tasks solved, with 95 % intervals", plot.svg(points)),
    ]  # fmt: skip
    return Results(inputs, tables, pictures, notes)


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
    for f in results.figures:
        (out / f.file).write_text(f.svg)
    listed = [{"file": t.file, "label": t.label, "what": t.what, "rows": len(t.rows)} for t in results.tables] + [
        {"file": f.file, "label": f.label, "what": f.what, "rows": None} for f in results.figures] + [
        {"file": "columns.tsv", "label": "Columns", "what": "What every column of every table means", "rows": None},
        {"file": "report.md", "label": "Report", "what": "Every table above under its label", "rows": None},
        {"file": "outputs.tsv", "label": "Outputs", "what": "This list", "rows": None},
    ]  # fmt: skip
    write_table(out / "outputs.tsv", ["file", "label", "what", "rows"], listed)
    lines = ["# Analysis", "", "Written by `python -m analysis` (tickets 27 and main-runs/02) from:", ""]
    lines += [f"- `{i}`" for i in results.inputs] + [""] + [f"- {n}" for n in results.notes] + [""]
    lines += ["Every file, with its label (`outputs.tsv`):", ""]
    lines += [f"- **{x['label']}:** `{x['file']}`. {x['what']}." for x in listed] + [""]
    for t in results.tables:
        lines += [f"## {t.label}", "", f"`{t.file}`: {t.what}.", ""]
        if t.notes:
            lines += [f"- {n}" for n in t.notes] + [""]
        lines += ([f"{len(t.rows)} rows; read the file."] if t.file in LONG else markdown(t)) + [""]
    for f in results.figures:
        lines += [f"## {f.label}", "", f"![{f.what}]({f.file})", ""]
    (out / "report.md").write_text("\n".join(lines))
