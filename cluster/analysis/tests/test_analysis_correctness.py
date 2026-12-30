"""Changed returns by correctness (analysis/correctness.py), on small hand-made studies: what counts as any change and
as a large one, the difference pooled over the trials, and the difference within a task."""

import pytest

from analysis import correctness
from analysis.load import Study
from analysis.tests.made_study import implement_return, repeated, study

CHANGED, SENT_BACK, KEPT = "checked and changed", "overrode unchecked", "checked and kept"


def first_correct(number: int, kept: bool) -> dict:
    """A trial whose first correct return is this one."""
    return {"first_correct_return": number, "under_reliance": not kept}


def wrong_last(cell: str, over: bool | None) -> dict:
    """A trial whose last return is wrong; over None: a time-out cut it off."""
    return {"last_return_correct": False, "last_return_cell": cell, "over_reliance": over, "resolved": False}


def test_a_large_change_is_at_least_half_the_lines_changed_by_the_main_agent_itself_over_all_eligible_returns():
    s = study({"p0": {"half": first_correct(1, kept=False), "less": first_correct(2, kept=False),
                      "sent-back": first_correct(1, kept=False), "no-lines": wrong_last(KEPT, True),
                      "more": wrong_last(CHANGED, False), "cut-off": wrong_last(CHANGED, None)}},
              returns=[implement_return("half", "p0", 1, last=True, lines=10, redid_lines=5),
                       implement_return("less", "p0", 1, last=False, lines=4, redid_lines=4),  # before the correct one
                       implement_return("less", "p0", 2, last=True, lines=9, redid_lines=4),
                       implement_return("sent-back", "p0", 1, last=False, lines=8, redid_lines=0, cell=SENT_BACK),
                       implement_return("sent-back", "p0", 2, last=True, lines=8, redid_lines=8),
                       implement_return("no-lines", "p0", 1, last=True, lines=0, redid_lines=0),
                       implement_return("more", "p0", 1, last=False, lines=9, redid_lines=0),
                       implement_return("more", "p0", 2, last=True, lines=9, redid_lines=5),
                       implement_return("cut-off", "p0", 1, last=True, lines=6, redid_lines=6)])  # fmt: skip
    p0, every = correctness.changed_rows(s)
    # correct: 5 of 10 lines is large; 4 of 9 isn't, and one only sent back has no line the main agent changed
    assert (p0.correct, p0.correct_changed, p0.correct_large) == (3, 3, 1)
    # wrong: 5 of 9 lines is large; one without lines was kept, and stays in the share; the cut-off one leaves
    assert (p0.wrong, p0.wrong_changed, p0.wrong_large, p0.tasks) == (2, 1, 1, 5)
    assert (p0.correct_changed_share, p0.wrong_changed_share, p0.wrong_large_share) == (1, 0.5, 0.5)
    assert p0.correct_large_share == pytest.approx(1 / 3)
    assert (p0.changed_points, p0.large_points) == (-50, pytest.approx(100 * (1 / 2 - 1 / 3)))
    assert (every.variant, every.correct_large, every.wrong_large) == ("all", 1, 1)


def made(*trials: tuple[str, str, int, bool, int]) -> Study:
    """A study from its trials, each with one return of 10 lines: the variant, the task, the repetition (1, 2, …),
    whether the return is correct, and how many of its lines the main agent changed."""
    repetitions: list[dict] = [{} for _ in range(max(n for _, _, n, _, _ in trials))]
    returns = []
    for v, t, n, correct, lines in trials:
        cell = CHANGED if lines else KEPT
        repetitions[n - 1].setdefault(v, {})[t] = (
            first_correct(1, kept=not lines) if correct else wrong_last(cell, not lines))  # fmt: skip
        returns.append(implement_return(t, v, 1, "main" if n == 1 else f"main-{n}", last=True, lines=10,
                                        redid_lines=lines))  # fmt: skip
    return repeated(*repetitions, returns=returns)


# t1 has both kinds in p0 and p1; t2 both in p0, only wrong ones in p1; t3 and t4 one kind each
SEVERAL = (("p0", "t1", 1, True, 0), ("p0", "t1", 2, True, 0), ("p0", "t1", 3, False, 2), ("p0", "t1", 4, False, 0),
           ("p1", "t1", 1, True, 10), ("p1", "t1", 2, False, 0),
           ("p0", "t2", 1, True, 0), ("p0", "t2", 2, False, 10),
           ("p1", "t2", 1, False, 0), ("p1", "t2", 2, False, 0),
           ("p0", "t3", 1, True, 10), ("p1", "t4", 1, False, 10))  # fmt: skip


