"""The shell rule (measures/shell.py): which repo files a frontier agent's shell command reads, and whether it runs
tests or the code (decisions.md, "Measures", checking; ticket 26). Each case is a command as GLM wrote it in a trial, or
one of its kind, with the answer worked out by hand."""

from measures.shell import ALL_CHANGES, CODE, TESTS, read_shell, saw_test_failure


def test_reading_a_file_with_cat_sed_head_or_tail_reads_it_relative_to_the_repo():
    for command in ("cat /testbed/lib/a.py", "sed -n 1680,1720p /testbed/lib/a.py", "head -50 lib/a.py",
                    "tail -n 20 ./lib/a.py", "nl -ba lib/a.py | sed -n 10,20p"):  # fmt: skip
        assert read_shell(command).reads == {"lib/a.py"}, command
        assert read_shell(command).runs == "", command


def test_grep_reads_the_files_it_names_but_not_a_folder_or_its_pattern():
    changed = {"lib/a.py", "lib/b.py", "lib/spack/c.py"}
    assert read_shell('grep -n "explicit" /testbed/lib/a.py').reads_of(changed) == {"lib/a.py"}
    assert read_shell("grep -rn explicit /testbed/lib/spack").reads_of(changed) == set()
    assert read_shell("grep -e lib/a.py lib/b.py").reads_of(changed) == {"lib/b.py"}


def test_git_diff_without_a_path_reads_every_changed_file():
    assert read_shell("git diff").reads_of({"lib/a.py", "lib/b.py"}) == {"lib/a.py", "lib/b.py"}


def test_a_file_outside_the_repo_is_no_read_of_the_repo():
    assert read_shell("cat /tmp/opencode/repro.py").reads == set()
    assert read_shell("cd /tmp/opencode && cat lib/a.py").reads == set()


def test_cd_changes_the_folder_later_paths_are_read_from():
    assert read_shell("cd /testbed/lib && cat a.py").reads == {"lib/a.py"}
    assert read_shell("cd lib; cat ../setup.py").reads == {"setup.py"}


def test_git_diff_reads_the_files_it_names_or_every_change_when_it_names_none():
    assert read_shell("git -C /testbed diff lib/a.py lib/b.py").reads == {"lib/a.py", "lib/b.py"}
    assert read_shell("git diff").reads == {ALL_CHANGES}
    assert read_shell("git -C /testbed diff -- lib/a.py").reads == {"lib/a.py"}
    assert read_shell("git diff; git status --short").reads == {ALL_CHANGES}


def test_git_diff_that_lists_only_names_or_counts_reads_nothing():
    for command in ("git diff --stat", "git -C /testbed diff --name-only", "git status --short && git diff --stat",
                    "git diff --stat lib/a.py"):  # fmt: skip
        assert read_shell(command).reads == set(), command


def test_listing_or_counting_files_reads_none():
    for command in ("ls lib/", "find lib -name a.py", "wc -l lib/a.py", "git log --oneline -5", "ls lib/a.py"):
        assert read_shell(command).reads == set(), command


def test_pytest_in_any_form_runs_tests_and_names_its_targets():
    for command in ("pytest lib/t/test_a.py -q", "python -m pytest lib/t/test_a.py::TestX::test_y -x",
                    "python3 -m pytest 'lib/t/test_a.py' -q 2>&1 | tail -3",
                    "export SPACK_ROOT=/testbed; source /testbed/share/spack/setup-env.sh >/dev/null 2>&1; "
                    "python -m pytest /testbed/lib/t/test_a.py -q", "timeout 300 py.test -k foo lib/t/test_a.py",
                    "cd /testbed && uv run pytest lib/t/test_a.py"):  # fmt: skip
        line = read_shell(command)
        assert line.runs == TESTS, command
        assert line.test_targets == {"lib/t/test_a.py"}, command


def test_pytest_without_a_path_runs_the_whole_suite():
    line = read_shell("python -m pytest -q -x")
    assert (line.runs, line.test_targets) == (TESTS, set())


def test_python_running_a_script_a_snippet_or_a_module_of_the_project_runs_the_code():
    for command in ('python -c "import spack; print(spack.__version__)"', "python /tmp/opencode/repro.py",
                    "cd /tmp/opencode/repro && PYTHONPATH=/testbed/lib/spack python -c 'import x'",
                    "python - <<'EOF'\nimport re\nprint(re)\nEOF", "python3.11 -m spack.main --help"):  # fmt: skip
        assert read_shell(command).runs == CODE, command


