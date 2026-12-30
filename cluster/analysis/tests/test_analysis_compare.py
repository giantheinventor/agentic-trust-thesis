"""The comparisons (analysis/compare.py; analysis-plan.md, "Tests" and "Other measures") on hand-made studies: which
tasks a comparison pairs, the nine tests and Holm's family, the noise label, the quality rule, and the sensitivity
checks."""

import math

import pytest

from analysis import compare
from analysis.load import Task
from analysis.tests.made_study import same, study

TASKS = [f"t{i}" for i in range(6)]


def everything(rows):
    """The quality rule's rows over all tasks, not a subgroup."""
    return [q for q in rows if q.subset == compare.ALL_TASKS]


def test_a_comparison_pairs_the_two_variants_task_by_task():
    s = study({"b": {"t1": {"frontier_total": 1000}, "t2": {"frontier_total": 400}},
               "p0": {"t1": {"frontier_total": 500}, "t2": {"frontier_total": 800}}})  # fmt: skip
    r = compare.ratio_row(s, ("p0", "b"), "frontier_total")
    assert r.tasks == 2
    assert r.estimate == pytest.approx(math.sqrt(0.5 * 2.0))  # the geometric mean of 0.5 and 2


def test_a_task_without_a_result_in_either_variant_leaves_and_is_counted_with_why():
    s = study({"b": same(TASKS) | {"t5": {"stop_reason": "infrastructure"}},
               "p0": same(TASKS[:5]) | {"t3": {"frontier_total": None}}})  # fmt: skip
    r = compare.ratio_row(s, ("p0", "b"), "frontier_total")
    assert (r.tasks, r.left_out) == (4, 2)
    assert r.left_out_why == "p0: 1 no trial, 1 unknown; b: 1 unrunnable"


def test_a_task_without_subagent_context_leaves_the_subagent_comparison_only():
    s = study({"p0": same(TASKS), "p1": same(TASKS) | {"t0": {"subagent_total": 0}}})
    assert compare.ratio_row(s, ("p1", "p0"), "subagent_total").left_out_why == "p1: 1 no subagent context"
    assert compare.ratio_row(s, ("p1", "p0"), "frontier_total").left_out == 0


def test_the_nine_tests_are_corrected_together_and_a_variant_that_didnt_run_leaves_the_family():
    s = study({v: same(TASKS) for v in ("b", "p0", "p1", "p2", "p3")})  # no P4: its two tests leave
    rows = compare.nine_tests(s)
    assert [(r.comparison, r.measure) for r in rows] == [
        ("P0 vs B", "frontier_total"), ("P1 vs P0", "frontier_total"), ("P2 vs P0", "frontier_total"),
        ("P3 vs P2", "frontier_total"), ("P1 vs P0", "subagent_total"), ("P2 vs P0", "subagent_total"),
        ("P3 vs P2", "subagent_total")]  # fmt: skip


def test_holm_corrects_over_the_tests_that_ran():
    drop = {t: {"frontier_total": 500 + i} for i, t in enumerate(TASKS)}  # P0 halves B's tokens on every task
    s = study({"b": same(TASKS), "p0": drop})
    (r,) = compare.nine_tests(s)
    assert r.p == pytest.approx(2 / 64)  # 6 tasks: only the result and its mirror image are as far from 1
    assert r.p_holm == r.p  # the one test that ran is a family of one
    assert r.noise == ""


def test_a_difference_the_paired_test_doesnt_tell_from_no_difference_is_labelled_noise():
    mixed = {t: {"frontier_total": 900 if i % 2 else 1100} for i, t in enumerate(TASKS)}
    s = study({"b": same(TASKS), "p0": mixed})
    (r,) = compare.nine_tests(s)
    assert r.p_holm is not None and r.p_holm >= 0.05 and r.noise == compare.NOISE


def test_outside_the_nine_tests_the_noise_label_follows_the_interval():
    s = study({"b": same(TASKS, compute_pflop=1.0),
               "p0": {t: {"compute_pflop": 2.0 + i / 10} for i, t in enumerate(TASKS)}})  # fmt: skip
    r = compare.ratio_row(s, ("p0", "b"), "compute_pflop", test=False)
    assert r.low is not None and r.low > 1 and r.noise == "" and r.p is None


