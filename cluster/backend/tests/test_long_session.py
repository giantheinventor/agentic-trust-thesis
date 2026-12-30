"""check_long_session.py: the long-session check's analysis over B trials on GLM (ticket 14). Each test builds trial
folders as Harbor and the backend leave them (trial_folder/tests/made.py) and reads what the command prints and the
table it writes."""

import csv
from pathlib import Path

import pytest

from backend.tests import check_long_session, checks
from trial_folder.tests.made import QWEN, MadeFolder


@pytest.fixture(autouse=True)
def no_failures_left():
    checks.FAILED.clear()
    yield
    checks.FAILED.clear()


def run(args: list[str]) -> int | str | None:
    """The command, as the CPU job runs it; its exit status (0 or None: everything passed)."""
    with pytest.raises(SystemExit) as ended:
        check_long_session.main(args)
    return ended.value.code


def table(path: Path) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def status(out: str, name: str) -> tuple[str, str]:
    """A CHECK line's status (PASS, FAIL or INFO) and detail, by the check's name."""
    for line in out.splitlines():
        words = line.split(maxsplit=3)
        if words[:2] == ["CHECK", name]:
            return words[2], words[3] if len(words) > 3 else ""
    raise AssertionError(f"no CHECK {name} in:\n{out}")


def call(trial: MadeFolder, sid: str, reasoning: int = 20, **request) -> None:
    """One model call stored on both sides alike: OpenCode's step and the relay's request."""
    trial.step(sid, 900, 9000, 30, reasoning)
    trial.request(sid, 9900, 9000, 30 + reasoning, reasoning, **request)


TASKS = ["vprusso__toqito-1538", "raullenchai__rapid-mlx-227", "spack__spack-52244",
         "stanfordnlp__dspy-9478_interface", "pypa__build-1027"]  # the pilot tasks  # fmt: skip


def b_trial(folder: Path, task: str, calls: int = 25, reward: float | None = 1.0, error: tuple[str, str] | None = None,
            stuck: int = 0, reasoning: int = 20) -> MadeFolder:  # fmt: skip
    """A B trial on GLM: one frontier session of `calls` model calls, each with one tool call and `reasoning` tokens of
    reasoning, the first `stuck` of them flagged stuck by the relay."""
    trial = MadeFolder(folder, name=f"{task}__abc{len(list(folder.glob('*'))) if folder.exists() else 0}", variant="b")
    trial.task, trial.reward, trial.error = task, reward, error
    trial.session("root")
    for i in range(calls):
        call(trial, "root", reasoning, stuck={"repeat": "= ", "times": 40} if i < stuck else None)
        trial.tool("root", "bash")
    trial.write()
    return trial


def test_five_graded_high_trials_that_ended_on_their_own_are_full_length(tmp_path, capsys):
    for task in TASKS:
        b_trial(tmp_path / "high", task, reward=0.0 if task == TASKS[0] else 1.0)

    run([f"high={tmp_path / 'high'}"])

    assert status(capsys.readouterr().out, "full-length-trials")[0] == "PASS"


@pytest.mark.parametrize("problem", ["time-out", "not graded", "only four"])
def test_a_trial_stopped_at_its_time_limit_or_not_graded_or_too_few_trials_aren_t_five_full_length_ones(
    tmp_path, capsys, problem
):
    for task in TASKS[:4] if problem == "only four" else TASKS:
        b_trial(tmp_path / "high", task)
    if problem == "time-out":
        b_trial(tmp_path / "high", "late", error=("AgentTimeoutError", "Agent execution timed out after 9000 s"))
    if problem == "not graded":
        b_trial(tmp_path / "high", "ungraded", reward=None, error=("GradingDidNotRunError", "the patch didn't apply"))

    assert run([f"high={tmp_path / 'high'}"]) == 1
    assert status(capsys.readouterr().out, "full-length-trials")[0] == "FAIL"


