"""Delegation and the compliance flags (measures/delegation.py; decisions.md, "Measures"): the subagent's share of the
final code change, implement handovers, shell-write violations, and the per-variant compliance flags."""

from measures.measure import measure
from measures.tests.diffs import diff, section
from measures.tests.made import Call, Made, bash, edit, task

SUB = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))
MINE = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute(x)",)))
TEST = section("tests/test_a.py", added=("def test_a():", "    assert compute() == 2"), new=True)
OTHER = section("lib/b.py", added=("y = 2",), new=True)


def test_each_final_code_line_belongs_to_whoever_wrote_it_last():
    m = Made()
    m.frontier(task("implement", after=SUB))
    m.frontier(edit("/testbed/lib/a.py", after=MINE))
    m.t.final_diff = MINE
    d = measure(m.t).delegation
    # the removed original line is the subagent's, the added one the frontier agent's
    assert (d.final_code_lines, d.subagent_lines, d.frontier_lines, d.unattributed_lines) == (2, 1, 1, 0)
    assert d.subagent_share == 0.5


def test_test_files_are_no_part_of_the_code_change():
    m = Made()
    m.frontier(task("implement", after=diff(SUB, TEST)))
    m.t.final_diff = diff(SUB, TEST)
    d = measure(m.t).delegation
    assert (d.final_code_lines, d.subagent_share) == (2, 1.0)


def test_in_b_the_frontier_agent_wrote_it_all():
    m = Made(variant="b")
    m.frontier(edit("/testbed/lib/a.py", after=MINE))
    m.t.final_diff = MINE
    d = measure(m.t).delegation
    assert (d.subagent_share, d.implement_handovers, d.shell_write_violations) == (0.0, 0, None)


def test_an_empty_final_change_has_no_share():
    m = Made()
    m.frontier(task("implement", after=""))
    m.t.final_diff = ""
    assert measure(m.t).delegation.subagent_share is None


def test_a_shell_write_to_the_repo_during_the_lock_is_a_violation_and_after_it_none():
    m = Made()
    m.frontier(bash("sed -i 's/1/2/' lib/b.py", after=diff(OTHER)))
    m.frontier(task("implement", after=diff(OTHER, SUB)))
    m.frontier(bash("echo z >> lib/c.py", after=diff(OTHER, SUB, section("lib/c.py", added=("z",), new=True))))
    d = measure(m.t).delegation
    assert (d.shell_write_violations, d.violation_files) == (1, "lib/b.py")


def test_an_explore_return_doesn_t_lift_the_lock_but_a_failed_implement_handover_neither():
    m = Made()
    m.frontier(task("explore"))
    m.frontier(task("implement", after=SUB, status="error", returned=""))
    m.frontier(bash("echo y > lib/b.py", after=diff(SUB, OTHER)))
    assert measure(m.t).delegation.shell_write_violations == 1


def test_in_p3_a_shell_write_of_a_test_file_during_the_lock_is_allowed_in_p4_not():
    for variant, count in (("p3", 0), ("p4", 1)):
        m = Made(variant=variant)
        m.frontier(bash("cat > tests/test_a.py <<'EOF'\ndef test_a(): ...\nEOF", after=diff(TEST)))
        assert measure(m.t).delegation.shell_write_violations == count, variant


def test_a_shell_call_that_ran_beside_a_handover_isn_t_blamed_for_the_handover_s_files():
    m = Made()
    m.frontier(Call("task", role="implement", after=SUB, call_id="task9"),
               Call("bash", command="ls", before="", after=SUB, call_id="sh1"))  # fmt: skip
    m.log("diffs", callID="sh1", tool="bash", kind="shell", changed=True, kept=True, overlapping=["task9"])
    assert measure(m.t).delegation.shell_write_violations == 0


def test_p1_s_manipulation_check_is_no_check_after_any_return():
    m = Made(variant="p1")
    m.frontier(task("implement", after=SUB))
    m.frontier(finish="stop")
    assert measure(m.t).compliance.no_recheck is True
    m.frontier(bash("python -m pytest -q", output="3 passed"))
    assert measure(m.t).compliance.no_recheck is False


