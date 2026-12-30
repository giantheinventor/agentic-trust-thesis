"""Line changes from saved diffs (measures/lines.py): which lines a call wrote or undid, whether a later call changed
lines an earlier one changed (redid, re-delegated, kept), and who wrote each line of the final change (the subagent's
share). Each saved diff is the repo's whole change so far against the trial's start, as the plugin saves it."""

from collections import Counter

from measures.lines import Change, Ledger, lines_of
from measures.tests.diffs import diff, section


def test_a_diff_s_lines_are_its_added_lines_and_the_original_lines_it_removed_per_file():
    d = diff(section("lib/a.py", removed=("    return 1",), added=("    return 2",), context=("def f():",)),
             section("lib/b.py", added=("x = 1", "y = 2"), new=True))  # fmt: skip
    assert lines_of(d) == Counter({("lib/a.py", "-", "    return 1"): 1, ("lib/a.py", "+", "    return 2"): 1,
                                   ("lib/b.py", "+", "x = 1"): 1, ("lib/b.py", "+", "y = 2"): 1})  # fmt: skip


def test_no_newline_markers_and_headers_are_no_lines():
    d = (
        "diff --git a/a.py b/a.py\nindex 1..2 100644\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x\n\\ No newline at end of "
        "file\n+y\n\\ No newline at end of file\n"
    )
    assert lines_of(d) == Counter({("a.py", "-", "x"): 1, ("a.py", "+", "y"): 1})


def test_a_binary_file_counts_as_one_line_that_differs_with_its_content():
    first = "diff --git a/img.png b/img.png\nnew file mode 100644\nindex 0..1\nGIT binary patch\nliteral 3\nKcmZ?l\n\n"
    second = "diff --git a/img.png b/img.png\nnew file mode 100644\nindex 0..2\nGIT binary patch\nliteral 3\nLcmZ?m\n\n"
    assert sum(lines_of(first).values()) == 1
    assert lines_of(first) != lines_of(second)


def test_a_filter_keeps_only_the_files_it_names():
    d = diff(section("lib/a.py", added=("x",)), section("tests/test_a.py", added=("def test_a(): pass",), new=True))
    assert set(lines_of(d, keep=lambda p: not p.startswith("tests/"))) == {("lib/a.py", "+", "x")}


def test_a_call_s_change_is_what_its_after_diff_has_that_its_before_diff_hadn_t_and_the_reverse():
    before = diff(section("lib/a.py", removed=("old",), added=("sub 1",)))
    after = diff(section("lib/a.py", removed=("old", "base 2"), added=("sub 1", "mine")))
    c = Change.between(before, after)
    assert c.wrote == Counter({("lib/a.py", "+", "mine"): 1, ("lib/a.py", "-", "base 2"): 1})
    assert c.undid == Counter()
    assert (c.files, c.size) == ({"lib/a.py"}, 2)


def test_a_frontier_edit_of_a_line_the_return_wrote_changes_the_return():
    start = ""
    returned = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))
    edited = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute(x)",)))
    assert reversed_lines(start, returned, edited) == 1


def test_an_edit_elsewhere_in_the_same_file_leaves_the_return_s_lines_alone():
    returned = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))
    edited = diff(section("lib/a.py", removed=("    return 1", "import os"),
                          added=("    return compute()", "import sys")))  # fmt: skip
    assert reversed_lines("", returned, edited) == 0


def test_putting_back_an_original_line_the_return_removed_changes_the_return():
    returned = diff(section("lib/a.py", removed=("keep_me()", "    return 1"), added=("    return 2",)))
    reverted = diff(section("lib/a.py", removed=("    return 1",), added=("    return 2",)))  # keep_me() is back
    assert reversed_lines("", returned, reverted) == 1


def test_a_git_checkout_of_the_file_undoes_every_line_the_return_changed():
    returned = diff(section("lib/a.py", removed=("a", "b"), added=("c", "d", "e")))
    assert reversed_lines("", returned, "") == 5


def test_a_reformat_that_only_changes_indentation_still_changes_the_lines():
    returned = diff(section("lib/a.py", added=("x=1",), new=True))
    formatted = diff(section("lib/a.py", added=("x = 1",), new=True))
    assert reversed_lines("", returned, formatted) == 1


