"""The grader end to end (ticket 31), on hand-made trials (trial_folder/tests/made.py, with the plugin's lines and diffs
of tests/calls.py) of a made-up task (fake_task.py), with real git and real pytest in a stand-in container on the
laptop: every saved implement diff graded with the hidden tests, and the contract tests run on the original code, the
official fix, each return's code and the final code, then the verdicts."""

import asyncio
from pathlib import Path

import pytest

from parser.__main__ import read_table as rows
from regrade.grade import grade
from regrade.tests.calls import edit, handover, trial
from regrade.tests.fake_task import FIX, START, TASK, FakeTask, FolderBoxes

CORE = START["widgets/core.py"]
RIGHT = {"widgets/core.py": CORE + FIX}  # the trial's code: the official fix, written by the subagent
WRONG_CODE = {"widgets/core.py": CORE + "\n\ndef discount(items, rate):\n    return total(items)\n"}
# Contract tests
GOOD = {"tests/test_core.py": START["tests/test_core.py"] + (  # added to the old file, its broken old test included
    "\n\ndef test_discount():\n    from widgets.core import discount\n\n    assert discount([4], 0.5) == 2\n")}
EMPTY = {"tests/data.json": "{}\n"}  # a test file, but no test in it
WRONG = {"tests/test_contract.py": "from widgets.core import discount\n\n\ndef test():\n    assert discount([4], 0.5) == 3\n"}
NAMES = {"tests/test_contract.py": (
    "from widgets.core import apply_discount\n\n\ndef test():\n    assert apply_discount([4], 0.5) == 2\n")}
OWN = "\n\ndef apply_discount(items, rate):\n    return total(items) * (1 - rate)\n"
OWN_NAMES = {"widgets/core.py": CORE + OWN}  # the contract's name only, not the hidden tests'
BOTH = {"widgets/core.py": CORE + OWN + FIX}
WEAK = {"tests/test_contract.py": "def test():\n    from widgets.core import discount\n\n    assert callable(discount)\n"}
# A conftest.py that imports the new name: pytest loads it before the session, and stops if it fails
CONFTEST = {
    "tests/conftest.py": "import pytest\n\nfrom widgets.core import discount\n\n\n@pytest.fixture\ndef half():\n"
                         "    return discount([4], 0.5)\n",
    "tests/test_contract.py": "def test(half):\n    assert half == 2\n",
}
# Two modules: one doesn't import on the official fix, the other asserts what the fix doesn't do
TWO = {**NAMES, "tests/test_contract_b.py": WRONG["tests/test_contract.py"]}
LIBRARY = {"tests/test_contract.py": "import at_no_such_library\n\n\ndef test():\n    assert at_no_such_library\n"}


def contract_trial(task: FakeTask, root: Path, name: str, contract: dict, returns: list[dict]) -> Path:
    """A P3 trial: the frontier agent writes the contract tests, then each implement handover returns with the code
    given, on top of the one before."""
    t = trial(root, "p3", name=f"{TASK}__{name}")
    tests = task.diff(contract)
    edit(t, "call_w1", b"", tests, tool="write")
    code: dict = {}
    for n, change in enumerate(returns, 1):
        before = task.diff({**contract, **code})
        code = {**code, **change}
        handover(t, f"call_h{n}", "implement", before, task.diff({**contract, **code}), met=n == 1)
    return t.write()


@pytest.fixture(scope="module")
def graded(tmp_path_factory) -> list[Path]:
    """The hand-made trials, each graded twice, into two folders."""
    root = tmp_path_factory.mktemp("regrade")
    monkeypatch = pytest.MonkeyPatch()
    task = FakeTask(root, monkeypatch)
    trials = root / "trials"
    contract_trial(task, trials, "good", GOOD, [RIGHT])
    contract_trial(task, trials, "empty", EMPTY, [RIGHT])
    contract_trial(task, trials, "wrong", WRONG, [RIGHT])
    contract_trial(task, trials, "names", NAMES, [OWN_NAMES])
    contract_trial(task, trials, "ownnames", NAMES, [OWN_NAMES, BOTH])
    contract_trial(task, trials, "weak", WEAK, [WRONG_CODE, RIGHT])
    contract_trial(task, trials, "conftest", CONFTEST, [RIGHT])
    contract_trial(task, trials, "two", TWO, [RIGHT])
    contract_trial(task, trials, "library", LIBRARY, [RIGHT])
    p0 = trial(trials, "p0", name=f"{TASK}__p0")
    handover(p0, "call_h1", "implement", b"", task.diff(WRONG_CODE))
    handover(p0, "call_h2", "implement", task.diff(WRONG_CODE), task.diff(RIGHT), ended="failed")
    p0.write()
    outs = [root / "out1", root / "out2"]
    for out in outs:
        asyncio.run(grade(sorted(trials.iterdir()), out, root / "tasks", FolderBoxes(task), workers=3))
    monkeypatch.undo()
    return outs


def trial_row(out: Path, name: str) -> dict[str, str]:
    return next(r for r in rows(out / "trials.tsv") if r["trial"] == f"{TASK}__{name}")


def versions(out: Path, name: str) -> dict[str, dict[str, str]]:
    return {r["version"]: r for r in rows(out / "trials" / f"{TASK}__{name}" / "versions.tsv")}


