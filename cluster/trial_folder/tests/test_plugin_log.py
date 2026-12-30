"""The plugin log's list (trial_folder/plugin-log.json, deepening/08), the module's names for what the Python readers
take of the log (deepening/09), and log_line, which makes the Python tests' lines of the plugin's log by the list."""

import pytest

from trial_folder import EVENT, KINDS_READ
from trial_folder.tests.made import LOG_LIST, MadeFolder, log_line


@pytest.mark.parametrize("kind", KINDS_READ)
def test_each_kind_the_module_names_is_a_kind_in_the_list(kind):
    assert kind in LOG_LIST["kinds"]


def test_the_module_names_each_kind_once():
    assert len(set(KINDS_READ)) == len(KINDS_READ)


def test_the_field_the_module_reads_a_line_s_kind_from_is_one_every_line_carries():
    assert EVENT in LOG_LIST["every_line"]


def test_a_field_the_kind_doesn_t_carry_is_refused():
    """test_handover_numbers.py wrote result-file-moved with `place`, but the plugin writes `path` (returns.js)."""
    with pytest.raises(ValueError, match="place"):
        log_line("result-file-moved", callID="c", place="/testbed/result.json")


def test_a_kind_the_list_doesn_t_have_is_refused():
    with pytest.raises(ValueError, match="handover-ended"):
        log_line("handover-ended", callID="c")  # the plugin's are handover-returned, -failed, -ended-without-return


def test_a_line_has_its_kind_and_the_fields_given_and_only_those():
    """The fields the kind always carries aren't asked for; when the line was written (time) may be given for any."""
    assert log_line("loaded") == {"event": "loaded"}
    assert log_line("result-file-moved", callID="c", path="result.json") == {
        "event": "result-file-moved", "callID": "c", "path": "result.json"}  # fmt: skip
    assert log_line("diffs", time="2026-11-24T12:40:00.000Z", role="implement")["time"] == "2026-11-24T12:40:00.000Z"


def test_the_list_has_the_plugin_s_27_kinds_each_with_its_sentence_and_its_fields_once():
    """16 kinds written in protocol.js, 11 in returns.js; the plugin's laptop tests check them against the plugin."""
    assert LOG_LIST["every_line"] == ["time", "event"]
    assert len(LOG_LIST["kinds"]) == 27
    for name, kind in LOG_LIST["kinds"].items():
        assert set(kind) == {"means", "always", "sometimes"}, name
        assert kind["means"].endswith("."), name
        fields = [*LOG_LIST["every_line"], *kind["always"], *kind["sometimes"]]
        assert all(isinstance(field, str) for field in fields), name
        assert len(set(fields)) == len(fields), name


def test_a_made_folder_logs_only_what_log_line_makes(tmp_path):
    made = MadeFolder(tmp_path)
    made.log("result-file-moved", callID="c", path="result.json")
    with pytest.raises(ValueError, match="place"):
        made.log("result-file-moved", callID="c", place="/testbed/result.json")
    assert made.protocol_log == [log_line("result-file-moved", callID="c", path="result.json")]


def test_a_line_changed_after_it_was_logged_is_held_to_the_list_when_the_folder_is_written(tmp_path):
    made = MadeFolder(tmp_path)
    made.log("diffs", callID="c", kind="handover", role="implement")
    (line,) = made.logged("diffs")
    line["task_id"] = None  # a diffs line has the handover's role, not its task_id
    with pytest.raises(ValueError, match="task_id"):
        made.write()


def test_a_made_folder_gives_its_own_lines_of_a_kind_and_of_those_the_ones_with_the_fields_given(tmp_path):
    """The lines as they are in the folder's log, so a test can read them or change them before it is written."""
    made = MadeFolder(tmp_path)
    assert made.logged("handover-started") == []
    made.log("handover-started", callID="call_1", role="explore")
    made.log("handover-started", callID="call_2", role="implement")
    made.log("handover-returned", callID="call_1", role="explore")
    assert [line["callID"] for line in made.logged("handover-started")] == ["call_1", "call_2"]
    (implement,) = made.logged("handover-started", role="implement")
    assert made.protocol_log is not None
    assert implement is made.protocol_log[1]


def test_a_made_folder_can_t_be_asked_for_lines_with_a_field_their_kind_doesn_t_carry(tmp_path):
    made = MadeFolder(tmp_path)
    made.log("result-file-moved", callID="c", path="result.json")
    with pytest.raises(ValueError, match="place"):
        made.logged("result-file-moved", place="result.json")
