"""The secondary measures and other views (analysis/secondary.py; analysis-plan.md, "Other measures"): the ratio of
totals, frontier context per resolved task, the break-even ratio, handover measures averaged per task, the
solved-in-both view and the subgroups."""

import math

import pytest

from analysis import secondary
from analysis.load import Task
from analysis.tests.made_study import repeated, same, study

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
    s = study({"p0": same(TASKS[:1]), "p1": same(TASKS[:1])}, handovers=[
        {"trial": "t0__p0", "started": True, "brief_tokens": 100},
        {"trial": "t0__p0", "started": True, "brief_tokens": 300},
        {"trial": "t0__p1", "started": True, "brief_tokens": 100},
        {"trial": "t0__p1", "started": False, "brief_tokens": 900}])  # fmt: skip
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


# ------------------------------------------------------------------------------------------ several repetitions


def test_a_trials_handovers_are_its_own_repetitions():
    # the trials of both repetitions have the same name; their briefs: 100 and 400 in P0, 100 and 100 in P1
    brief = {"started": True, "brief_tokens": 100}
    s = repeated({"p0": same(["t0"]), "p1": same(["t0"])}, {"p0": same(["t0"]), "p1": same(["t0"])}, handovers=[
        {"trial": "t0__p0", **brief}, {"trial": "t0__p1", **brief},
        {"repetition": "main-2", "trial": "t0__p0", "started": True, "brief_tokens": 400},
        {"repetition": "main-2", "trial": "t0__p1", **brief}])  # fmt: skip
    r = by_measure(secondary.ratios(s), "P1 vs P0", secondary.PER_HANDOVER.format(c="brief_tokens"))
    assert r.estimate == pytest.approx(100 / 200)  # the geometric mean of 100 and 400, not the mean over all briefs


def test_totals_and_per_resolved_task_use_each_tasks_ordinary_mean():
    failed = {"resolved": False}
    s = repeated({"b": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 300}},
                  "p0": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 100, **failed}}},
                 {"b": {"t0": {"frontier_total": 300}, "t1": {"frontier_total": 300}},
                  "p0": {"t0": {"frontier_total": 100}, "t1": {"frontier_total": 300}}})  # fmt: skip
    rows = secondary.ratios(s)
    # B's mean tokens: 200 + 300; P0's: 100 + 200
    assert by_measure(rows, "P0 vs B", secondary.TOTALS.format(c="frontier_total")).estimate == pytest.approx(300 / 500)
    # B solved 1 + 1 tasks, P0 1 + 0.5
    assert by_measure(rows, "P0 vs B", secondary.PER_RESOLVED).estimate == pytest.approx((300 / 1.5) / (500 / 2))


def test_a_trial_without_subagent_context_counts_as_zero_in_its_tasks_mean():
    s = repeated({"p0": {"t0": {"subagent_total": 100}}, "p1": {"t0": {"subagent_total": 0}}},
                 {"p0": {"t0": {"subagent_total": 100}}, "p1": {"t0": {"subagent_total": 100}}})  # fmt: skip
    r = by_measure(secondary.ratios(s), "P1 vs P0", secondary.TOTALS.format(c="subagent_total"))
    assert (r.tasks, r.estimate) == (1, pytest.approx(0.5))


def test_the_break_even_ratio_adds_up_the_tasks_means():
    s = repeated({"b": {"t0": {"frontier_computed": 900}},
                  "p0": {"t0": {"frontier_computed": 500, "subagent_computed": 1000}}},
                 {"b": {"t0": {"frontier_computed": 1100}},
                  "p0": {"t0": {"frontier_computed": 700, "subagent_computed": 3000}}})  # fmt: skip
    (r,) = secondary.break_even(s)
    assert (r.tasks, r.estimate) == (1, pytest.approx((1000 - 600) / 2000))


def outcomes(b: dict[str, int], p0: dict[str, int], n: int, b_tokens: dict[str, float], p0_tokens: dict[str, float]):
    """n repetitions of B and P0 in which a task is solved in its first b (or p0) ones, with these tokens; a trial
    that didn't solve it has a million, which nothing here may count."""
    def trial(solved: bool, tokens: float) -> dict:
        return {"resolved": solved, "frontier_total": tokens if solved else 1_000_000}

    return repeated(*[{"b": {t: trial(i < k, b_tokens[t]) for t, k in b.items()},
                       "p0": {t: trial(i < k, p0_tokens[t]) for t, k in p0.items()}} for i in range(n)])  # fmt: skip


def test_solved_in_both_weights_each_task_by_the_share_of_trial_pairs_that_both_solved():
    # the ticket's example, t0: 5 of 5 and 3 of 5 give 15 of 25 pairs. t1: 1 of 5 and 5 of 5. t2: never in P0
    s = outcomes({"t0": 3, "t1": 5, "t2": 5}, {"t0": 5, "t1": 1, "t2": 0}, 5, {"t0": 100, "t1": 100, "t2": 100},
                 {"t0": 50, "t1": 200, "t2": 100})  # fmt: skip
    (r,) = secondary.solved_in_both(s)
    assert r.both == pytest.approx(0.6 + 0.2)
    assert r.only_a == pytest.approx(0.4 + 0.0)  # P0 alone: t0 5/5 × 2/5
    assert r.only_b == pytest.approx(0.0 + 0.8 + 1.0)  # B alone: t1 4/5 × 5/5, t2
    assert r.neither == pytest.approx(0.0)
    assert (r.weighted_tasks, r.tasks) == (2, 2)
    # t0 halves the tokens with weight 0.6, t1 doubles them with 0.2: 2^((-0.6 + 0.2) / 0.8)
    assert r.estimate == pytest.approx(2**-0.5)
    assert (r.low, r.high) == (pytest.approx(0.5), pytest.approx(2.0))  # t0 or t1 alone, whatever their weights


