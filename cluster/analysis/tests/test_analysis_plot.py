"""The cost–quality plot's points (analysis/plot.py; analysis-plan.md, "Other measures", Secondary) on hand-made
studies: each variant's compute cost and solved share, from its tasks' averages over the repetitions."""

import pytest

from analysis import plot
from analysis.tests.made_study import repeated


def test_a_variants_point_averages_its_tasks_averages():
    # t0 cost 1 and 4 and was solved once; t1 ran in one repetition, cost 8 and was solved: each task counts the same
    s = repeated({"b": {"t0": {"compute_pflop": 1.0}, "t1": {"compute_pflop": 8.0}}},
                 {"b": {"t0": {"compute_pflop": 4.0, "resolved": False}}})  # fmt: skip
    (r,) = plot.point_rows(s)
    assert (r.compute_trials, r.compute_pflop) == (3, pytest.approx(4.0))  # the geometric mean of 2 and 8
    assert (r.graded_trials, r.solved) == (3, 0.75)  # the mean of 1/2 and 1
    assert (r.compute_low, r.compute_high) == (pytest.approx(2.0), pytest.approx(8.0))
    assert (r.solved_low, r.solved_high) == (0.5, 1.0)


def test_an_ungraded_cap_hit_counts_as_not_solved_in_a_variants_point():
    s = repeated({"b": {"t0": {"compute_pflop": 1.0}, "t1": {"compute_pflop": 1.0, "stop_reason": "cap hit",
                                                                "resolved": None}}})  # fmt: skip
    (r,) = plot.point_rows(s)
    assert (r.graded_trials, r.solved) == (2, 0.5)
