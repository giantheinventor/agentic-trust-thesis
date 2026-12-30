"""Grading: the agents' test-file changes undone before the hidden tests run (ticket 15), and reading test.sh's output
afterwards (tickets 15 and 32)."""

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from backend.grading import Reverted, HiddenTestRun, check_test_output, record_start, revert_test_files
from backend.tests import grading_output as output
from backend.tests.grading_output import CHECKOUT, GIT_REFUSED, NOTHING_TO_APPLY, PASSING, PATCHED_WITH_FUZZ, RESULT
from backend.tests.laptop_container import LaptopContainer, commit, git
from backend.trial_repo import hide_agent_files, restore_agent_files
from trial_folder import AGENT_FILES, TrialFolder


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """The trial folder, whose grading/ gets the start record."""
    return tmp_path / "trial"


def start(repo: Path, folder: Path) -> None:
    asyncio.run(record_start(LaptopContainer(), folder, str(repo)))


def revert(repo: Path, folder: Path) -> Reverted:
    return asyncio.run(revert_test_files(LaptopContainer(), folder, str(repo)))


def task_repo(repo: Path) -> None:
    """A small task repo: source, a tests folder with a conftest, and a doc."""
    commit(repo, "src/pkg/core.py", "def f():\n    return 1\n")
    commit(repo, "tests/conftest.py", "import pytest\n")
    commit(repo, "tests/test_core.py", "def test_f():\n    assert True\n")
    commit(repo, "README.md", "readme\n")


def test_a_changed_and_an_added_test_file_are_both_undone(repo, folder):
    task_repo(repo)
    start(repo, folder)
    (repo / "src/pkg/core.py").write_text("def f():\n    return 2\n")  # the fix: stays
    (repo / "tests/conftest.py").write_text("import pytest\nraise RuntimeError\n")
    (repo / "tests/test_mine.py").write_text("def test_mine():\n    pass\n")

    reverted = revert(repo, folder)

    assert reverted.restored == ["tests/conftest.py"]
    assert reverted.deleted == ["tests/test_mine.py"]
    assert (repo / "tests/conftest.py").read_text() == "import pytest\n"
    assert not (repo / "tests/test_mine.py").exists()
    assert (repo / "src/pkg/core.py").read_text() == "def f():\n    return 2\n"
    assert git(repo, "status", "--porcelain") == "M src/pkg/core.py"


def test_the_records_lie_where_the_trial_folder_module_reads_them(repo, folder):
    task_repo(repo)
    start(repo, folder)
    (repo / "tests/test_mine.py").write_text("def test_mine():\n    pass\n")
    revert(repo, folder)

    t = TrialFolder(folder)
    assert t.grading_start == {"commit": git(repo, "rev-parse", "HEAD"), "differing": []}
    assert (t.reverted or {})["deleted"] == ["tests/test_mine.py"]


def test_changes_the_agent_hid_from_git_or_committed_are_undone_too(repo, folder):
    task_repo(repo)
    commit(repo, "tests/test_io.py", "def test_io():\n    pass\n")
    commit(repo, "tests/data/case.txt", "case\n")
    begin = git(repo, "rev-parse", "HEAD")
    start(repo, folder)
    (repo / "tests/conftest.py").write_text("hidden change\n")
    git(repo, "update-index", "--skip-worktree", "tests/conftest.py")  # git status no longer shows it
    (repo / "tests/test_core.py").unlink()
    (repo / "tests/test_io.py").unlink()
    (repo / "tests/test_io.py").mkdir()  # a test file turned into a folder
    (repo / "tests/test_io.py/x.py").write_text("x\n")
    (repo / "tests/data/case.txt").unlink()
    (repo / "tests/data/case.txt").symlink_to("/etc/hosts")  # and one into a link
    (repo / "tests/test_staged.py").write_text("staged\n")
    git(repo, "add", "tests/test_staged.py")
    (repo / "src/pkg/core.py").write_text("def f():\n    return 2\n")
    commit(repo, "tests/test_committed.py", "committed\n")  # the agent's own commit, with the source change
    git(repo, "commit", "-q", "-am", "the agent's work")

    reverted = revert(repo, folder)

    assert reverted.restored == ["tests/conftest.py", "tests/data/case.txt", "tests/test_core.py", "tests/test_io.py"]
    assert reverted.deleted == ["tests/test_committed.py", "tests/test_io.py/x.py", "tests/test_staged.py"]
    assert (repo / "tests/conftest.py").read_text() == "import pytest\n"
    assert (repo / "tests/test_io.py").read_text() == "def test_io():\n    pass\n"
    assert (repo / "tests/data/case.txt").read_text() == "case\n" and not (repo / "tests/data/case.txt").is_symlink()
    assert not (repo / "tests/test_staged.py").exists() and not (repo / "tests/test_committed.py").exists()
    assert (repo / "src/pkg/core.py").read_text() == "def f():\n    return 2\n"
    assert git(repo, "diff", "--name-only", begin) == "src/pkg/core.py"  # index and work tree, against the start
    assert [line for line in git(repo, "ls-files", "-v").splitlines() if not line.startswith("H ")] == []