def test_the_project_s_own_command_runs_the_code():
    assert read_shell("spack -c config:set:config:debug=false unit_test -m").runs == CODE
    assert read_shell("/testbed/bin/spack style --root /testbed").runs == CODE
    assert read_shell("make test").runs == CODE
    assert read_shell("bash run_checks.sh").runs == CODE


def test_linters_formatters_installers_and_git_run_nothing():
    for command in ("black --check lib/a.py", "python -m flake8 lib/a.py", "ruff check .", "pip install -e .",
                    "python -m pip list", "git checkout -- lib/a.py", "mypy lib", "python --version",
                    "sed -i 's/a/b/' lib/a.py", "mkdir -p /tmp/x && cp lib/a.py /tmp/x/"):  # fmt: skip
        assert read_shell(command).runs == "", command


def test_a_heredoc_s_lines_are_not_commands():
    line = read_shell("cat > /tmp/opencode/spack.yaml <<'EOF'\nspack:\n  specs:\n  - pytest\nEOF\nls")
    assert (line.runs, line.reads) == ("", set())


def test_a_heredoc_appended_to_a_repo_file_is_no_read():
    assert read_shell("cat >> /testbed/lib/t/test_a.py <<'EOF'\ndef test_x():\n    pass\nEOF").reads == set()


def test_bash_c_is_read_as_the_command_it_runs():
    assert read_shell("bash -c 'cd /testbed && python -m pytest lib/t/test_a.py'").test_targets == {"lib/t/test_a.py"}


def test_a_line_runs_tests_if_any_of_its_commands_does():
    assert read_shell("git diff --stat && python -m pytest -q; git status").runs == TESTS
    assert read_shell("python -c 'print(1)' && pytest -q").runs == TESTS


def test_a_failing_pytest_run_is_read_from_its_output():
    run = read_shell("python -m pytest lib/t/test_a.py -q 2>&1 | tail -3")
    assert saw_test_failure(run, "F.\n1 failed, 1 passed in 0.12s\n", 0) is True
    assert saw_test_failure(run, "..\n2 passed in 0.10s\n", 0) is False
    collection = ("=== short test summary info ===\nERROR lib/t/test_a.py\n"
                  "!!! Interrupted: 1 error during collection !!!\n")
    assert saw_test_failure(run, collection, 0) is True
    assert saw_test_failure(run, "FAILED lib/t/test_a.py::test_x - AssertionError\n", 0) is True


def test_a_failing_run_is_read_from_the_exit_code_only_if_the_run_is_the_line_s_last_command():
    assert saw_test_failure(read_shell("pytest lib/t/test_a.py -q"), "", 1) is True
    assert saw_test_failure(read_shell("pytest lib/t/test_a.py -q | tail -3"), "", 1) is False
    assert saw_test_failure(read_shell("pytest lib/t/test_a.py -q; echo done"), "", 1) is False


def test_a_unittest_failure_counts_and_a_line_without_tests_has_no_answer():
    assert saw_test_failure(read_shell("python -m unittest tests.test_a"), "FAILED (failures=2)\n", 0) is True
    assert saw_test_failure(read_shell("cat lib/a.py"), "1 failed", 1) is None


def test_a_command_substitution_s_commands_count_and_the_word_around_it_stays_one_word():
    line = read_shell('ls $(dirname $(python3 -c "import spack.paths; print(spack.paths.prefix)"))/packages')
    assert [c.words[0] for c in line.commands] == ["python3", "dirname", "ls"]
    assert line.runs == CODE
    assert read_shell("SPACK_PYTHON=$(command -v python3) python3 -m pytest lib/t/test_a.py -q").runs == TESTS
    assert [c.words[0] for c in read_shell("X=$(command -v python3) ls").commands] == ["ls"]


def test_find_s_escaped_brackets_are_its_words():
    line = read_shell(r'find /testbed/var \( -name "package.py" -o -name "*.yaml" \) | head')
    assert ([c.words[0] for c in line.commands], line.runs) == (["find", "head"], "")
