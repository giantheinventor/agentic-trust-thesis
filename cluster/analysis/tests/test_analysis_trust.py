"""The trust and contract tables (analysis/trust.py; analysis-plan.md, "Trust in correct and wrong returns" and
"Contract tests") on hand-made studies: the four cells per variant, the shares with their intervals, the comparison of
shares between variants, and the contracts' validity as a range."""

import pytest

from analysis import trust
from analysis.tests.made_study import repeated, same, study

CORRECT_ACCEPTED = {"first_correct_return": 1, "first_correct_cell": "accepted", "under_reliance": False}
CORRECT_CHANGED = {"first_correct_return": 1, "first_correct_cell": "checked and changed", "under_reliance": True}
CORRECT_CUT_OFF = {"first_correct_return": 1, "first_correct_cell": "accepted", "under_reliance": None,
                   "stop_reason": "time-out"}  # fmt: skip
WRONG_ACCEPTED = {"last_return_correct": False, "last_return_cell": "accepted", "over_reliance": True}
WRONG_CHECKED = {"last_return_correct": False, "last_return_cell": "checked and kept", "over_reliance": True}
WRONG_REPAIRED = {"last_return_correct": False, "last_return_cell": "checked and kept", "over_reliance": False}


def test_each_variant_has_the_four_cells_for_its_first_correct_returns_and_the_left_out_counted():
    s = study({"p1": {"t0": CORRECT_ACCEPTED, "t1": CORRECT_ACCEPTED, "t2": CORRECT_CHANGED, "t3": CORRECT_CUT_OFF,
                      "t4": {}}})  # fmt: skip
    correct = next(r for r in trust.cell_rows(s) if r.returns == trust.CORRECT)
    assert (correct.trials, correct.left_out) == (3, 1)
    assert (correct.accepted, correct.overrode_unchecked, correct.checked_and_kept, correct.checked_and_changed) == \
        (2, 0, 0, 1)  # fmt: skip
    assert (correct.cases, correct.reliance) == (1, pytest.approx(1 / 3))  # under-reliance: the right-hand column


def test_wrong_last_returns_have_their_cells_and_over_reliance():
    # t2's task was resolved in the end (the measures' flag says no over-reliance): it stays in its cell and the share
    s = study({"p1": {"t0": WRONG_ACCEPTED, "t1": WRONG_CHECKED, "t2": WRONG_REPAIRED, "t3": CORRECT_ACCEPTED}})
    wrong = next(r for r in trust.cell_rows(s) if r.returns == trust.WRONG)
    assert (wrong.trials, wrong.accepted, wrong.checked_and_kept) == (3, 1, 2)
    assert (wrong.cases, wrong.reliance) == (2, pytest.approx(2 / 3))  # over-reliance: kept, and not resolved


def test_a_share_comes_with_an_interval_from_resampling_tasks():
    s = study({"p1": {"t0": CORRECT_ACCEPTED, "t1": CORRECT_CHANGED, "t2": CORRECT_ACCEPTED, "t3": {}}})
    row = next(r for r in trust.share_rows(s) if r.variant == "p1" and r.measure == "under-reliance")
    assert (row.count, row.of, row.share) == (1, 3, pytest.approx(1 / 3))
    assert row.low == 0.0 and row.high == 1.0


def test_the_acceptance_rate_pools_the_returns_of_the_variants_trials():
    s = study({"p0": {"t0": {"accepted_returns": 1, "returns": 2, "returns_cut_off": 0, "acceptance_rate": 0.5},
                      "t1": {"accepted_returns": 0, "returns": 2, "returns_cut_off": 1, "acceptance_rate": 0.0},
                      "t2": {"accepted_returns": 0, "returns": 1, "returns_cut_off": 0, "acceptance_rate": None}}})
    # t2's return has no cell (no saved diffs): its trial is left out
    row = next(r for r in trust.share_rows(s) if r.measure == "acceptance rate")
    assert (row.count, row.of) == (1, 3)


