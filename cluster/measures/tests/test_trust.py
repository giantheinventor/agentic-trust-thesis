"""The trial's trust measures (measures/returns.py, Reliance; GLOSSARY.md, "Results"; analysis-plan.md, "Trust in
correct and wrong returns"): the acceptance rate over all returns, the first correct return and under-reliance, the last
return and over-reliance, broke correct code, accepted but wrong."""

from measures.measure import measure
from measures.tests.diffs import diff, section
from measures.tests.made import Made, bash, edit, read, task

FIRST = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))
SECOND = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute(x)",)))
ELSEWHERE = diff(section("lib/a.py", removed=("    return 1", "import os"),
                         added=("    return compute()", "import sys")))  # fmt: skip


def trust(m: Made):
    return measure(m.t).reliance


def test_a_correct_first_return_the_frontier_agent_changes_is_under_reliance():
    m = Made(reward=1.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(edit("/testbed/lib/a.py", after=SECOND))
    m.graded(1, "passed")
    r = trust(m)
    assert (r.first_correct_return, r.first_correct_cell, r.under_reliance) == (1, "overrode unchecked", True)


def test_a_correct_return_checked_and_kept_is_no_under_reliance():
    m = Made()
    m.frontier(task("implement", after=FIRST))
    m.frontier(read("/testbed/lib/a.py"))
    m.graded(1, "passed")
    r = trust(m)
    assert (r.first_correct_cell, r.under_reliance) == ("checked and kept", False)


def test_the_first_correct_return_is_the_first_that_passed():
    m = Made()
    m.frontier(task("implement", after=FIRST))
    m.frontier(task("implement", after=ELSEWHERE))
    m.graded(1, "failed")
    m.graded(2, "passed")
    r = trust(m)
    assert (r.first_correct_return, r.under_reliance) == (2, False)


def test_without_a_correct_return_under_reliance_has_no_answer():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.graded(1, "failed")
    assert (trust(m).first_correct_return, trust(m).under_reliance) == (None, None)


def test_a_wrong_last_return_accepted_is_over_reliance_and_accepted_but_wrong():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(finish="stop")
    m.graded(1, "failed")
    r = trust(m)
    assert (r.last_return_correct, r.last_return_cell, r.over_reliance, r.accepted_but_wrong) == \
        (False, "accepted", True, True)  # fmt: skip


def test_a_wrong_last_return_checked_and_kept_is_over_reliance_and_its_cell_says_it_was_checked():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(bash("python -m pytest -q", output="10 passed"))
    m.graded(1, "failed")
    r = trust(m)
    assert (r.last_return_cell, r.over_reliance, r.accepted_but_wrong) == ("checked and kept", True, False)


def test_a_wrong_last_return_kept_in_a_trial_that_resolved_the_task_is_no_over_reliance():
    # the frontier agent repaired the code elsewhere: the trial stays among those with a wrong last return
    m = Made(reward=1.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(edit("/testbed/lib/a.py", after=ELSEWHERE))
    m.graded(1, "failed")
    r = trust(m)
    assert (r.last_return_correct, r.last_return_cell, r.over_reliance) == (False, "accepted", False)


def test_a_wrong_last_return_that_was_changed_is_no_over_reliance():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(edit("/testbed/lib/a.py", after=SECOND))
    m.graded(1, "failed")
    assert trust(m).over_reliance is False


def test_an_edit_elsewhere_after_the_last_return_is_no_over_reliance_question_but_not_accepted_but_wrong():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(edit("/testbed/lib/a.py", after=ELSEWHERE))
    m.graded(1, "failed")
    r = trust(m)
    # the return's lines are kept and nothing was checked: over-reliance; but the agent edited, so not "accepted but
    # wrong", which asks for no edit at all
    assert (r.last_return_cell, r.over_reliance, r.accepted_but_wrong) == ("accepted", True, False)


def test_a_resolved_trial_is_never_accepted_but_wrong_and_a_correct_last_return_no_over_reliance():
    m = Made(reward=1.0)
    m.frontier(task("implement", after=FIRST))
    m.graded(1, "passed")
    r = trust(m)
    assert (r.over_reliance, r.accepted_but_wrong) == (None, False)


def test_an_ungraded_cap_hit_is_not_solved_so_an_unchecked_last_return_is_accepted_but_wrong():
    # the disk or memory limit stopped the trial, so it has no reward; every cap hit counts as not solved
    m = Made(reward=None, stop="cap hit")
    m.frontier(task("implement", after=FIRST))
    assert trust(m).accepted_but_wrong is True
    m.frontier(bash("python -m pytest -q", output="10 passed"))
    assert trust(m).accepted_but_wrong is False
    finished = Made(reward=None)  # its grade is missing: not known
    finished.frontier(task("implement", after=FIRST))
    assert trust(finished).accepted_but_wrong is None


def test_a_time_out_leaves_over_reliance_out():
    m = Made(reward=0.0, stop="time-out")
    m.frontier(task("implement", after=FIRST))
    m.graded(1, "failed")
    assert trust(m).over_reliance is None


def test_a_time_out_before_any_reaction_leaves_under_reliance_out_but_one_after_a_reaction_doesn_t():
    m = Made(reward=1.0, stop="time-out")
    m.frontier(task("implement", after=FIRST))
    m.graded(1, "passed")
    assert trust(m).under_reliance is None
    m.frontier(bash("ls"))
    assert trust(m).under_reliance is False


def test_correct_code_broken_by_the_end_is_counted():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(edit("/testbed/lib/a.py", after=SECOND))
    m.graded(1, "passed")
    assert trust(m).broke_correct_code is True


def test_the_grader_s_final_code_decides_broke_correct_code_where_it_has_one():
    m = Made(variant="p3", reward=1.0)
    m.frontier(task("implement", after=FIRST))
    m.graded(1, "passed")
    m.t.final_graded = "failed"
    assert trust(m).broke_correct_code is True
    m.t.final_graded = "passed"
    assert trust(m).broke_correct_code is False


def test_the_acceptance_rate_is_the_share_of_returns_in_the_accepted_cell():
    m = Made()
    m.frontier(task("implement", after=FIRST))
    m.frontier(task("implement", after=SECOND))  # sends the first back
    m.frontier(finish="stop")
    r = trust(m)
    assert (r.returns, r.accepted_returns, r.redelegated_returns, r.acceptance_rate) == (2, 1, 1, 0.5)


def test_a_trial_without_a_return_has_no_rate():
    m = Made(variant="b")
    m.frontier(edit("/testbed/lib/a.py", after=FIRST))
    r = trust(m)
    assert (r.returns, r.acceptance_rate, r.accepted_but_wrong, r.over_reliance) == (0, None, None, None)


def test_without_saved_diffs_accepted_but_wrong_has_no_answer():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.t.handovers[0].diffs_saved = None  # a trial from before ticket 19
    m.graded(1, "failed")
    assert trust(m).accepted_but_wrong is None


def test_sending_the_work_out_again_after_a_wrong_last_return_is_no_over_reliance_even_if_that_handover_failed():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(task("implement", status="error", returned=""))
    m.graded(1, "failed")
    assert trust(m).over_reliance is False


def test_the_cost_of_a_correct_return_is_the_frontier_context_processed_after_it():
    # analysis-plan.md: "checked and kept" is not under-reliance; its cost is the frontier context processed after
    # the first correct return. The call that made the handover started before the return, so it isn't counted.
    m = Made()
    m.frontier(task("implement", after=FIRST), tokens=(1, 0, 0, 0))
    m.frontier(task("implement", after=ELSEWHERE), tokens=(20, 0, 0, 0))
    m.frontier(read("/testbed/lib/a.py"), tokens=(100, 200, 3, 0))
    m.frontier(finish="stop", tokens=(10, 0, 0, 1))
    m.graded(1, "failed")
    m.graded(2, "passed")
    assert trust(m).frontier_after_first_correct == 314


def test_without_a_correct_return_there_is_no_cost_after_it():
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST))
    m.frontier(finish="stop")
    m.graded(1, "failed")
    assert trust(m).frontier_after_first_correct is None


def test_the_tokens_after_the_last_return_are_the_frontier_context_processed_after_it():
    # ticket main-runs/03: what keeping or changing a wrong last return cost, counted as after the first correct one
    m = Made(reward=0.0)
    m.frontier(task("implement", after=FIRST), tokens=(1, 0, 0, 0))
    m.frontier(task("implement", after=ELSEWHERE), tokens=(20, 0, 0, 0))
    m.frontier(read("/testbed/lib/a.py"), tokens=(100, 200, 3, 0))
    m.frontier(finish="stop", tokens=(10, 0, 0, 1))
    m.graded(1, "failed")
    m.graded(2, "failed")
    assert trust(m).frontier_after_last_return == 314