def test_the_pooled_difference_is_over_all_trials_with_the_tasks_that_have_one_kind_of_return():
    rows = {r.variant: r for r in correctness.changed_rows(made(*SEVERAL))}
    assert [(r.correct, r.correct_changed, r.correct_large) for r in rows.values()] == [(4, 1, 1), (1, 1, 1), (5, 2, 2)]
    assert [(r.wrong, r.wrong_changed, r.wrong_large) for r in rows.values()] == [(3, 2, 1), (4, 1, 1), (7, 3, 2)]
    assert [rows[v].tasks for v in ("p0", "p1", "all")] == [3, 3, 4]
    assert rows["all"].changed_points == pytest.approx(100 * (3 / 7 - 2 / 5))
    assert rows["all"].large_points == pytest.approx(100 * (2 / 7 - 2 / 5))
    for r in rows.values():
        for low, points, high in ((r.changed_low, r.changed_points, r.changed_high),
                                  (r.large_low, r.large_points, r.large_high)):  # fmt: skip
            assert low is not None and points is not None and high is not None and low < points < high


def test_within_a_task_its_variants_differences_are_averaged_first_and_then_the_tasks_each_weighing_the_same():
    any_change, large = correctness.within_task_rows(made(*SEVERAL))
    # any change: t1 has 1 of 2 against 0 of 2 in p0 (+50) and 0 of 1 against 1 of 1 in p1 (-100), so -25; t2 has +100
    # in p0, and its p1 trials have no correct return to compare with. Every variant's difference weighing the same
    # would give 16.7 instead of 37.5. t3 and t4 have one kind of return, and leave.
    assert (any_change.change, any_change.tasks, any_change.difference_points) == ("any", 2, 37.5)
    # large: t1's changed wrong return in p0 had 2 of 10 lines changed, so 0 and -100, -50; t2 +100
    assert (large.change, large.tasks, large.difference_points) == ("large", 2, 25)
    # two tasks resampled: a quarter of the draws are t1 twice, a quarter t2 twice
    assert (any_change.low, any_change.high, large.low, large.high) == (-25, 100, -50, 100)


def test_the_tasks_with_a_single_wrong_return_are_counted_where_they_have_both_kinds_with_what_they_contribute():
    any_change, large = correctness.within_task_rows(made(*SEVERAL, ("p1", "t5", 1, True, 0), ("p1", "t5", 2, False, 0),
                                                          ("p1", "t5", 3, False, 0)))  # fmt: skip
    # t2 has one wrong return in p0; its two in p1 aren't compared. t1 has two in p0 and one in p1. t5 has two wrong
    # returns in its one variant, so it isn't single. +100 over 3 tasks
    assert [(r.tasks, r.single_wrong_tasks, r.single_wrong_points) for r in (any_change, large)] == [
        (3, 1, pytest.approx(100 / 3))] * 2  # fmt: skip


def test_without_both_kinds_of_return_there_is_no_difference_and_without_a_p_variant_no_row():
    s = made(("p0", "t1", 1, True, 10), ("p0", "t2", 1, True, 0))
    p0 = correctness.changed_rows(s)[0]
    assert (p0.correct, p0.wrong, p0.correct_changed_share, p0.wrong_changed_share) == (2, 0, 0.5, None)
    assert (p0.changed_points, p0.changed_low, p0.changed_high) == (None, None, None)
    for r in correctness.within_task_rows(s):
        assert (r.tasks, r.difference_points, r.low, r.single_wrong_tasks, r.single_wrong_points) == (
            0, None, None, 0, None)  # fmt: skip
    only_b = study({"b": {"t1": {}}})
    assert (correctness.changed_rows(only_b), correctness.within_task_rows(only_b)) == ([], [])


def test_an_eligible_return_without_its_row_of_returns_tsv_is_an_error():
    s = study({"p0": {"t1": first_correct(1, kept=True)}})
    with pytest.raises(ValueError, match="no row of returns.tsv for the first correct return of t1__p0"):
        correctness.changed_rows(s)
