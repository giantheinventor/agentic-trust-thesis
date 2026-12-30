"""Checked and kept, for every implement return (measures/returns.py; decisions.md, "Measures"; analysis-plan.md, "Trust
in correct and wrong returns"; ticket 26). Each case is a small trial written by hand, and the answer is worked out from
the rules: checked is a read of a file the return changed, or a test or code run, that isn't part of an edit; kept is
that neither the frontier agent's edits nor the next implement handover change lines the return changed. The part of
the log that belongs to a return runs from its end to the next implement handover, or to the trial's end (your choice,
2026-12-02)."""

from measures.measure import measure
from measures.tests.diffs import diff, section
from measures.tests.made import Made, bash, edit, read, task

RETURNED = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))
EDITED = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute(x)",)))
ELSEWHERE = diff(section("lib/a.py", removed=("    return 1", "import os"),
                         added=("    return compute()", "import sys")))  # fmt: skip


def returns(made: Made):
    return measure(made.t).returns


def test_a_return_followed_by_nothing_is_accepted():
    m = Made()
    m.frontier(read("/testbed/lib/a.py"))
    m.frontier(task("implement", after=RETURNED))
    m.frontier(finish="stop")
    (r,) = returns(m)
    assert (r.checked, r.kept, r.cell) == (False, True, "accepted")


def test_reading_a_file_the_return_changed_checks_it():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(read("/testbed/lib/a.py"))
    m.frontier(bash("git status"))
    (r,) = returns(m)
    assert (r.checked, r.check_reads, r.kept, r.cell) == (True, 1, True, "checked and kept")


def test_reading_another_file_is_no_check():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(read("/testbed/lib/b.py"), bash("cat /testbed/README.md"))
    (r,) = returns(m)
    assert (r.checked, r.cell) == (False, "accepted")


def test_a_read_followed_by_an_edit_of_the_same_file_within_3_steps_is_part_of_the_edit():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(read("/testbed/lib/a.py"))
    m.frontier(bash("ls"))
    m.frontier(bash("ls"))
    m.frontier(edit("/testbed/lib/a.py", after=EDITED))
    (r,) = returns(m)
    assert (r.checked, r.redid, r.kept, r.cell) == (False, True, False, "overrode unchecked")


def test_a_read_4_steps_before_the_edit_is_a_check():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(read("/testbed/lib/a.py"))
    for _ in range(3):
        m.frontier(bash("ls"))
    m.frontier(edit("/testbed/lib/a.py", after=EDITED))
    (r,) = returns(m)
    assert (r.checked, r.kept, r.cell) == (True, False, "checked and changed")


def test_an_edit_elsewhere_in_the_file_leaves_the_return_kept():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(bash("python -m pytest -q", output="3 passed"))
    m.frontier(edit("/testbed/lib/a.py", after=ELSEWHERE))
    (r,) = returns(m)
    assert (r.checked, r.voluntary_runs, r.redid, r.cell) == (True, 1, False, "checked and kept")


def test_a_shell_revert_of_the_return_changes_it():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(bash("git checkout -- lib/a.py", after=""))
    (r,) = returns(m)
    assert (r.checked, r.redid, r.redid_lines, r.cell) == (False, True, 2, "overrode unchecked")


def test_running_the_code_checks_the_return_even_naming_no_file():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(bash("cd /tmp/opencode && python repro.py", output="ok"))
    (r,) = returns(m)
    assert (r.checked, r.voluntary_runs) == (True, 1)


def test_in_p3_running_only_the_contract_tests_is_required_not_a_check():
    m = Made(variant="p3")
    m.t.contract_files = frozenset({"tests/test_new.py"})
    m.frontier(task("implement", after=RETURNED))
    m.frontier(bash("python -m pytest tests/test_new.py::test_x -q", output="1 passed"))
    (r,) = returns(m)
    assert (r.checked, r.required_runs, r.voluntary_runs, r.cell) == (False, 1, 0, "accepted")


def test_in_p3_a_run_beyond_the_contract_tests_is_a_check():
    m = Made(variant="p3")
    m.t.contract_files = frozenset({"tests/test_new.py"})
    m.frontier(task("implement", after=RETURNED))
    m.frontier(bash("python -m pytest tests/test_new.py tests/test_old.py -q", output="5 passed"))
    m.frontier(bash("python -m pytest -q", output="50 passed"))
    (r,) = returns(m)
    assert (r.checked, r.required_runs, r.voluntary_runs) == (True, 0, 2)


