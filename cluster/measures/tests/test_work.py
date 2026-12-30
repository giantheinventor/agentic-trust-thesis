"""Types of work (measures/work.py; decisions.md, "Measures", decomposition, by type since your choice of 2026-12-02):
each model call's tokens go to the type of what it does, fixed overhead taken out of every call; setup, exploration
before the first implement brief, and B's offloadable share."""

from measures.measure import measure
from measures.tests.diffs import diff, section
from measures.tests.made import Made, Sub, bash, edit, read, task

SUB = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))
MINE = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute(x)",)))
ELSEWHERE = diff(section("lib/a.py", removed=("    return 1", "import os"),
                         added=("    return compute()", "import sys")))  # fmt: skip
TEST = diff(section("tests/test_a.py", added=("def test_a():", "    assert compute() == 2"), new=True))
T = (100, 900, 0, 0)  # each call's tokens: 1,000


def words(text: str) -> int:
    return len(text.split())


def test_each_frontier_call_s_tokens_go_to_the_type_of_what_it_does():
    m = Made()
    m.frontier(read("/testbed/lib/a.py"), tokens=T)  # exploring
    m.frontier(task("implement", after=SUB), tokens=T)  # briefing
    m.frontier(bash("git diff"), tokens=T)  # reading a return: the first call after it
    m.frontier(edit("/testbed/lib/a.py", after=ELSEWHERE), tokens=T)  # editing: elsewhere
    m.frontier(edit("/testbed/lib/a.py", after=diff(section("lib/a.py", removed=("    return 1", "import os"),
                                                           added=("    return 2", "import sys")))), tokens=T)  # redo
    m.frontier(read("/testbed/lib/a.py"), tokens=T)  # checking: a file the return changed, no edit after it
    m.frontier(bash("cat lib/b.py"), tokens=T)  # exploring: a file it didn't change
    m.frontier(bash("python -m pytest -q", output="3 passed"), tokens=T)  # checking: a run
    m.frontier(tokens=T)  # other: the closing summary
    w = measure(m.t).work
    assert (w.frontier_exploring_tokens, w.frontier_briefing_tokens) == (2000, 1000)
    assert w.frontier_reading_returns_tokens == 1000
    assert (w.frontier_checking_tokens, w.frontier_editing_tokens, w.frontier_redo_tokens) == (2000, 1000, 1000)
    assert (w.frontier_other_tokens, w.frontier_contract_tests_tokens) == (1000, 0)
    assert w.frontier_fixed_overhead_tokens is None


def test_exploring_after_a_return_is_still_exploring():
    m = Made()
    m.frontier(task("explore"), tokens=T)
    m.frontier(read("/testbed/lib/a.py"), tokens=T)  # reading the explore return
    m.frontier(read("/testbed/lib/b.py"), tokens=T)
    m.frontier(task("implement", after=SUB), tokens=T)
    m.frontier(read("/testbed/lib/c.py"), tokens=T)
    m.frontier(read("/testbed/lib/d.py"), tokens=T)
    w = measure(m.t).work
    assert (w.frontier_exploring_tokens, w.frontier_reading_returns_tokens) == (2000, 2000)
    assert w.frontier_briefing_tokens == 2000
    assert (w.exploring_calls_before_implement, w.setup_tokens) == (1, 4000)


def test_a_check_read_that_is_part_of_an_edit_counts_as_the_edit():
    m = Made()
    m.frontier(task("implement", after=SUB), tokens=T)
    m.frontier(bash("ls"), tokens=T)
    m.frontier(read("/testbed/lib/a.py"), tokens=T)
    m.frontier(edit("/testbed/lib/a.py", after=MINE), tokens=T)
    w = measure(m.t).work
    assert (w.frontier_redo_tokens, w.frontier_checking_tokens) == (2000, 0)


def test_p3_s_test_writing_before_the_first_implement_brief_is_contract_tests_and_after_it_editing():
    m = Made(variant="p3")
    m.frontier(read("/testbed/lib/a.py"), tokens=T)
    m.frontier(edit("/testbed/tests/test_a.py", after=TEST), tokens=T)
    m.frontier(bash("python -m pytest tests/test_a.py", output="1 failed"), tokens=T)
    m.frontier(read("/testbed/tests/test_a.py"), tokens=T)
    m.frontier(task("implement", after=diff(TEST, SUB)), tokens=T)
    m.frontier(bash("ls"), tokens=T)  # reading the return
    m.frontier(edit("/testbed/tests/test_a.py", after=diff(SUB)), tokens=T)
    w = measure(m.t).work
    assert (w.frontier_contract_tests_tokens, w.contract_tests_calls, w.frontier_exploring_tokens) == (3000, 3, 1000)
    assert (w.frontier_editing_tokens, w.setup_tokens) == (1000, 5000)


def test_fixed_overhead_is_the_first_request_s_prompt_less_its_user_message_taken_from_every_call():
    m = Made()
    m.frontier(read("/testbed/lib/a.py"), tokens=(1000, 0, 10, 0))
    m.frontier(read("/testbed/lib/b.py"), tokens=(100, 1000, 10, 0))
    m.t.first_user_text["ses_root"] = "fix the bug in a"  # 5 words
    w = measure(m.t, glm=words).work
    assert (w.frontier_fixed_prompt, w.frontier_fixed_overhead_tokens) == (995, 2 * 995)
    assert w.frontier_exploring_tokens == 1010 + 1110 - 2 * 995