@pytest.mark.parametrize(("stuck", "verdict"), [(2, "PASS"), (3, "FAIL")])
def test_glm_stays_unless_more_than_2_percent_of_the_high_run_s_frontier_requests_are_stuck(
    tmp_path, capsys, stuck, verdict
):
    for task in TASKS:  # 5 x 20 = 100 frontier requests
        b_trial(tmp_path / "high", task, calls=20, stuck=stuck if task == TASKS[2] else 0)
    for task in TASKS:  # the requests at max don't count: high is the study's effort, and max isn't kept here
        b_trial(tmp_path / "max", task, calls=20, stuck=10)

    run([f"high={tmp_path / 'high'}", f"max={tmp_path / 'max'}"])

    out = capsys.readouterr().out
    assert status(out, "stuck-requests") == (verdict, status(out, "stuck-requests")[1])
    assert f"{stuck} of 100" in status(out, "stuck-requests")[1]
    assert status(out, "stuck-requests-max")[0] == "INFO"
    assert "50 of 100" in status(out, "stuck-requests-max")[1]


def test_requests_that_found_the_server_down_had_no_answer_to_be_stuck_in_and_are_counted_apart(tmp_path, capsys):
    for task in TASKS:
        b_trial(tmp_path / "high", task, calls=20, stuck=2 if task == TASKS[0] else 0)
    late = MadeFolder(tmp_path / "high", name="pypa__build-1027__down", variant="b")
    late.session("root")
    for _ in range(3):
        late.server_down("root")
    late.write()

    run(["--tsv", str(tmp_path / "rows.tsv"), f"high={tmp_path / 'high'}"])

    rows = {r["trial"]: r for r in table(tmp_path / "rows.tsv")}
    assert (rows["pypa__build-1027__down"]["requests"], rows["pypa__build-1027__down"]["server_down"]) == ("0", "3")
    out = capsys.readouterr().out
    assert status(out, "stuck-requests")[0] == "PASS"
    assert "2 of 100" in status(out, "stuck-requests")[1]
    assert "3 that found the server down" in status(out, "stuck-requests")[1]


@pytest.mark.parametrize(("most", "cap"), [(90, 300), (100, 300), (101, 350)])
def test_the_step_cap_is_three_times_the_most_steps_rounded_up_to_50_for_the_frontier_agent_and_every_role(
    tmp_path, capsys, most, cap
):
    for task, calls in zip(TASKS, [25, 30, 47, 60, most], strict=True):
        b_trial(tmp_path / "high", task, calls=calls)

    run([f"high={tmp_path / 'high'}"])

    out = capsys.readouterr().out
    assert status(out, "frontier-steps")[0] == "INFO"
    assert f"most {most}" in status(out, "frontier-steps")[1]
    verdict, detail = status(out, "step-caps")
    assert verdict == "INFO"
    assert f"{cap} for the frontier agent and {cap} per handover for each subagent role" in detail


def test_a_trial_s_row_counts_the_frontier_agent_s_steps_tool_calls_and_stuck_requests(tmp_path):
    trial = MadeFolder(tmp_path / "high", variant="p0")
    trial.session("root")
    trial.session("child", agent="implement", parent="root", model=QWEN)
    call(trial, "root")
    trial.tool("root", "read")
    call(trial, "root", stuck={"repeat": "= ", "times": 40})
    trial.tool("root", "invalid")
    trial.step("root", 900, 9000, 30, 20, agent="compaction")  # a compaction is a step of the session it compacts
    trial.request("root", 9900, 9000, 50, 20)
    call(trial, "root", finish_reason="length", stuck={"cut_off_without_tool_call": True})
    trial.step("child", 100, 0, 10, 5, agent="implement")  # a subagent's call: not the frontier agent's
    trial.request("child", 100, 0, 15, 5, parent="root", server="qwen")
    trial.tool("child", "edit", agent="implement")
    trial.write()

    run(["--tsv", str(tmp_path / "rows.tsv"), f"high={tmp_path / 'high'}"])

    [row] = table(tmp_path / "rows.tsv")
    assert row["effort"] == "high"
    assert row["task"] == "spack__spack-52244"
    # 4 model calls, one of them a compaction: OpenCode queues a compaction in the pass whose call overflowed, so each
    # model call is one step toward the cap (OpenCode 1.19.5, session/prompt.ts and session/processor.ts)
    assert (row["steps"], row["compactions"]) == ("4", "1")
    assert (row["tool_calls"], row["unmatched_tool_calls"]) == ("2", "1")
    assert (row["requests"], row["stuck"], row["stuck_repeat"], row["stuck_cut_off"]) == ("4", "2", "1", "1")
    assert row["cut_off"] == "1"