def test_solved_in_both_compares_the_geometric_mean_of_the_solved_trials():
    s = repeated({"b": {"t0": {"frontier_total": 100}}, "p0": {"t0": {"frontier_total": 100}}},
                 {"b": {"t0": {"frontier_total": 400}}, "p0": {"t0": {"frontier_total": 9, "resolved": False}}})
    (r,) = secondary.solved_in_both(s)
    assert (r.both, r.only_b, r.estimate) == (0.5, 0.5, pytest.approx(100 / 200))


TYPES = ("cached_offline", "uncached_offline", "output", "reasoning", "computed", "total")


def tokens(agent: str, *counts: int) -> dict[str, int]:
    """One agent's tokens by type: cached input, uncached input, output, reasoning."""
    cached, *new = counts
    return {f"{agent}_{c}": n for c, n in zip(TYPES, (*counts, sum(new), cached + sum(new)), strict=True)}


def token_type(rows, comparison, agent, kind):
    return next(r for r in rows if (r.comparison, r.agent, r.type) == (comparison, agent, kind))


def test_each_token_type_is_compared_task_by_task_so_a_large_task_counts_no_more_than_a_small_one():
    # P0 halves the cached input of the small task and leaves the large one as it is. The sums would hide it.
    s = study({"b": {"t0": tokens("frontier", 100, 10, 4, 6), "t1": tokens("frontier", 9900, 10, 4, 6)},
               "p0": {"t0": tokens("frontier", 50, 10, 4, 6), "t1": tokens("frontier", 9900, 20, 4, 6)}})  # fmt: skip
    rows = secondary.token_types(s)
    cached = token_type(rows, "P0 vs B", "frontier", "cached input")
    assert (cached.tasks, cached.estimate) == (2, pytest.approx(math.sqrt(0.5)))
    assert token_type(rows, "P0 vs B", "frontier", "uncached input").estimate == pytest.approx(math.sqrt(2))
    assert token_type(rows, "P0 vs B", "frontier", "output").estimate == pytest.approx(1)
    assert token_type(rows, "P0 vs B", "frontier", "reasoning").estimate == pytest.approx(1)
    assert token_type(rows, "P0 vs B", "frontier", "newly computed").estimate == pytest.approx(math.sqrt(30 / 20))


def test_a_types_share_is_of_all_the_variants_tokens():
    s = study({"b": {"t0": tokens("frontier", 90, 5, 2, 3), "t1": tokens("frontier", 870, 15, 8, 7)},
               "p0": {"t0": tokens("frontier", 80, 10, 5, 5), "t1": tokens("frontier", 60, 20, 10, 10)}})  # fmt: skip
    r = token_type(secondary.token_types(s), "P0 vs B", "frontier", "cached input")
    assert (r.share_a, r.share_b) == (pytest.approx(140 / 200), pytest.approx(960 / 1000))


def test_a_token_types_task_value_is_averaged_over_its_repetitions_first():
    b = {"t0": tokens("frontier", 100, 1, 1, 1)}
    s = repeated({"b": b, "p0": {"t0": tokens("frontier", 50, 1, 1, 1)}},
                 {"b": b, "p0": {"t0": tokens("frontier", 200, 1, 1, 1)}})  # fmt: skip
    r = token_type(secondary.token_types(s), "P0 vs B", "frontier", "cached input")
    assert (r.tasks, r.estimate) == (1, pytest.approx(1.0))  # the geometric mean of 50 and 200 is 100


def test_the_subagents_token_types_are_compared_between_p_variants_only():
    p = tokens("frontier", 100, 1, 1, 1)
    s = study({"b": {"t0": p}, "p0": {"t0": p | tokens("subagent", 100, 10, 5, 5)},
               "p1": {"t0": p | tokens("subagent", 300, 10, 5, 5)}})  # fmt: skip
    rows = secondary.token_types(s)
    assert {r.comparison for r in rows if r.agent == "subagent"} == {"P1 vs P0"}
    assert token_type(rows, "P1 vs P0", "subagent", "cached input").estimate == pytest.approx(3)
    assert token_type(rows, "P1 vs P0", "subagent", "all types").estimate == pytest.approx(320 / 120)


def test_the_setup_s_share_is_its_mean_over_the_main_agent_s_mean_each_over_the_trials_where_it_is_known():
    # a trial without an implement handover has no setup, but its main agent's tokens count in their mean
    s = repeated({"p0": {"t1": {"setup_tokens": 30, "frontier_total": 100}, "t2": {"setup_tokens": 10,
                                                                                  "frontier_total": 100}}},
                 {"p0": {"t1": {"setup_tokens": None, "frontier_total": 400}, "t2": {"setup_tokens": 20,
                                                                                    "frontier_total": None}}})
    (row,) = [r for r in secondary.setup_share_rows(s) if r.variant == "p0"]
    assert (row.setup_trials, row.frontier_trials, row.setup_mean, row.frontier_mean, row.share) == (3, 3, 20, 200, 0.1)