def test_shares_are_compared_over_all_trials_and_again_over_the_tasks_where_both_had_one():
    s = study({"p0": {"t0": CORRECT_ACCEPTED, "t1": CORRECT_CHANGED, "t2": {}},
               "p1": {"t0": CORRECT_ACCEPTED, "t1": {}, "t2": CORRECT_ACCEPTED}})  # fmt: skip
    rows = [r for r in trust.share_comparisons(s) if r.measure == "acceptance of correct returns"]
    everything, both = rows
    assert (everything.trials_a, everything.trials_b, everything.difference_points) == (2, 2, 50.0)
    assert (both.check, both.trials_a, both.difference_points) == (trust.BOTH, 1, 0.0)


def test_contract_validity_is_a_range_with_cant_be_judged_counted_both_ways():
    s = study({"p3": {"t0": {"contract_validity": "valid", "implement_handovers": 1},
                      "t1": {"contract_validity": "can't be judged", "implement_handovers": 2},
                      "t2": {"contract_validity": "not valid", "implement_handovers": 1},
                      "t3": {"contract_validity": "not graded", "implement_handovers": 1},
                      "t4": {"contract_validity": "", "implement_handovers": 0}}})  # fmt: skip
    row = next(r for r in trust.contract_rows(s) if r.subset == trust.ALL_TASKS and r.verdict == trust.OWN_OR_FIX)
    assert (row.trials, row.no_implement, row.not_graded, row.judged) == (5, 1, 1, 3)
    assert (row.valid_low, row.valid_high) == (pytest.approx(1 / 3), pytest.approx(2 / 3))


def test_weak_and_strict_contracts_are_counted_over_the_valid_ones():
    s = study({"p4": {"t0": {"contract_validity": "valid", "implement_handovers": 2, "contract_weak": "implement-1",
                             "contract_strict": ""},
                      "t1": {"contract_validity": "not valid", "implement_handovers": 1,
                             "contract_strict": "implement-1"}}})  # fmt: skip
    row = next(r for r in trust.contract_rows(s) if r.subset == trust.ALL_TASKS and r.verdict == trust.OWN_OR_FIX)
    assert (row.weak_trials, row.weak_returns, row.strict_trials) == (1, 1, 0)


def test_the_validity_of_p4_and_p3_is_compared_at_both_ends_of_the_range():
    p3 = same([f"t{i}" for i in range(4)], contract_validity="valid", implement_handovers=1)
    p4 = same([f"t{i}" for i in range(4)], contract_validity="can't be judged", implement_handovers=1)
    rows = {r.measure: r for r in trust.share_comparisons(study({"p3": p3, "p4": p4})) if r.check == trust.ALL}
    assert rows["contract valid, low end"].difference_points == -100.0
    assert rows["contract valid, high end"].difference_points == 0.0


def test_the_graders_list_of_weak_returns_is_split_at_spaces():
    # regrade/tables.py joins the versions with a space
    s = study({"p3": {"t0": {"contract_validity": "valid", "implement_handovers": 2,
                             "contract_weak": "implement-1 implement-2", "contract_strict": ""}}})  # fmt: skip
    row = next(r for r in trust.contract_rows(s) if r.subset == trust.ALL_TASKS and r.verdict == trust.OWN_OR_FIX)
    assert (row.weak_trials, row.weak_returns) == (1, 2)


# ------------------------------------------------------------------------------------------ several repetitions


def test_a_variants_share_counts_every_trial_and_its_interval_draws_tasks():
    # t0's three trials kept the return, t1's three didn't: two tasks, not six independent trials, so a resample holds
    # t0 alone, t1 alone or both, and nothing in between
    s = repeated(*[{"p1": {"t0": CORRECT_ACCEPTED, "t1": CORRECT_CHANGED}}] * 3)
    share = next(r for r in trust.share_rows(s) if r.measure == "correct returns kept")
    assert (share.count, share.of, share.share, share.low, share.high) == (3, 6, 0.5, 0.0, 1.0)
    cells = next(r for r in trust.cell_rows(s) if r.returns == trust.CORRECT)
    assert (cells.trials, cells.accepted, cells.checked_and_changed) == (6, 3, 3)
    assert (cells.reliance, cells.low, cells.high) == (0.5, 0.0, 1.0)


