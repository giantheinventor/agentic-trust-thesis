"""The verdicts (regrade/verdicts.py): why a contract test failed, what a version's run comes to, and the contract's
validity, weak and strict (analysis-plan.md, "Contract tests"; ticket 31)."""

import pytest

from regrade.verdicts import Error, Result, Run, Tally, failure_kind, tally, validity, weak_or_strict

BUILTIN_MRO = {
    "AssertionError": ("AssertionError", "Exception", "BaseException", "object"),
    "ImportError": ("ImportError", "Exception", "BaseException", "object"),
    "ModuleNotFoundError": ("ModuleNotFoundError", "ImportError", "Exception", "BaseException", "object"),
    "AttributeError": ("AttributeError", "Exception", "BaseException", "object"),
    "TypeError": ("TypeError", "Exception", "BaseException", "object"),
    "ValueError": ("ValueError", "Exception", "BaseException", "object"),
    "NameError": ("NameError", "Exception", "BaseException", "object"),
}


def error(kind: str, message: str, file: str | None = "tests/test_x.py", owner: str | None = "pkg/core.py") -> Error:
    """An error as the plugin records it; `owner`, for a missing module or name, is the file of the module it was looked
    for in, relative to the repo ("" outside it, None if not known)."""
    if kind == "Failed":  # pytest.fail, or pytest.raises that saw nothing raised
        return Error("_pytest.outcomes.Failed", ("Failed", "OutcomeException", "BaseException", "object"), message, file)
    return Error(f"builtins.{kind}", BUILTIN_MRO[kind], message, file, owner)


@pytest.mark.parametrize(
    ("kind", "message", "file"),
    [
        ("AssertionError", "assert 2 == 3", "tests/test_x.py"),
        ("AssertionError", "assert 2 == 3", "pkg/core.py"),  # an assert in the code under test counts the same
        ("Failed", "DID NOT RAISE <class 'ValueError'>", "tests/test_x.py"),
    ],
)
def test_assertions(kind, message, file):
    assert failure_kind(error(kind, message, file)) == "assertion"


@pytest.mark.parametrize(
    ("kind", "message", "file"),
    [
        ("ImportError", "cannot import name 'grouped' from 'pkg.core' (/testbed/pkg/core.py)", "tests/test_x.py"),
        ("ModuleNotFoundError", "No module named 'pkg.groups'", "tests/test_x.py"),
        ("AttributeError", "module 'pkg.core' has no attribute 'grouped'", "tests/test_x.py"),
        ("AttributeError", "'Env' object has no attribute 'groups'", "lib/spack/spack/test/env.py"),
        ("TypeError", "gc() got an unexpected keyword argument 'groups'", "tests/test_x.py"),
        ("TypeError", "Env.__init__() takes 2 positional arguments but 3 were given", "tests/conftest.py"),
        ("TypeError", "gc() missing 1 required positional argument: 'groups'", "tests/test_x.py"),
    ],
)
def test_a_name_or_signature_the_code_lacks_where_the_test_uses_it(kind, message, file):
    assert failure_kind(error(kind, message, file)) == "missing-name"


def test_a_module_the_agent_named_that_the_code_lacks(tmp_path):
    # "No module named 'pkg.groups'": the nearest package that exists is the repo's own
    assert failure_kind(error("ModuleNotFoundError", "No module named 'pkg.groups'", owner="pkg/__init__.py")) == (
        "missing-name")  # fmt: skip
    # an attribute missing on an object whose module isn't known (Python before 3.10 doesn't say)
    assert failure_kind(error("AttributeError", "'Env' object has no attribute 'groups'", owner=None)) == "missing-name"


@pytest.mark.parametrize(
    ("kind", "message", "owner"),
    [
        ("ModuleNotFoundError", "No module named 'hypothesis'", None),  # a library the image lacks
        ("ImportError", "cannot import name 'safe_dump_all' from 'yaml'", ""),  # a library's, outside the repo
        ("AttributeError", "module 'yaml' has no attribute 'grouped'", ""),
    ],
)
def test_a_name_a_library_lacks_is_no_name_the_agent_chose(kind, message, owner):
    assert failure_kind(error(kind, message, owner=owner)) == "other"


@pytest.mark.parametrize(
    ("kind", "message", "file"),
    [
        ("ImportError", "cannot import name 'x' from 'yaml'", "pkg/core.py"),  # the code's own import broke
        ("AttributeError", "'Env' object has no attribute 'groups'", "pkg/core.py"),  # behaviour, deep in the code
        ("AttributeError", "'NoneType' object has no attribute 'groups'", "tests/test_x.py"),  # the code returned None
        ("TypeError", "unsupported operand type(s) for +: 'int' and 'str'", "tests/test_x.py"),
        ("TypeError", "gc() got an unexpected keyword argument 'groups'", "pkg/core.py"),
        ("ValueError", "bad group", "pkg/core.py"),
        ("NameError", "name 'grouped' is not defined", "tests/test_x.py"),  # the test's own slip
        ("ImportError", "cannot import name 'grouped'", None),  # raised outside the repo
    ],
)
def test_everything_else_is_other(kind, message, file):
    assert failure_kind(error(kind, message, file)) == "other"


