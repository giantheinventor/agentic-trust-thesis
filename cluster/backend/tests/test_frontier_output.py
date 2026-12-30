"""check_frontier_output.py: the frontier model's output over one OpenCode session (decisions.md, "Choosing the
frontier model"). Each test builds a trial folder by hand (trial_folder/tests/made.py), with parts shaped like
OpenCode 1.19.5's (packages/schema/src/v1/session.ts)."""

import json
import sqlite3
from pathlib import Path

import pytest

from backend.tests import check_frontier_output as cfo
from backend.tests import checks
from trial_folder import DATABASE, RESULT
from trial_folder.tests.made import MadeFolder


@pytest.fixture(autouse=True)
def no_failures_left():
    checks.FAILED.clear()
    yield
    checks.FAILED.clear()


def tool(name: str = "read", status: str = "completed") -> dict:
    state = {"status": status, "input": {"filePath": "/testbed/a.py"}, "time": {"start": 1, "end": 2}}
    state.update({"error": "File not found"} if status == "error" else {"output": "ok", "title": "a.py", "metadata": {}})
    return {"type": "tool", "callID": "c", "tool": name, "state": state}


def text(t: str, kind: str = "text") -> dict:
    return {"type": kind, "text": t}


def step_end(reason: str = "tool-calls") -> dict:
    return {"type": "step-finish", "reason": reason, "cost": 0,
            "tokens": {"input": 1, "output": 1, "reasoning": 0, "cache": {"read": 0, "write": 0}}}  # fmt: skip


def trial_with(tmp_path: Path, parts: list[dict], child_parts: tuple[dict, ...] | list[dict] = ()) -> Path:
    """A trial folder whose OpenCode database holds a root session with these parts, and a child session."""
    trial = MadeFolder(tmp_path, name="trial")
    trial.session("root")
    trial.session("child", agent="implement", parent="root")
    for part in parts:
        trial.part("root", "frontier", part)
    for part in child_parts:
        trial.part("child", "implement", part)
    return trial.write()


def clean_session(tool_calls: int = 20) -> list[dict]:
    parts = [text("Let me look at the failing test first.", "reasoning")]
    for _ in range(tool_calls):
        parts += [tool(), step_end()]
    parts += [text("Fixed. Summary:\n\n| file | change |\n| --- | --- |\n| a.py | guard |\n\n" + "-" * 80), step_end("stop")]
    return parts


def lines(capsys) -> dict[str, str]:
    """CHECK lines by name: 'PASS …', 'FAIL …' or 'INFO …'."""
    out = {}
    for line in capsys.readouterr().out.splitlines():
        if line.startswith("CHECK "):
            name, rest = line[6:].split(None, 1)
            out[name] = rest
    return out


def run(trial: Path, capsys, min_tool_calls: int = cfo.MIN_TOOL_CALLS) -> tuple[object, dict[str, str]]:
    with pytest.raises(SystemExit) as end:
        cfo.main(trial, min_tool_calls)
    return end.value.code, lines(capsys)


def test_a_clean_session_with_20_tool_calls_passes(tmp_path, capsys):
    code, out = run(trial_with(tmp_path, clean_session()), capsys)
    assert code == 0, out
    assert out["tool-calls"].startswith("PASS 20 tool calls")
    assert out["clean-output"].startswith("PASS 0 of 2")
    assert "'stop': 1" in out["step-ends"]


def test_fewer_than_20_tool_calls_fail(tmp_path, capsys):
    code, out = run(trial_with(tmp_path, clean_session(19)), capsys)
    assert code == 1
    assert out["tool-calls"].startswith("FAIL 19 tool calls")


def test_tool_call_markup_left_in_the_text_fails(tmp_path, capsys):
    parts = clean_session() + [text('I will read it.\n<tool_call>read<arg_key>filePath</arg_key>')]
    code, out = run(trial_with(tmp_path, parts), capsys)
    assert code == 1
    assert out["tool-calls-not-in-text"].startswith("FAIL 1 of 3")
    assert out["clean-output"].startswith("PASS")


