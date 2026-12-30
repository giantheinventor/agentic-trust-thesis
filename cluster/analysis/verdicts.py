"""One verdict per predicted part (analysis-plan.md, "Predictions"; the rules in "Tests", Verdicts).

- A direction is **supported** or **contradicted** if the result excludes "no difference" in or against the predicted
  direction: the Holm-adjusted p < 0.05 for the nine tests, the 95 % interval for everything else; otherwise
  **inconclusive**.
- **"About the same"** is supported if the whole 95 % interval lies within a ratio of 0.80 to 1.25, contradicted if
  it lies wholly outside, otherwise inconclusive.
- **Contract validity** (prediction 5) is supported or contradicted only if both ends of its range agree.
- A part whose two variants didn't both run is **not tested** (the plan: if P4 isn't run, prediction 5 and its tests
  are listed as not tested).
- Every verdict on frontier context processed carries its comparison's quality label and the ratio per solved task,
  since a variant can also use fewer tokens by failing sooner. Every part carries the noise label.
- "About the same" can be supported while the test finds a difference: with several repetitions it also finds small
  ones. The part then says "a real but small difference".
- P1's manipulation check (does the instruction work at all?) gets "check passed" or "check failed", not a verdict:
  it is no finding.
"""

from dataclasses import dataclass
from typing import Annotated

from analysis.compare import (
    ALL_TASKS,
    COMPARISONS,
    FRONTIER,
    NOISE,
    SUBAGENT,
    QualityRow,
    RatioRow,
    holds,
    name,
    nine_tests,
    quality_rows,
    ran,
    ratio_row,
)
from analysis.load import Study
from analysis.secondary import PER_RESOLVED, per_resolved_row
from analysis.trust import ALL, ShareComparison, compare_share

SUPPORTED, CONTRADICTED, INCONCLUSIVE, NOT_TESTED = "supported", "contradicted", "inconclusive", "not tested"
# P1's manipulation check is no finding (decisions.md, "Compliance flags"): it passed or failed
CHECK = {SUPPORTED: "check passed", CONTRADICTED: "check failed", INCONCLUSIVE: INCONCLUSIVE, NOT_TESTED: NOT_TESTED}
BAND = (0.80, 1.25)
TEST, INTERVAL, SAME, SHARE, RANGE = "test", "interval", "about the same", "share", "range"
SETUP = "setup_tokens"
SMALL = "a real but small difference"


@dataclass
class Part:
    number: int  # the prediction, 1-5, on the comparison of that place; 0 for P1's manipulation check
    pair: tuple[str, str]
    text: str
    kind: str
    measure: str
    direction: int  # +1 up, -1 down, 0 about the same


PARTS = [
    Part(1, COMPARISONS[0], "Frontier context processed ↓", TEST, FRONTIER, -1),
    Part(2, COMPARISONS[1], "Frontier ↓ (it redoes less)", TEST, FRONTIER, -1),
    Part(2, COMPARISONS[1], "Subagent about the same", SAME, SUBAGENT, 0),
    Part(3, COMPARISONS[2], "Frontier setup ↑", INTERVAL, SETUP, +1),
    Part(3, COMPARISONS[2], "Frontier total about the same", SAME, FRONTIER, 0),
    Part(3, COMPARISONS[2], "Subagent ↑", TEST, SUBAGENT, +1),
    Part(4, COMPARISONS[3], "Frontier setup ↑", INTERVAL, SETUP, +1),
    Part(4, COMPARISONS[3], "Frontier total ↓", TEST, FRONTIER, -1),
    Part(4, COMPARISONS[3], "Correct returns kept ↑", SHARE, "correct returns kept", +1),
    Part(4, COMPARISONS[3], "Subagent ↑", TEST, SUBAGENT, +1),
    Part(5, COMPARISONS[4], "Frontier ↓", TEST, FRONTIER, -1),
    Part(5, COMPARISONS[4], "Frontier setup ↓", INTERVAL, SETUP, -1),
    Part(5, COMPARISONS[4], "Correct returns kept slightly ↓", SHARE, "correct returns kept", -1),
    Part(5, COMPARISONS[4], "Subagent ↑", TEST, SUBAGENT, +1),
    Part(5, COMPARISONS[4], "Contract validity ↓", RANGE, "contract valid", -1),
    # Since ticket 35, P1's line allows checking and asks to keep correct work (analysis-plan.md, "Dated notes").
    Part(0, COMPARISONS[1], "Manipulation check: P1 keeps more correct returns (correct returns kept ↑)", SHARE,
         "correct returns kept", +1),
]  # fmt: skip


def direction(predicted: int, effect: float, significant: bool, null: float = 1.0) -> str:
    """effect: the estimate (a ratio, or a difference with null 0)."""
    if not significant or effect == null:
        return INCONCLUSIVE
    return SUPPORTED if (effect > null) == (predicted > 0) else CONTRADICTED


def about_the_same(low: float | None, high: float | None) -> str:
    if low is None or high is None:
        return INCONCLUSIVE
    if BAND[0] <= low and high <= BAND[1]:
        return SUPPORTED
    if high < BAND[0] or low > BAND[1]:
        return CONTRADICTED
    return INCONCLUSIVE


def both_ends(low_end: str, high_end: str) -> str:
    return low_end if low_end == high_end else INCONCLUSIVE


