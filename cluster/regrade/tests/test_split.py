"""The diff splitter (regrade/split.py): a saved diff into its code part, which the hidden tests grade with the test
files dropped as grading drops them, and its test part, which holds the contract tests (ticket 31)."""

from regrade.split import split_diff
from regrade.tests.repos import apply, plugin_diff, task_repo


def test_the_code_part_and_the_test_part_each_apply_on_their_own(tmp_path, monkeypatch):
    repo = task_repo(tmp_path / "trial", monkeypatch, {"pkg/core.py": "x = 1\n", "tests/test_core.py": "old\n"})
    (repo / "pkg/core.py").write_text("x = 2\n")
    (repo / "pkg/new.py").write_text("y = 3\n")
    (repo / "tests/test_core.py").write_text("new\n")
    (repo / "tests/test_new.py").write_text("def test(): pass\n")

    parts = split_diff(plugin_diff(repo))

    code = task_repo(tmp_path / "code", monkeypatch, {"pkg/core.py": "x = 1\n", "tests/test_core.py": "old\n"})
    apply(code, parts.code)
    assert (code / "pkg/core.py").read_text() == "x = 2\n"
    assert (code / "pkg/new.py").read_text() == "y = 3\n"
    assert (code / "tests/test_core.py").read_text() == "old\n"
    assert not (code / "tests/test_new.py").exists()

    tests = task_repo(tmp_path / "tests", monkeypatch, {"pkg/core.py": "x = 1\n", "tests/test_core.py": "old\n"})
    apply(tests, parts.tests)
    assert (tests / "pkg/core.py").read_text() == "x = 1\n"
    assert not (tests / "pkg/new.py").exists()
    assert (tests / "tests/test_core.py").read_text() == "new\n"
    assert (tests / "tests/test_new.py").read_text() == "def test(): pass\n"


def test_odd_paths_binary_files_deletions_caches_and_ignored_test_files(tmp_path, monkeypatch):
    start = {"pkg/core.py": "x = 1\n", "tests/test_gone.py": "def test(): pass\n", "tests/data.bin": b"\x00\x01"}
    repo = task_repo(tmp_path / "trial", monkeypatch, start, ignore="ignored/\n__pycache__/\n")
    (repo / "pkg/café au lait.py").write_text("z = 1\n")  # git quotes the é, and keeps the spaces
    (repo / "tests/tést_é.py").write_text("def test(): pass\n")
    (repo / "tests/data.bin").write_bytes(b"\x00\x02\xff")
    (repo / "tests/test_gone.py").unlink()
    (repo / "ignored/tests").mkdir(parents=True)
    (repo / "ignored/tests/test_hidden.py").write_text("def test(): pass\n")  # git-ignored, still in the diff
    (repo / "tests/.pytest_cache").mkdir()
    (repo / "tests/.pytest_cache/README.md").write_text("cache\n")  # not ignored here, so in the diff, but a cache

    parts = split_diff(plugin_diff(repo))

    assert sorted((s.path, s.change) for s in parts.test_files) == [
        ("ignored/tests/test_hidden.py", "added"),
        ("tests/data.bin", "changed"),
        ("tests/test_gone.py", "deleted"),
        ("tests/tést_é.py", "added"),
    ]
    code = task_repo(tmp_path / "code", monkeypatch, start, ignore="ignored/\n__pycache__/\n")
    apply(code, parts.code)
    assert (code / "pkg/café au lait.py").read_text() == "z = 1\n"
    assert (code / "tests/data.bin").read_bytes() == b"\x00\x01"
    tests = task_repo(tmp_path / "tests", monkeypatch, start, ignore="ignored/\n__pycache__/\n")
    apply(tests, parts.tests)
    assert (tests / "tests/data.bin").read_bytes() == b"\x00\x02\xff"
    assert not (tests / "tests/test_gone.py").exists()
    assert (tests / "ignored/tests/test_hidden.py").is_file()
    assert not (tests / "tests/.pytest_cache").exists()
    assert not (tests / "pkg/café au lait.py").exists()


def test_a_third_party_install_s_tests_are_no_contract_tests(tmp_path, monkeypatch):
    # An agent made a virtual environment in a repo that doesn't git-ignore it: the plugin saves every new file, so the
    # diff holds the installed package's tests too. The plugin doesn't count them (deepening/10).
    repo = task_repo(tmp_path / "trial", monkeypatch, {"pkg/core.py": "x = 1\n"})
    (repo / "venv/lib/python3.11/site-packages/pkg/tests").mkdir(parents=True)
    (repo / "venv/lib/python3.11/site-packages/pkg/tests/test_x.py").write_text("def test(): pass\n")
    (repo / "tests").mkdir()
    (repo / "tests/test_contract.py").write_text("def test(): pass\n")

    parts = split_diff(plugin_diff(repo))

    assert [s.path for s in parts.test_files] == ["tests/test_contract.py"]


def test_an_empty_diff_has_empty_parts():
    parts = split_diff(b"")
    assert (parts.code, parts.tests, parts.test_files) == (b"", b"", [])