def test_test_files_that_already_differed_at_the_start_are_left_as_they_are(repo, folder):
    task_repo(repo)
    commit(repo, ".gitignore", "*.dat\n")
    (repo / "tests/data").mkdir()
    (repo / "tests/data/made-at-install.dat").write_text("from the image\n")  # ignored, there before the agent
    start(repo, folder)
    (repo / "tests/data/made-at-install.dat").write_text("the agent's\n")
    (repo / "tests/data/agent-output.dat").write_text("the agent's\n")  # ignored too, but new

    reverted = revert(repo, folder)

    assert reverted.deleted == ["tests/data/agent-output.dat"]
    assert reverted.kept == ["tests/data/made-at-install.dat"]
    assert (repo / "tests/data/made-at-install.dat").read_text() == "the agent's\n"


def test_caches_from_the_agents_test_runs_are_deleted_but_not_counted_as_test_files(repo, folder):
    task_repo(repo)
    start(repo, folder)
    (repo / "tests/__pycache__").mkdir()
    (repo / "tests/__pycache__/test_core.cpython-312-pytest-9.2.0.pyc").write_bytes(b"\0")
    (repo / "tests/.pytest_cache/v").mkdir(parents=True)
    (repo / "tests/.pytest_cache/v/lastfailed").write_text("{}\n")
    (repo / "tests/test_mine.py").write_text("def test_mine():\n    pass\n")

    reverted = revert(repo, folder)

    assert reverted.deleted == ["tests/test_mine.py"]
    assert reverted.caches == ["tests/.pytest_cache/v/lastfailed",
                               "tests/__pycache__/test_core.cpython-312-pytest-9.2.0.pyc"]  # fmt: skip
    assert not (repo / "tests/__pycache__/test_core.cpython-312-pytest-9.2.0.pyc").exists()


def test_a_lock_left_by_a_git_command_killed_at_the_agents_end_is_removed(repo, folder):
    task_repo(repo)
    start(repo, folder)
    (repo / "tests/conftest.py").write_text("changed\n")
    (repo / ".git/index.lock").write_text("")  # git status was killed while it held the index

    reverted = revert(repo, folder)

    assert reverted.stale_lock and not (repo / ".git/index.lock").exists()
    assert reverted.restored == ["tests/conftest.py"]
    git(repo, "checkout", "HEAD", "--", "tests/conftest.py")  # what test.sh does first; it needs the lock free


def test_a_test_file_that_cant_be_put_back_stops_grading(repo, folder):
    task_repo(repo)
    start(repo, folder)
    (repo / "tests/stuck").mkdir()
    (repo / "tests/stuck/test_planted.py").write_text("planted\n")
    (repo / "tests/stuck").chmod(0o555)  # its file can't be deleted (not as root on the laptop)
    (repo / "tests/test_zzz.py").write_text("deleted after it, fine\n")
    try:
        with pytest.raises(RuntimeError, match="tests/stuck/test_planted.py"):
            revert(repo, folder)
    finally:
        (repo / "tests/stuck").chmod(0o755)