def reversed_lines(*diffs: str) -> int:
    """How many of the return's lines the edit changed: the repo's change before the return, after it, after the
    edit."""
    start, returned, edited = diffs
    ledger = Ledger()
    ledger.apply("return", Change.between(start, returned))
    ledger.apply("edit", Change.between(returned, edited))
    return ledger.reversed_by("return", "edit")


def test_each_line_of_the_final_change_belongs_to_the_last_call_that_wrote_it():
    after_sub = diff(section("lib/a.py", removed=("base",), added=("s1", "s2", "s3")))
    after_frontier = diff(section("lib/a.py", removed=("base",), added=("s1", "s2", "f3", "f4")))
    final = lines_of(after_frontier)
    ledger = Ledger()
    ledger.apply("subagent", Change.between("", after_sub))
    ledger.apply("frontier", Change.between(after_sub, after_frontier))
    # s1, s2 and the removed base line are the subagent's; f3 and f4 the frontier agent's (s3 is gone)
    assert ledger.owners_of(final) == Counter({"subagent": 3, "frontier": 2})


def test_a_final_line_no_call_wrote_belongs_to_no_one():
    final = lines_of(diff(section("lib/a.py", added=("from_nowhere", "s1"), new=True)))
    ledger = Ledger()
    ledger.apply("subagent", Change.between("", diff(section("lib/a.py", added=("s1",), new=True))))
    assert ledger.owners_of(final) == Counter({"subagent": 1, "": 1})


def test_a_call_that_undoes_a_line_it_wrote_itself_undoes_its_own_copy_first():
    returned = diff(section("lib/a.py", added=("def f():", "    return None"), new=True))
    mine = diff(section("lib/a.py", added=("def f():", "    return None", "def g():", "    return None"), new=True))
    rewritten = diff(section("lib/a.py", added=("def f():", "    return None", "def g():", "    return 0"), new=True))
    ledger = Ledger()
    ledger.apply("return", Change.between("", returned))
    ledger.apply("frontier 1", Change.between(returned, mine))
    ledger.apply("frontier 2", Change.between(mine, rewritten))
    assert ledger.reversed_by("return", "frontier 2") == 0
    assert ledger.reversed_by("frontier 1", "frontier 2") == 1


def test_the_ledger_gives_each_final_line_s_owner():
    after_sub = diff(section("lib/a.py", removed=("base",), added=("s1", "s2", "s3")))
    after_frontier = diff(section("lib/a.py", removed=("base",), added=("s1", "s2", "f3", "f4")))
    ledger = Ledger()
    ledger.apply("subagent", Change.between("", after_sub))
    ledger.apply("frontier", Change.between(after_sub, after_frontier))
    final = lines_of(after_frontier) + lines_of(diff(section("lib/b.py", added=("nobody's",), new=True)))
    assert ledger.owners_of(final) == Counter({"subagent": 3, "frontier": 2, "": 1})


def test_a_line_taken_away_and_put_back_keeps_its_owner_and_counts_as_no_change():
    returned = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))
    ledger = Ledger()
    ledger.apply("return", Change.between("", returned))
    ledger.apply("git stash", Change.between(returned, ""))
    ledger.apply("git stash pop", Change.between("", returned))
    assert ledger.reversed_by("return", "git stash") == 0
    assert ledger.owners_of(lines_of(returned)) == Counter({"return": 2})


def test_a_line_another_call_deleted_and_the_frontier_agent_put_back_reverses_the_deletion_not_the_writer():
    mine = diff(section("lib/a.py", added=("x = 1",), new=True))
    ledger = Ledger()
    ledger.apply("frontier 1", Change.between("", mine))
    ledger.apply("return", Change.between(mine, ""))
    ledger.apply("frontier 2", Change.between("", mine))
    assert (ledger.reversed_by("frontier 1", "return"), ledger.reversed_by("return", "frontier 2")) == (0, 1)
    assert ledger.owners_of(lines_of(mine)) == Counter({"frontier 1": 1})
