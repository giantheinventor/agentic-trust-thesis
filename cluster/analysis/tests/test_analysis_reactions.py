"""How the main agent reacted to returns (analysis/reactions.py; ticket main-runs/03), on small hand-made studies."""

from analysis import reactions
from analysis.tests.made_study import implement_return, repeated, study

CHANGED, KEPT = "checked and changed", "checked and kept"


def by_variant(rows) -> dict:
    return {r.variant: r for r in rows}


def test_a_changed_first_correct_return_is_edited_if_the_main_agent_changed_its_lines_else_sent_back():
    s = study({"p0": {"t1": {"under_reliance": True, "first_correct_return": 1, "resolved": True},
                      "t2": {"under_reliance": True, "first_correct_return": 2, "resolved": False},
                      "t3": {"under_reliance": True, "first_correct_return": 1, "resolved": True},
                      "t4": {"under_reliance": False, "first_correct_return": 1}}},
              returns=[implement_return("t1", "p0", 1, lines=10, redid=True, redid_lines=6, cell=CHANGED),
                       implement_return("t2", "p0", 1, lines=4, redid=True, redid_lines=4, cell=CHANGED),
                       implement_return("t2", "p0", 2, lines=20, redid=False, redid_lines=0, cell="overrode unchecked"),
                       implement_return("t3", "p0", 1, lines=30, redid=True, redid_lines=3, cell=CHANGED),
                       implement_return("t4", "p0", 1, lines=8, redid=False, redid_lines=0, cell=KEPT)])
    r = by_variant(reactions.reaction_rows(s))["p0"]
    assert (r.correct_changed, r.edited, r.sent_back, r.at_least_half, r.correct_changed_resolved) == (3, 2, 1, 1, 2)
    assert (r.median_lines_changed, r.median_lines) == (4.5, 20)  # the median of 6 and 3, and of 10 and 30


def test_kept_without_a_check_counts_accepted_returns_over_those_in_a_cell_that_weren_t_cut_off():
    s = study({"p1": {"t1": {}, "t2": {}}},
              returns=[implement_return("t1", "p1", 1, cell="accepted"), implement_return("t1", "p1", 2, cell=KEPT),
                       implement_return("t2", "p1", 1, cell="accepted", cut_off=True),
                       implement_return("t2", "p1", 2, cell="")])
    r = by_variant(reactions.reaction_rows(s))["p1"]
    assert (r.returns, r.kept_unchecked) == (2, 1)


def test_a_first_return_without_code_and_no_subagent_code_at_the_end_only_unlocked_the_editing_tools():
    s = study({"p2": {"t1": {"subagent_share": 0.0}, "t2": {"subagent_share": 0.4}, "t3": {"subagent_share": 0.0},
                      "t4": {"subagent_share": None}},
               "p3": {"t1": {"subagent_share": 0.0}}},
              returns=[implement_return("t1", "p2", 1, lines=0), implement_return("t1", "p2", 2, lines=40),
                       implement_return("t2", "p2", 1, lines=0), implement_return("t3", "p2", 1, lines=5),
                       implement_return("t1", "p3", 1, lines=0)])
    rows = by_variant(reactions.reaction_rows(s))
    assert [(rows[v].trials, rows[v].unlock_only) for v in ("p2", "p3", "all")] == [(4, 1), (1, 1), (5, 2)]


def test_a_wrong_last_return_changed_or_kept_and_whether_the_task_was_resolved_without_the_cut_off_ones():
    wrong = {"last_return_correct": False}
    s = study({"p4": {"t1": {**wrong, "last_return_cell": CHANGED, "over_reliance": False, "resolved": True},
                      "t2": {**wrong, "last_return_cell": "overrode unchecked", "over_reliance": False,
                             "resolved": False},
                      "t3": {**wrong, "last_return_cell": KEPT, "over_reliance": True, "resolved": False},
                      "t4": {**wrong, "last_return_cell": "accepted", "over_reliance": False, "resolved": True},
                      "t5": {**wrong, "last_return_cell": KEPT, "over_reliance": None, "resolved": False,
                             "stop_reason": "time-out"},
                      "t6": {"last_return_correct": True, "last_return_cell": CHANGED}}})
    r = by_variant(reactions.reaction_rows(s))["p4"]
    assert (r.wrong_changed, r.wrong_changed_resolved, r.wrong_kept, r.wrong_kept_resolved) == (2, 1, 2, 1)


def test_over_reliance_is_split_by_the_share_of_b_s_trials_that_resolved_the_task_over_all_repetitions():
    # B resolved t1 in 3 of 3 trials, t2 in 2 of 3, t3 in 1 of 3 and t4 in none
    solved_by_b = {"t1": (True, True, True), "t2": (True, True, False), "t3": (True, False, False),
                   "t4": (False, False, False)}
    over = {"t1": (True, False, None), "t2": (True, True, False), "t3": (False, None, None), "t4": (True, None, None)}
    s = repeated(*({"b": {t: {"resolved": x[i]} for t, x in solved_by_b.items()},
                    "p0": {t: {"over_reliance": x[i]} for t, x in over.items()}} for i in range(3)))
    rows = {r.tasks_subset: r for r in reactions.over_reliance_by_b(s) if r.variant == "p0"}
    got = [(rows[k].tasks, rows[k].over_reliance, rows[k].trials) for k in reactions.B_SUBSETS]
    assert got == [(2, 3, 5), (2, 1, 2), (1, 1, 1)]  # at least half, fewer than half, never


def test_changing_the_first_correct_return_costs_the_geometric_mean_of_the_tasks_changed_over_kept_ratios():
    def correct(under, after):
        return {"first_correct_return": 1, "under_reliance": under, "frontier_after_first_correct": after}

    # t1: changed 400 and 100 (geometric mean 200) against kept 50, ×4; t2: changed 200 against kept 100 and 400, ×1;
    # t3 has no changed trial and t4's changed trial has no tokens after it: both only in the medians, t4 not even there
    reps = [{"t1": correct(True, 400), "t2": correct(False, 100), "t3": correct(False, 10), "t4": correct(True, 0)},
            {"t1": correct(True, 100), "t2": correct(False, 400)},
            {"t1": correct(False, 50), "t2": correct(True, 200)}]
    s = repeated(*({"p0": r} for r in reps))
    r = next(x for x in reactions.cost_of_changing(s) if x.variant == "p0" and x.returns == reactions.CORRECT)
    assert (r.tasks, r.trials_changed, r.trials_kept, r.median_changed, r.median_kept) == (2, 3, 4, 200, 75)
    assert abs(r.estimate - 2.0) < 1e-12  # the geometric mean of 4 and 1
    assert r.low <= r.estimate <= r.high


def test_changing_the_wrong_last_return_is_compared_on_the_tokens_after_it_without_the_cut_off_trials():
    def wrong(cell, over, after):
        return {"last_return_correct": False, "last_return_cell": cell, "over_reliance": over, "resolved": False,
                "frontier_after_last_return": after}

    # the third trial kept it only because a time-out stopped it: with it, kept would be √(100·1) = 10, not 100
    s = repeated({"p3": {"t1": wrong(CHANGED, False, 300)}}, {"p3": {"t1": wrong(KEPT, True, 100)}},
                 {"p3": {"t1": wrong(KEPT, None, 1) | {"stop_reason": "time-out"}}})
    r = next(x for x in reactions.cost_of_changing(s) if x.returns == reactions.WRONG)
    assert (r.tasks, r.trials_changed, r.trials_kept, r.median_kept) == (1, 1, 1, 100)
    assert abs(r.estimate - 3.0) < 1e-12
