"""The trial-folder module read through its interface: each fact of result.json, and every file missing, empty, cut off
and whole."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trial_folder import (
    BUNDLE,
    DATABASE,
    DATABASE_FILES,
    DIFFS,
    GRADING_START,
    HIDDEN_TESTS,
    LIMITS,
    PIECES,
    PROMPTS,
    PROTOCOL_LOG,
    RECORD,
    RESULT,
    RETURNS,
    REVERTED,
    SELF_CHECK,
    STARTED,
    STOP,
    TRIAL_LOG,
    VERIFIER,
    Database,
    Error,
    JsonLines,
    Session,
    TrialFolder,
    database_copy,
)
from trial_folder.tests.made import QWEN, MadeFolder

HARBOR_RESULT: dict = {
    "task_name": "swe-rebench/spack__spack-52244",
    "trial_name": "spack__spack-52244__fTzXrBp",
    "config": {
        "task": {"path": "/sc/projects/x/tasks/swe-rebench-leaderboard/pypa__build-1027"},
        "agent": {"name": "opencode", "env": {"OPENCODE_CONFIG": "/opt/bundle/variants/p2.json"}},
    },
    "verifier_result": {"rewards": {"reward": 1.0}},
    "exception_info": None,
    "started_at": "2026-12-01T20:55:28.830451Z",
    "agent_execution": {"started_at": "2026-12-01T20:55:35.161441Z", "finished_at": "2026-12-01T21:27:03.882220Z"},
    "verifier": {"started_at": "2026-12-01T21:27:12.773773Z", "finished_at": "2026-12-01T21:27:26.001047Z"},
}


def put(folder: Path, file: Path, content: str | bytes) -> None:
    """A file of a trial folder's, as it is."""
    (folder / file).parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        (folder / file).write_bytes(content)
    else:
        (folder / file).write_text(content)


def folder_with(tmp_path: Path, result: dict | str) -> TrialFolder:
    """A trial folder with only result.json: the dictionary as JSON, or the text as it is."""
    put(tmp_path, RESULT, result if isinstance(result, str) else json.dumps(result))
    return TrialFolder(tmp_path)


def test_the_facts_of_a_harbor_result(tmp_path):
    t = folder_with(tmp_path, HARBOR_RESULT)
    assert t.trial_name == "spack__spack-52244__fTzXrBp"
    assert t.variant == "p2"
    assert t.reward == 1.0
    assert t.graded is True
    assert t.error is None
    assert t.agent_name == "opencode"
    assert t.trial_started == datetime(2026, 12, 1, 20, 55, 28, 830451, tzinfo=UTC)
    assert t.agent_started == datetime(2026, 12, 1, 20, 55, 35, 161441, tzinfo=UTC)
    assert t.agent_ended == datetime(2026, 12, 1, 21, 27, 3, 882220, tzinfo=UTC)
    assert t.verifier_started == datetime(2026, 12, 1, 21, 27, 12, 773773, tzinfo=UTC)
    assert t.result == HARBOR_RESULT  # the whole dictionary, for the checks


def test_the_task_is_the_name_of_its_folder_before_the_task_name(tmp_path):
    assert folder_with(tmp_path, HARBOR_RESULT).task == "pypa__build-1027"


def test_without_a_task_folder_the_task_is_the_last_part_of_the_task_name(tmp_path):
    result = HARBOR_RESULT | {"config": {"agent": HARBOR_RESULT["config"]["agent"]}}
    assert folder_with(tmp_path, result).task == "spack__spack-52244"


def test_a_reward_is_a_number(tmp_path):
    assert folder_with(tmp_path, HARBOR_RESULT | {"verifier_result": {"rewards": {"reward": 0}}}).reward == 0.0


def test_an_error_and_no_grading(tmp_path):
    error = {"exception_type": "AgentTimeoutError", "exception_message": "Agent execution timed out after 3600 s",
             "exception_traceback": "Traceback …", "occurred_at": "2026-12-01T21:27:03Z"}  # fmt: skip
    t = folder_with(tmp_path, HARBOR_RESULT | {"verifier_result": None, "exception_info": error})
    assert t.error == Error("AgentTimeoutError", "Agent execution timed out after 3600 s")
    assert (t.graded, t.reward) == (False, None)