def test_ai_agent_files_in_a_test_folder_survive_hiding_putting_back_and_the_revert(repo, folder):
    """The order the backend and the verifier use: record the start, hide the AI-agent files; after the agent, put
    them back, then revert."""
    task_repo(repo)
    commit(repo, "tests/AGENTS.md", "how to run the tests\n")
    (repo / "tests/.claude").mkdir()
    (repo / "tests/.claude/settings.json").write_text("{}\n")  # untracked
    saved = folder / AGENT_FILES
    start(repo, folder)
    asyncio.run(hide_agent_files(LaptopContainer(), saved, str(repo)))
    (repo / "tests/conftest.py").write_text("changed\n")

    asyncio.run(restore_agent_files(LaptopContainer(), saved, str(repo)))
    reverted = revert(repo, folder)

    assert reverted.restored == ["tests/conftest.py"] and reverted.deleted == []
    assert reverted.kept == ["tests/.claude/settings.json"]
    assert (repo / "tests/AGENTS.md").read_text() == "how to run the tests\n"
    assert (repo / "tests/.claude/settings.json").read_text() == "{}\n"


def read(text: str) -> HiddenTestRun:
    return check_test_output(text + RESULT)


def test_clean_test_output_means_the_hidden_tests_ran():
    run = read(CHECKOUT + PASSING)

    assert run == HiddenTestRun(
        test_patch="git apply", patch_error=None, collected=2, no_test_ran=None, no_test_ran_line=None
    )


@pytest.mark.parametrize("extra", ["", "File tests/test_core.py is read-only; trying to patch anyway\n"])
def test_a_patch_git_refused_but_patch_applied_with_fuzz_counts_as_applied(extra):
    run = read(CHECKOUT + GIT_REFUSED + extra + PATCHED_WITH_FUZZ + PASSING)

    assert (run.test_patch, run.patch_error, run.no_test_ran) == ("patch", None, None)


NOT_APPLIED = [
    # The patch file is empty: patch says nothing.
    (NOTHING_TO_APPLY, 'error: No valid patches in input (allow with "--allow-empty")'),
    (
        "error: can't open patch '/tmp/test_patch.diff': No such file or directory\n"
        "patch: **** Can't open patch file /tmp/test_patch.diff : No such file or directory\n",
        "error: can't open patch '/tmp/test_patch.diff': No such file or directory",
    ),
    (
        NOTHING_TO_APPLY + "patch: **** Only garbage was found in the patch input.\n",
        'error: No valid patches in input (allow with "--allow-empty")',
    ),
    (
        "error: corrupt patch at line 7\npatching file f.py\npatch: **** unexpected end of file in patch\n",
        "error: corrupt patch at line 7",
    ),
    (
        GIT_REFUSED + "patching file tests/test_core.py\nHunk #1 FAILED at 1.\n"
        "1 out of 1 hunk FAILED -- saving rejects to file tests/test_core.py.rej\n",
        "error: patch failed: tests/test_core.py:1",
    ),
    # Only part of it applied.
    (
        GIT_REFUSED + "patching file tests/a.py\npatching file tests/test_core.py\nHunk #2 FAILED at 40.\n"
        "1 out of 2 hunks FAILED -- saving rejects to file tests/test_core.py.rej\n",
        "error: patch failed: tests/test_core.py:1",
    ),
    (
        GIT_REFUSED + "patching file f.py\nReversed (or previously applied) patch detected!  Assume -R? [n] \n"
        "Apply anyway? [n] \nSkipping patch.\n1 out of 1 hunk ignored -- saving rejects to file f.py.rej\n",
        "error: patch failed: tests/test_core.py:1",
    ),
    (
        "error: f.py: wrong type\npatching file f.py\n"
        "Reversed (or previously applied) patch detected!  Assuming -R.\n",
        "Reversed (or previously applied) patch detected!  Assuming -R.",
    ),
    (
        GIT_REFUSED + "patching file f.py\nNot deleting file f.py as content differs from patch\n",
        "error: patch failed: tests/test_core.py:1",
    ),
    (GIT_REFUSED + "/tests/test.sh: line 101: patch: command not found\n", "error: patch failed: tests/test_core.py:1"),
    # git's own line is one that code under test prints too: patch's decides.
    (
        "error: q.py: No such file or directory\ncan't find file to patch at input line 4\nFile to patch: \n"
        "Skip this patch? [y] \nSkipping patch.\n1 out of 1 hunk ignored\n",
        "can't find file to patch at input line 4",
    ),
    (
        "error: f.py: is a symlink\nFile f.py is not a symbolic link -- refusing to patch\n"
        "1 out of 1 hunk ignored -- saving rejects to file f.py.rej\n",
        "File f.py is not a symbolic link -- refusing to patch",
    ),
    (
        "error: f.py: wrong type\npatching file a.py\nFile b.png: git binary diffs are not supported.\n",
        "File b.png: git binary diffs are not supported.",
    ),
    (
        "error: q.py: No such file or directory\nCannot rename file without two valid file names\n",
        "Cannot rename file without two valid file names",
    ),
    (
        "error: f.py: wrong type\nFile f.py: can't change file type from 0100644 to 0120000.\npatching file g.py\n",
        "File f.py: can't change file type from 0100644 to 0120000.",
    ),
    (
        "error: invalid path '../f.py'\nInvalid file name ../f.py -- skipping patch\npatching file g.py\n",
        "Invalid file name ../f.py -- skipping patch",
    ),
    # Nothing of git's at all.
    (
        "/tests/test.sh: line 104:   812 Killed                  git apply --whitespace=nowarn /tmp/test_patch.diff\n"
        "patching file f.py\nHunk #1 FAILED at 1.\n",
        "Hunk #1 FAILED at 1.",
    ),
    (
        "/tests/test.sh: line 104: git: command not found\n/tests/test.sh: line 104: patch: command not found\n",
        "/tests/test.sh: line 104: patch: command not found",
    ),
    (
        "error: f.py: wrong type\npatching file f.py\n"
        "/tests/test.sh: line 104:   813 Killed                  patch --fuzz=5 -p1 -i /tmp/test_patch.diff\n",
        "/tests/test.sh: line 104:   813 Killed                  patch --fuzz=5 -p1 -i /tmp/test_patch.diff",
    ),
]