def test_a_failure_without_an_exception_is_other():
    assert failure_kind(None) == "other"


def run(*tests: tuple[str, str, str | None], status: str = "ran") -> Run:
    return Run(status, tuple(Result(test, result, failure) for test, result, failure in tests))


def test_a_version_passes_fails_or_has_no_tests_and_already_failing_tests_dont_count():
    excluded = frozenset({"tests/test_x.py::test_broken_in_the_image"})
    broken = ("tests/test_x.py::test_broken_in_the_image", "failed", "other")

    assert tally(run(("t::a", "passed", None), broken), excluded) == Tally("passed", None, 1, 1, 0)
    assert tally(run(("t::a", "skipped", None), broken), excluded) == Tally("no tests", None, 0, 0, 0)
    assert tally(run(), excluded) == Tally("no tests", None, 0, 0, 0)
    assert tally(None, excluded) == Tally("not run", None, 0, 0, 0)
    assert tally(run(status="not run"), excluded) == Tally("not run", None, 0, 0, 0)


def test_a_failing_version_is_named_by_its_worst_failure():
    names = ("t::a", "failed", "missing-name")
    other = ("t::b", "failed", "other")
    wrong = ("t::c", "failed", "assertion")
    ok = ("t::d", "passed", None)

    assert tally(run(names, ok), frozenset()) == Tally("failed", "missing-name", 2, 1, 1)
    assert tally(run(names, other), frozenset()) == Tally("failed", "other", 2, 0, 2)
    assert tally(run(names, other, wrong), frozenset()) == Tally("failed", "assertion", 3, 0, 3)
    # a run cut off at its time limit: the test that hung has no result, and counts as other
    assert tally(run(ok, names, status="timed out"), frozenset()) == Tally("failed", "other", 2, 1, 1)


PASSED = Tally("passed", None, 2, 2, 0)
NAMES = Tally("failed", "missing-name", 2, 0, 2)
WRONG = Tally("failed", "assertion", 2, 1, 1)
OTHER = Tally("failed", "other", 2, 1, 1)
EMPTY = Tally("no tests", None, 0, 0, 0)
NOT_RUN = Tally("not run", None, 0, 0, 0)


@pytest.mark.parametrize(
    ("original", "official", "own", "verdict", "official_only"),
    [
        pytest.param(NAMES, PASSED, [], "valid", "valid", id="good"),
        pytest.param(EMPTY, EMPTY, [], "not valid", "not valid", id="empty"),
        pytest.param(PASSED, PASSED, [], "not valid", "not valid", id="passes-on-the-original-code"),
        pytest.param(NAMES, WRONG, [], "not valid", "not valid", id="wrong"),
        pytest.param(NAMES, OTHER, [], "not valid", "not valid", id="other-on-the-official-fix"),
        pytest.param(WRONG, NAMES, [], "can't be judged", "can't be judged", id="names-the-official-fix-lacks"),
        pytest.param(WRONG, NAMES, [("implement-1", PASSED, True)], "valid", "can't be judged",
                     id="names-the-fix-lacks-but-the-trial-s-correct-code-has"),
        pytest.param(WRONG, NAMES, [("implement-1", PASSED, False)], "can't be judged", "can't be judged",
                     id="passes-only-on-code-the-hidden-tests-fail"),
        pytest.param(WRONG, WRONG, [("final", PASSED, True)], "valid", "not valid", id="wrong-on-the-fix-not-on-own"),
        pytest.param(NOT_RUN, PASSED, [], "not graded", "not graded", id="original-not-run"),
        pytest.param(NAMES, NOT_RUN, [], "not graded", "not graded", id="official-not-run"),
    ],
)
def test_validity(original, official, own, verdict, official_only):
    v = validity(original, official, own)
    assert (v.verdict, v.official_only) == (verdict, official_only)


def test_validity_says_why():
    assert validity(EMPTY, EMPTY, []).reason == "no contract test ran on the original code"
    assert validity(PASSED, PASSED, []).reason == "no contract test fails on the original code"
    assert validity(NAMES, PASSED, []).reason == "all pass on the official fix"
    assert validity(WRONG, NAMES, [("final", PASSED, True)]).reason == "all pass on the trial's own correct code: final"
    assert validity(NAMES, WRONG, []).reason == "fails on the official fix: assertion"
    assert validity(WRONG, NAMES, []).reason == "fails on the official fix only for a missing name or signature"


@pytest.mark.parametrize(
    ("contract", "hidden", "expected"),
    [
        (PASSED, False, "weak"),  # the contract passes on code that doesn't resolve the task
        (WRONG, True, "strict"),  # it fails on code that does
        (PASSED, True, ""),
        (WRONG, False, ""),
        (EMPTY, False, ""),
        (PASSED, None, ""),  # the hidden tests didn't run
    ],
)
def test_weak_or_strict(contract, hidden, expected):
    assert weak_or_strict(contract, hidden) == expected