def test_when_max_is_kept_the_glm_decision_and_the_full_length_check_are_on_its_trials(tmp_path, capsys):
    for i, task in enumerate(TASKS):  # max solves 2 more; high's requests are 10% stuck, max's none
        b_trial(tmp_path / "high", task, calls=20, reward=1.0 if i < 3 else 0.0, stuck=2)
        b_trial(tmp_path / "max", task, calls=20)
    b_trial(tmp_path / "max", "late", error=("AgentTimeoutError", "Agent execution timed out after 9000 s"))

    run([f"high={tmp_path / 'high'}", f"max={tmp_path / 'max'}"])

    out = capsys.readouterr().out
    assert "keep max" in status(out, "effort")[1]
    assert status(out, "stuck-requests")[0] == "PASS"
    assert "0 of 125" in status(out, "stuck-requests")[1]  # 5 x 20, and the late trial's 25 calls; none stuck
    assert status(out, "stuck-requests-high")[0] == "INFO"
    assert status(out, "full-length-trials")[0] == "FAIL"  # max's late trial ended at its time limit
    assert "at effort max" in status(out, "full-length-trials")[1]


@pytest.mark.parametrize(("max_solves", "kept"), [(5, "max"), (4, "high")])
def test_max_is_kept_only_if_it_solves_at_least_two_tasks_more_than_high_and_the_caps_follow_the_kept_effort(
    tmp_path, capsys, max_solves, kept
):
    for i, task in enumerate(TASKS):  # high solves 3 of 5 in 40 steps each; max takes 30 and thinks 10 times longer
        b_trial(tmp_path / "high", task, calls=40, reward=1.0 if i < 3 else 0.0)
        b_trial(tmp_path / "max", task, calls=30, reward=1.0 if i < max_solves else 0.0, reasoning=200)

    run([f"high={tmp_path / 'high'}", f"max={tmp_path / 'max'}"])

    out = capsys.readouterr().out
    verdict, detail = status(out, "effort")
    assert verdict == "INFO"
    assert f"high solves 3, max {max_solves}" in detail
    assert f"keep {kept}" in detail
    assert status(out, f"effort-{TASKS[4]}")[0] == "INFO"
    assert "reasoning 800" in status(out, f"effort-{TASKS[4]}")[1]  # high: 40 calls x 20
    assert "reasoning 6,000" in status(out, f"effort-{TASKS[4]}")[1]  # max: 30 calls x 200
    caps = status(out, "step-caps")[1]
    assert f"effort {kept} (" in caps
    assert f"{100 if kept == 'max' else 150} for the frontier agent" in caps  # 3 x 30 = 90 or 3 x 40 = 120


def test_without_a_max_run_there_is_no_comparison_yet(tmp_path, capsys):
    for task in TASKS:
        b_trial(tmp_path / "high", task)

    run([f"high={tmp_path / 'high'}"])

    verdict, detail = status(capsys.readouterr().out, "effort")
    assert verdict == "INFO"
    assert "no trial at effort max" in detail


@pytest.mark.parametrize(("calls", "verdict"), [(20, "PASS"), (19, "FAIL")])
def test_one_session_needs_20_tool_calls(tmp_path, capsys, calls, verdict):
    for task in TASKS:
        trial = b_trial(tmp_path / "high", task, calls=calls if task == TASKS[0] else 10)
        trial.text("root", "Done: the groups now install as asked.")

    run([f"high={tmp_path / 'high'}"])

    assert status(capsys.readouterr().out, "session-with-20-tool-calls")[0] == verdict


def test_a_tool_call_left_as_markup_in_the_text_fails_and_that_session_doesn_t_count(tmp_path, capsys):
    for task in TASKS:
        trial = MadeFolder(tmp_path / "high", name=f"{task}__abc", variant="b")
        trial.task = task
        trial.session("root")
        for _ in range(10 if task != TASKS[0] else 30):
            call(trial, "root")
            trial.tool("root", "bash")
        if task == TASKS[0]:
            trial.text("root", "Now run it.\n<tool_call>bash<arg_key>command</arg_key><arg_value>ls</arg_value>")
            trial.text("root", "Thinking � about it", kind="reasoning")
        trial.write()

    assert run(["--tsv", str(tmp_path / "rows.tsv"), f"high={tmp_path / 'high'}"]) == 1

    out = capsys.readouterr().out
    assert status(out, "session-with-20-tool-calls")[0] == "FAIL"
    assert status(out, "tool-calls-not-in-text")[0] == "FAIL"
    assert status(out, "clean-output")[0] == "INFO"
    row = next(r for r in table(tmp_path / "rows.tsv") if r["task"] == TASKS[0])
    assert (row["markup_parts"], row["unclean_parts"]) == ("1", "1")