def test_graded_without_a_reward(tmp_path):
    """Harbor wrote rewards, though not the one the study reads: graded, as the stop reason asks it, and no reward."""
    t = folder_with(tmp_path, HARBOR_RESULT | {"verifier_result": {"rewards": {}}})
    assert (t.graded, t.reward) == (True, None)


def test_what_a_result_doesnt_say_is_none(tmp_path):
    """A trial that ended before its agent started: Harbor's result names the trial and the task, nothing else."""
    t = folder_with(tmp_path, {"task_name": "swe-rebench/spack__spack-52244", "trial_name": "x", "config": {}})
    assert t.task == "spack__spack-52244"
    assert (t.variant, t.reward, t.graded, t.error, t.agent_name) == (None, None, False, None, None)
    assert (t.trial_started, t.agent_started, t.agent_ended, t.verifier_started) == (None, None, None, None)


@pytest.mark.parametrize("text", [None, "", '{"task_name": "swe-rebench/spa', "[1, 2]"])
def test_without_a_whole_result_every_fact_is_none(tmp_path, text):
    """Missing, empty, cut off when the node died while Harbor wrote it, or not an object: nothing raises."""
    t = folder_with(tmp_path, text) if text is not None else TrialFolder(tmp_path)
    assert t.result is None
    assert (t.trial_name, t.task, t.variant, t.reward, t.graded, t.error) == (None, None, None, None, False, None)


READ_WHOLE = [(RESULT, "result"), (GRADING_START, "grading_start"), (REVERTED, "reverted"),
           (HIDDEN_TESTS, "hidden_tests"), (LIMITS, "limits"), (BUNDLE, "bundle"), (SELF_CHECK, "self_check"),
           (STARTED, "started"), (STOP, "stop")]  # fmt: skip


@pytest.mark.parametrize(("file", "attribute"), READ_WHOLE)
def test_a_record_whole(tmp_path, file, attribute):
    put(tmp_path, file, json.dumps({"cap_hit": None, "events": []}, indent=1))
    t = TrialFolder(tmp_path)
    assert getattr(t, attribute) == {"cap_hit": None, "events": []}
    assert t.broken(file) is None


@pytest.mark.parametrize(("file", "attribute"), READ_WHOLE)
def test_a_record_missing(tmp_path, file, attribute):
    t = TrialFolder(tmp_path)
    assert getattr(t, attribute) is None
    assert t.broken(file) is None


@pytest.mark.parametrize(("file", "attribute"), READ_WHOLE)
@pytest.mark.parametrize(("text", "why"), [("", "empty"), ('{"attempt": 2, "started_at": "2026-12', "cut off"),
                                           ("null", "not a JSON object")])  # fmt: skip
def test_a_record_broken(tmp_path, file, attribute, text, why):
    """An empty or cut-off record reads as one that isn't there, and broken() tells them apart."""
    put(tmp_path, file, text)
    t = TrialFolder(tmp_path)
    assert getattr(t, attribute) is None
    assert why in (t.broken(file) or "")


def test_a_file_is_read_when_first_asked_for_and_kept(tmp_path):
    t = TrialFolder(tmp_path)  # made before its files are there: it opens nothing
    folder_with(tmp_path, HARBOR_RESULT)
    assert t.reward == 1.0
    folder_with(tmp_path, HARBOR_RESULT | {"verifier_result": None})
    assert t.reward == 1.0


READ_BY_LINE = [(RECORD, "record"), (PROMPTS, "prompts"), (PIECES, "pieces"), (PROTOCOL_LOG, "protocol_log")]


@pytest.mark.parametrize(("file", "attribute"), READ_BY_LINE)
def test_a_log_with_every_line_as_written(tmp_path, file, attribute):
    """A line ends at its line break alone: the plugin's JSON keeps U+2028 as it is."""
    put(tmp_path, file, '{"n": 1, "x": "a"}\n{"n": 2, "x": "a\u2028b"}\n')
    lines = [{"n": 1, "x": "a"}, {"n": 2, "x": "a\u2028b"}]
    assert getattr(TrialFolder(tmp_path), attribute) == JsonLines(lines, [])


