"""Which stop reason an attempt gets from its trial folder (run/stop_reason.py; ticket 21; decisions.md, "Stop reasons
and retries"). The trial folders are hand-made (trial_folder/tests/made.py), as Harbor and the backend leave them."""

import json
import sqlite3
from datetime import timedelta
from pathlib import Path

from run.stop_reason import Stop, stop_of
from trial_folder import DATABASE, TrialFolder
from trial_folder.tests.made import AGENT_START, MadeFolder


def stop_reason_of(folder: Path, stopped: Stop | None = None) -> Stop:
    """The stop reason as the study reads it: through the attempt's one TrialFolder."""
    return stop_of(TrialFolder(folder), stopped)


def ended(tmp_path: Path, error: tuple[str, str] | None = None, reward: float | None = 1.0) -> MadeFolder:
    """A B trial that took two steps and closed with a text answer."""
    trial = MadeFolder(tmp_path)
    trial.error, trial.reward = error, reward
    trial.session("root")
    for text in ("", "All done."):
        if text:
            trial.text("root", text)
        else:
            trial.tool("root")
        trial.step("root", 900, 9000, 30, 20, reason="stop" if text else "tool-calls")
        trial.request("root", 9900, 9000, 50, 20, finish_reason="stop" if text else "tool_calls")
    return trial


def test_a_trial_that_ended_on_its_own_and_was_graded_is_finished(tmp_path: Path) -> None:
    assert stop_reason_of(ended(tmp_path).write()) == Stop("finished", "own end")


def test_the_reward_doesnt_change_the_stop_reason(tmp_path: Path) -> None:
    assert stop_reason_of(ended(tmp_path, reward=0.0).write()) == Stop("finished", "own end")


def test_a_trial_at_its_agent_time_limit_is_a_time_out(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("AgentTimeoutError", "Agent execution timed out after 9000.0 seconds"), reward=0.0)

    assert stop_reason_of(trial.write()) == Stop("time-out", "agent time limit")


def test_a_failed_self_check_is_an_infrastructure_failure(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("SelfCheckFailedError", "network: eth0 is up"), reward=None)

    stop = stop_reason_of(trial.write())

    assert stop.reason == "infrastructure"
    assert stop.detail == "SelfCheckFailedError: network: eth0 is up"


def test_grading_that_didnt_run_is_an_infrastructure_failure(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("GradingDidNotRunError", "The hidden tests didn't run"), reward=None)

    assert stop_reason_of(trial.write()).reason == "infrastructure"


def test_opencode_ending_with_an_error_is_an_infrastructure_failure_though_harbor_graded_it(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("NonZeroAgentExitCodeError", "OpenCode emitted error event(s): boom"), reward=1.0)

    assert stop_reason_of(trial.write()).reason == "infrastructure"


def test_grading_at_its_own_time_limit_is_an_infrastructure_failure(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("VerifierTimeoutError", "Verifier execution timed out"), reward=None)

    assert stop_reason_of(trial.write()).reason == "infrastructure"


def test_a_time_out_whose_grading_didnt_run_is_an_infrastructure_failure(tmp_path: Path) -> None:
    # Harbor keeps only the first error: the time-out hides the one grading raised.
    trial = ended(tmp_path, ("AgentTimeoutError", "Agent execution timed out"), reward=None)

    stop = stop_reason_of(trial.write())

    assert stop.reason == "infrastructure"
    assert "not graded" in stop.detail


def test_a_trial_without_result_json_was_interrupted_with_its_job(tmp_path: Path) -> None:
    folder = ended(tmp_path).write()
    (folder / "result.json").unlink()

    assert stop_reason_of(folder) == Stop("infrastructure", "no result.json: the CPU job ended or crashed")


def test_a_trial_that_ended_normally_but_wasnt_graded_is_an_infrastructure_failure(tmp_path: Path) -> None:
    stop = stop_reason_of(ended(tmp_path, reward=None).write())

    assert stop.reason == "infrastructure"
    assert "not graded" in stop.detail


# ---------------------------------------------------------------------- caps


def with_limits(folder: Path, cap_hit: str | None, **record) -> Path:
    """limits.json, as the watchdogs leave it (backend/watchdogs.py)."""
    (folder / "limits.json").write_text(json.dumps({"cap_hit": cap_hit, "events": [], **record}))
    return folder


def test_a_trial_its_disk_limit_ended_is_a_cap_hit(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("CapHitError", "disk: the container's files take too much"), reward=None)

    assert stop_reason_of(with_limits(trial.write(), "disk")) == Stop("cap hit", "disk")


