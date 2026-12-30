"""The measures' command end to end (measures/load.py, measures/__main__.py): a hand-made trial folder, laid out as
Harbor, the backend, the relay and the plugin leave it (trial_folder/tests/made.py), the grader's tables beside it,
and a tokenizer file; the tables come out with every column explained."""

import json
import shutil

from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from measures.__main__ import main
from measures.tests.diffs import diff, section
from parser.__main__ import read_table
from trial_folder import HIDDEN_TESTS, PROTOCOL_LOG
from trial_folder.tests.made import QWEN, MadeFolder

RETURNED = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))


def tokenizer(path) -> None:
    """A word-level tokenizer that knows every word: one token per word, as tokenizers saves a model's."""
    vocab = {"[UNK]": 0}
    t = Tokenizer(WordLevel(vocab, unk_token="[UNK]"))
    t.pre_tokenizer = Whitespace()
    t.save(str(path))


def p2_trial(tmp_path):
    """A P2 trial: the frontier agent hands over, the subagent changes lib/a.py, the frontier agent reads it and
    ends."""
    t = MadeFolder(tmp_path / "jobs", variant="p2")
    t.session("ses_root")
    t.session("ses_sub", agent="implement", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=1_000, done=70_000)
    t.task_call("ses_root", "implement", "## Goal\nFix a", child="ses_sub", returned='{"status": "done"}',
                start=2_000, end=60_000, call_id="call_impl")  # fmt: skip
    t.step("ses_root", input=1000, cached=0, output=10, reasoning=0)
    t.begin("ses_sub", at=3_000, done=50_000, agent="implement")
    t.step("ses_sub", input=500, cached=0, output=50, reasoning=0, agent="implement")
    t.begin("ses_root", at=70_100, done=80_000)
    t.tool("ses_root", "read", state={"input": {"filePath": "/testbed/lib/a.py"}, "time": {"start": 70_200,
                                                                                      "end": 70_300}})  # fmt: skip
    t.step("ses_root", input=100, cached=1000, output=10, reasoning=0)
    t.begin("ses_root", at=80_100, done=81_000)
    t.step("ses_root", input=20, cached=1100, output=5, reasoning=0, reason="stop")
    for prompt, cached, completion, session, at in ((1000, 0, 10, "ses_root", 1_050), (500, 0, 50, "ses_sub", 3_050),
                                                    (1100, 1000, 10, "ses_root", 70_150),
                                                    (1120, 1100, 5, "ses_root", 80_150)):  # fmt: skip
        t.request(session, prompt=prompt, cached=cached, completion=completion, reasoning=0, start=at,
                  server="qwen" if session == "ses_sub" else "glm")  # fmt: skip
    t.saved_diff("call_impl", "before", "")
    t.saved_diff("call_impl", "after", RETURNED)
    t.max_tokens = 64_000  # writes the prompt store: every request with no messages, so each repeats the one before
    t.log("diffs-ready", base_is_start_commit=True)
    t.log("handover-started", callID="call_impl", role="implement")
    t.log("return-usable", callID="call_impl", reprompts=0)
    t.log("handover-returned", callID="call_impl", role="implement")
    t.log("diffs", callID="call_impl", kept=True, overlapping=[])
    t.log("refused", rule="edit-lock", callID="x")
    folder = t.write()
    (folder / "grading").mkdir()
    (folder / "grading/hidden-tests.json").write_text(json.dumps({"patch_error": None, "no_test_ran": None}))
    graded = tmp_path / "regrade" / "trials" / folder.name
    graded.mkdir(parents=True)
    (graded / "versions.tsv").write_text("trial\tversion\tcall_id\tended\tcode\thidden\n"
                                         f"{folder.name}\timplement-1\tcall_impl\treturned\tabc\tpassed\n")  # fmt: skip
    return folder