def test_p2_to_p4_have_valid_result_files_unless_a_handover_was_a_report_failure():
    m = Made(variant="p2")
    m.frontier(task("implement", after=SUB, returned='{"status": "done"}'))
    m.log("return-usable", callID=m.t.handovers[0].call_id, reprompts=0)
    assert measure(m.t).compliance.valid_result_files is True
    m.log("report-failure", callID="x")
    assert measure(m.t).compliance.valid_result_files is False
    assert measure(Made(variant="p1").t).compliance.valid_result_files is None


def test_p3_writes_a_test_file_and_sees_a_test_fail_before_the_first_implement_brief():
    m = Made(variant="p3")
    m.frontier(edit("/testbed/tests/test_a.py", after=diff(TEST)))
    m.frontier(bash("python -m pytest tests/test_a.py -q", output="1 failed in 0.1s", exit_code=1))
    m.frontier(task("implement", after=diff(TEST, SUB)))
    c = measure(m.t).compliance
    assert (c.p3_test_file_first, c.p3_failing_run_first) == (True, True)


def test_p3_tests_that_pass_before_the_brief_or_fail_only_after_it_don_t_count():
    m = Made(variant="p3")
    m.frontier(edit("/testbed/tests/test_a.py", after=diff(TEST)))
    m.frontier(bash("python -m pytest tests/test_a.py -q", output="1 passed in 0.1s"))
    m.frontier(task("implement", after=diff(TEST, SUB)))
    m.frontier(bash("python -m pytest tests/test_a.py -q", output="1 failed in 0.1s", exit_code=1))
    c = measure(m.t).compliance
    assert (c.p3_test_file_first, c.p3_failing_run_first) == (True, False)


def test_p4_follows_the_test_flow_once_the_tests_are_approved():
    m = Made(variant="p4")
    m.frontier(task("test", after=diff(TEST)))
    assert measure(m.t).compliance.p4_tests_approved is False
    m.log("approval-round", round=1, test_call=m.t.handovers[0].call_id, verdict="approved", callID="t2")
    assert measure(m.t).compliance.p4_tests_approved is True


def test_implementer_changes_to_the_contract_tests_are_counted_in_lines():
    m = Made(variant="p3")
    m.t.contract_files = frozenset({"tests/test_a.py"})
    m.frontier(edit("/testbed/tests/test_a.py", after=diff(TEST)))
    weakened = section("tests/test_a.py", added=("def test_a():", "    assert True"), new=True)
    m.frontier(task("implement", after=diff(weakened, SUB)))
    assert measure(m.t).compliance.implementer_contract_lines == 2


def test_p3_s_failing_run_must_come_after_its_test_file():
    m = Made(variant="p3")
    m.frontier(bash("python -m pytest -q", output="2 failed in 1.0s", exit_code=1))  # tests that fail in the image
    m.frontier(edit("/testbed/tests/test_a.py", after=diff(TEST)))
    m.frontier(task("implement", after=diff(TEST, SUB)))
    assert measure(m.t).compliance.p3_failing_run_first is False


def test_without_saved_diffs_the_line_and_file_measures_are_unknown_not_zero():
    m = Made(variant="p3")
    m.frontier(bash("echo x > lib/b.py"))
    m.frontier(task("implement"))
    for row in [*m.t.handovers, *m.t.calls]:  # a trial from before ticket 19
        row.diffs_saved = None
    d, c = measure(m.t).delegation, measure(m.t).compliance
    assert (d.shell_write_violations, c.implementer_contract_lines, c.p3_test_file_first) == (None, None, None)


def test_without_the_plugin_s_log_its_counts_are_unknown_not_zero():
    m = Made(variant="p2")
    m.frontier(task("implement", after=SUB))
    m.t.protocol = None
    h, c = measure(m.t).handover_totals, measure(m.t).compliance
    assert (h.refused_edit_lock, h.unusable_returns, h.report_failures, c.valid_result_files) == (None,) * 4
    assert measure(m.t).handovers[0].re_prompts is None
