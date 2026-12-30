"""The per-variant description and counts (analysis/describe.py): every measure with an interval, and the numbers the
plan and decisions.md ask to report per variant: stop reasons, unrunnable trials, collection errors, retries and what
interrupted attempts used, tasks without subagent context, trials without an implement handover."""

import pytest

from analysis import describe
from analysis.tests.made_study import same, study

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
