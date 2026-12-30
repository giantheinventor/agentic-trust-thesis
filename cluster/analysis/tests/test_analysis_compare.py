"""The comparisons (analysis/compare.py; analysis-plan.md, "Tests" and "Other measures") on hand-made studies: which
tasks a comparison pairs, the nine tests and Holm's family, the noise label, the quality rule, and the sensitivity
checks."""

import math

import pytest

from analysis import compare
from analysis.load import Study, Task
from analysis.tests.made_study import Trials, repeated, same, study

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


def eleven_repetitions(failed: dict[str, int]) -> Study:
    """B solves every task in all eleven repetitions, P0 fails each task in as many as given."""
    return repeated(*({"b": same(list(failed)), "p0": {t: {"resolved": i >= n} for t, n in failed.items()}}
                      for i in range(11)))  # fmt: skip


def test_a_loss_the_interval_shows_to_be_smaller_than_ten_points_is_called_a_loss():
    s = eleven_repetitions({t: 1 for t in TASKS})  # one of eleven on every task: 9 points, whichever tasks are drawn
    (q,) = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert (q.low, q.high) == (pytest.approx(-100 / 11), pytest.approx(-100 / 11))
    assert (q.label, q.noise) == ("a quality loss, but smaller than 10 points", "")


def test_a_certain_loss_that_may_be_larger_than_ten_points_is_called_a_loss_too():
    s = eleven_repetitions({t: 3 if i < 2 else 1 for i, t in enumerate(TASKS)})  # 27 points on two tasks, else 9
    (q,) = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert q.low is not None and q.high is not None and q.low < -10 < q.high < 0
    assert q.label == "a quality loss, possibly larger than 10 points"


def test_every_p_variant_is_also_held_against_b_for_quality_with_its_frontier_ratio_beside():
    s = study({v: same(TASKS) for v in ("b", "p0", "p1")})
    rows = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert [q.comparison for q in rows] == ["P0 vs B", "P1 vs P0", "P1 vs B"]
    assert all(q.frontier_estimate == pytest.approx(1.0) for q in rows)


def test_the_sensitivity_check_drops_tasks_with_a_time_out_or_cap_hit_in_either_variant():
    s = study({"b": same(TASKS) | {"t0": {"stop_reason": "time-out"}},
               "p0": same(TASKS) | {"t1": {"stop_reason": "cap hit"}}})  # fmt: skip
    (r,) = compare.nine_tests(s, compare.WITHOUT_LIMITS, compare.without_limits)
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


# ------------------------------------------------------------------------------------------ several repetitions


def test_a_tasks_value_in_a_ratio_is_the_geometric_mean_of_its_trials():
    s = repeated({"b": {"t0": {"frontier_total": 100}}, "p0": {"t0": {"frontier_total": 100}}},
                 {"b": {"t0": {"frontier_total": 400}}, "p0": {"t0": {"frontier_total": 900}}})  # fmt: skip
    r = compare.ratio_row(s, ("p0", "b"), "frontier_total")
    assert (r.tasks, r.estimate) == (1, pytest.approx(300 / 200))


def test_a_trial_without_subagent_context_leaves_its_tasks_average_and_the_task_only_without_another_trial():
    used, unused = {"subagent_total": 400}, {"subagent_total": 0}
    s = repeated({"p0": {"t0": used, "t1": used}, "p1": {"t0": unused, "t1": unused}},
                 {"p0": {"t0": used, "t1": used}, "p1": {"t0": {"subagent_total": 200}, "t1": unused}})  # fmt: skip
    r = compare.ratio_row(s, ("p1", "p0"), "subagent_total")
    assert (r.tasks, r.estimate) == (1, pytest.approx(0.5))
    assert (r.left_out, r.left_out_why) == (1, "p1: 1 no subagent context")


def test_solved_is_the_share_of_the_tasks_trials_that_solved_it():
    solved, failed = {"resolved": True}, {"resolved": False}
    s = repeated({"b": {"t0": solved, "t1": solved}, "p0": {"t0": solved, "t1": failed}},
                 {"b": {"t0": solved, "t1": solved}, "p0": {"t0": failed, "t1": failed}})  # fmt: skip
    (q,) = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert (q.tasks, q.solved_a, q.solved_b, q.difference_points) == (2, 0.25, 1.0, -75.0)


def test_a_time_out_or_cap_hit_that_was_never_graded_counts_as_not_solved():
    s = study({"b": same(["t0", "t1", "t2"]),
               "p0": {"t0": {"stop_reason": "cap hit", "resolved": None}, "t1": {"resolved": None}, "t2": {}}})
    (q,) = everything(compare.quality_rows(s, compare.nine_tests(s)))
    assert (q.tasks, q.solved_a, q.left_out_why) == (2, 0.5, "p0: 1 unknown")  # t1 finished: its grade is missing


def test_two_trials_of_a_task_in_a_variant_are_an_error_only_within_one_repetition():
    trial = {"trial": "t__b", "task": "t", "variant": "b", "stop_reason": "finished"}
    with pytest.raises(ValueError, match="more than one trial"):
        Study([{"repetition": "main", **trial}, {"repetition": "main", **trial}])
    both = Study([{"repetition": "main", **trial}, {"repetition": "main-2", **trial}])
    assert both.repetitions == ["main", "main-2"] and len(both.trials_of("b")) == 2


def one_check(s: Study, check: str) -> compare.RatioRow:
    """A check's test of P0 against B, the only one of the nine these studies have."""
    (r,) = compare.nine_tests(s, check, dict(compare.checks(s))[check])
    return r


def test_a_check_takes_out_the_trials_concerned_and_the_task_only_without_another_trial():
    out = {"stop_reason": "time-out", "frontier_total": 9000}
    s = repeated({"b": same(["t0", "t1"]), "p0": {"t0": out, "t1": out}},
                 {"b": same(["t0", "t1"]), "p0": {"t0": {"frontier_total": 500}, "t1": out}})  # fmt: skip
    r = one_check(s, compare.WITHOUT_LIMITS)
    assert (r.tasks, r.estimate, r.removed) == (1, pytest.approx(0.5), 1)


def test_a_retry_counts_for_its_own_repetition_only():
    first: Trials = {"b": same(["t0"]), "p0": {"t0": {"frontier_total": 4000}}}
    second: Trials = {"b": same(["t0"]), "p0": {"t0": {"frontier_total": 500}}}
    s = repeated(first, second, attempts=[{"task": "t0", "variant": "p0", "attempt": 2}])  # main's trial
    r = one_check(s, compare.WITHOUT_RETRIES)
    assert (r.tasks, r.estimate, r.removed) == (1, pytest.approx(0.5), 0)


def test_the_side_analysis_keeps_the_trials_in_which_the_protocol_held():
    held = {"subagent_share": 0.9, "shell_write_violations": 0, "frontier_total": 500}
    own_work = {"subagent_share": 0.1, "shell_write_violations": 0, "frontier_total": 4000}
    s = repeated({"b": same(["t0"]), "p0": {"t0": held}}, {"b": same(["t0"]), "p0": {"t0": own_work}})
    r = one_check(s, compare.PROTOCOL_HELD)
    assert (r.tasks, r.estimate, r.removed) == (1, pytest.approx(0.5), 0)