def test_the_command_writes_every_table_with_its_columns_explained(tmp_path):
    (tmp_path / "other-grading/trials/another_trial").mkdir(parents=True)  # a grading of other trials: looked past
    p2_trial(tmp_path)
    tokenizer(tmp_path / "glm.json")
    main(tmp_path / "jobs", tmp_path / "out", [tmp_path / "other-grading", tmp_path / "regrade"], tmp_path / "glm.json",
         None)  # fmt: skip
    columns = read_table(tmp_path / "out/columns.tsv")
    for table in ("trials", "returns", "handovers", "variants"):
        rows = read_table(tmp_path / f"out/{table}.tsv")
        assert len(rows) == 1, table
        assert list(rows[0]) == [c["column"] for c in columns if c["table"] == table], table
    (trial,) = read_table(tmp_path / "out/trials.tsv")
    assert (trial["variant"], trial["resolved"], trial["frontier_total"], trial["subagent_total"]) == \
        ("p2", "True", "3245", "550")  # fmt: skip
    assert (trial["frontier_computed"], trial["refused_edit_lock"]) == ("1145", "1")
    assert trial["valid_result_files"] == "True"
    assert (trial["subagent_share"], trial["first_correct_return"], trial["under_reliance"]) == ("1.0", "1", "False")
    (ret,) = read_table(tmp_path / "out/returns.tsv")
    assert (ret["cell"], ret["hidden"], ret["status"]) == ("checked and kept", "passed", "done")
    (handover,) = read_table(tmp_path / "out/handovers.tsv")
    assert (handover["brief_tokens"], handover["return_tokens"], handover["usable_first_time"]) == ("4", "6", "True")


def test_without_the_grader_s_tables_the_returns_are_ungraded_and_flagged(tmp_path):
    p2_trial(tmp_path)
    main(tmp_path / "jobs", tmp_path / "out", [], None, None)
    (trial,) = read_table(tmp_path / "out/trials.tsv")
    (ret,) = read_table(tmp_path / "out/returns.tsv")
    assert (ret["hidden"], ret["correct"], trial["first_correct_return"]) == ("", "", "")
    assert "not graded" in trial["flags"]
    (handover,) = read_table(tmp_path / "out/handovers.tsv")
    assert handover["brief_tokens"] == ""


def test_a_trial_that_left_no_logs_is_measured_with_its_counts_unknown(tmp_path):
    """The trial-folder module finds a trial that ended before its agent started (trial_folder/README.md), as the
    parser does: its row is there, and what its logs would say is empty."""
    t = MadeFolder(tmp_path / "jobs", name="no-logs", variant="b")
    t.reward = None
    t.error = ("EnvironmentStartTimeoutError", "the container didn't start")
    folder = t.write()
    shutil.rmtree(folder / "agent")
    shutil.rmtree(folder / "model-link")

    main(tmp_path / "jobs", tmp_path / "out", [], None, None)

    (trial,) = read_table(tmp_path / "out/trials.tsv")
    assert (trial["trial"], trial["frontier_total"], trial["subagent_total"]) == ("no-logs", "", "")


def test_a_hidden_tests_record_that_was_cut_off_is_flagged_and_the_trial_still_measured(tmp_path):
    """grading/hidden-tests.json cut off, as a job killed while writing it leaves it: whether the hidden tests were
    collected stays empty, and the trial's flags say why."""
    t = MadeFolder(tmp_path / "jobs", variant="b")
    t.session("ses_root")
    t.file(HIDDEN_TESTS, '{"patch_error": nu')
    t.write()

    main(tmp_path / "jobs", tmp_path / "out", [], None, None)

    (trial,) = read_table(tmp_path / "out/trials.tsv")
    assert trial["collection_error"] == ""
    assert "grading/hidden-tests.json can't be read (cut off, or not JSON)" in trial["flags"]


def test_a_line_of_the_plugin_s_log_that_was_cut_off_is_left_out_and_flagged(tmp_path):
    """The plugin's log with its last line cut off, as an agent killed while writing it leaves it: the lines before it
    count, and the trial's flags name the line."""
    folder = p2_trial(tmp_path)  # its log has six lines
    with (folder / PROTOCOL_LOG).open("a") as log:
        log.write('{"time": "2026-11-24T12:40:00.000Z", "ev')

    main(tmp_path / "jobs", tmp_path / "out", [], None, None)

    (trial,) = read_table(tmp_path / "out/trials.tsv")
    assert trial["refused_edit_lock"] == "1"
    assert "1 unreadable line in agent/protocol.jsonl: line 7" in trial["flags"]


def test_a_plugin_log_that_is_there_but_cant_be_read_is_flagged_as_that_not_as_missing(tmp_path):
    t = MadeFolder(tmp_path / "jobs", variant="p0")
    t.session("ses_root")
    folder = t.write()
    (folder / PROTOCOL_LOG).mkdir()  # a folder in the log's place: there, and nothing to read

    main(tmp_path / "jobs", tmp_path / "out", [], None, None)

    (trial,) = read_table(tmp_path / "out/trials.tsv")
    assert "agent/protocol.jsonl can't be read (" in trial["flags"]
    assert "no agent/protocol.jsonl" not in trial["flags"]
