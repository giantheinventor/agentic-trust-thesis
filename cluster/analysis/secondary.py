"""The secondary measures and the other views of analysis-plan.md, "Other measures": all descriptive, with intervals
from resampling tasks, and no p values. All from each task's average over its trials (compare.py): the geometric mean,
but for sums (the ratio of totals, per resolved task, the break-even ratio) the ordinary mean.

- **Ratios** for the five comparisons and each P variant against B (ratios.tsv): compute cost, setup (P variants), the
  ratio of totals (the sums' ratio, not the tasks' mean; a trial without subagent context counts as 0), frontier context
  processed per resolved task, and the handover measures (brief and return length, the frontier agent's idle time and
  its time net of server queueing), each averaged over the trial's handovers before the variants are compared.
  Re-prompts, mostly 0, are no ratio: describe.tsv has them per variant.
- **Token types** (token-types.tsv): each agent's cached input, uncached input, output and reasoning, and the last
  three together (newly computed), compared like the totals: the geometric mean of the tasks' ratios. Comparing the
  variants' averages over the whole benchmark instead would let the few largest tasks decide. Those averages only give
  each type's share of one variant's tokens. The types' ratios don't add up to the total's.
- **The setup's share** of the main agent's tokens per P variant (setup-share.tsv; ticket main-runs/03): the mean of
  setup_tokens over the mean of frontier_total, each over the trials where it is known (a trial without an implement
  handover has no setup, but its main agent's tokens count). It describes the variant.
- **The break-even ratio** per P variant against B, with its interval (break-even.tsv; measures/README.md, "Tokens").
- **Solved in both variants** (solved-in-both.tsv): the 2×2 outcome table and the ratios over the trials that solved
  their task, conditioned on outcome. A task's weight is the share of all pairs of its trials, one from each variant,
  in which both solved it (analysis-plan.md, the dated note "averages over the repetitions"): p·q, if the variants
  solved it in the shares p and q of their trials. No other result is weighted.
- **Subgroups** (subgroups.tsv): the nine tests' measures by interface (spec, criteria and none, and spec or criteria
  against none: reported apart) and by whether the task is newer than Qwen's release (contamination); exploratory,
  without a test.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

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
from analysis.load import Row, Study, solved

TOTALS = "{c}: ratio of totals"
PER_RESOLVED = "frontier_total per resolved task"
PER_HANDOVER = "{c} per handover, averaged per task"
HANDOVER_COLUMNS = ("brief_tokens", "return_tokens", "wait_ms", "wait_net_ms")
P_ONLY = ("setup_tokens",)  # B has no implement brief


def pairs(study: Study) -> list[tuple[str, str]]:
    return [p for p in COMPARISONS + VERSUS_B if ran(study, p)]


def statistic_row(study: Study, pair: tuple[str, str], measure: str, p: Paired,
                  stat: Callable[[list[Any], list[Any]], float | None], draws: str = "") -> RatioRow:  # fmt: skip
    """A ratio-like statistic of the paired values, with its paired bootstrap interval. draws: the name its random
    draws go by, if not the measure's."""
    estimate = stat(p.a, p.b) if p.tasks else None
    b = stats.Bootstrap(None, None, 0)
    if estimate is not None:
        b = stats.bootstrap(len(p.tasks), lambda idx: stat([p.a[i] for i in idx], [p.b[i] for i in idx]),
                            f"secondary|{name(pair)}|{draws or measure}")  # fmt: skip
    return RatioRow(check="main", comparison=name(pair), measure=measure, tasks=len(p.tasks), left_out=p.left_out,
                    left_out_why=p.why, removed=p.removed, estimate=estimate, low=b.low, high=b.high,
                    noise=NOISE if holds(b.low, b.high, 1.0) else "")  # fmt: skip


def ratio_of_sums(a: list[float], b: list[float]) -> float | None:
    """Σ the first variant's values / Σ the second's, over the same tasks."""
    return sum(a) / sum(b) if sum(b) else None


def per_handover(study: Study, c: str) -> Callable[[Row], float | None]:
    """A handover measure averaged over the trial's handovers (task calls whose subagent started)."""

    def value(r: Row) -> float | None:
        known = [h[c] for h in study.handovers_of(r) if h.get("started") and h.get(c) is not None]
        return sum(known) / len(known) if known else None

    return value