def test_a_limit_that_cut_a_copy_short_is_a_cap_hit_whatever_the_error(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("AddTestsDirError", "Failed to add tests directory"), reward=None)

    assert stop_reason_of(with_limits(trial.write(), "memory")) == Stop("cap hit", "memory")


def test_a_cap_hit_counts_although_the_limits_record_couldnt_be_written(tmp_path: Path) -> None:
    # With the share full, limits.json still says no cap was hit; the error names it.
    trial = ended(tmp_path, ("CapHitError", "memory: the container's processes took 17179869184 bytes"), reward=None)

    assert stop_reason_of(with_limits(trial.write(), None)) == Stop("cap hit", "memory")


def graded_without_a_test(tmp_path: Path, *, killed_min: float | None, error: tuple[str, str] | None = None) -> Path:
    """A trial as ticket 32 leaves it when no hidden test ran: no error of grading's, reward 0, and the cause in
    grading/hidden-tests.json. killed_min: when the memory watchdog killed a process, in minutes after grading began."""
    folder = ended(tmp_path, error, reward=0.0).write()
    began = AGENT_START + timedelta(minutes=21)
    result = json.loads((folder / "result.json").read_text())
    result["verifier"] = {"started_at": began.isoformat(), "finished_at": (began + timedelta(minutes=5)).isoformat()}
    (folder / "result.json").write_text(json.dumps(result))
    (folder / "grading").mkdir()
    hidden = {"test_patch": "git apply", "patch_error": None, "collected": None, "no_test_ran": "pytest killed"}
    (folder / "grading/hidden-tests.json").write_text(json.dumps(hidden))
    at = began + timedelta(minutes=killed_min or 0)
    events = [{"time": at.timestamp(), "limit": "memory", "killed": "python -m pytest", "opencode": False}]
    return with_limits(folder, None, events=events if killed_min is not None else [])


def test_tests_killed_for_memory_before_one_ran_are_an_infrastructure_failure_though_graded(tmp_path: Path) -> None:
    # From ticket 32 on, "no test ran" isn't an error any more: the trial is finished and unresolved. Not this one: it
    # stays an infrastructure failure (your choice, 2026-11-30).
    folder = graded_without_a_test(tmp_path, killed_min=1)

    assert stop_reason_of(folder) == Stop("infrastructure", "grading killed for memory before a test ran")


def test_the_same_after_the_agents_time_limit(tmp_path: Path) -> None:
    folder = graded_without_a_test(tmp_path, killed_min=1, error=("AgentTimeoutError", "timed out"))

    assert stop_reason_of(folder).reason == "infrastructure"


def test_a_trial_whose_tests_couldnt_be_collected_is_finished(tmp_path: Path) -> None:
    assert stop_reason_of(graded_without_a_test(tmp_path, killed_min=None)) == Stop("finished", "own end")


def test_a_program_of_the_agents_killed_for_memory_before_grading_doesnt_count(tmp_path: Path) -> None:
    assert stop_reason_of(graded_without_a_test(tmp_path, killed_min=-10)) == Stop("finished", "own end")


def test_a_process_killed_for_memory_while_tests_ran_leaves_the_trial_finished(tmp_path: Path) -> None:
    folder = graded_without_a_test(tmp_path, killed_min=1)
    hidden = json.loads((folder / "grading/hidden-tests.json").read_text())
    (folder / "grading/hidden-tests.json").write_text(json.dumps(hidden | {"collected": 7, "no_test_ran": None}))

    assert stop_reason_of(folder) == Stop("finished", "own end")


# ---------------------------------------------------------------------- the last answer


def with_last_answer(tmp_path: Path, *, text: str, reason: str) -> Path:
    trial = MadeFolder(tmp_path)
    trial.session("root")
    trial.tool("root")
    trial.step("root", 900, 9000, 30, 20)
    trial.text("root", "Let me think.", kind="reasoning")
    if text:
        trial.text("root", text)
    trial.step("root", 900, 9000, 30, 20, reason=reason)
    trial.request("root", 9900, 9000, 50, 20, finish_reason=reason)
    return trial.write()


def test_an_answer_cut_off_at_the_output_limit_is_a_cap_hit(tmp_path: Path) -> None:
    assert stop_reason_of(with_last_answer(tmp_path, text="so", reason="length")) == Stop("cap hit", "output cap")


def test_an_answer_with_neither_text_nor_a_tool_call_is_finished_and_named(tmp_path: Path) -> None:
    assert stop_reason_of(with_last_answer(tmp_path, text="", reason="stop")) == Stop("finished", "empty answer")