def test_b_s_offloadable_share_is_its_tokens_from_its_first_edit_on():
    m = Made(variant="b")
    m.frontier(read("/testbed/lib/a.py"), tokens=T)
    m.frontier(read("/testbed/lib/b.py"), tokens=T)
    m.frontier(bash("sed -i s/1/2/ lib/a.py", after=MINE), tokens=T)
    m.frontier(bash("python -m pytest -q"), tokens=T)
    w = measure(m.t).work
    assert (w.offloadable_share, w.setup_tokens, w.frontier_editing_tokens) == (0.5, None, 1000)
    assert measure(Made(variant="p0").t).work.offloadable_share is None


def test_each_subagent_call_s_tokens_go_to_the_type_of_what_it_does():
    m = Made(variant="p2")
    m.frontier(task("implement", after=SUB, subs=[
        Sub([("read", "/testbed/lib/a.py"), ("grep", "/testbed/lib")], tokens=T),  # exploring
        Sub([("edit", "/testbed/lib/a.py")], changed=("/testbed/lib/a.py",), tokens=T),  # implementing
        Sub([("bash", "python -m pytest tests/test_a.py -q")], tokens=T),  # testing
        Sub([("edit", "/testbed/tests/test_b.py")], changed=("/testbed/tests/test_b.py",), tokens=T),  # testing
        Sub([("write", "/handover/result.json")], tokens=T),  # writing the return
        Sub([("read", "/handover/result.json")], tokens=T, parent="msg_re"),  # a re-prompt's: writing the return
        Sub([("todowrite", "")], tokens=T),  # other
        Sub(finish="stop", tokens=T),  # the closing call without a tool call: writing the return
    ]))  # fmt: skip
    m.log("re-prompt-ended", callID=m.t.handovers[0].call_id, number=1, message_id="msg_re")
    w = measure(m.t).work
    assert (w.subagent_exploring_tokens, w.subagent_implementing_tokens) == (1000, 1000)
    assert w.subagent_testing_tokens == 2000
    assert (w.subagent_writing_return_tokens, w.subagent_other_tokens) == (3000, 1000)


def test_a_result_file_written_into_the_repo_by_mistake_is_writing_the_return():
    m = Made(variant="p2")
    m.frontier(task("implement", subs=[Sub([("write", "/testbed/handover/result.json")], tokens=T),
                                       Sub([("write", "/testbed/result.json")], tokens=T)]))  # fmt: skip
    assert measure(m.t).work.subagent_writing_return_tokens == 2000


def test_a_read_counts_as_checking_only_for_files_a_return_already_changed():
    other = diff(RETURNED := SUB, section("lib/b.py", added=("y = 2",), new=True))
    m = Made()
    m.frontier(task("implement", after=RETURNED), tokens=T)
    m.frontier(bash("ls"), tokens=T)
    m.frontier(read("/testbed/lib/b.py"), tokens=T)  # only the second return changes b.py
    m.frontier(task("implement", after=other), tokens=T)
    w = measure(m.t).work
    assert (w.frontier_exploring_tokens, w.frontier_checking_tokens) == (1000, 0)


def test_a_read_that_is_part_of_two_edits_takes_the_type_of_the_edit_that_came_first():
    # the return changed two files; one model call reads both, the next two change one each: first its lines (redo),
    # then lines elsewhere (editing). Which file is changed first mustn't matter, nor the order of a set of file names.
    def tokens_by_type(first: str, second: str) -> tuple[int | None, int | None, int | None]:
        def sections(redone: bool, elsewhere: bool) -> dict[str, str]:
            out = {p: section(p, removed=("    return 1",), added=("    return compute()",)) for p in (first, second)}
            if redone:
                out[first] = section(first, removed=("    return 1",), added=("    return compute(x)",))
            if elsewhere:
                out[second] = section(second, removed=("    return 1", "import os"),
                                      added=("    return compute()", "import sys"))  # fmt: skip
            return out

        def after(redone: bool, elsewhere: bool) -> str:
            return diff(*(s for _, s in sorted(sections(redone, elsewhere).items())))

        m = Made()
        m.frontier(task("implement", after=after(False, False)), tokens=T)
        m.frontier(bash("ls"), tokens=T)  # reading the return
        m.frontier(bash("cat lib/a.py lib/b.py"), tokens=T)  # one call reads both: part of the edits that follow
        m.frontier(edit(f"/testbed/{first}", after=after(True, False)), tokens=T)  # redo
        m.frontier(edit(f"/testbed/{second}", after=after(True, True)), tokens=T)  # editing
        w = measure(m.t).work
        return w.frontier_redo_tokens, w.frontier_editing_tokens, w.frontier_checking_tokens

    assert tokens_by_type("lib/a.py", "lib/b.py") == (2000, 1000, 0)
    assert tokens_by_type("lib/b.py", "lib/a.py") == (2000, 1000, 0)
