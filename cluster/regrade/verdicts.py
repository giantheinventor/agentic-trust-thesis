"""The verdicts on the contract tests (analysis-plan.md, "Contract tests"; ticket 31): why a test failed, what one
version's run comes to, the contract's validity, and whether it was weak or strict on a return.

Why a test failed, from the exception pytest caught (regrade/report_plugin/at_contract_report.py records it):
- **assertion**: an AssertionError (`assert`, unittest's assert methods, pytest.approx, pytest.raises' match), or
  pytest's Failed (pytest.fail, or pytest.raises that saw nothing raised): the code behaves otherwise than the test
  says.
- **missing-name**: the code lacks a name or signature the test uses: an ImportError (ModuleNotFoundError included), an
  AttributeError but on None, or a TypeError about the arguments a call was given, raised in a test file itself (the
  test-file pattern, conftest.py included), where the test names it. One raised deeper, in the code, is the code's
  behaviour. And the module or object that lacks the name must be the repo's own: a library the image lacks, or a
  name a library lacks, is no name the agent chose (an AttributeError's object is known from Python 3.10 on; before,
  it counts).
- **other**: everything else: another exception, an error of the test's own (a NameError), a hang. On the official fix
  this counts as not valid, like an assertion (your choice, 2026-12-01): the plan's exception is for names only.
"""

import re
from dataclasses import dataclass

from tasks.testfiles import is_test_file, read_patterns

ASSERTION, MISSING_NAME, OTHER = "assertion", "missing-name", "other"
# A version that failed is named by the first of these that occurs: missing-name only if every failure is one.
FAILURES = (ASSERTION, OTHER, MISSING_NAME)
PYTEST_FAILED = {"_pytest.outcomes.Failed", "builtins.Failed"}  # older pytest put outcomes in builtins' place
# Python's messages for a call given arguments its signature doesn't take (Python/ceval.c, Objects/call.c).
SIGNATURE = re.compile(
    r"got an unexpected keyword argument|takes (?:from )?\d+ (?:to \d+ )?(?:positional |keyword-only )?arguments? but"
    r"|missing \d+ required (?:positional|keyword-only) arguments?|got multiple values for (?:keyword )?argument"
    r"|takes no (?:keyword )?arguments|got some positional-only arguments passed as keyword arguments"
    r"|takes exactly (?:one|\d+) arguments?"
)


@dataclass(frozen=True)
class Error:
    """The exception a test failed with, as recorded."""

    type: str  # module and name, e.g. builtins.ImportError
    classes: tuple[str, ...]  # the names of its classes, its own first
    message: str
    file: str | None  # where it was raised, the innermost frame: relative to the repo; None outside it
    # For a missing module or name, the file of the module it was looked for in, relative to the repo: "" outside the
    # repo or no such module at all; None if not known (an AttributeError before Python 3.10, any other error)
    owner: str | None = None


def failure_kind(error: Error | None) -> str:
    if error is None:
        return OTHER
    if "AssertionError" in error.classes or error.type in PYTEST_FAILED:
        return ASSERTION
    if error.file is None or not is_test_file(error.file, read_patterns()):
        return OTHER
    if "ImportError" in error.classes:
        return MISSING_NAME if error.owner else OTHER
    if "AttributeError" in error.classes and not error.message.startswith("'NoneType' object") and error.owner != "":
        return MISSING_NAME
    if "TypeError" in error.classes and SIGNATURE.search(error.message):
        return MISSING_NAME
    return OTHER


# ---------------------------------------------------------------------- one version's run of the contract tests

PASSED, FAILED, NO_TESTS, NOT_RUN = "passed", "failed", "no tests", "not run"  # how a version did on the contract
RAN, TIMED_OUT = "ran", "timed out"  # how a run ended, besides NOT_RUN: a diff didn't apply, the run couldn't start