def test_a_subagents_cut_off_answer_doesnt_make_the_trial_a_cap_hit(tmp_path: Path) -> None:
    trial = ended(tmp_path)
    trial.session("child", agent="implement", parent="root")
    trial.text("child", "so", agent="implement")
    trial.step("child", 900, 9000, 30, 20, agent="implement", reason="length")

    assert stop_reason_of(trial.write()) == Stop("finished", "own end")


def test_a_trial_that_ended_past_its_step_cap_is_a_cap_hit(tmp_path: Path) -> None:
    folder = ended(tmp_path).write()
    asked(folder, n=1, last={"role": "user", "content": "Fix the bug."})
    asked(folder, n=2, last={"role": "assistant", "content": "CRITICAL - MAXIMUM STEPS REACHED\n\nThe maximum ..."})

    assert stop_reason_of(folder) == Stop("cap hit", "step cap")


def test_a_subagents_step_cap_doesnt_make_the_trial_a_cap_hit(tmp_path: Path) -> None:
    trial = ended(tmp_path)
    trial.session("child", agent="explore", parent="root")
    trial.request("child", 900, 0, 50, 20, parent="root", server="qwen")
    folder = trial.write()
    asked(folder, n=3, last={"role": "assistant", "content": "CRITICAL - MAXIMUM STEPS REACHED\n\nThe maximum ..."})

    assert stop_reason_of(folder) == Stop("finished", "own end")


def asked(folder: Path, n: int, last: dict) -> None:
    """The prompt store's lines for request n, as the relay writes them (backend/relay.py, PromptStore)."""
    with (folder / "model-link/pieces.jsonl").open("a") as f:
        f.write(json.dumps({"hash": f"h{n}", "piece": last}) + "\n")
    with (folder / "model-link/prompts.jsonl").open("a") as f:
        f.write(json.dumps({"n": n, "messages": [f"h{n}"], "tools": None, "params": {}, "answer": None}) + "\n")


# ---------------------------------------------------------------------- the model servers


def test_a_request_that_found_the_server_down_makes_the_attempt_an_infrastructure_failure(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("NonZeroAgentExitCodeError", "OpenCode emitted error event(s)"))
    trial.server_down("root")

    assert stop_reason_of(trial.write()) == Stop("infrastructure", "server down: glm, no address file")


def test_a_server_that_was_down_for_a_while_outweighs_how_the_attempt_ended(tmp_path: Path) -> None:
    # OpenCode retried until the server was back; the attempt ran on after it, and to its time limit.
    trial = ended(tmp_path, ("AgentTimeoutError", "Agent execution timed out"), reward=0.0)
    trial.server_down("root")
    trial.request("root", 9900, 9000, 50, 20)

    assert stop_reason_of(trial.write()).reason == "infrastructure"


def test_an_error_the_server_reported_and_a_retry_got_over_changes_nothing(tmp_path: Path) -> None:
    trial = ended(tmp_path)
    server_error(trial, "root")
    trial.request("root", 9900, 9000, 50, 20)

    assert stop_reason_of(trial.write()) == Stop("finished", "own end")


def test_an_error_the_server_reported_that_ended_a_subagents_session_is_an_infrastructure_failure(
    tmp_path: Path,
) -> None:
    trial = ended(tmp_path)
    trial.session("child", agent="implement", parent="root")
    server_error(trial, "child", server="qwen")

    assert stop_reason_of(trial.write()) == Stop("infrastructure", "server error: qwen, EngineDeadError")


def test_a_request_the_server_refuses_as_wrong_isnt_the_servers_failure(tmp_path: Path) -> None:
    trial = ended(tmp_path)
    trial.session("child", agent="implement", parent="root")
    server_error(trial, "child", server="qwen", status=400)

    assert stop_reason_of(trial.write()) == Stop("finished", "own end")


def test_an_error_after_a_200_counts_as_the_servers(tmp_path: Path) -> None:
    trial = ended(tmp_path)
    trial.session("child", agent="implement", parent="root")
    server_error(trial, "child", server="qwen", status=200)

    assert stop_reason_of(trial.write()).reason == "infrastructure"


def server_error(trial: MadeFolder, session: str, server: str = "glm", status: int = 500) -> None:
    """A chat request the server answered with an error of its own: a 5xx, or an error event in a 200 stream."""
    trial.request(session, 0, 0, 0, 0, server=server)
    trial.requests[-1] |= {"status": status, "usage": None, "server_error": "EngineDeadError", "stream_ended": False}


# ---------------------------------------------------------------------- stopped from outside


GUARD = Stop("infrastructure", "job memory guard")