@pytest.mark.parametrize("bad, shown", [
    ("!" * 4096, "'!' 4096 times in a row"),                      # job 3437570's noise: token 0 only
    ("Let me check the file again. " * 10, "phrase 'Let me check the file again. ' 10 times"),
    ("The fix is in a��.py", "2 replacement character(s)"),
    ("abc\x07def", "control character"),
])  # fmt: skip
def test_unclean_output_fails(tmp_path, capsys, bad, shown):
    code, out = run(trial_with(tmp_path, clean_session() + [text(bad, "reasoning")]), capsys)
    assert code == 1
    assert out["clean-output"].startswith("FAIL 1 of 3"), out["clean-output"]
    assert shown in out["clean-output"]


@pytest.mark.parametrize("fine", [
    "=" * 99,                                         # a long separator line, just under 100
    "0, " * 40,                                       # numbers repeated: no letter in the phrase
    "    \n" * 20,                                    # blank lines
    "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    "def test_a():\n    assert f(1) == 1\n\ndef test_b():\n    assert f(2) == 2\n",
])  # fmt: skip
def test_ordinary_writing_isnt_flagged(fine):
    assert cfo.problems_in(fine) == []


def test_unmatched_and_failed_tool_calls_are_information(tmp_path, capsys):
    parts = clean_session() + [tool("invalid", "error"), tool("bash", "error")]
    code, out = run(trial_with(tmp_path, parts), capsys)
    assert code == 0, out
    assert out["tool-calls-unmatched"].startswith("INFO 1 call(s)")
    assert out["tool-calls-with-errors"].startswith("INFO 2 ended with an error, e.g. invalid: 'File not found'")


def test_only_the_root_session_counts(tmp_path, capsys):
    child = [tool()] * 30 + [text("!" * 500, "reasoning")]  # a subagent's session: Qwen's output, not GLM's
    code, out = run(trial_with(tmp_path, clean_session(5), child), capsys)
    assert out["tool-calls"].startswith("FAIL 5 tool calls")
    assert out["clean-output"].startswith("PASS")


def test_cut_off_steps_are_counted(tmp_path, capsys):
    code, out = run(trial_with(tmp_path, clean_session() + [step_end("length")]), capsys)
    assert code == 0
    assert "'length': 1" in out["step-ends"]


def test_a_trial_without_a_database_fails(tmp_path, capsys):
    (tmp_path / "trial").mkdir()
    code, out = run(tmp_path / "trial", capsys)
    assert code == 1
    assert out["opencode-database"].startswith("FAIL no agent/opencode/xdg-data/opencode/opencode.db")


def test_harbors_job_folder_with_one_trial_works_too(tmp_path, capsys):
    trial = trial_with(tmp_path / "jobs" / "b-trial", clean_session())  # jobs/b-trial/trial/agent/…
    (tmp_path / "jobs" / "b-trial" / "config.json").write_text("{}")
    (tmp_path / "jobs" / "b-trial" / RESULT).write_text(json.dumps({"id": "job", "n_total_trials": 1}))  # the job's
    code, out = run(trial.parent, capsys)
    assert code == 0, out
    assert out["tool-calls"].startswith("PASS 20 tool calls")


def test_a_trial_whose_result_can_t_be_read_is_found_only_as_the_folder_given(tmp_path, capsys):
    """The trial-folder module's rule: in a job folder, a trial is a folder whose result.json names it."""
    trial = trial_with(tmp_path / "jobs" / "b-trial", clean_session())
    (trial / RESULT).write_text('{"task_name": "swe-rebench/spa')  # cut off when Harbor was killed
    code, out = run(trial.parent, capsys)
    assert code == 1
    assert out["opencode-database"].endswith(f"; result.json that can't be read: {trial / RESULT}")
    checks.FAILED.clear()
    code, out = run(trial, capsys)
    assert code == 0, out


def test_a_row_of_the_database_that_was_cut_off_fails(tmp_path, capsys):
    """The output it held can't be looked at; the database doesn't say whose session the row was."""
    trial = trial_with(tmp_path, clean_session(), [text("Found it.")])
    db = sqlite3.connect(trial / DATABASE)
    db.execute("UPDATE part SET data = '{\"type\": \"te' WHERE session_id = 'child'")
    db.commit()
    db.close()
    code, out = run(trial, capsys)
    assert code == 1
    assert out["opencode-database"] == ("FAIL 43 parts in the root session; 1 unreadable row in opencode.db: prt0043, "
                                        "whoever's session it was")
