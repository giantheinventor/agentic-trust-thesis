"""parser/tokens.py: the token totals of each trial from opencode.db, held against the relay's record (ticket 10).

Each test builds a trial folder laid out as Harbor and the backend leave it (trial_folder/tests/made.py)."""

import sqlite3

from parser import tokens
from trial_folder import DATABASE, RECORD
from trial_folder.tests.made import QWEN, MadeFolder


def test_a_trials_steps_are_summed_reasoning_included_and_agree_with_the_relay(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    t.step("ses_root", input=50, cached=1300, output=40, reasoning=0)
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200)
    t.request("ses_root", prompt=1350, cached=1300, completion=40, reasoning=0)

    trial = tokens.read_trial(t.write())

    [s] = trial.sessions
    assert (s.session, s.parent, s.agent, s.opencode_agent, s.model) == (
        "ses_root", "", "frontier", "frontier", "glm/nvidia/GLM-5.3-Flash-NVFP4")  # fmt: skip
    assert (s.steps, s.input, s.cached_input, s.output, s.reasoning, s.total) == (2, 250, 2300, 140, 200, 2890)
    assert (s.relay_requests, s.relay_input, s.relay_cached_input, s.relay_output, s.relay_reasoning) == (
        2, 250, 2300, 140, 200)  # fmt: skip
    assert s.relay_agrees
    row = trial.row
    assert (row.trial, row.task, row.reward) == ("spack__spack-52244__sU9PqNG", "spack__spack-52244", 1.0)
    assert (row.frontier_total, row.frontier_reasoning, row.subagent_total) == (2890, 200, 0)
    assert row.relay_agrees
    assert row.flags == ""