@pytest.mark.parametrize(("file", "attribute"), READ_BY_LINE)
def test_a_log_missing_or_empty(tmp_path, file, attribute):
    assert getattr(TrialFolder(tmp_path / "a"), attribute) is None
    put(tmp_path / "b", file, "")
    assert getattr(TrialFolder(tmp_path / "b"), attribute) == JsonLines([], [])


@pytest.mark.parametrize(("file", "attribute"), READ_BY_LINE)
def test_a_log_cut_off(tmp_path, file, attribute):
    """A line cut off when its writer was killed, one with a byte that isn't UTF-8, a blank one and one that is JSON
    but no object: each that isn't an object is skipped and counted, by its number."""
    put(tmp_path, file, b'{"n": 1}\n[1]\n{"n": 2, "x": "\xe9"}\n\n{"n": 3, "endpoint": "chat/compl')
    log = getattr(TrialFolder(tmp_path), attribute)
    assert log == JsonLines([{"n": 1}, {"n": 2, "x": "\ufffd"}], [2, 4, 5])


def test_the_chat_requests_that_reached_a_server(tmp_path):
    """The relay's record also has the requests for the model list and the ones it refused (backend/relay.py)."""
    lines = [{"n": 1, "endpoint": "models"}, {"n": 2, "endpoint": "chat/completions", "status": 200},
             {"n": 3, "endpoint": "chat/completions", "refused": "the server's address file is gone"},
             {"n": 4, "endpoint": "chat/completions", "server_down": True, "status": 503}]  # fmt: skip
    put(tmp_path, RECORD, "".join(json.dumps(line) + "\n" for line in lines))
    assert [r["n"] for r in TrialFolder(tmp_path).chat_requests or []] == [2, 4]
    assert TrialFolder(tmp_path / "none").chat_requests is None


def test_saved_diffs_as_bytes(tmp_path):
    """Line ends and bytes that aren't UTF-8 as they are, for git to apply; an empty diff says nothing had changed."""
    diff = b"diff --git a/x.py b/x.py\r\n+caf\xe9\n"
    put(tmp_path, DIFFS / "call_1/before.diff", b"")
    put(tmp_path, DIFFS / "call_1/after.diff", diff)
    put(tmp_path, DIFFS / "call_2/before.diff", diff[:9])  # cut off: as it lies
    t = TrialFolder(tmp_path)
    assert (t.saved_diff("call_1", "before"), t.saved_diff("call_1", "after")) == (b"", diff)
    assert (t.saved_diff("call_2", "before"), t.saved_diff("call_2", "after")) == (b"diff --gi", None)
    assert t.saved_diff("call_3", "before") is None
    assert t.diff_calls == ["call_1", "call_2"]


def test_no_saved_diffs(tmp_path):
    assert TrialFolder(tmp_path).diff_calls == []


@pytest.mark.parametrize("call_id", ["../call_1", "call_1/..", "", ".", "call 1", "callé"])
def test_a_call_id_that_cant_name_a_folder_has_nothing_saved(tmp_path, call_id):
    """The model servers' call ids are letters, digits, _ and -; the plugin saves nothing under any other."""
    put(tmp_path, DIFFS / "call_1/before.diff", b"x")
    put(tmp_path, RETURNS / "call_1/result.json", b"{}")
    put(tmp_path / "agent", Path("before.diff"), b"x")
    t = TrialFolder(tmp_path)
    assert t.saved_diff(call_id, "before") is None
    assert t.saved_returns(call_id) is None


def test_saved_returns_by_name(tmp_path):
    """A handover's checked result files: result.json if usable, unusable-<n>.json, a moved misplaced one."""
    put(tmp_path, RETURNS / "call_1/unusable-0.json", b'{"status": "do')
    put(tmp_path, RETURNS / "call_1/result.json", b'{"status": "done"}')
    (tmp_path / RETURNS / "call_2").mkdir()
    t = TrialFolder(tmp_path)
    assert t.saved_returns("call_1") == {"result.json": b'{"status": "done"}', "unusable-0.json": b'{"status": "do'}
    assert t.saved_returns("call_2") == {}
    assert t.saved_returns("call_3") is None