@pytest.mark.parametrize("pytest_output", [PASSING, output.COLLECTION_ERROR, output.QUIET, output.KILLED, ""])
@pytest.mark.parametrize(("patch_output", "why"), NOT_APPLIED)
def test_a_test_patch_neither_git_nor_patch_applied_didnt_apply_whatever_pytest_did(patch_output, why, pytest_output):
    run = read(CHECKOUT + patch_output + pytest_output)

    assert (run.test_patch, run.patch_error) == (None, why)


# What code under test, a plugin or a conftest can print, before pytest's header too. Only what git and patch say
# decides about the patch.
NOT_GITS = [
    "fatal: No names found, cannot describe anything.\n",
    "error: no config file\n",
    "error: settings.toml: No such file or directory\n",
]


@pytest.mark.parametrize("printed", NOT_GITS)
@pytest.mark.parametrize("pytest_output", [PASSING, output.QUIET, output.CONFTEST_ERROR, output.BAD_CONFIG])
def test_an_error_line_that_isnt_gits_doesnt_mean_that_the_patch_didnt_apply(printed, pytest_output):
    run = read(CHECKOUT + printed + pytest_output)

    assert (run.test_patch, run.patch_error) == ("git apply", None)
    assert (run.no_test_ran is None) == (pytest_output in (PASSING, output.QUIET))


@pytest.mark.parametrize("printed", [GIT_REFUSED, PATCHED_WITH_FUZZ, "Hunk #1 FAILED at 1.\n"])
def test_what_a_test_prints_about_a_patch_of_its_own_says_nothing_about_the_test_patch(printed):
    """copier's own tests run git apply, and pytest shows what a failed test printed."""
    run = read(CHECKOUT + PASSING.replace("=== PASSES ===", "=== FAILURES ===\n" + printed))

    assert (run.test_patch, run.patch_error) == ("git apply", None)


@pytest.mark.parametrize("printed", ["collected 3 items\n", "PASSED tests/a.py::test_a\n", "_ ERROR collecting a.py _\n"])
def test_what_is_printed_before_pytests_header_isnt_pytests(printed):
    run = read(CHECKOUT + printed + output.NOT_FOUND)

    assert (run.collected, run.no_test_ran) == (0, "test not found")


