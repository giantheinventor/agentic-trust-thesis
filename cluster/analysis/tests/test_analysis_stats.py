"""The statistics of analysis-plan.md, "Tests", on worked examples whose answers were found by hand or come from the
plan: the geometric-mean ratio, the sign-flip test, Wilcoxon's signed-rank test, Holm's correction, the paired bootstrap
and the smallest detectable change."""

import math

import pytest

from analysis import stats

# The worked example: five tasks' ratios of P1's frontier tokens to P0's.
RATIOS = [0.80, 1.10, 0.90, 0.80, 1.10]
LOGS = [math.log(r) for r in RATIOS]


def test_the_estimate_is_the_geometric_mean_of_the_tasks_ratios():
    assert stats.geometric_mean_ratio(LOGS) == pytest.approx(0.9303, abs=1e-4)


def test_the_sign_flip_test_counts_the_name_swaps_as_far_from_one_as_the_result():
    # 10 of the 32 ways to swap the names task by task give an average at least as far from 1 (counted by hand)
    assert stats.sign_flip_p(LOGS, "example") == pytest.approx(10 / 32)


def test_with_many_tasks_the_swaps_are_drawn_at_random_and_a_consistent_drop_stands_out():
    drop = [math.log(0.85)] * 20  # 2^20 swaps: random ones; only 2 of them are as far from 1
    assert stats.sign_flip_p(drop, "drop") == pytest.approx(1 / 10_001, abs=2e-4)
    assert stats.sign_flip_p(drop, "drop") == stats.sign_flip_p(drop, "drop")  # the same label, the same draws


def test_a_result_of_exactly_one_is_as_far_as_every_swap():
    balanced = [math.log(1.1), math.log(1 / 1.1)] * 10
    assert stats.sign_flip_p(balanced, "balanced") == 1.0


def test_wilcoxon_on_five_rising_differences_is_two_of_thirty_two():
    assert stats.wilcoxon_p([0.1, 0.2, 0.3, 0.4, 0.5]) == pytest.approx(2 / 32)


def test_wilcoxon_counts_the_rank_sums_as_far_from_their_mean():
    # ranks 1..8, the negative ones 2 and 6: W- = 8. Subsets of 1..8 with a sum of at most 8: 25 (by hand), on each side
    assert stats.wilcoxon_p([0.1, -0.2, 0.3, 0.4, 0.5, -0.6, 0.7, 0.8]) == pytest.approx(2 * 25 / 256)


def test_wilcoxon_drops_tasks_without_a_difference():
    assert stats.wilcoxon_p([0.0, 0.1, 0.2, 0.3, 0.4, 0.5]) == pytest.approx(2 / 32)
    assert stats.wilcoxon_p([0.0, 0.0]) is None


def test_holm_multiplies_the_smallest_p_by_the_number_of_tests_and_keeps_the_order():
    adjusted = stats.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.005})
    assert adjusted == pytest.approx({"d": 0.02, "a": 0.03, "c": 0.06, "b": 0.06})
    assert stats.holm({"a": 0.5, "b": 0.6}) == pytest.approx({"a": 1.0, "b": 1.0})


def test_the_interval_is_the_2_5th_and_97_5th_percentile():
    assert stats.interval([float(x) for x in range(101)]) == pytest.approx((2.5, 97.5))


def test_the_bootstrap_interval_of_the_geometric_mean_lies_within_the_tasks_ratios():
    b = stats.bootstrap(len(LOGS), lambda idx: stats.geometric_mean_ratio([LOGS[i] for i in idx]), "example")
    assert b.low is not None and b.high is not None and 0.80 <= b.low < 0.9303 < b.high <= 1.10
    assert b.undefined == 0
    again = stats.bootstrap(len(LOGS), lambda idx: stats.geometric_mean_ratio([LOGS[i] for i in idx]), "example")
    assert (again.low, again.high) == (b.low, b.high)


def test_a_constant_has_no_spread():
    b = stats.bootstrap(4, lambda idx: 2.0, "constant")
    assert (b.low, b.high) == (2.0, 2.0)


def test_resamples_without_a_value_are_left_out_and_counted():
    b = stats.bootstrap(3, lambda idx: None if 0 not in idx else 1.0, "undefined")
    assert (b.low, b.high) == (1.0, 1.0)
    assert 0 < b.undefined < stats.REPS  # a resample misses task 0 with chance (2/3)^3


def test_the_repository_bootstrap_resamples_whole_repositories():
    seen = []

    def stat(idx):
        seen.append(idx)
        return float(len(idx))

    stats.bootstrap(3, stat, "repos", groups=[[0, 1], [2]], reps=200)
    assert all(idx.count(0) == idx.count(1) for idx in seen)
    assert any(len(idx) == 4 for idx in seen) and any(len(idx) == 2 for idx in seen)


def test_t_quantiles_match_the_tables():
    assert stats.t_quantile(0.975, 10) == pytest.approx(2.2281, abs=1e-4)
    assert stats.t_quantile(0.975, 1) == pytest.approx(12.7062, abs=1e-3)
    assert 0.8446 < stats.t_quantile(0.80, 90) < 0.8477  # between the tables' 120 and 60 degrees of freedom
    assert stats.t_quantile(0.5, 7) == pytest.approx(0.0, abs=1e-9)


def test_the_smallest_detectable_change_is_the_plans():
    # analysis-plan.md, "Tests": 91 tasks and a spread of 0.6 give about 20 % for the nine tests, 16 % uncorrected
    decrease, increase = stats.detectable(0.6, 91, 0.05)
    assert round(100 * decrease) == 16 and increase > decrease
    decrease, _ = stats.detectable(0.6, 91, 0.05 / 9)
    assert round(100 * decrease) in (20, 21)


def test_a_single_task_has_no_interval_and_a_single_repository_none_either():
    # one task resampled is always itself: a point, not an interval, and no verdict may rest on it
    assert stats.bootstrap(1, lambda idx: 0.92, "one") == stats.Bootstrap(None, None, 0)
    assert stats.bootstrap(3, lambda idx: 1.0, "one repo", groups=[[0, 1, 2]]) == stats.Bootstrap(None, None, 0)