def test_harbor_s_trial_log_as_written(tmp_path):
    """Harbor's log of the trial, with the backend's lines in it; a byte that isn't UTF-8 becomes U+FFFD."""
    put(tmp_path, TRIAL_LOG, b"Enroot container up: /opt/bundle/bin first on PATH\nAgent ended: caf\xe9\n")
    t = TrialFolder(tmp_path)
    assert t.trial_log == "Enroot container up: /opt/bundle/bin first on PATH\nAgent ended: caf�\n"
    assert t.broken(TRIAL_LOG) is None
    assert TrialFolder(tmp_path / "none").trial_log is None
    put(tmp_path / "empty", TRIAL_LOG, "")
    assert TrialFolder(tmp_path / "empty").trial_log == ""


def test_what_grading_left_in_the_verifier_folder(tmp_path):
    """reward.txt and test.sh's output, by name, as bytes; none without the folder."""
    put(tmp_path, VERIFIER / "reward.txt", b"1\n")
    put(tmp_path, VERIFIER / "test-stdout.txt", b"")
    assert TrialFolder(tmp_path).verifier_files == {"reward.txt": b"1\n", "test-stdout.txt": b""}
    assert TrialFolder(tmp_path / "none").verifier_files is None
    (tmp_path / "empty" / VERIFIER).mkdir(parents=True)
    assert TrialFolder(tmp_path / "empty").verifier_files == {}


def made_database(tmp_path: Path) -> MadeFolder:
    """A frontier session with a step, and a subagent's session started by a handover."""
    made = MadeFolder(tmp_path)
    made.session("ses_1", at=5)
    made.session("ses_2", agent="explore", parent="ses_1", model=QWEN, at=9)
    made.begin("ses_1", at=10, done=20)
    made.text("ses_1", "Let me look.")
    made.step("ses_1", 100, 50, 10, 5)
    made.text("ses_2", "Found it.", agent="explore")
    return made


def database_of(t: TrialFolder) -> Database:
    db = t.database
    assert db is not None, t.broken(DATABASE)
    return db


def test_the_database_as_opencode_wrote_it(tmp_path):
    t = TrialFolder(made_database(tmp_path).write())
    db = database_of(t)
    glm = '{"id": "nvidia/GLM-5.3-Flash-NVFP4", "providerID": "glm"}'
    qwen = '{"id": "Qwen/Qwen3.6-35B-A3B-FP8", "providerID": "qwen"}'
    assert db.sessions == [Session("ses_1", None, "frontier", glm, 5, 20),
                           Session("ses_2", "ses_1", "explore", qwen, 9, 2)]  # fmt: skip
    assert [(m.id, m.session, m.created_ms, m.data["role"]) for m in db.messages] == [
        ("msg0002", "ses_2", 2, "assistant"), ("msgb0000", "ses_1", 10, "assistant")]  # fmt: skip
    assert [(p.id, p.message, p.session, p.created_ms, p.data["type"]) for p in db.parts] == [
        ("prt0000", "msgb0000", "ses_1", 0, "text"), ("prt0001", "msgb0000", "ses_1", 1, "step-finish"),
        ("prt0002", "msg0002", "ses_2", 2, "text")]  # fmt: skip
    assert db.unreadable == []
    assert t.broken(DATABASE) is None


def test_no_database(tmp_path):
    made = made_database(tmp_path)
    made.database = False
    t = TrialFolder(made.write())
    assert t.database is None
    assert t.broken(DATABASE) is None


def test_an_empty_database(tmp_path):
    """OpenCode's tables without a row."""
    t = TrialFolder(MadeFolder(tmp_path).write())
    assert t.database == Database([], [], [], [])