# What pytest prints when it runs no test; how many it had collected, the cause recorded, and the line that says so.
NO_TEST_RAN = [
    pytest.param(
        output.COLLECTION_ERROR, 0, "collection error",
        "ImportError: cannot import name 'ButtonField' from 'wtforms.fields' (/testbed/src/wtforms/fields/__init__.py)",
        id="the-hidden-tests-import-a-name-the-agent-didnt-add",
    ),
    pytest.param(
        output.INTERRUPTED_AFTER_COLLECTING, 5, "collection error",
        "ImportError: cannot import name 'Thing' from 'pkg'",
        id="one-file-of-several-has-a-collection-error",
    ),
    pytest.param(
        output.SYNTAX_ERROR, 0, "collection error", "SyntaxError: invalid syntax", id="the-code-has-a-syntax-error"
    ),
    pytest.param(
        output.LONG_TRACEBACK, 0, "collection error", "ValueError: no", id="the-code-raises-when-it-is-imported"
    ),
    pytest.param(
        output.MISMATCH, 1, "collection error", "tests/api/test_core.py", id="a-collection-error-without-an-exception"
    ),
    pytest.param(
        output.XDIST_COLLECTION_ERROR, 0, "collection error",
        "ImportError: cannot import name 'Thing' from 'pkg' (/testbed/pkg.py)",
        id="xdist-prints-no-interrupted-line",
    ),
    pytest.param(output.XDIST_WORKERS_DIFFER, 1, "collection error", "gw1", id="xdists-workers-differ"),
    pytest.param(
        output.QUIET_COLLECTION_ERROR, None, "collection error",
        "ImportError: cannot import name 'Nope' from 'pkg' (/testbed/pkg.py)",
        id="quiet",
    ),
    pytest.param(
        output.CONFTEST_ERROR, None, "conftest didn't load",
        "ImportError while loading conftest '/testbed/tests/conftest.py'.",
        id="conftest",
    ),
    pytest.param(
        output.NOT_FOUND, 0, "test not found", "ERROR: file or directory not found: tests/test_new.py", id="no-such-file"
    ),
    pytest.param(
        output.NAME_NOT_FOUND, 0, "test not found", "ERROR: not found: /testbed/tests/test_a.py::test_new",
        id="no-such-test",
    ),
    pytest.param(
        output.PYTEST_MISSING, None, "pytest missing", "/tests/test.sh: line 106: pytest: command not found",
        id="no-pytest-command",
    ),
    pytest.param(
        output.NO_PYTEST_MODULE, None, "pytest missing", "ModuleNotFoundError: No module named 'pytest'",
        id="no-pytest-module",
    ),
    pytest.param(output.KILLED, None, "pytest killed", output.KILLED.strip(), id="killed-with-its-output-unwritten"),
    pytest.param(
        "============================= test session starts ==============================\n"
        "collecting ... " + output.KILLED.replace("Killed   ", "Bus error"), None, "pytest killed",
        "collecting ... " + output.KILLED.replace("Killed   ", "Bus error").strip(),
        id="killed-while-collecting",
    ),
    pytest.param(output.CRASHED, 1, "pytest crashed", "RuntimeError: x", id="crashed-after-collecting"),
    pytest.param(output.CRASHED_WITH_A_WARNING, 1, "pytest crashed", "RuntimeError: x", id="crashed-with-a-warning"),
    pytest.param(output.CRASHED_AT_START, None, "pytest crashed", "RuntimeError: x", id="crashed-before-its-header"),
    pytest.param(
        output.INTERRUPTED_COLLECTING, 0, "pytest stopped", "KeyboardInterrupt", id="interrupted-while-collecting"
    ),
    pytest.param(output.BAD_CONFIG, None, "pytest didn't start", output.BAD_CONFIG.strip(), id="config-file-broken"),
    pytest.param(
        output.BAD_OPTION, None, "pytest didn't start", "pytest: error: unrecognized arguments: --nope", id="bad-option"
    ),
    pytest.param(output.SKIPPED, 0, "no test collected", None, id="the-test-file-skipped-itself"),
    pytest.param(output.DESELECTED, 1, "no test selected", None, id="every-test-deselected"),
    pytest.param("", None, "no collection line", None, id="pytest-ended-without-a-word"),
]  # fmt: skip


@pytest.mark.parametrize("patch_output", ["", GIT_REFUSED + PATCHED_WITH_FUZZ], ids=["git-apply", "patch"])
@pytest.mark.parametrize(("pytest_output", "collected", "cause", "line"), NO_TEST_RAN)
def test_the_patch_applied_and_pytest_ran_no_test(patch_output, pytest_output, collected, cause, line):
    """decisions.md, "One trial", step 10 (2026-12-01): no infrastructure failure, whatever kept pytest from a test."""
    run = read(CHECKOUT + patch_output + pytest_output)

    assert (run.test_patch, run.patch_error) == ("patch" if patch_output else "git apply", None)
    assert (run.collected, run.no_test_ran, run.no_test_ran_line) == (collected, cause, line)