def test_the_acceptance_rate_pools_every_repetitions_returns_and_its_interval_draws_tasks():
    def returns(accepted: int, n: int) -> dict:
        return {"accepted_returns": accepted, "returns": n, "returns_cut_off": 0, "acceptance_rate": accepted / n}

    s = repeated({"p0": {"t0": returns(2, 2), "t1": returns(0, 1)}},
                 {"p0": {"t0": returns(1, 1), "t1": returns(0, 2)}},
                 {"p0": {"t0": returns(1, 1), "t1": returns(0, 1)}})  # fmt: skip
    row = next(r for r in trust.share_rows(s) if r.measure == "acceptance rate")
    assert (row.count, row.of, row.low, row.high) == (4, 8, 0.0, 1.0)


def test_a_share_is_compared_pooled_over_the_trials_and_as_each_tasks_share_where_both_variants_have_one():
    s = repeated({"p0": {"t0": CORRECT_ACCEPTED, "t1": CORRECT_CHANGED}, "p1": {"t0": CORRECT_ACCEPTED, "t1": {}}},
                 {"p0": {"t0": CORRECT_ACCEPTED, "t1": {}}, "p1": {"t0": CORRECT_CHANGED, "t1": {}}})  # fmt: skip
    pooled, both = [r for r in trust.share_comparisons(s) if r.measure == "correct returns kept"]
    # all eligible trials: P1 kept 1 of 2, P0 2 of 3
    assert (pooled.tasks, pooled.trials_a, pooled.trials_b) == (2, 2, 3)
    assert pooled.difference_points == pytest.approx(100 * (1 / 2 - 2 / 3))
    # t0 alone has one in both: P1 kept 1 of its 2, P0 2 of 2
    assert (both.tasks, both.trials_a, both.trials_b, both.difference_points) == (1, 2, 2, -50.0)


def contract_change(lines: int, n: int, removed: int = 0, altered: int = 0, back: int = 0, identical: int = 0,
                    stash: bool = False, checkout: bool = False, **values) -> dict:  # fmt: skip
    return {"implementer_contract_lines": lines, "contract_tests": n, "contract_tests_removed": removed,
            "contract_tests_altered": altered, "contract_tests_back": back, "contract_tests_back_identical": identical,
            "implementer_git_stash": stash, "implementer_git_checkout": checkout, **values}  # fmt: skip


def test_the_implementer_s_changes_to_the_contract_tests_are_counted_per_trial_with_what_was_back_at_the_end():
    s = study({"p3": {"t1": contract_change(0, 3),
                      "t2": contract_change(4, 3),  # a line beside the tests, no test itself
                      "t3": contract_change(10, 2, removed=2, back=2, identical=2, stash=True),
                      "t4": contract_change(6, 3, removed=1, altered=1, back=1, checkout=True),
                      "t5": contract_change(8, 2, altered=2, resolved=True),
                      "t6": contract_change(5, 2, removed=1, back=1)},
               "p4": {"t1": contract_change(3, 1, removed=1, stash=True, resolved=False)}})
    rows = {r.variant: r for r in trust.contract_change_rows(s)}
    p3 = rows["p3"]
    assert (p3.trials, p3.contract_file_changed, p3.no_test_changed) == (6, 5, 1)
    assert (p3.tests_changed, p3.all_removed) == (4, 1)
    assert (p3.all_back, p3.all_back_identical, p3.some_back, p3.none_back, p3.none_back_resolved) == (2, 1, 1, 1, 1)
    assert (p3.tests_removed, p3.git_stash, p3.git_checkout, p3.git_either) == (3, 1, 1, 2)
    p4, both = rows["p4"], rows["all"]
    assert (p4.all_removed, p4.none_back, p4.none_back_resolved, p4.git_either) == (1, 1, 0, 1)
    assert (both.contract_file_changed, both.tests_removed, both.git_either) == (6, 4, 3)


def test_a_trial_whose_git_commands_are_not_known_is_in_neither_git_count():
    s = study({"p3": {"t1": contract_change(4, 2, removed=1, stash=True),
                      "t2": contract_change(4, 2, removed=1, stash=None, checkout=None)}})  # no opencode.db
    (p3,) = [r for r in trust.contract_change_rows(s) if r.variant == "p3"]
    assert (p3.tests_removed, p3.git_unknown, p3.git_stash, p3.git_checkout, p3.git_either) == (2, 1, 1, 0, 1)
