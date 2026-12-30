"""The secondary measures and other views (analysis/secondary.py; analysis-plan.md, "Other measures"): the ratio of
totals, frontier context per resolved task, the break-even ratio, handover measures averaged per task, the
solved-in-both view and the subgroups."""

import math

import pytest

from analysis import secondary
from analysis.load import Task
from analysis.tests.made_study import same, study

TASKS = [f"t{i}" for i in range(4)]


def by_measure(rows, comparison, measure):
    return next(r for r in rows if r.comparison == comparison and r.measure == measure)


def test_the_ratio_of_totals_divides_the_sums_not_the_tasks_ratios():
    s = study({"b": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 900}},
               "p0": {"t0": {"frontier_total": 200}, "t1": {"frontier_total": 300}}})  # fmt: skip
    r = by_measure(secondary.ratios(s), "P0 vs B", secondary.TOTALS.format(c="frontier_total"))
    assert r.estimate == pytest.approx(500 / 1000)


def test_frontier_context_per_resolved_task_divides_each_variants_total_by_its_resolved_tasks():
    s = study({"b": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 100, "resolved": False}},
               "p0": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 100}}})  # fmt: skip
    r = by_measure(secondary.ratios(s), "P0 vs B", secondary.PER_RESOLVED)
    assert r.estimate == pytest.approx((200 / 2) / (200 / 1))


def test_handover_measures_are_averaged_per_task_before_the_variants_are_compared():
    s = study({"p0": same(TASKS[:1]), "p1": same(TASKS[:1])})
    s.by_trial = {"t0__p0": [{"started": True, "brief_tokens": 100}, {"started": True, "brief_tokens": 300}],
                  "t0__p1": [{"started": True, "brief_tokens": 100}, {"started": False, "brief_tokens": 900}]}
    r = by_measure(secondary.ratios(s), "P1 vs P0", secondary.PER_HANDOVER.format(c="brief_tokens"))
    assert r.estimate == pytest.approx(100 / 200)  # a refused call is no handover


def test_the_break_even_ratio_is_the_frontier_tokens_saved_over_the_subagents_computed():
    s = study({"b": same(TASKS, frontier_computed=1000),
               "p0": same(TASKS, frontier_computed=600, subagent_computed=2000)})  # fmt: skip
    (r,) = secondary.break_even(s)
    assert (r.variant, r.tasks, r.estimate) == ("p0", 4, pytest.approx(0.2))


def test_solved_in_both_counts_the_two_by_two_table_and_compares_on_the_tasks_both_solved():
    s = study({"b": {"t0": {"frontier_total": 100}, "t1": {}, "t2": {"resolved": False}, "t3": {"resolved": False}},
               "p0": {"t0": {"frontier_total": 50}, "t1": {"resolved": False}, "t2": {}, "t3": {"resolved": False}}})
    (r,) = [x for x in secondary.solved_in_both(s) if x.measure == "frontier_total"]
    assert (r.both, r.only_a, r.only_b, r.neither) == (1, 1, 1, 1)
    assert (r.tasks, r.estimate) == (1, pytest.approx(0.5))


def test_subgroups_split_the_nine_tests_by_interface_and_by_age():
    tasks = {"t0": Task("t0", interface="spec", created_at="2026-05-01"),
             "t1": Task("t1", interface="none", created_at="2026-03-01")}  # fmt: skip
    s = study({"b": same(["t0", "t1"]), "p0": same(["t0", "t1"])}, tasks=tasks)
    checks = {r.check: r.tasks for r in secondary.subgroup_rows(s)}
    assert checks == {"interface: spec": 1, "interface: criteria": 0, "interface: spec or criteria": 1,
                      "interface: none": 1,
                      "created after Qwen's release (2026-04-15)": 1, "created before": 1}
    assert math.isclose(next(iter(secondary.subgroup_rows(s))).estimate or 0, 1.0)


def test_a_task_without_subagent_context_adds_zero_to_the_ratio_of_totals():
    s = study({"p0": {"t0": {"subagent_total": 100}, "t1": {"subagent_total": 100}},
               "p1": {"t0": {"subagent_total": 0}, "t1": {"subagent_total": 100}}})  # fmt: skip
    r = by_measure(secondary.ratios(s), "P1 vs P0", secondary.TOTALS.format(c="subagent_total"))
    assert (r.tasks, r.estimate) == (2, pytest.approx(0.5))