@pytest.mark.parametrize(("pytest_output", "collected", "cause", "line"), NO_TEST_RAN)
def test_that_no_test_ran_is_on_record_when_the_patch_didnt_apply_either(pytest_output, collected, cause, line):
    run = read(NOTHING_TO_APPLY + pytest_output)

    assert run.patch_error == 'error: No valid patches in input (allow with "--allow-empty")'
    assert (run.collected, run.no_test_ran, run.no_test_ran_line) == (collected, cause, line)


def test_without_any_output_nothing_says_that_the_patch_applied():
    run = check_test_output("\n")

    assert (run.test_patch, run.patch_error) == (None, "test.sh left no output")


@pytest.mark.parametrize(
    ("pytest_output", "collected"),
    [
        pytest.param(output.XDIST, 7, id="xdist-prints-the-workers-count"),  # copier-2646 and qcodes-8039
        pytest.param(output.XDIST_ONE_FILE_OF_TWO, 1, id="xdist-goes-on-after-a-collection-error-in-one-file"),
        pytest.param(output.QUIET, None, id="quiet"),
        pytest.param(output.INTERRUPTED_IN_THE_FIRST_TEST, 2, id="interrupted-in-the-first-test"),
    ],
)
def test_a_run_whose_tests_started_ran_them(pytest_output, collected):
    run = read(CHECKOUT + pytest_output)

    assert (run.collected, run.no_test_ran, run.no_test_ran_line) == (collected, None, None)


ORACLE_RUNS = Path(__file__).resolve().parents[3] / "context/evidence/oracle"


@dataclass
class OracleRun:
    task: str
    kind: str  # fix1, fix2, fix3 or nofix
    test_stdout: str
    reward: str


def oracle_runs() -> list[OracleRun]:
    """The oracle check's saved runs of the kept tasks (cluster/oracle/)."""
    kept = {row.split("\t")[0] for row in (ORACLE_RUNS / "tasks.tsv").read_text().splitlines() if "\tyes\t" in row}
    return [OracleRun(task=p.parts[-4], kind=p.parts[-3], test_stdout=p.read_text(errors="replace"),
                      reward=(p.parent / "reward.txt").read_text().strip())
            for p in sorted(ORACLE_RUNS.glob("runs/*/*/verifier/test-stdout.txt")) if p.parts[-4] in kept]  # fmt: skip


def test_every_oracle_fix_run_of_a_kept_task_ran_its_tests():
    """All 303 fix runs of the 101 kept tasks got reward 1, so their hidden tests ran."""
    runs = [r for r in oracle_runs() if r.kind != "nofix"]
    outputs = [check_test_output(r.test_stdout) for r in runs]

    assert len(runs) == 303 and {r.reward for r in runs} == {"1"}
    assert [(r.task, run) for r, run in zip(runs, outputs) if run.patch_error or run.no_test_ran or not run.collected] == []


def test_without_the_fix_only_the_tasks_whose_tests_dont_import_ran_no_test_and_each_is_unresolved():
    """The no-fix runs: the oracle check flagged 7 kept tasks whose tests weren't found at all, because they import a
    name the fix adds (tasks.tsv, nofix-f2p-tests-not-found). Every other no-fix run ran its tests and failed."""
    flagged = {row.split("\t")[0] for row in (ORACLE_RUNS / "tasks.tsv").read_text().splitlines()
               if "\tyes\t" in row and "nofix-f2p-tests-not-found" in row}  # fmt: skip
    runs = [(r, check_test_output(r.test_stdout)) for r in oracle_runs() if r.kind == "nofix"]
    none_ran = {r.task: run.no_test_ran for r, run in runs if run.no_test_ran}

    assert len(runs) == 101 and len(flagged) == 7
    assert none_ran.keys() == flagged
    assert set(none_ran.values()) == {"collection error"}
    assert [run for _, run in runs if run.no_test_ran and not re.match(r"\w+Error: ", run.no_test_ran_line or "")] == []
    assert [r.task for r, run in runs if run.patch_error or r.reward != "0"] == []