def test_the_quality_rule_labels_a_whole_interval_below_minus_ten_points_a_quality_cost():
    s = study({"b": same(TASKS, resolved=True), "p0": same(TASKS, resolved=False)})
    (q,) = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert (q.difference_points, q.high, q.label) == (-100.0, -100.0, compare.QUALITY_COST)


def test_the_quality_rule_labels_a_whole_interval_above_minus_ten_points_no_loss_larger_than_ten():
    s = study({"b": same(TASKS, resolved=True), "p0": same(TASKS, resolved=True)})
    (q,) = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert (q.low, q.label) == (0.0, compare.NO_LOSS)


def test_the_quality_rule_otherwise_says_a_loss_of_ten_points_isnt_ruled_out():
    s = study({"b": same(TASKS, resolved=True), "p0": same(TASKS, resolved=True) | {"t0": {"resolved": False}}})
    (q,) = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert q.low is not None and q.high is not None and q.low < -10 < q.high
    assert q.label == compare.NOT_RULED_OUT


def test_every_p_variant_is_also_held_against_b_for_quality_with_its_frontier_ratio_beside():
    s = study({v: same(TASKS) for v in ("b", "p0", "p1")})
    rows = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert [q.comparison for q in rows] == ["P0 vs B", "P1 vs P0", "P1 vs B"]
    assert all(q.frontier_estimate == pytest.approx(1.0) for q in rows)


def test_the_sensitivity_check_drops_tasks_with_a_time_out_or_cap_hit_in_either_variant():
    s = study({"b": same(TASKS) | {"t0": {"stop_reason": "time-out"}},
               "p0": same(TASKS) | {"t1": {"stop_reason": "cap hit"}}})  # fmt: skip
    (r,) = compare.nine_tests(s, compare.WITHOUT_LIMITS, compare.without_limits(s))
    assert (r.tasks, r.removed) == (4, 2)


def test_the_sensitivity_check_drops_tasks_retried_in_either_variant():
    tried = [{"task": "t0", "variant": "p0", "attempt": 2}, {"task": "t0", "variant": "p0", "attempt": 1},
             {"task": "t1", "variant": "p1", "attempt": 2}]  # fmt: skip
    s = study({"b": same(TASKS), "p0": same(TASKS), "p1": same(TASKS)}, attempts=tried)
    rows = compare.nine_tests(s, compare.WITHOUT_RETRIES, compare.without_retries(s))
    assert [(r.comparison, r.measure, r.removed) for r in rows] == [
        ("P0 vs B", "frontier_total", 1), ("P1 vs P0", "frontier_total", 2), ("P1 vs P0", "subagent_total", 2)]


def test_the_quality_difference_has_the_noise_label_when_its_interval_holds_zero():
    s = study({"b": same(TASKS, resolved=True), "p0": same(TASKS, resolved=True) | {"t0": {"resolved": False}}})
    (q,) = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert q.noise == compare.NOISE


def test_the_quality_rule_is_repeated_on_the_subgroups_reported_apart():
    tasks = {t: Task(t, interface="spec" if t == "t0" else "none", created_at="2026-05-01") for t in TASKS}
    s = study({"b": same(TASKS), "p0": same(TASKS) | {"t0": {"resolved": False}}}, tasks=tasks)
    spec = next(q for q in compare.quality_rows(s, compare.nine_tests(s)) if q.subset == "interface: spec")
    assert (spec.tasks, spec.difference_points, spec.label) == (1, -100.0, "")  # one task: no interval, no label


def test_a_test_whose_variants_ran_stays_in_holms_family_without_a_task():
    s = study({"b": same(TASKS), "p0": same(TASKS, subagent_total=0),
               "p1": {t: {"frontier_total": 500 + i, "subagent_total": 0} for i, t in enumerate(TASKS)}})
    rows = {(r.comparison, r.measure): r for r in compare.nine_tests(s)}
    assert rows[("P1 vs P0", "subagent_total")].p is None  # no task with subagent context in both
    halved = rows[("P1 vs P0", "frontier_total")]
    # a family of 3: P0 vs B, P1 vs P0 and the one without a task
    assert halved.p is not None and halved.p_holm == pytest.approx(min(1.0, halved.p * 3))