def per_resolved_row(study: Study, pair: tuple[str, str]) -> RatioRow:
    """Frontier context processed per resolved task, the first variant's over the second's."""
    both = paired(study, pair, lambda r: None if solved(r) is None or r.get(FRONTIER) is None
                  else (r[FRONTIER], solved(r)), positive=False)  # fmt: skip
    return statistic_row(study, pair, PER_RESOLVED, both, per_resolved, "per resolved")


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
        rows.append(per_resolved_row(study, pair))
        if p_pair:
            for c in HANDOVER_COLUMNS:
                p = paired(study, pair, per_handover(study, c), positive=True)
                rows.append(statistic_row(study, pair, PER_HANDOVER.format(c=c), p,
                                          lambda a, b: stats.geometric_mean_ratio(
                                              [math.log(x / y) for x, y in zip(a, b, strict=True)])))  # fmt: skip
    return rows


def per_resolved(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float | None:
    """(Σ the first variant's frontier context processed / Σ its solved shares) over the same for the second, from each
    task's mean tokens and solved share over the same trials."""
    (tokens_a, solved_a), (tokens_b, solved_b) = ((sum(x[0] for x in v), sum(x[1] for x in v)) for v in (a, b))
    if not solved_a or not solved_b or not tokens_b:
        return None
    return (tokens_a / solved_a) / (tokens_b / solved_b)


# --------------------------------------------------------------------------------------------- token types

TYPES = {"all types": "total", "cached input": "cached_offline", "uncached input": "uncached_offline",
         "output": "output", "reasoning": "reasoning", "newly computed": "computed"}  # fmt: skip


@dataclass
class TokenTypeRow:
    """token-types.tsv: one token type of one agent, compared between two variants."""

    comparison: Annotated[str, "first-named variant vs the second: the ratio is the first over the second"]
    agent: Annotated[str, "frontier or subagent (B has none)"]
    type: Annotated[str, "'cached input' (it repeats the session's previous request, computed offline), 'uncached "
                         "input', 'output' (without reasoning), 'reasoning', 'newly computed' (the last three "
                         "together) or 'all types' (context processed, as in tests.tsv)"]  # fmt: skip
    tasks: Annotated[int, "tasks with a value above 0 in both variants, each the geometric mean of its trials"]
    left_out: Annotated[int, "tasks that left it: no such tokens, or not known, in a variant"]
    estimate: Annotated[float | None, "the geometric mean of the tasks' ratios. The types' ratios don't add up to "
                                      "that of all types"]  # fmt: skip
    low: Annotated[float | None, "its 95 % interval: paired bootstrap, tasks resampled; no p value"]
    high: Annotated[float | None, "the interval's upper end"]
    noise: Annotated[str, f"'{NOISE}': the interval holds 1"]
    share_a: Annotated[float | None, "the type's share of all the agent's tokens in the first-named variant (sums of "
                                     "the tasks' means, so large tasks count more): describes the variant, not the "
                                     "comparison"]  # fmt: skip
    share_b: Annotated[float | None, "the same, the second"]


def token_types(study: Study) -> list[TokenTypeRow]:
    rows = []
    for pair in pairs(study):
        for agent in ("frontier", "subagent") if B not in pair else ("frontier",):
            for kind, suffix in TYPES.items():
                c, total = f"{agent}_{suffix}", f"{agent}_total"
                r = ratio_row(study, pair, c, test=False)
                amounts = paired(study, pair, lambda t, c=c, total=total: None if t.get(c) is None or
                                 t.get(total) is None else (t[c], t[total]), positive=False)  # fmt: skip
                shares = [ratio_of_sums([x for x, _ in v], [y for _, y in v]) for v in (amounts.a, amounts.b)]
                rows.append(TokenTypeRow(comparison=r.comparison, agent=agent, type=kind, tasks=r.tasks,
                                         left_out=r.left_out, estimate=r.estimate, low=r.low, high=r.high,
                                         noise=r.noise, share_a=shares[0], share_b=shares[1]))  # fmt: skip
    return rows


# --------------------------------------------------------------------------------------------- the setup's share


@dataclass
class SetupShareRow:
    """setup-share.tsv: one P variant."""

    variant: Annotated[str, "the P variant"]
    setup_trials: Annotated[int, "its trials with setup_tokens known, of all repetitions (none without an implement "
                                 "handover)"]  # fmt: skip
    frontier_trials: Annotated[int, "its trials with frontier_total known, of all repetitions"]
    setup_mean: Annotated[float, "the mean setup tokens: the main agent's context processed up to and including its "
                                 "first implement brief"]  # fmt: skip
    frontier_mean: Annotated[float, "the mean frontier context processed, the whole trial"]
    share: Annotated[float, "setup_mean / frontier_mean: the setup's share of the main agent's tokens"]


def setup_share_rows(study: Study) -> list[SetupShareRow]:
    """Each mean over the trials where its measure is known, as describe.tsv's (the ticket's rule)."""
    rows = []
    for v in study.variants:
        trials = study.trials_of(v)
        setup, frontier = ([r[c] for r in trials if r.get(c) is not None] for c in ("setup_tokens", FRONTIER))
        if setup and frontier and sum(frontier):
            s, f = sum(setup) / len(setup), sum(frontier) / len(frontier)
            rows.append(SetupShareRow(v, len(setup), len(frontier), s, f, s / f))
    return rows


# ------------------------------------------------------------------------------------------- break-even ratio


@dataclass
class BreakEvenRow:
    """break-even.tsv: one P variant against B."""

    variant: Annotated[str, "the P variant"]
    tasks: Annotated[int, "tasks both it and B ran with known computed tokens, each the mean of its trials over the "
                          "repetitions"]  # fmt: skip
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
    measure: Annotated[str, "the measures' column compared over the trials that solved their task"]
    both: Annotated[float, "tasks both variants solved. Here and in the next three columns, a task adds the share of "
                           "its trial pairs, one trial from each variant, with that outcome"]  # fmt: skip
    only_a: Annotated[float, "only the first-named solved"]
    only_b: Annotated[float, "only the second solved"]
    neither: Annotated[float, "neither solved"]
    weighted_tasks: Annotated[int, "tasks with a weight above 0: each variant solved it in at least one trial. The "
                                   "weight is the share of pairs in which both solved it, what the task adds to both"]
    tasks: Annotated[int, "of those, the ones with a value in both: the subset compared"]
    estimate: Annotated[float | None, "the weighted geometric mean of their ratios, each from the geometric means of "
                                      "its solved trials: conditioned on outcome, descriptive"]  # fmt: skip
    low: Annotated[float | None, "its 95 % interval: those tasks resampled, each with its weight"]
    high: Annotated[float | None, "the interval's upper end"]


def solved_in_both(study: Study) -> list[BothRow]:
    rows = []
    for pair in [p for p in COMPARISONS if ran(study, p)]:
        outcome = paired(study, pair, solved, positive=False)
        shares = list(zip(outcome.a, outcome.b, strict=True))
        weights = {t: p * q for t, (p, q) in zip(outcome.tasks, shares, strict=True)}
        for m in (FRONTIER, SUBAGENT) if B not in pair else (FRONTIER,):
            r = ratio_row(study, pair, m, "solved in both", solved, test=False, weights=weights)
            rows.append(BothRow(comparison=name(pair), measure=m, both=sum(p * q for p, q in shares),
                                only_a=sum(p * (1 - q) for p, q in shares), only_b=sum((1 - p) * q for p, q in shares),
                                neither=sum((1 - p) * (1 - q) for p, q in shares),
                                weighted_tasks=sum(w > 0 for w in weights.values()), tasks=r.tasks,
                                estimate=r.estimate, low=r.low, high=r.high))  # fmt: skip
    return rows


# ------------------------------------------------------------------------------------------------- subgroups


def subgroup_rows(study: Study) -> list[RatioRow]:
    """The nine tests' measures in each subgroup, as intervals (the solved shares are in quality.tsv)."""
    return [ratio_row(study, pair, m, check, lambda trial, within=within: within(trial["task"]), test=False)
            for check, within in subgroups(study) for pair, m in NINE if ran(study, pair)]  # fmt: skip
