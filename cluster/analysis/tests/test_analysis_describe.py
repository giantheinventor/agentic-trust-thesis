"""The per-variant description and counts (analysis/describe.py): every measure with an interval, and the numbers the
plan and decisions.md ask to report per variant: stop reasons, unrunnable trials, collection errors, retries and what
interrupted attempts used, tasks without subagent context, trials without an implement handover."""

import pytest

from analysis import compare, describe
from analysis.tests.made_study import repeated, same, study

TASKS = ["t0", "t1", "t2"]


def test_each_variant_has_its_counts():
    tried = [{"task": "t0", "variant": "p0", "attempt": 1, "stop_reason": "infrastructure", "seconds": 60,
              "frontier_total": 1000, "subagent_total": 10},
             {"task": "t0", "variant": "p0", "attempt": 2, "stop_reason": "finished", "seconds": 600,
              "frontier_total": 5000, "subagent_total": 50}]  # fmt: skip
    s = study({"p0": same(TASKS, implement_handovers=1) | {"t1": {"stop_reason": "time-out", "subagent_total": 0},
                                                             "t2": {"stop_reason": "infrastructure"}}}, attempts=tried)
    (c,) = describe.count_rows(s)
    assert (c.trials, c.unrunnable, c.finished, c.time_out) == (3, 1, 1, 1)
    assert (c.retried, c.interrupted_attempts, c.interrupted_seconds, c.interrupted_frontier_total) == (1, 1, 60, 1000)
    assert (c.no_subagent_context, c.no_implement_handover) == (1, 1)


def test_every_measure_is_described_per_variant_with_an_interval():
    s = study({"b": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 300}, "t2": {"frontier_total": None}}})
    row = next(r for r in describe.describe_rows(s) if r.variant == "b" and r.column == "frontier_total")
    assert (row.known, row.mean, row.median) == (2, 200.0, 200.0)
    assert row.low is not None and row.high is not None and 100 <= row.low <= row.high <= 300
    flag = next(r for r in describe.describe_rows(s) if r.column == "resolved")
    assert flag.mean == pytest.approx(1.0)


# ------------------------------------------------------------------------------------------ several repetitions


def test_a_variants_description_is_over_all_its_trials_and_its_interval_draws_tasks():
    # three repetitions of two tasks: a resample holds t0 alone, t1 alone or both, and nothing in between
    s = repeated(*[{"b": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 300}}}] * 3)
    row = next(r for r in describe.describe_rows(s) if r.column == "frontier_total")
    assert (row.trials, row.known, row.mean, row.low, row.high, row.median) == (6, 6, 200.0, 100.0, 300.0, 200.0)


def test_an_ungraded_cap_hit_is_described_as_not_solved_and_still_counted_as_not_graded():
    s = study({"b": {"t0": {}, "t1": {"stop_reason": "cap hit", "resolved": None}}})
    row = next(r for r in describe.describe_rows(s) if r.column == "resolved")
    assert (row.known, row.mean) == (2, 0.5)
    (c,) = describe.count_rows(s)
    assert (c.resolved, c.not_graded) == (1, 1)


def test_a_task_retried_in_two_repetitions_is_two_retried_trials():
    again = {"task": "t0", "variant": "b", "attempt": 2, "stop_reason": "finished"}
    s = repeated({"b": same(TASKS)}, {"b": same(TASKS)}, attempts=[again, {"repetition": "main-2", **again}])
    (c,) = describe.count_rows(s)
    assert (c.trials, c.retried) == (6, 2)


def test_each_checks_trials_are_counted_per_variant_with_how_many_each_task_has():
    late = {"stop_reason": "time-out"}
    s = repeated({"b": same(TASKS), "p0": same(TASKS) | {"t0": late}},
                 {"b": same(TASKS), "p0": same(TASKS) | {"t0": late, "t1": late}},
                 {"b": same(TASKS), "p0": same(TASKS) | {"t0": late, "t2": {"stop_reason": "infrastructure"}}})
    rows = {(r.check, r.variant): r for r in describe.repetition_rows(s)}
    everything = rows[(compare.MAIN, "p0")]
    assert (everything.trials, everything.removed, everything.tasks) == (8, 0, 3)
    assert everything.per_task == "3 on 2 tasks, 2 on 1 task"
    check = rows[(compare.WITHOUT_LIMITS, "p0")]
    assert (check.trials, check.removed, check.tasks) == (4, 4, 2)  # t0 has no trial left
    assert rows[(compare.WITHOUT_LIMITS, "b")].per_task == "3 on 3 tasks"