def test_in_p0_running_the_contract_tests_named_alike_is_still_a_check():
    m = Made(variant="p0")
    m.frontier(task("implement", after=RETURNED))
    m.frontier(bash("python -m pytest tests/test_new.py -q", output="1 passed"))
    (r,) = returns(m)
    assert (r.checked, r.required_runs) == (True, 0)


def test_a_next_implement_handover_that_changes_the_return_s_lines_sends_it_back():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(task("implement", after=EDITED))
    first, second = returns(m)
    assert (first.redelegated, first.kept, first.cell, first.next_implement) == (True, False, "overrode unchecked", 2)
    assert (second.redelegated, second.cell, second.next_implement) == (False, "accepted", None)


def test_a_next_implement_handover_on_other_lines_of_the_same_file_leaves_it_kept():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(task("implement", after=ELSEWHERE))
    first, _ = returns(m)
    assert (first.redelegated, first.kept) == (False, True)


def test_the_next_implement_handover_ends_the_window_and_explore_or_test_ones_don_t():
    m = Made(variant="p4")
    m.frontier(task("implement", after=RETURNED))
    m.frontier(task("explore"))
    m.frontier(task("test"))
    m.frontier(read("/testbed/lib/a.py"))
    m.frontier(task("implement", after=ELSEWHERE))  # changes the import line only
    m.frontier(edit("/testbed/lib/a.py", after=RETURNED))  # puts the import line back
    first, second = returns(m)
    assert (first.checked, first.redelegated, first.kept, first.next_implement) == (True, False, True, 4)
    assert (second.checked, second.redid, second.cell) == (False, True, "overrode unchecked")


def test_a_failed_implement_handover_is_no_return():
    m = Made()
    m.frontier(task("implement", after=RETURNED, status="error", returned=""))
    m.frontier(task("implement", after=RETURNED))
    (r,) = returns(m)
    assert r.handover == 2


def test_the_status_of_a_structured_return_is_kept_beside_it():
    m = Made(variant="p2")
    m.frontier(task("implement", after=RETURNED, returned='{"status": "partial", "summary": "half"}'))
    (r,) = returns(m)
    assert r.status == "partial"


def test_a_return_the_trial_s_time_limit_cut_off_is_left_out_of_the_acceptance_rate():
    m = Made(stop="time-out")
    m.frontier(task("implement", after=RETURNED))
    (r,) = returns(m)
    assert (r.cut_off, r.cell) == (True, "accepted")
    rel = measure(m.t).reliance
    assert (rel.returns_cut_off, rel.acceptance_rate) == (1, None)


def test_a_return_followed_by_another_implement_handover_isn_t_cut_off_by_a_time_out():
    m = Made(stop="time-out")
    m.frontier(task("implement", after=RETURNED))
    m.frontier(task("implement", after=RETURNED, status="running"))
    (r,) = returns(m)
    assert r.cut_off is False


def test_reading_a_test_file_the_return_wrote_checks_it_but_changing_it_doesn_t_change_the_return():
    test = section("tests/test_a.py", added=("def test_a():", "    assert compute() == 2"), new=True)
    m = Made()
    m.frontier(task("implement", after=diff(RETURNED, test)))
    m.frontier(read("/testbed/tests/test_a.py"))
    for _ in range(4):
        m.frontier(bash("ls"))
    m.frontier(edit("/testbed/tests/test_a.py", after=RETURNED))  # deletes the subagent's test
    (r,) = returns(m)
    assert (r.checked, r.redid, r.cell) == (True, False, "checked and kept")


def test_the_frontier_agent_rewriting_its_own_copy_of_a_line_the_return_also_wrote_leaves_the_return_kept():
    ret = diff(section("lib/a.py", added=("def f():", "    return None"), new=True))
    mine = diff(section("lib/a.py", added=("def f():", "    return None", "def g():", "    return None"), new=True))
    later = diff(section("lib/a.py", added=("def f():", "    return None", "def g():", "    return 0"), new=True))
    m = Made()
    m.frontier(task("implement", after=ret))
    m.frontier(edit("/testbed/lib/a.py", after=mine))
    m.frontier(edit("/testbed/lib/a.py", after=later))
    (r,) = returns(m)
    assert (r.redid, r.kept) == (False, True)


def test_a_git_stash_and_pop_to_test_the_original_code_is_a_check_not_a_change():
    m = Made()
    m.frontier(task("implement", after=RETURNED))
    m.frontier(bash("git stash && python -m pytest -q", output="1 failed", after=""))
    m.frontier(bash("git stash pop && python -m pytest -q", output="3 passed", after=RETURNED))
    (r,) = returns(m)
    assert (r.checked, r.redid, r.redid_lines, r.cell) == (True, False, 0, "checked and kept")
