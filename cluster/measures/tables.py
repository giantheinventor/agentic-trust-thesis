"""The measures as tables (ticket 26), which the analysis pipeline reads (ticket 27):
- trials.tsv: one row per trial, Outcome's columns, then Context's, HandoverTotals', Delegation's, Compliance's,
  Reliance's, WorkTypes' and ContractTests';
- returns.tsv: one row per implement return (ReturnRow);
- handovers.tsv: one row per `task` call of the frontier agent (HandoverMeasures);
- variants.tsv: one row per variant (VariantRow), the sums decisions.md asks per variant and the break-even ratio;
- columns.tsv: what every column means.
"""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from typing import Annotated

from bundle.variant_configs import BASELINE_VARIANT
from measures.contract_tests import ContractTests
from measures.cost import Context
from measures.delegation import Compliance, Delegation
from measures.handovers import REFUSAL_COLUMNS, HandoverMeasures, HandoverTotals
from measures.measure import Measured, Outcome
from measures.returns import ACCEPTED, CHECKED_CHANGED, CHECKED_KEPT, OVERRODE, Reliance, ReturnRow
from measures.work import WorkTypes
from parser.columns import meanings

CELL_NAMES = {ACCEPTED: "accepted", OVERRODE: "overrode_unchecked", CHECKED_KEPT: "checked_and_kept",
              CHECKED_CHANGED: "checked_and_changed"}  # fmt: skip


@dataclass
class VariantRow:
    """One variant, over its trials."""

    variant: Annotated[str, "the variant"]
    trials: Annotated[int, "its trials"]
    resolved: Annotated[int, "of those, resolved"]
    collection_errors: Annotated[int, "of those, whose code kept the hidden tests from being collected (ticket 32)"]
    gaps: Annotated[int, "gaps between two consecutive frontier requests whose times are known"]
    gaps_unknown: Annotated[int, "gaps left out: a time isn't known"]
    handover_gaps: Annotated[int, "of the known gaps, those with a handover"]
    handover_gaps_over_5min: Annotated[int, "of those, longer than 5 minutes"]
    handover_gaps_over_1h: Annotated[int, "of those, longer than 1 hour"]
    handover_gap_share_over_5min: Annotated[float | None, "handover_gaps_over_5min / handover_gaps"]
    handover_gap_share_over_1h: Annotated[float | None, "handover_gaps_over_1h / handover_gaps"]
    own_gaps: Annotated[int, "of the known gaps, those with only the agent's own work"]
    own_gaps_over_5min: Annotated[int, "of those, longer than 5 minutes"]
    own_gaps_over_1h: Annotated[int, "of those, longer than 1 hour"]
    own_gap_share_over_5min: Annotated[float | None, "own_gaps_over_5min / own_gaps"]
    own_gap_share_over_1h: Annotated[float | None, "own_gaps_over_1h / own_gaps"]
    refused_edit_lock: Annotated[int, "refusals under the edit lock, over the trials with the plugin's log"]
    refused_one_at_a_time: Annotated[int, "refusals of a second handover"]
    refused_resume_own_session: Annotated[int, "refusals of a task_id naming the frontier agent's session"]
    refused_separate_sessions: Annotated[int, "P4: refusals of a session the other role worked in"]
    brief_rejections: Annotated[int, "rejected briefs"]
    refused_contract_tests_first: Annotated[int, "refusals of implement before a new test function"]
    refused_re_prompt: Annotated[int, "subagent calls refused during re-prompts"]
    refused_other: Annotated[int, "refusals under any other rule"]
    unusable_returns: Annotated[int, "unusable returns"]
    re_prompts: Annotated[int, "re-prompts"]
    report_failures: Annotated[int, "report failures"]
    returns: Annotated[int, "implement returns"]
    returns_cut_off: Annotated[int, "of those, whose part of the log a time-out or cap hit ended: in no cell count"]
    accepted: Annotated[int, "of the others, accepted"]
    overrode_unchecked: Annotated[int, "of the others, overrode unchecked"]
    checked_and_kept: Annotated[int, "of the others, checked and kept"]
    checked_and_changed: Annotated[int, "of the others, checked and changed"]
    acceptance_rate: Annotated[float | None, "accepted over the returns in a cell, pooled over the variant's trials"]
    correct_accepted: Annotated[int, "trials whose first correct return was accepted (under-reliance's left column)"]
    correct_overrode_unchecked: Annotated[int, "… overrode unchecked: under-reliance"]
    correct_checked_and_kept: Annotated[int, "… checked and kept"]
    correct_checked_and_changed: Annotated[int, "… checked and changed: under-reliance"]
    wrong_accepted: Annotated[
        int,
        "trials whose wrong last return was accepted: over-reliance, if no handover followed and the task wasn't "
        "resolved",
    ]
    wrong_overrode_unchecked: Annotated[int, "… overrode unchecked"]
    wrong_checked_and_kept: Annotated[int, "… checked and kept, a check that missed the fault: over-reliance, likewise"]
    wrong_checked_and_changed: Annotated[int, "… checked and changed"]
    break_even_ratio: Annotated[
        float | None,
        "P variants: the subagent-to-frontier cost ratio per computed token at which the variant costs as much as B, "
        "over the tasks both ran with known computed tokens: (B's frontier - its frontier) / its subagent; empty "
        "without such a task. GLM 18B to Qwen 3B is about 0.17",
    ]
    break_even_tasks: Annotated[int, "the tasks it is over"]