@pytest.mark.parametrize(("cut", "why"), [(0, "no such table: session"), (4096, "malformed")])
def test_a_database_cut_off(tmp_path, cut, why):
    """A file of 0 bytes, as OpenCode leaves one that died before it made its tables, and one cut off."""
    folder = made_database(tmp_path).write()
    whole = (folder / DATABASE).read_bytes()
    (folder / DATABASE).write_bytes(whole[:cut])
    t = TrialFolder(folder)
    assert t.database is None
    assert why in (t.broken(DATABASE) or "")


def test_a_row_whose_data_isnt_json_is_skipped_and_counted(tmp_path):
    """A message cut off, which would end a query that looks into it, and a part that is JSON but no object."""
    folder = made_database(tmp_path).write()
    db = sqlite3.connect(folder / DATABASE)
    db.execute("UPDATE message SET data = '{\"role\": \"assi' WHERE id = 'msgb0000'")
    db.execute("UPDATE part SET data = '[]' WHERE id = 'prt0002'")
    db.commit()
    db.close()
    found = database_of(TrialFolder(folder))
    assert ([m.id for m in found.messages], [p.id for p in found.parts]) == (["msg0002"], ["prt0000", "prt0001"])
    assert found.unreadable == ["msgb0000", "prt0002"]  # messages first, then parts


def sessions_by_query(folder: Path) -> list[str]:
    """The sessions as a check's own query on the copy finds them."""
    with database_copy(folder) as db:
        return [sid for (sid,) in db.execute("SELECT id FROM session ORDER BY id")]


@pytest.mark.parametrize("sessions", [lambda folder: [s.id for s in database_of(TrialFolder(folder)).sessions],
                                      sessions_by_query], ids=["read", "query"])  # fmt: skip
def test_the_database_is_read_from_a_copy_with_its_wal(tmp_path, sessions):
    """OpenCode killed before it closed its database leaves the latest writes in opencode.db-wal, with its index in
    -shm (ticket 09). They are read, and none of the three changes: opening a database may fold the WAL into it."""
    folder = made_database(tmp_path).write()
    live = sqlite3.connect(folder / DATABASE)
    live.execute("PRAGMA journal_mode=WAL")
    live.execute("INSERT INTO session VALUES ('ses_3', 'ses_1', 'implement', NULL, 30)")
    live.commit()  # in the WAL: the database stays open, as OpenCode's when it was killed
    files = [folder / f for f in DATABASE_FILES]
    before = [(f.read_bytes(), f.stat().st_mtime_ns) for f in files]
    try:
        assert sessions(folder) == ["ses_1", "ses_2", "ses_3"]
        assert [(f.read_bytes(), f.stat().st_mtime_ns) for f in files] == before
    finally:
        live.close()


def test_what_a_made_folder_writes_reads_back(tmp_path):
    """The builder writes each file where the module reads it."""
    made = MadeFolder(tmp_path, variant="p3")
    made.task_in_config = False
    made.log("loaded", edit_lock=True)
    made.log("handover-started", callID="call_1", role="implement")
    made.saved_diff("call_1", "before", b"")
    made.saved_diff("call_1", "after", "diff --git a/x.py b/x.py\n")
    made.saved_return("call_1", "result.json", '{"status": "done"}')
    for file, _ in READ_WHOLE[1:]:
        made.file(file, {"file": str(file)})
    t = TrialFolder(made.write())
    assert (t.task, t.variant, t.reward) == ("spack__spack-52244", "p3", 1.0)
    assert t.protocol_log is not None
    assert t.protocol_log.lines == made.protocol_log
    assert (t.saved_diff("call_1", "before"), t.saved_diff("call_1", "after")) == (b"", b"diff --git a/x.py b/x.py\n")
    assert t.saved_returns("call_1") == {"result.json": b'{"status": "done"}'}
    records = [getattr(t, attribute) for _, attribute in READ_WHOLE[1:]]
    assert [(r or {}).get("file") for r in records] == [
        "grading/start.json", "grading/reverted.json", "grading/hidden-tests.json", "limits.json", "bundle.json",
        "self-check.json", "started.json", "stop.json"]  # fmt: skip
