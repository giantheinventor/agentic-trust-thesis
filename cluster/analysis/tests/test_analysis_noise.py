"""The calibration batch's noise (analysis/noise.py; analysis-plan.md, "Other measures", Noise, and the dated note of
2026-12-05): each variant's drift between its two runs, how often outcomes flip, the split of each comparison's spread
over tasks into run noise and the effect differing between tasks, and the table of detectable effects."""

import math

import pytest

from analysis import noise
from analysis.tests.made_study import repeated, same, study

TASKS = ["t0", "t1", "t2", "t3"]


def test_a_variants_drift_is_the_geometric_mean_of_its_second_run_over_its_first():
    first = study({"b": same(TASKS, frontier_total=100)})
    second = study({"b": same(TASKS, frontier_total=200) | {"t0": {"frontier_total": 200, "resolved": False}}})
    d = next(r for r in noise.drift_rows(first, second) if r.measure == "frontier_total")
    assert (d.tasks, d.estimate, d.spread) == (4, pytest.approx(2.0), pytest.approx(0.0))
    assert (d.flips, d.flip_of) == (1, 4)


def test_a_comparisons_spread_over_tasks_splits_into_run_noise_and_the_effect_differing_between_tasks():
    # logs worked by hand: P0's effect +-0.2 per task, its rerun drifts +-0.1; B never drifts
    effect, drift = [0.2, -0.2, 0.2, -0.2], [0.1, -0.1, 0.1, -0.1]
    first = study({"b": same(TASKS, frontier_total=1.0),
                   "p0": {t: {"frontier_total": math.exp(x)} for t, x in zip(TASKS, effect, strict=True)}})
    second = study({"b": same(TASKS, frontier_total=1.0),
                    "p0": {t: {"frontier_total": math.exp(x + d)} for t, x, d in zip(TASKS, effect, drift,
                                                                                         strict=True)}})  # fmt: skip
    s = next(r for r in noise.split_rows(first, second) if r.measure == "frontier_total")
    # between: the two rounds' variances (0.16/3, 0.36/3) pooled; run: (P0's drift variance 0.04/3 + B's 0) / 2
    assert s.spread_between == pytest.approx(math.sqrt((0.16 / 3 + 0.36 / 3) / 2))
    assert s.spread_noise == pytest.approx(math.sqrt(0.04 / 3 / 2))
    assert s.spread_effect == pytest.approx(math.sqrt(0.08))


def test_the_detectable_effects_start_from_the_plans_planning_spreads():
    rows = noise.detectable_rows(None, [])
    planned = next(r for r in rows if r.spread == 0.6 and r.tasks == 91 and r.alpha == 0.05)
    assert round(100 * planned.decrease) == 16
    corrected = next(r for r in rows if r.spread == 0.6 and r.tasks == 91 and r.alpha == pytest.approx(0.05 / 9))
    assert round(100 * corrected.decrease) in (20, 21)


def test_with_a_calibration_each_comparison_gets_its_measured_spread():
    first = study({v: same(TASKS) for v in ("b", "p0")})
    second = study({v: same(TASKS) for v in ("b", "p0")})
    rows = noise.detectable_rows(None, noise.split_rows(first, second))
    assert any(r.source == noise.CALIBRATION and r.comparison == "P0 vs B" for r in rows)


def test_an_ungraded_cap_hit_in_a_round_is_a_flip_if_the_other_round_solved_the_task():
    first = study({"b": same(TASKS) | {"t0": {"stop_reason": "cap hit", "resolved": None}}})
    second = study({"b": same(TASKS)})
    d = next(r for r in noise.drift_rows(first, second) if r.measure == "frontier_total")
    assert (d.flips, d.flip_of) == (1, 4)


def test_the_detectable_effects_are_given_for_one_repetition_and_for_the_number_used():
    trials = {v: same(TASKS) for v in ("b", "p0")}
    split = [noise.SplitRow("P0 vs B", "frontier_total", 20, 0.5, 0.4, 0.3, 0.64)]
    rows = [r for r in noise.detectable_rows(repeated(*[trials] * 4), split) if r.source == noise.CALIBRATION
            and r.tasks == 91 and r.alpha_name == "uncorrected"]  # fmt: skip
    one, four = rows
    assert (one.repetitions, one.spread) == (1, 0.5)
    assert (four.repetitions, four.spread) == (4, pytest.approx(0.13**0.5))  # 0.3² + 0.4² / 4
    assert four.decrease < one.decrease
    alone = [r for r in noise.detectable_rows(repeated(trials), split) if r.source == noise.CALIBRATION]
    assert {r.repetitions for r in alone} == {1}
