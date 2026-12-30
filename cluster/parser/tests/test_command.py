"""The parser's command, python -m parser FOLDER OUT_DIR (parser/__main__.py): every trial below a folder, its
tables with every column explained, and an exit code that fails on a trial disagreeing with the relay or failing the
manipulation check."""

import shutil

import pytest

from parser.__main__ import main, read_table
from trial_folder import RESULT
from trial_folder.tests.made import QWEN, MadeFolder

TABLES = ["trials", "sessions", "handovers", "steps", "tool_calls", "compactions"]


def test_the_command_writes_the_tables_for_every_trial_below_the_folder(tmp_path, capsys):
    b = MadeFolder(tmp_path / "b-trial/3451860/jobs/b-trial", name="spack__spack-52244__sU9PqNG")
    b.session("ses_a")
    b.step("ses_a", input=200, cached=1000, output=100, reasoning=200)
    b.request("ses_a", prompt=1200, cached=1000, completion=300, reasoning=200)
    b.write()
    (tmp_path / "b-trial/3451860/jobs/b-trial/result.json").write_text("{}")  # Harbor's job result: not a trial
    p0 = MadeFolder(tmp_path / "p0-trial/3460001/jobs/p0-trial", name="spack__spack-52244__Xq3TzaA", variant="p0")
    p0.session("ses_root")
    p0.session("ses_sub", agent="explore", parent="ses_root", model=QWEN)
    brief = "Find the writer.\n\tReport\tthe file."  # newlines and tabs survive the table
    p0.task_call("ses_root", "explore", brief, child="ses_sub", returned="writers.py\nline 12")
    p0.tool("ses_sub", "read", agent="explore", state={"input": {"filePath": "/testbed/writers.py"}})
    p0.step("ses_sub", input=900, cached=0, output=80, reasoning=20, agent="explore")
    p0.request("ses_sub", prompt=900, cached=0, completion=100, reasoning=20, parent="ses_root", server="qwen")
    p0.write()
    out = tmp_path / "tables"

    with pytest.raises(SystemExit) as end:
        main(tmp_path, out)

    assert end.value.code == 0
    trials = read_table(out / "trials.tsv")
    assert [(r["trial"], r["variant"], r["frontier_total"], r["subagent_total"], r["relay_agrees"],
             r["handovers"], r["manipulation_check"]) for r in trials] == [
        ("spack__spack-52244__sU9PqNG", "b", "1500", "0", "True", "0", "True"),
        ("spack__spack-52244__Xq3TzaA", "p0", "0", "1000", "True", "1", "True"),
    ]  # fmt: skip
    assert [(r["trial"], r["session"], r["agent"]) for r in read_table(out / "sessions.tsv")] == [
        ("spack__spack-52244__sU9PqNG", "ses_a", "frontier"),
        ("spack__spack-52244__Xq3TzaA", "ses_root", "frontier"),
        ("spack__spack-52244__Xq3TzaA", "ses_sub", "subagent"),
    ]
    [h] = read_table(out / "handovers.tsv")
    assert (h["child_session"], h["role"], h["total"]) == ("ses_sub", "explore", "1000")
    assert h["model"] == "qwen/Qwen/Qwen3.6-35B-A3B-FP8"
    assert (h["brief"], h["return_text"]) == (brief, "writers.py\nline 12")
    steps = read_table(out / "steps.tsv")
    assert [(r["trial"], r["step"], r["agent"], r["handover"], r["total"]) for r in steps if r["total"]] == [
        ("spack__spack-52244__sU9PqNG", "1", "frontier", "", "1500"),
        ("spack__spack-52244__Xq3TzaA", "3", "subagent", "1", "1000"),
    ]  # fmt: skip
    assert [(r["agent"], r["tool"], r["path"]) for r in read_table(out / "tool_calls.tsv")] == [
        ("frontier", "task", ""), ("subagent", "read", "/testbed/writers.py")]  # fmt: skip
    assert read_table(out / "compactions.tsv") == []
    printed = capsys.readouterr().out
    assert "2 trials: 0 disagree with the relay, 0 fail the manipulation check" in printed
    assert "handover 1: explore, ses_sub on qwen/Qwen/Qwen3.6-35B-A3B-FP8, completed, 1 step, 1,000 tokens" in printed


def test_the_command_fails_on_a_trial_that_disagrees_or_fails_the_manipulation_check(tmp_path, capsys):
    disagrees = MadeFolder(tmp_path / "a", variant="b")
    disagrees.session("ses_a")
    disagrees.step("ses_a", input=10, cached=0, output=5, reasoning=0)  # no relay request
    disagrees.write()
    helped = MadeFolder(tmp_path / "b", variant="b")
    helped.session("ses_b")
    helped.session("ses_sub", agent="explore", parent="ses_b", model=QWEN)
    helped.write()

    with pytest.raises(SystemExit) as end:
        main(tmp_path, tmp_path / "tables")

    assert end.value.code == 1
    printed = capsys.readouterr().out
    assert "2 trials: 1 disagrees with the relay, 1 fails the manipulation check" in printed
    assert "manipulation check FAILS" in printed
    assert "delegation flags: manipulation check: b has a child session: ses_sub" in printed


def test_the_command_fails_when_it_finds_no_trial(tmp_path):
    with pytest.raises(SystemExit) as end:
        main(tmp_path, tmp_path / "tables")
    assert end.value.code == f"no trial folder (a result.json that names its trial) below {tmp_path}"


