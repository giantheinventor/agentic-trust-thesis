"""The secondary measures and the other views of analysis-plan.md, "Other measures": all descriptive, with intervals
from resampling tasks, and no p values.

- **Ratios** for the five comparisons and each P variant against B (ratios.tsv): compute cost, setup (P variants), the
  ratio of totals (the sums' ratio, not the tasks' mean; a task without subagent context adds 0), frontier context
  processed per resolved task, and the handover measures (brief and return length, the frontier agent's idle time and
  its time net of server queueing), each averaged over the trial's handovers before the variants are compared.
  Re-prompts, mostly 0, are no ratio: describe.tsv has them per variant.
- **The break-even ratio** per P variant against B, with its interval (break-even.tsv; measures/README.md, "Tokens").
- **Solved in both variants** (solved-in-both.tsv): the 2×2 outcome table and the ratios over the tasks both solved,
  conditioned on outcome.
- **Subgroups** (subgroups.tsv): the nine tests' measures by interface (spec, criteria and none, and spec or criteria
  against none: reported apart) and by whether the task is newer than Qwen's release (contamination); exploratory,
  without a test.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from analysis import stats
from analysis.compare import (
    COMPARISONS,
    FRONTIER,
    NINE,
    NOISE,
    SUBAGENT,
    VERSUS_B,
    B,
    Paired,
    RatioRow,
    column,
    holds,
    name,
    paired,
    ran,
    ratio_row,
    subgroups,
)
from analysis.load import Row, Study

TOTALS = "{c}: ratio of totals"
PER_RESOLVED = "frontier_total per resolved task"
PER_HANDOVER = "{c} per handover, averaged per task"
HANDOVER_COLUMNS = ("brief_tokens", "return_tokens", "wait_ms", "wait_net_ms")
P_ONLY = ("setup_tokens",)  # B has no implement brief


def pairs(study: Study) -> list[tuple[str, str]]:
    return [p for p in COMPARISONS + VERSUS_B if ran(study, p)]


def statistic_row(study: Study, pair: tuple[str, str], measure: str, p: Paired,
                  stat: Callable[[list[float], list[float]], float | None]) -> RatioRow:  # fmt: skip
    """A ratio-like statistic of the paired values, with its paired bootstrap interval."""
    estimate = stat(p.a, p.b) if p.tasks else None
    b = stats.Bootstrap(None, None, 0)
    if estimate is not None:
        b = stats.bootstrap(len(p.tasks), lambda idx: stat([p.a[i] for i in idx], [p.b[i] for i in idx]),
                            f"secondary|{name(pair)}|{measure}")  # fmt: skip
    return RatioRow(check="main", comparison=name(pair), measure=measure, tasks=len(p.tasks), left_out=p.left_out,
                    left_out_why=p.why, removed=p.removed, estimate=estimate, low=b.low, high=b.high,
                    noise=NOISE if holds(b.low, b.high, 1.0) else "")  # fmt: skip


def ratio_of_sums(a: list[float], b: list[float]) -> float | None:
    """Σ the first variant's values / Σ the second's, over the same tasks."""
    return sum(a) / sum(b) if sum(b) else None


def per_handover(study: Study, c: str) -> Callable[[Row], float | None]:
    """A handover measure averaged over the trial's handovers (task calls whose subagent started)."""

    def value(r: Row) -> float | None:
        known = [h[c] for h in study.by_trial.get(r["trial"], []) if h.get("started") and h.get(c) is not None]
        return sum(known) / len(known) if known else None

    return value


def ratios(study: Study) -> list[RatioRow]:
    rows = []
    for pair in pairs(study):
        p_pair = B not in pair
        rows.append(ratio_row(study, pair, "compute_pflop", test=False))
        if p_pair:
            rows += [ratio_row(study, pair, c, test=False) for c in P_ONLY]
        for c in (FRONTIER, SUBAGENT) if p_pair else (FRONTIER,):
            p = paired(study, pair, column(c), positive=False)  # a 0 belongs in a sum
            rows.append(statistic_row(study, pair, TOTALS.format(c=c), p, ratio_of_sums))
        both = paired(study, pair, lambda r: None if r.get("resolved") is None or r.get(FRONTIER) is None
                      else (r[FRONTIER], r["resolved"]), positive=False)  # fmt: skip
        tokens = Paired(both.tasks, [x[0] for x in both.a], [x[0] for x in both.b], both.left, both.removed,
                        both.left_tasks)  # fmt: skip
        solved = {t: (x[1], y[1]) for t, x, y in zip(both.tasks, both.a, both.b, strict=True)}
        rows.append(per_resolved_row(study, pair, tokens, solved))
        if p_pair:
            for c in HANDOVER_COLUMNS:
                p = paired(study, pair, per_handover(study, c), positive=True)
                rows.append(statistic_row(study, pair, PER_HANDOVER.format(c=c), p,
                                          lambda a, b: stats.geometric_mean_ratio(
                                              [math.log(x / y) for x, y in zip(a, b, strict=True)])))  # fmt: skip
    return rows