def test_a_subagent_session_counts_for_the_subagent_and_is_held_against_its_own_requests(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.session("ses_sub", agent="implement", parent="ses_root", model=QWEN)
    t.step("ses_root", input=300, cached=0, output=50, reasoning=150)
    t.step("ses_sub", input=900, cached=0, output=80, reasoning=20, agent="implement")
    t.step("ses_sub", input=40, cached=900, output=60, reasoning=0, agent="implement")
    t.request("ses_root", prompt=300, cached=0, completion=200, reasoning=150)
    t.request("ses_sub", prompt=900, cached=0, completion=100, reasoning=20, parent="ses_root", server="qwen")
    t.request("ses_sub", prompt=940, cached=900, completion=60, reasoning=0, parent="ses_root", server="qwen")

    trial = tokens.read_trial(t.write())

    root, sub = sorted(trial.sessions, key=lambda s: s.parent)
    assert (sub.session, sub.parent, sub.agent, sub.opencode_agent, sub.model) == (
        "ses_sub", "ses_root", "subagent", "implement", "qwen/Qwen/Qwen3.6-35B-A3B-FP8")  # fmt: skip
    assert (sub.steps, sub.total, sub.relay_requests, sub.relay_agrees) == (2, 2000, 2, True)
    assert (root.steps, root.total, root.relay_requests, root.relay_agrees) == (1, 500, 1, True)
    row = trial.row
    assert (row.sessions, row.frontier_total, row.frontier_reasoning) == (2, 500, 150)
    assert (row.subagent_input, row.subagent_cached_input, row.subagent_output, row.subagent_reasoning) == (
        940, 900, 140, 20)  # fmt: skip
    assert row.subagent_total == 2000
    assert row.relay_agrees


def test_a_request_without_a_step_and_a_step_without_a_request_are_flagged_by_name(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    t.step("ses_root", input=7, cached=0, output=3, reasoning=0)  # no request has these counts
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200)
    t.request("ses_root", prompt=1500, cached=1200, completion=90, reasoning=60)  # n 2: no step has these

    trial = tokens.read_trial(t.write())

    [s] = trial.sessions
    assert not s.relay_agrees
    assert (s.total, s.relay_requests, s.relay_tokens().total) == (
        1510, 2, 3090)  # fmt: skip
    assert not trial.row.relay_agrees
    flags = trial.row.flags
    assert "ses_root: 1 relay request without a step in opencode.db: n 2 (300 input, 1,200 cached, 30 output, " \
           "60 reasoning)" in flags  # fmt: skip
    assert "ses_root: 1 step without a relay request: prt0001 (7 input, 0 cached, 3 output, 0 reasoning)" in flags


def test_relay_requests_of_no_session_in_the_database_are_flagged(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200)
    t.request(None, prompt=80, cached=0, completion=12, reasoning=0)  # n 2: no session header
    t.request("ses_gone", prompt=500, cached=0, completion=20, reasoning=5)  # n 3: a session opencode.db hasn't got

    trial = tokens.read_trial(t.write())

    [s] = trial.sessions
    assert s.relay_agrees  # the root session's own requests still agree
    row = trial.row
    assert not row.relay_agrees
    assert (row.relay_requests, row.relay_unattributed) == (3, 2)
    assert "2 relay requests of no session in opencode.db: n 2 (no session; 80 input, 0 cached, 12 output, " \
           "0 reasoning), n 3 (ses_gone; 500 input, 0 cached, 15 output, 5 reasoning)" in row.flags  # fmt: skip


def test_calls_without_token_counts_are_flagged_as_missing_but_dont_disagree(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    t.step("ses_root", input=0, cached=0, output=0, reasoning=0)  # prt0001: OpenCode got no counts (stored as zeros)
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200)
    t.request("ses_root", prompt=0, cached=0, completion=0, reasoning=0)
    cut_off = t.requests[-1]  # n 2: cut off by the trial's end, before vLLM's last chunk with the counts
    del cut_off["usage"]
    cut_off.update(stream_ended=False, finish_reason=None, error="relay stopped (end of the trial)")

    trial = tokens.read_trial(t.write())

    [s] = trial.sessions
    assert (s.steps, s.total, s.relay_requests) == (2, 1500, 1)
    assert s.relay_agrees and trial.row.relay_agrees
    assert "ses_root: 1 step without token counts: prt0001" in trial.row.flags
    assert "ses_root: 1 relay request without token counts: n 2 (relay stopped (end of the trial))" in trial.row.flags


def test_a_trial_without_a_relay_record_disagrees(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    folder = t.write()
    (folder / RECORD).unlink()

    trial = tokens.read_trial(folder)

    assert not trial.row.relay_agrees
    assert trial.row.flags.startswith("no model-link/requests.jsonl; ses_root: 1 step without a relay request")


def test_a_trial_without_a_database_disagrees(tmp_path):
    t = MadeFolder(tmp_path)
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200)
    folder = t.write()
    (folder / DATABASE).unlink()

    trial = tokens.read_trial(folder)

    assert (trial.sessions, trial.row.sessions, trial.row.relay_agrees) == ([], None, False)
    assert trial.row.flags.startswith("no agent/opencode/xdg-data/opencode/opencode.db; 1 relay request of no session")


def test_a_database_sqlite_can_t_read_disagrees_and_says_why(tmp_path):
    """A file of 0 bytes, as OpenCode leaves one that died before it made its tables: its counts are unknown, as
    without one, but the flag tells the two apart."""
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    folder = t.write()
    (folder / DATABASE).write_bytes(b"")

    trial = tokens.read_trial(folder)

    assert (trial.sessions, trial.row.sessions, trial.row.relay_agrees) == ([], None, False)
    assert trial.row.flags == ("agent/opencode/xdg-data/opencode/opencode.db can't be read (OperationalError: no such "
                               "table: session)")  # fmt: skip


def test_a_row_of_the_database_whose_data_is_cut_off_is_left_out_and_flagged(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200)
    t.text("ses_root", "Done.")
    folder = t.write()
    db = sqlite3.connect(folder / DATABASE)
    db.execute("UPDATE part SET data = '{\"type\": \"te' WHERE id = 'prt0001'")  # OpenCode killed while writing it
    db.commit()
    db.close()

    trial = tokens.read_trial(folder)

    assert (trial.row.frontier_total, trial.row.relay_agrees) == (1500, True)
    assert trial.row.flags == "1 unreadable row in opencode.db: prt0001"


def test_a_half_written_line_in_the_relay_record_is_flagged(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200)
    folder = t.write()
    with (folder / RECORD).open("a") as f:
        f.write('{"n": 2, "start": "2026-11-24T13:2')  # the relay killed while writing

    trial = tokens.read_trial(folder)

    assert trial.row.relay_agrees
    assert trial.row.flags == "1 unreadable line in model-link/requests.jsonl: line 2"


def test_a_trial_with_neither_a_database_nor_a_relay_record_disagrees(tmp_path):
    folder = MadeFolder(tmp_path).write()
    (folder / DATABASE).unlink()
    (folder / RECORD).unlink()

    trial = tokens.read_trial(folder)

    assert not trial.row.relay_agrees
    assert trial.row.flags == "no agent/opencode/xdg-data/opencode/opencode.db; no model-link/requests.jsonl"


def test_a_database_without_sessions_disagrees(tmp_path):
    trial = tokens.read_trial(MadeFolder(tmp_path).write())

    assert not trial.row.relay_agrees
    assert trial.row.flags == "no session in opencode.db"


def test_a_second_root_session_is_flagged(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_a")
    t.session("ses_b")
    t.step("ses_a", input=200, cached=1000, output=100, reasoning=200)
    t.request("ses_a", prompt=1200, cached=1000, completion=300, reasoning=200)

    trial = tokens.read_trial(t.write())

    assert trial.row.relay_agrees
    assert trial.row.flags == "2 root sessions, both counted for the frontier agent: ses_a, ses_b"


def test_a_request_answered_by_another_model_than_its_sessions_is_flagged(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.session("ses_sub", agent="implement", parent="ses_root", model=QWEN)
    t.step("ses_sub", input=900, cached=0, output=80, reasoning=20, agent="implement")
    t.request("ses_sub", prompt=900, cached=0, completion=100, reasoning=20, parent="ses_root", server="glm")

    trial = tokens.read_trial(t.write())

    assert trial.row.relay_agrees  # the counts still agree; only the model is wrong
    assert trial.row.flags == ("ses_sub: 1 relay request to another model than the session's "
                               "(qwen/Qwen/Qwen3.6-35B-A3B-FP8): n 1 (glm/nvidia/GLM-5.3-Flash-NVFP4)")  # fmt: skip


def test_a_compaction_call_counts_for_the_agent_of_the_session_it_compacts(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    t.step("ses_root", input=5000, cached=0, output=800, reasoning=300, agent="compaction")
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200)
    t.request("ses_root", prompt=5000, cached=0, completion=1100, reasoning=300)  # no parent header, like OpenCode's

    trial = tokens.read_trial(t.write())

    [s] = trial.sessions
    assert (s.agent, s.steps, s.total, s.relay_agrees) == ("frontier", 2, 7600, True)
    assert trial.row.frontier_total == 7600