def test_every_column_of_every_table_is_explained_in_columns_tsv(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.write()

    with pytest.raises(SystemExit):
        main(tmp_path, tmp_path / "tables")

    explained = read_table(tmp_path / "tables/columns.tsv")
    assert all(row["meaning"] for row in explained)
    for table in TABLES:
        header = (tmp_path / f"tables/{table}.tsv").read_text().split("\n")[0].split("\t")
        assert [row["column"] for row in explained if row["table"] == table] == header
    assert {row["table"] for row in explained} == set(TABLES)


def test_any_text_comes_back_from_a_table_as_the_trial_logged_it(tmp_path):
    # A shell's progress bars have carriage returns, a cut-off character is half of one, and a file's text is long.
    texts = ["10%\r100%\r\ndone", '"quoted"\t\n', "nul \x00 byte", "x" * 300_000]
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    for text in texts:
        t.tool("ses_root", "bash", state={"output": text})
    t.tool("ses_root", "bash", state={"output": "half \ud83d a character"})
    t.write()

    with pytest.raises(SystemExit):
        main(tmp_path, tmp_path / "tables")

    *whole, half = [row["output"] for row in read_table(tmp_path / "tables/tool_calls.tsv")]
    assert whole == texts
    assert half == "half \\ud83d a character"  # it has no UTF-8 form, so it's written as its escape


def test_a_trial_without_a_database_or_a_relay_record_is_still_in_the_tables_and_printed_as_unknown(tmp_path, capsys):
    no_database = MadeFolder(tmp_path / "a", name="no-database", variant="p0")
    no_database.database = False
    no_database.write()
    no_record = MadeFolder(tmp_path / "b", name="no-record", variant="p0")
    no_record.session("ses_root")
    no_record.session("ses_sub", agent="explore", parent="ses_root", model=QWEN)
    no_record.task_call("ses_root", "explore", "Find it.", child="ses_sub", returned="There.")
    no_record.task_call("ses_root", "explore", "Find it.", child="ses_gone", returned="There.")
    no_record.record = False
    no_record.write()

    with pytest.raises(SystemExit) as end:
        main(tmp_path, tmp_path / "tables")

    assert end.value.code == 1
    trials = read_table(tmp_path / "tables/trials.tsv")
    assert [(r["trial"], r["frontier_total"], r["relay_requests"], r["wait_ms"]) for r in trials] == [
        ("no-database", "", "0", ""), ("no-record", "0", "", "61000")]  # fmt: skip
    printed = capsys.readouterr().out
    assert "no opencode.db; relay 0 requests" in printed
    assert "frontier 1 session(s); opencode.db 0 steps" in printed
    assert "0 reasoning = 0; no relay record" in printed
    assert "handover 2: explore, ses_gone on no model, completed, ? steps, ? tokens, 61 s" in printed


def test_a_trial_that_left_no_logs_is_in_the_tables_and_a_job_s_own_result_is_not(tmp_path):
    t = MadeFolder(tmp_path / "jobs/b", name="no-logs", variant="b")
    folder = t.write()
    shutil.rmtree(folder / "agent")
    shutil.rmtree(folder / "model-link")
    (tmp_path / "jobs/b/result.json").write_text('{"stats": {}}')

    with pytest.raises(SystemExit) as end:
        main(tmp_path, tmp_path / "tables")

    assert end.value.code == 1
    [trial] = read_table(tmp_path / "tables/trials.tsv")
    assert (trial["trial"], trial["frontier_total"], trial["relay_agrees"]) == ("no-logs", "", "False")
    assert trial["flags"].startswith("no agent/opencode/xdg-data/opencode/opencode.db; no model-link/requests.jsonl")


def test_a_result_json_that_can_t_be_read_is_printed_and_fails_the_command_and_the_other_trials_are_in_the_tables(
    tmp_path, capsys
):
    whole = MadeFolder(tmp_path / "a", name="whole")
    whole.session("ses_a")
    whole.step("ses_a", input=200, cached=1000, output=100, reasoning=200)
    whole.request("ses_a", prompt=1200, cached=1000, completion=300, reasoning=200)
    whole.write()
    cut_off = MadeFolder(tmp_path / "b", name="cut-off")
    cut_off.file(RESULT, '{"trial_name": "cut-o')  # Harbor killed while writing it
    cut_off.write()

    with pytest.raises(SystemExit) as end:
        main(tmp_path, tmp_path / "tables")

    assert end.value.code == 1
    assert [r["trial"] for r in read_table(tmp_path / "tables/trials.tsv")] == ["whole"]
    printed = capsys.readouterr().out
    assert f"{tmp_path / 'b/cut-off/result.json'} can't be read (cut off, or not JSON)" in printed
    assert printed.rstrip().endswith("; 1 result.json that can't be read")


def test_the_study_s_interrupted_attempts_are_left_out(tmp_path):
    """An infrastructure failure's attempt is retried from scratch (run/README.md): only trials/ has the trial's
    result."""
    MadeFolder(tmp_path / "study/trials", name="spack__spack-52244__b").write()
    MadeFolder(tmp_path / "study/interrupted", name="spack__spack-52244__b__1").write()

    with pytest.raises(SystemExit):
        main(tmp_path / "study", tmp_path / "tables")

    assert [r["trial"] for r in read_table(tmp_path / "tables/trials.tsv")] == ["spack__spack-52244__b"]
