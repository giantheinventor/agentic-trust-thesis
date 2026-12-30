"""Each variant at a glance (analysis/overview.py; ticket main-runs/06), on hand-made studies: the level of each agent's
tokens, which trials and tasks it leaves out, that two levels divide to their comparison's estimate, and the resolution
rate."""

import pytest

from analysis import compare, overview
from analysis.load import Study
from analysis.tests.made_study import repeated, same, study

TASKS = ["t0", "t1", "t2"]


def levels_ratio(s: Study, first: str, second: str) -> float:
    """The first variant's level of the main agent's tokens over the second's."""
    level = {r.variant: r.frontier_level for r in overview.overview_rows(s, overview.levels(s))}
    a, b = level[first], level[second]
    assert a is not None and b is not None
    return a / b


def test_a_variants_level_is_the_geometric_mean_over_its_tasks_of_each_tasks_geometric_mean_over_its_trials():
    s = repeated({"b": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 50}}},
                 {"b": {"t0": {"frontier_total": 400}, "t1": {"stop_reason": "infrastructure"}}})  # fmt: skip
    (row,) = overview.overview_rows(s, overview.levels(s))
    # t0: √(100 · 400) = 200, t1: 50, its unrunnable trial left out; √(200 · 50) = 100. The three trials' own
    # geometric mean would be 126, their mean 183.
    assert (row.frontier_tasks, row.frontier_level) == (2, pytest.approx(100.0))


def test_two_variants_levels_over_the_same_tasks_divide_to_their_comparisons_estimate():
    s = repeated({"b": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 3000}, "t2": {"frontier_total": 70}},
                  "p0": {"t0": {"frontier_total": 80}, "t1": {"frontier_total": 900}, "t2": {"frontier_total": 210}}},
                 {"b": {"t0": {"frontier_total": 400}, "t1": {"frontier_total": 2000}, "t2": {"frontier_total": 90}},
                  "p0": {"t0": {"frontier_total": 60}, "t1": {"frontier_total": None}, "t2": {"frontier_total": 300}}})
    estimate = compare.ratio_row(s, ("p0", "b"), "frontier_total").estimate
    # the tasks' ratios: 0.346, 0.367 and 3.16; the ratio of the trials' means would be 0.33
    assert estimate == pytest.approx(0.7383, abs=1e-4)
    assert levels_ratio(s, "p0", "b") == pytest.approx(estimate, rel=1e-12)


def test_the_subagents_level_leaves_out_trials_without_subagent_context_and_b_has_none():
    none = {"subagent_total": 0}  # no handover
    s = repeated({"b": same(TASKS), "p0": {"t0": {"subagent_total": 100}, "t1": {"subagent_total": 50}, "t2": none}},
                 {"b": same(TASKS), "p0": {"t0": {"subagent_total": 400}, "t1": none, "t2": none}})  # fmt: skip
    b, p0 = overview.overview_rows(s, overview.levels(s))
    assert (b.subagent_tasks, b.subagent_level) == (None, None)
    # t0: √(100 · 400) = 200; t1: 50, from its one trial with a handover; t2 has none, and leaves the level
    assert (p0.subagent_tasks, p0.subagent_level) == (2, pytest.approx(100.0))
    assert p0.frontier_tasks == 3  # the main agent's level keeps t2


def test_the_resolution_rate_is_the_resolved_trials_over_the_variants_trials():
    failed, never_graded = {"resolved": False}, {"stop_reason": "cap hit", "resolved": None}
    s = repeated({"b": {"t0": {}, "t1": failed, "t2": {}}},
                 {"b": {"t0": {}, "t1": never_graded, "t2": {"stop_reason": "infrastructure", "resolved": None}}})
    (row,) = overview.overview_rows(s, overview.levels(s))
    # the unrunnable trial has no part, the cap hit that was never graded is not resolved; the mean of the tasks'
    # shares (1, 0 and 1) would be 0.67
    assert (row.trials, row.resolved, row.resolution_rate) == (5, 3, 0.6)


def test_a_finished_trial_without_a_grade_has_no_part_in_the_resolution_rate():
    s = study({"b": {"t0": {}, "t1": {"resolved": None}, "t2": {"resolved": False}}})
    (row,) = overview.overview_rows(s, overview.levels(s))
    assert (row.trials, row.resolved, row.resolution_rate) == (2, 1, 0.5)  # its outcome isn't known


def test_the_notes_name_the_tasks_a_comparison_leaves_out_that_one_of_its_levels_has():
    s = study({"b": same(TASKS) | {"t1": {"stop_reason": "infrastructure"}},
               "p0": {"t0": {"frontier_total": 500}, "t1": {"frontier_total": 4000},
                      "t2": {"frontier_total": 500, "subagent_total": 0}},
               "p1": same(TASKS)})  # fmt: skip
    summary, *uneven = overview.comparison_notes(overview.levels(s))
    assert "leave out a task" in summary
    assert uneven == ["P0 vs B, frontier_total: only P0's level has t1",
                      "P1 vs P0, subagent_total: only P1's level has t2",
                      "P1 vs B, frontier_total: only P1's level has t1"]  # fmt: skip
    # what the note warns of: the comparison says half on both of its tasks, the levels' ratio is 1
    assert compare.ratio_row(s, ("p0", "b"), "frontier_total").estimate == pytest.approx(0.5)
    assert levels_ratio(s, "p0", "b") == pytest.approx(1.0)


def test_the_notes_say_so_when_every_comparison_is_over_the_tasks_of_both_its_levels():
    unrunnable = {"stop_reason": "infrastructure"}
    s = study({"b": same(TASKS) | {"t1": unrunnable}, "p0": same(TASKS) | {"t1": unrunnable}})
    (note,) = overview.comparison_notes(overview.levels(s))  # t1 leaves the comparison, but neither level has it
    assert "every comparison is over the tasks of both its levels" in note


def test_there_is_no_note_without_a_comparison_whose_two_variants_ran():
    s = study({"b": same(TASKS)})
    assert overview.comparison_notes(overview.levels(s)) == []