def test_a_trial_that_ended_because_its_last_answer_was_cut_off_at_the_output_limit_isn_t_full_length(tmp_path, capsys):
    for task in TASKS[1:]:
        b_trial(tmp_path / "high", task)
    trial = MadeFolder(tmp_path / "high", name=f"{TASKS[0]}__cut", variant="b")
    trial.task = TASKS[0]
    trial.session("root")
    for _ in range(3):
        call(trial, "root")
        trial.tool("root", "read")
    # OpenCode 1.19.5 ends the agent's run after an answer that stopped at the output limit without a tool call
    trial.step("root", 900, 9000, 0, 32000, reason="length")
    trial.request("root", 9900, 9000, 32000, 32000, finish_reason="length", stuck={"cut_off_without_tool_call": True})
    trial.write()

    assert run(["--tsv", str(tmp_path / "rows.tsv"), f"high={tmp_path / 'high'}"]) == 1

    out = capsys.readouterr().out
    verdict, detail = status(out, "full-length-trials")
    assert verdict == "FAIL"
    assert f"{TASKS[0]}__cut (cut off at the output limit" in detail
    row = next(r for r in table(tmp_path / "rows.tsv") if r["task"] == TASKS[0])
    assert row["ended"] == "cut off at the output limit"


def test_a_trial_that_ended_on_an_answer_with_neither_text_nor_a_tool_call_isn_t_full_length(tmp_path, capsys):
    for task in TASKS[1:]:
        b_trial(tmp_path / "high", task)
    trial = MadeFolder(tmp_path / "high", name=f"{TASKS[0]}__empty", variant="b")
    trial.task = TASKS[0]
    trial.session("root")
    for _ in range(3):  # in OpenCode's order: a step's parts, then its end
        trial.tool("root", "read")
        call(trial, "root")
    # its last answer: reasoning only, ended by the model ("stop"); OpenCode ends the run on any answer without a tool
    # call, as on a closing summary (job 3486251's rapid-mlx trial, which stopped where GLM was to write "<think>")
    trial.text("root", 'Key design considerations:\n- Qwen3 detection in `from_tokenizer()`: `if "', kind="reasoning")
    trial.step("root", 900, 9000, 1, 184, reason="stop")
    trial.request("root", 9900, 9000, 185, 184, finish_reason="stop")
    trial.write()

    assert run(["--tsv", str(tmp_path / "rows.tsv"), f"high={tmp_path / 'high'}"]) == 1

    out = capsys.readouterr().out
    assert (
        f"{TASKS[0]}__empty (ended on an answer with neither text nor a tool call"
        in status(out, "full-length-trials")[1]
    )
    rows = {r["task"]: r for r in table(tmp_path / "rows.tsv")}
    assert rows[TASKS[0]]["ended"] == "ended on an answer with neither text nor a tool call"
    assert rows[TASKS[1]]["ended"] == "finished"  # its last answer had a tool call, the test's stand-in for an end


def test_a_trial_s_row_shows_the_output_cap_its_frontier_requests_carried(tmp_path):
    trial = MadeFolder(tmp_path / "test", name=f"{TASKS[0]}__cap", variant="b")
    trial.task, trial.max_tokens = TASKS[0], 64000
    trial.session("root")
    call(trial, "root")
    trial.write()

    run(["--tsv", str(tmp_path / "rows.tsv"), f"high-out64000={tmp_path / 'test'}"])

    assert table(tmp_path / "rows.tsv")[0]["output_cap"] == "64000"


def test_trials_under_a_label_of_their_own_only_report_without_trials_at_the_kept_effort(tmp_path, capsys):
    b_trial(tmp_path / "test", TASKS[0], calls=6)  # a test of one task with a few tool calls, as the 64k test may be

    assert run([f"high-out64000={tmp_path / 'test'}"]) in (0, None)

    out = capsys.readouterr().out
    for name in ("full-length-trials", "session-with-20-tool-calls"):
        assert status(out, name)[0] == "INFO"
    assert f"{TASKS[0]} 6;" in status(out, "frontier-steps-high-out64000")[1]