def test_an_attempt_stopped_from_outside_has_the_reason_it_was_stopped_for(tmp_path: Path) -> None:
    # Harbor ends a stopped trial with CancelledError (trial/trial.py).
    trial = ended(tmp_path, ("CancelledError", ""), reward=None)

    assert stop_reason_of(trial.write(), stopped=GUARD) == GUARD


def test_a_stop_that_came_too_late_changes_nothing(tmp_path: Path) -> None:
    # The attempt had ended by itself when the guard asked for its stop.
    assert stop_reason_of(ended(tmp_path).write(), stopped=GUARD) == Stop("finished", "own end")


def test_a_stop_before_result_json_was_written_has_the_reason_it_was_stopped_for(tmp_path: Path) -> None:
    folder = ended(tmp_path).write()
    (folder / "result.json").unlink()

    assert stop_reason_of(folder, stopped=GUARD) == GUARD


def test_an_attempt_cancelled_by_nobody_known_is_an_infrastructure_failure(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("CancelledError", ""), reward=None)

    assert stop_reason_of(trial.write()).reason == "infrastructure"


def test_a_trial_folder_that_cant_be_read_is_an_infrastructure_failure(tmp_path: Path) -> None:
    folder = ended(tmp_path).write()
    (folder / "result.json").write_text('{"task_name": "swe')  # the node died while Harbor wrote it

    assert stop_reason_of(folder).reason == "infrastructure"


def test_a_trial_stopped_while_graded_after_its_time_limit_has_the_reason_it_was_stopped_for(tmp_path: Path) -> None:
    # Harbor keeps only the first error, the time limit, and the stop that came later isn't in result.json.
    trial = ended(tmp_path, ("AgentTimeoutError", "Agent execution timed out"), reward=None)

    greedy = Stop("cap hit", "job memory guard")
    assert stop_reason_of(trial.write(), stopped=greedy) == greedy


def test_a_limit_of_its_own_outweighs_a_stop_that_came_after_it(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("CapHitError", "disk: the container's files take too much"), reward=None)

    assert stop_reason_of(with_limits(trial.write(), "disk"), stopped=GUARD) == Stop("cap hit", "disk")


def test_a_cap_hit_outweighs_a_stop_that_came_while_its_logs_were_copied_out(tmp_path: Path) -> None:
    # The limit ended the trial, and its logs were being copied when the job guard stopped it too: the error in
    # result.json is then Harbor's for the stop. A cap hit is never retried, whatever the error.
    trial = ended(tmp_path, ("CancelledError", ""), reward=None)

    assert stop_reason_of(with_limits(trial.write(), "memory"), stopped=GUARD) == Stop("cap hit", "memory")


def test_the_guards_cap_hit_outweighs_a_server_error_the_agent_was_retrying(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("CancelledError", ""), reward=None)
    server_error(trial, "root")

    greedy = Stop("cap hit", "job memory guard")
    assert stop_reason_of(trial.write(), stopped=greedy) == greedy


def test_a_limit_outweighs_a_server_error_the_agent_was_retrying(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("CapHitError", "disk: ..."), reward=None)
    server_error(trial, "root")

    assert stop_reason_of(with_limits(trial.write(), "disk")) == Stop("cap hit", "disk")


# ---------------------------------------------------------------------- the bundle copy (ticket 29)


def with_bundle(folder: Path, changed: list[str] | None) -> Path:
    """bundle.json, as the trial's copy of the bundle leaves it (backend/bundle_copy.py)."""
    (folder / "bundle.json").write_text(json.dumps({"changed": changed, "files": 3509}))
    return folder


def test_a_trial_that_changed_its_bundle_is_an_infrastructure_failure_whatever_the_error(tmp_path: Path) -> None:
    errors = [("BundleChangedError", "..."), ("CapHitError", "disk: ..."), ("AgentTimeoutError", "...")]
    for i, error in enumerate(errors):
        trial = ended(tmp_path / str(i), error, reward=None)
        folder = with_bundle(with_limits(trial.write(), "disk" if i == 1 else None), ["bin/opencode: changed"])

        assert stop_reason_of(folder) == Stop("infrastructure", "bundle changed: bin/opencode: changed")


def test_a_trial_that_left_its_bundle_alone_has_its_own_stop_reason(tmp_path: Path) -> None:
    assert stop_reason_of(with_bundle(ended(tmp_path).write(), [])) == Stop("finished", "own end")


def test_a_graded_trial_whose_bundle_was_never_checked_is_an_infrastructure_failure(tmp_path: Path) -> None:
    # A trial with a reward never has null there, unless something is wrong with the record (ticket 29).
    stop = stop_reason_of(with_bundle(ended(tmp_path).write(), None))

    assert stop.reason == "infrastructure" and "bundle.json" in stop.detail