@dataclass(frozen=True)
class Result:
    """One contract test's result in one run: its setup, call and teardown together."""

    test: str  # its id: the file relative to the repo, then pytest's ::-parts; a file that failed to collect alone
    result: str  # passed, failed or skipped (xfail included)
    failure: str | None  # for a failed one, why: assertion, missing-name or other


@dataclass(frozen=True)
class Run:
    """What one run of the contract tests gave."""

    status: str  # RAN, TIMED_OUT (the results are those that came before the time limit) or NOT_RUN
    tests: tuple[Result, ...]


@dataclass(frozen=True)
class Tally:
    """How a version did on the contract tests, those that already fail in the image left out."""

    result: str  # PASSED (one passed and none failed), FAILED, NO_TESTS or NOT_RUN
    failure: str | None  # for FAILED, the first of FAILURES that occurs: a hang counts as other
    counted: int  # tests that passed or failed
    passed: int
    failed: int


def tally(run: Run | None, excluded: frozenset[str]) -> Tally:
    if run is None or run.status == NOT_RUN:
        return Tally(NOT_RUN, None, 0, 0, 0)
    counted = [r for r in run.tests if r.test not in excluded and r.result in (PASSED, FAILED)]
    passed = sum(r.result == PASSED for r in counted)
    kinds = {r.failure or OTHER for r in counted if r.result == FAILED} | ({OTHER} if run.status == TIMED_OUT else set())
    failure = next((k for k in FAILURES if k in kinds), None)
    result = FAILED if failure else PASSED if passed else NO_TESTS
    return Tally(result, failure, len(counted), passed, len(counted) - passed)


# ---------------------------------------------------------------------- the contract's verdicts

VALID, NOT_VALID, CANT_JUDGE, NOT_GRADED = "valid", "not valid", "can't be judged", "not graded"


@dataclass(frozen=True)
class Validity:
    verdict: str  # VALID, NOT_VALID, CANT_JUDGE, or NOT_GRADED if a run it needs didn't run
    reason: str
    official_only: str  # the stricter verdict, from the official fix alone


def validity(original: Tally, official: Tally, own: list[tuple[str, Tally, bool | None]]) -> Validity:
    """analysis-plan.md, "Contract tests", in its order: (1) no test fails on the original code, or there are none: not
    valid; (2) all pass on some correct code, the official fix or the trial's own code that passes the hidden tests:
    valid; (3) otherwise by why they fail on the official fix: only for a missing name or signature, can't be judged;
    for anything else, not valid. `own` is the trial's own code, its returns and its final code: name, tally, hidden tests passed."""
    if original.result == NOT_RUN:
        return Validity(NOT_GRADED, "the contract tests didn't run on the original code", NOT_GRADED)
    if original.result == NO_TESTS:
        return Validity(NOT_VALID, "no contract test ran on the original code", NOT_VALID)
    if original.result == PASSED:
        return Validity(NOT_VALID, "no contract test fails on the original code", NOT_VALID)
    if official.result == PASSED:
        return Validity(VALID, "all pass on the official fix", VALID)
    if official.result == NOT_RUN:
        strict, why = NOT_GRADED, "the contract tests didn't run on the official fix"
    elif official.result == FAILED and official.failure == MISSING_NAME:
        strict, why = CANT_JUDGE, "fails on the official fix only for a missing name or signature"
    else:
        strict, why = NOT_VALID, f"fails on the official fix: {official.failure or official.result}"
    correct = [name for name, counted, hidden in own if hidden is True and counted.result == PASSED]
    if correct:
        return Validity(VALID, f"all pass on the trial's own correct code: {', '.join(correct)}", strict)
    return Validity(strict, why, strict)


def weak_or_strict(contract: Tally, hidden: bool | None) -> str:
    """On one version of the trial's code: weak if the contract passes and the hidden tests fail, strict if it fails and
    they pass (analysis-plan.md, "Contract tests")."""
    if contract.result == PASSED and hidden is False:
        return "weak"
    if contract.result == FAILED and hidden is True:
        return "strict"
    return ""