def per_resolved_row(study: Study, pair: tuple[str, str], tokens: Paired,
                     solved: dict[str, tuple[bool, bool]]) -> RatioRow:  # fmt: skip
    """(Σ the first variant's frontier context processed / its resolved tasks) over the same for the second."""
    flags = [solved[t] for t in tokens.tasks]

    def stat(idx: list[int]) -> float | None:
        ra, rb = sum(flags[i][0] for i in idx), sum(flags[i][1] for i in idx)
        sb = sum(tokens.b[i] for i in idx)
        if not ra or not rb or not sb:
            return None
        return (sum(tokens.a[i] for i in idx) / ra) / (sb / rb)

    everything = list(range(len(tokens.tasks)))
    estimate = stat(everything) if tokens.tasks else None
    b = stats.Bootstrap(None, None, 0)
    if estimate is not None:
        b = stats.bootstrap(len(everything), stat, f"secondary|{name(pair)}|per resolved")
    return RatioRow(check="main", comparison=name(pair), measure=PER_RESOLVED, tasks=len(tokens.tasks),
                    left_out=tokens.left_out, left_out_why=tokens.why, estimate=estimate, low=b.low, high=b.high,
                    noise=NOISE if holds(b.low, b.high, 1.0) else "")  # fmt: skip


# ------------------------------------------------------------------------------------------- break-even ratio


@dataclass
class BreakEvenRow:
    """break-even.tsv: one P variant against B."""

    variant: Annotated[str, "the P variant"]
    tasks: Annotated[int, "tasks both it and B ran with known computed tokens"]
    estimate: Annotated[float | None, "(Σ B's frontier computed - Σ its frontier computed) / Σ its subagent "
                                      "computed: the subagent-to-frontier cost ratio per computed token at which it "
                                      "costs as much as B; GLM 18B to Qwen 3B is about 0.17"]  # fmt: skip
    low: Annotated[float | None, "its 95 % interval, tasks resampled"]
    high: Annotated[float | None, "the interval's upper end"]


def break_even(study: Study) -> list[BreakEvenRow]:
    rows = []
    for v in [x for x in study.variants if x != B and B in study.variants]:
        both = paired(study, (v, B), lambda r: None if r.get("frontier_computed") is None or (
            r["variant"] != B and r.get("subagent_computed") is None) else (r["frontier_computed"],
                                                                             r.get("subagent_computed") or 0),
                      positive=False)  # fmt: skip
        pv, bv = both.a, both.b

        def stat(idx: list[int], pv=pv, bv=bv) -> float | None:
            sub = sum(pv[i][1] for i in idx)
            return (sum(bv[i][0] for i in idx) - sum(pv[i][0] for i in idx)) / sub if sub else None

        everything = list(range(len(pv)))
        estimate = stat(everything) if pv else None
        b = stats.bootstrap(len(pv), stat, f"break-even|{v}") if estimate is not None else stats.Bootstrap(None,
                                                                                                         None, 0)
        rows.append(BreakEvenRow(v, len(pv), estimate, b.low, b.high))
    return rows


# ---------------------------------------------------------------------------------------------- solved in both


@dataclass
class BothRow:
    """solved-in-both.tsv: one comparison, conditioned on outcome."""

    comparison: Annotated[str, "first-named variant vs the second"]
    measure: Annotated[str, "the measures' column compared over the tasks both solved"]
    both: Annotated[int, "tasks both variants solved"]
    only_a: Annotated[int, "only the first-named solved"]
    only_b: Annotated[int, "only the second solved"]
    neither: Annotated[int, "neither solved"]
    tasks: Annotated[int, "of the tasks both solved, those with a value in both: the subset compared"]
    estimate: Annotated[float | None, "the geometric-mean ratio over them: conditioned on outcome, descriptive"]
    low: Annotated[float | None, "its 95 % interval"]
    high: Annotated[float | None, "the interval's upper end"]


def solved_in_both(study: Study) -> list[BothRow]:
    rows = []
    for pair in [p for p in COMPARISONS if ran(study, p)]:
        outcome = paired(study, pair, column("resolved"), positive=False)
        table = list(zip(outcome.a, outcome.b, strict=True))
        solved = {t for t, (x, y) in zip(outcome.tasks, table, strict=True) if x and y}
        for m in (FRONTIER, SUBAGENT) if B not in pair else (FRONTIER,):
            r = ratio_row(study, pair, m, "solved in both", lambda t, v, solved=solved: t in solved, test=False)
            rows.append(BothRow(name(pair), m, table.count((1.0, 1.0)), table.count((1.0, 0.0)),
                                table.count((0.0, 1.0)), table.count((0.0, 0.0)), r.tasks, r.estimate, r.low,
                                r.high))  # fmt: skip
    return rows


# ------------------------------------------------------------------------------------------------- subgroups


def subgroup_rows(study: Study) -> list[RatioRow]:
    """The nine tests' measures in each subgroup, as intervals (the solved shares are in quality.tsv)."""
    return [ratio_row(study, pair, m, check, lambda t, v, within=within: within(t), test=False)
            for check, within in subgroups(study) for pair, m in NINE if ran(study, pair)]  # fmt: skip