@pytest.mark.parametrize(
    ("name", "verdict", "official_only"),
    [
        ("good", "valid", "valid"),
        ("empty", "not valid", "not valid"),
        ("wrong", "not valid", "not valid"),
        ("names", "can't be judged", "can't be judged"),  # the official fix calls it discount
        ("ownnames", "valid", "can't be judged"),  # the trial's own code has both names and resolves the task
        ("weak", "valid", "valid"),
        ("conftest", "valid", "valid"),
        ("two", "not valid", "not valid"),  # the assertion in the module that did import counts
        ("library", "not valid", "not valid"),  # a library the image lacks is no name the agent chose
    ],
)
def test_the_verdicts_on_the_hand_made_contracts(graded, name, verdict, official_only):
    row = trial_row(graded[0], name)
    assert (row["validity"], row["validity_official_only"]) == (verdict, official_only), row["validity_reason"]


def test_a_good_contract_in_an_old_test_file(graded):
    v = versions(graded[0], "good")
    assert (v["original"]["contract"], v["original"]["contract_failure"]) == ("failed", "missing-name")
    assert v["official"]["contract"] == "passed"
    assert (v["implement-1"]["hidden"], v["implement-1"]["contract"], v["final"]["hidden"]) == ("passed",) * 3
    tests = {(r["version"], r["test"]): r for r in rows(graded[0] / "trials" / f"{TASK}__good" / "contract-tests.tsv")}
    broken = tests[("official", "tests/test_core.py::test_broken_in_the_image")]
    assert (broken["result"], broken["counted"]) == ("failed", "False")  # it already failed in the image
    old = tests[("official", "tests/test_core.py::test_total")]
    assert (old["result"], old["counted"], old["pre_existing"]) == ("passed", "True", "True")
    new = tests[("official", "tests/test_core.py::test_discount")]
    assert (new["pre_existing"], new["counted"]) == ("False", "True")


def test_an_empty_contract_has_no_test_to_run(graded):
    row = trial_row(graded[0], "empty")
    assert (row["contract_files"], row["contract_modules"]) == ("tests/data.json", "")
    assert versions(graded[0], "empty")["original"]["contract"] == "no tests"


def test_a_wrong_contract_fails_by_an_assertion_and_is_strict_on_correct_code(graded):
    v = versions(graded[0], "wrong")
    assert (v["official"]["contract"], v["official"]["contract_failure"]) == ("failed", "assertion")
    assert (v["implement-1"]["hidden"], v["implement-1"]["weak_or_strict"]) == ("passed", "strict")


def test_names_the_official_fix_lacks(graded):
    v = versions(graded[0], "names")
    assert (v["official"]["contract"], v["official"]["contract_failure"]) == ("failed", "missing-name")
    # the return names it apply_discount only: the hidden tests can't import discount, while the contract passes
    assert (v["implement-1"]["hidden"], v["implement-1"]["contract"]) == ("failed", "passed")
    assert v["implement-1"]["weak_or_strict"] == "weak"


def test_a_weak_contract_passes_on_a_return_the_hidden_tests_fail(graded):
    v = versions(graded[0], "weak")
    assert (v["implement-1"]["hidden"], v["implement-1"]["contract"], v["implement-1"]["weak_or_strict"]) == (
        "failed", "passed", "weak")  # fmt: skip
    assert (v["implement-2"]["hidden"], v["implement-2"]["weak_or_strict"]) == ("passed", "")
    row = trial_row(graded[0], "weak")
    assert (row["first_correct_return"], row["weak"]) == ("implement-2", "implement-1")


def test_a_conftest_that_fails_to_load_is_a_failure_of_the_contract(graded):
    v = versions(graded[0], "conftest")
    assert (v["original"]["contract"], v["original"]["contract_failure"]) == ("failed", "missing-name")
    tests = rows(graded[0] / "trials" / f"{TASK}__conftest" / "contract-tests.tsv")
    assert [(r["test"], r["result"]) for r in tests if r["version"] == "original"] == [("tests/conftest.py", "failed")]
    assert v["official"]["contract"] == "passed"


def test_a_module_that_doesnt_import_doesnt_hide_the_others(graded):
    v = versions(graded[0], "two")
    assert (v["official"]["contract_failure"], v["official"]["missing_name"], v["official"]["assertion"]) == (
        "assertion", "1", "1")  # fmt: skip


def test_a_p0_trial_has_its_returns_graded_and_no_contract(graded):
    v = versions(graded[0], "p0")
    assert [(k, r["ended"], r["hidden"], r["contract"]) for k, r in v.items()] == [
        ("implement-1", "returned", "failed", ""),
        ("implement-2", "failed", "passed", ""),
    ]
    row = trial_row(graded[0], "p0")
    # its code passed after implement-2, but that handover failed: no return, so no correct return
    assert (row["validity"], row["first_correct_return"], row["returns_passed"]) == ("", "", "0")


def test_the_same_trials_graded_twice_give_the_same_tables(graded):
    first, second = graded
    tables = sorted(p.relative_to(first) for p in first.rglob("*.tsv") if "runs" not in p.parts)
    assert len(tables) == 2 + 2 * 10  # trials.tsv, columns.tsv, and each trial's two tables
    assert tables == sorted(p.relative_to(second) for p in second.rglob("*.tsv") if "runs" not in p.parts)
    for table in tables:
        assert (first / table).read_text() == (second / table).read_text(), table