# ---------------------------------------------------------------------- logs that are missing or broken


def test_a_graded_trial_without_opencodes_database_is_an_infrastructure_failure(tmp_path: Path) -> None:
    # Harbor only logs it when copying the agent's logs out fails. Without the database the trial can't be measured, and
    # nothing says whether its last answer was cut off.
    trial = ended(tmp_path)
    trial.database = False

    assert stop_reason_of(trial.write()) == Stop("infrastructure", "no opencode.db")


def test_a_time_out_without_opencodes_database_is_an_infrastructure_failure_too(tmp_path: Path) -> None:
    trial = ended(tmp_path, ("AgentTimeoutError", "Agent execution timed out"), reward=0.0)
    trial.database = False

    assert stop_reason_of(trial.write()) == Stop("infrastructure", "no opencode.db")


def test_a_database_that_cant_be_read_is_an_infrastructure_failure(tmp_path: Path) -> None:
    folder = ended(tmp_path).write()
    db = folder / DATABASE
    db.write_bytes(db.read_bytes()[:5000])

    stop = stop_reason_of(folder)

    assert stop.reason == "infrastructure" and "opencode.db" in stop.detail


def test_a_row_of_the_database_cut_off_is_an_infrastructure_failure_whoever_s_it_was(tmp_path: Path) -> None:
    # A row whose data isn't whole is left out (trial_folder/README.md), and nothing says whose session it was: the
    # frontier agent's last answer, say, which would decide how the run ended.
    trial = ended(tmp_path)
    trial.session("child", agent="explore", parent="root")
    trial.text("child", "Found it.", agent="explore")
    folder = trial.write()
    db = sqlite3.connect(folder / DATABASE)
    db.execute("UPDATE part SET data = '{\"type\": \"te' WHERE session_id = 'child'")
    db.commit()
    db.close()

    stop = stop_reason_of(folder)

    assert stop.reason == "infrastructure" and stop.detail.startswith("opencode.db can't be read: unreadable rows prt")


def test_an_agent_that_isnt_opencode_needs_no_database(tmp_path: Path) -> None:
    trial = ended(tmp_path)
    trial.database = False
    folder = trial.write()
    result = json.loads((folder / "result.json").read_text())
    result["config"]["agent"]["name"] = None  # a constructed agent of the cluster checks
    (folder / "result.json").write_text(json.dumps(result))

    assert stop_reason_of(folder) == Stop("finished", "own end")


# ---------------------------------------------------------------------- a server that hangs as the time limit comes


def time_out_with_open_request(tmp_path: Path, silent_min: float, error: str, open_min: float = 60) -> Path:
    """A trial at its agent time limit, whose last request began 60 minutes before it and was open for open_min. Its
    server sent its last byte silent_min before the time limit."""
    trial = ended(tmp_path, ("AgentTimeoutError", "Agent execution timed out"), reward=0.0)
    trial.agent_minutes = 150.0
    end = AGENT_START + timedelta(minutes=150)
    trial.request("root", 0, 0, 0, 0)
    trial.requests[-1] |= {"usage": None, "stream_ended": False, "server_down": False, "error": error,
                           "start": (end - timedelta(minutes=60)).isoformat(), "seconds": open_min * 60,
                           "last_byte": (end - timedelta(minutes=silent_min)).isoformat()}  # fmt: skip
    return trial.write()


def test_a_server_that_was_silent_for_10_minutes_at_the_time_limit_makes_it_an_infrastructure_failure(
    tmp_path: Path,
) -> None:
    # The relay gives a server up after 25 minutes; the trial's time limit came before that.
    folder = time_out_with_open_request(tmp_path, 12, "relay stopped (end of the trial)")

    assert stop_reason_of(folder) == Stop("infrastructure", "server silent: glm, 12 minutes when the time limit came")


def test_a_server_that_was_still_answering_at_the_time_limit_leaves_it_a_time_out(tmp_path: Path) -> None:
    folder = time_out_with_open_request(tmp_path, 8, "the container hung up: ClientConnectionResetError: ...")

    assert stop_reason_of(folder) == Stop("time-out", "agent time limit")


def test_a_request_the_agent_gave_up_long_before_the_time_limit_doesnt_count(tmp_path: Path) -> None:
    # It hung up, and then ran a command for 40 minutes.
    folder = time_out_with_open_request(tmp_path, 40, "the container hung up: ...", open_min=20)

    assert stop_reason_of(folder) == Stop("time-out", "agent time limit")
