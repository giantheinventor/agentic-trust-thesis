"""The test-file pattern (tasks/test-files.tsv), as the grader uses it (ticket 15; the pattern is ticket 01's)."""

import pytest

from tasks.testfiles import is_test_file, read_patterns


@pytest.mark.parametrize(
    "path",
    [
        "tests/test_a.py",  # a tests folder at the root
        "tests/data/input.json",  # anything in it, not only Python
        "pandas/tests/frame/test_api.py",  # a tests folder deeper down
        "test/unit/helpers.py",  # the other spelling, at the root
        "lib/spack/spack/test/cmd/gc.py",  # and deeper down
        "test_cli.py",  # pytest's default name, at the root
        "dagster_tests/test_asset.py",  # outside a tests folder
        "keras/layers/core_test.py",  # pytest's other default name
        "conftest.py",
        "src/pkg/conftest.py",
    ],
)
def test_paths_that_count_as_test_files(path):
    assert is_test_file(path, read_patterns())


@pytest.mark.parametrize(
    "path",
    [
        "src/pkg/core.py",
        "TESTING.md",  # vera's exception: a doc in the test patch, outside the pattern
        "docs/testing.md",
        "unittests/resources/a.py",  # reframe's test folder name, dropped with the task
        "tests",  # the folder itself, not a file in it
        "contest.py",
        "pkg/testing.py",
    ],
)
def test_paths_that_dont(path):
    assert not is_test_file(path, read_patterns())


def test_the_list_has_the_nine_patterns_of_decisions_md():
    assert read_patterns() == ["tests/*", "*/tests/*", "test/*", "*/test/*", "test_*.py", "*/test_*.py", "*_test.py",
                               "conftest.py", "*/conftest.py"]  # fmt: skip