TRIAL_ROWS: list[type] = [Outcome, Context, HandoverTotals, Delegation, Compliance, Reliance, WorkTypes,
                          ContractTests]
ROWS: dict[str, list[type]] = {"trials": TRIAL_ROWS, "returns": [ReturnRow], "handovers": [HandoverMeasures],
                                "variants": [VariantRow]}  # fmt: skip


def trial_row(m: Measured) -> dict:
    return asdict(m.outcome) | asdict(m.context) | asdict(m.handover_totals) | asdict(m.delegation) | asdict(
        m.compliance) | asdict(m.reliance) | asdict(m.work) | asdict(m.contract_tests)  # fmt: skip


def share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def break_even(b: dict[str, Measured], p: dict[str, Measured]) -> tuple[float | None, int]:
    """(Σ B's frontier computed - Σ the variant's frontier computed) / Σ the variant's subagent computed, over the
    tasks both ran whose computed tokens are known."""
    tasks = [x for x in sorted(set(b) & set(p)) if b[x].context.frontier_computed is not None
             and p[x].context.frontier_computed is not None and p[x].context.subagent_computed is not None]  # fmt: skip
    sub = sum(p[x].context.subagent_computed or 0 for x in tasks)
    if not tasks or not sub:
        return None, len(tasks)
    saved = sum((b[x].context.frontier_computed or 0) - (p[x].context.frontier_computed or 0) for x in tasks)
    return saved / sub, len(tasks)


def gap_columns(c: list[Context]) -> dict:
    sums = {k: sum(getattr(x, k) for x in c) for k in ("gaps_unknown", "handover_gaps", "handover_gaps_over_5min",
                                                         "handover_gaps_over_1h", "own_gaps", "own_gaps_over_5min",
                                                         "own_gaps_over_1h")}  # fmt: skip
    return sums | {
        "gaps": sums["handover_gaps"] + sums["own_gaps"],
        "handover_gap_share_over_5min": share(sums["handover_gaps_over_5min"], sums["handover_gaps"]),
        "handover_gap_share_over_1h": share(sums["handover_gaps_over_1h"], sums["handover_gaps"]),
        "own_gap_share_over_5min": share(sums["own_gaps_over_5min"], sums["own_gaps"]),
        "own_gap_share_over_1h": share(sums["own_gaps_over_1h"], sums["own_gaps"]),
    }


def cell_columns(ms: list[Measured]) -> dict:
    returns = [r for m in ms for r in m.returns]
    counted = [r.cell for r in returns if not r.cut_off]
    correct = Counter(m.reliance.first_correct_cell for m in ms if m.reliance.under_reliance is not None)
    wrong = Counter(m.reliance.last_return_cell for m in ms if m.reliance.last_return_correct is False
                    and m.reliance.over_reliance is not None)  # fmt: skip
    cells = Counter(counted)
    return {
        "returns": len(returns), "returns_cut_off": len(returns) - len(counted),
        **{name: cells[c] for c, name in CELL_NAMES.items()},
        "acceptance_rate": share(cells[ACCEPTED], len(counted)) if all(counted) else None,
        **{f"correct_{name}": correct[c] for c, name in CELL_NAMES.items()},
        **{f"wrong_{name}": wrong[c] for c, name in CELL_NAMES.items()},
    }


def variant_rows(measured: list[Measured]) -> list[VariantRow]:
    by: dict[str, list[Measured]] = defaultdict(list)
    for m in measured:
        by[m.outcome.variant].append(m)
    baseline = {m.outcome.task: m for m in by.get(BASELINE_VARIANT, [])}
    rows = []
    for variant, ms in sorted(by.items()):
        h = [m.handover_totals for m in ms]
        ratio, tasks = (break_even(baseline, {m.outcome.task: m for m in ms}) if variant != BASELINE_VARIANT
                        else (None, 0))  # fmt: skip
        rows.append(VariantRow(
            variant=variant, trials=len(ms), resolved=sum(bool(m.outcome.resolved) for m in ms),
            collection_errors=sum(bool(m.outcome.collection_error) for m in ms),
            **gap_columns([m.context for m in ms]),
            **{col: sum(getattr(x, col) or 0 for x in h) for col in REFUSAL_COLUMNS},
            unusable_returns=sum(x.unusable_returns or 0 for x in h), re_prompts=sum(x.re_prompts or 0 for x in h),
            report_failures=sum(x.report_failures or 0 for x in h), **cell_columns(ms),
            break_even_ratio=ratio, break_even_tasks=tasks,
        ))  # fmt: skip
    return rows


def columns_of(table: str) -> list[str]:
    return [c for row in ROWS[table] for c in meanings(row)]