@dataclass
class PredictionRow:
    """One predicted part and its verdict: predictions.tsv."""

    number: Annotated[int, "the prediction (analysis-plan.md, the table's #); 0: P1's manipulation check"]
    comparison: Annotated[str, "first-named variant vs the second"]
    part: Annotated[str, "the predicted part, with its arrow"]
    rule: Annotated[str, f"'{TEST}' (Holm-adjusted p), '{INTERVAL}' or '{SHARE}' (95 % interval), '{SAME}', "
                         f"'{RANGE}' (both ends of contract validity's range)"]  # fmt: skip
    measure: Annotated[str, "the measures' column, or the share (shares.tsv)"]
    estimate: Annotated[float | None, "a ratio (geometric mean), or a difference of shares in points"] = None
    low: Annotated[float | None, "its 95 % interval; for a range, at its low end"] = None
    high: Annotated[float | None, "the interval's upper end"] = None
    p_holm: Annotated[float | None, "the nine tests' Holm-adjusted sign-flip p value"] = None
    high_end_estimate: Annotated[float | None, "a range: the difference at its high end"] = None
    high_end_low: Annotated[float | None, "its interval"] = None
    high_end_high: Annotated[float | None, "the interval's upper end"] = None
    verdict: Annotated[str, f"{SUPPORTED}, {CONTRADICTED}, {INCONCLUSIVE}, or {NOT_TESTED} (a variant didn't run); "
                            f"for the manipulation check, {CHECK[SUPPORTED]} or {CHECK[CONTRADICTED]}"] = (
        NOT_TESTED)  # fmt: skip
    noise: Annotated[str, f"'{NOISE}': the result can't be told from no difference"] = ""
    small: Annotated[str, f"'{SMALL}': 'about the same' is supported (within a ratio of 0.80 to 1.25), and the test "
                          "still finds a difference (p_holm < 0.05)"] = ""  # fmt: skip
    quality: Annotated[str, "frontier context processed: the comparison's quality label (quality.tsv)"] = ""
    per_solved: Annotated[float | None, "frontier context processed: the ratio per solved task (ratios.tsv). Near or "
                                        "above 1 although the estimate is below it: the tokens saved came with fewer "
                                        "solved tasks, or from small tasks"] = None  # fmt: skip
    per_solved_low: Annotated[float | None, "its 95 % interval"] = None
    per_solved_high: Annotated[float | None, "the interval's upper end"] = None


def predictions(study: Study, tests: list[RatioRow] | None = None, quality: list[QualityRow] | None = None,
                shares: list[ShareComparison] | None = None,
                ratios: list[RatioRow] | None = None) -> list[PredictionRow]:  # fmt: skip
    tests = nine_tests(study) if tests is None else tests
    quality = quality_rows(study, tests) if quality is None else quality
    rows = []
    for part in PARTS:
        row = PredictionRow(number=part.number, comparison=name(part.pair), part=part.text, rule=part.kind,
                            measure=part.measure)  # fmt: skip
        rows.append(row)
        if not ran(study, part.pair):
            continue
        if part.measure == FRONTIER:
            row.quality = next((q.label for q in quality if q.comparison == row.comparison and q.subset == ALL_TASKS),
                               "")  # fmt: skip
            solved = per_resolved_row(study, part.pair) if ratios is None else next(
                r for r in ratios if r.comparison == row.comparison and r.measure == PER_RESOLVED)  # fmt: skip
            row.per_solved, row.per_solved_low, row.per_solved_high = solved.estimate, solved.low, solved.high
        if part.kind in (TEST, SAME):
            r = next(t for t in tests if t.comparison == row.comparison and t.measure == part.measure)
            row.estimate, row.low, row.high, row.p_holm, row.noise = r.estimate, r.low, r.high, r.p_holm, r.noise
            significant = r.p_holm is not None and r.p_holm < 0.05
            if part.kind == SAME:
                row.verdict = about_the_same(r.low, r.high)
                row.small = SMALL if row.verdict == SUPPORTED and significant else ""
            else:
                row.verdict = direction(part.direction, r.estimate or 1.0, significant)
        elif part.kind == INTERVAL:
            r = ratio_row(study, part.pair, part.measure, test=False)
            row.estimate, row.low, row.high, row.noise = r.estimate, r.low, r.high, r.noise
            row.verdict = direction(part.direction, r.estimate or 1.0, not holds(r.low, r.high, 1.0))
        else:
            measures = [part.measure] if part.kind == SHARE else [f"{part.measure}, {end}" for end in ("low end",
                                                                                                         "high end")]
            found = []
            for m in measures:
                pool = shares if shares is not None else compare_share(study, part.pair, m)
                found.append(next((s for s in pool if s.comparison == row.comparison and s.measure == m
                                   and s.check == ALL), None))  # fmt: skip
            verdicts = [INCONCLUSIVE if s is None or s.difference_points is None else
                        direction(part.direction, s.difference_points, not holds(s.low, s.high, 0.0), null=0.0)
                        for s in found]  # fmt: skip
            first = found[0]
            if first is not None:
                row.estimate, row.low, row.high, row.noise = first.difference_points, first.low, first.high, first.noise
            if part.kind == RANGE:
                second = found[1]
                if second is not None:
                    row.high_end_estimate, row.high_end_low, row.high_end_high = (
                        second.difference_points, second.low, second.high)  # fmt: skip
                    row.noise = NOISE if NOISE in (first.noise if first else NOISE, second.noise) else ""
                row.verdict = both_ends(*verdicts)
            else:
                row.verdict = verdicts[0]
        if part.number == 0:
            row.verdict = CHECK[row.verdict]
    return rows
