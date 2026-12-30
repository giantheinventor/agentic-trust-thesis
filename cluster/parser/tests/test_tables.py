"""parser/tables.py: one trial's logs as rows, one list per table (ticket 25).

Each test builds a trial folder laid out as Harbor and the backend leave it (trial_folder/tests/made.py), reads it, and
looks at the rows. All times are in ms."""

from parser.tables import read_tables
from trial_folder.tests.made import QWEN, MadeFolder


def test_a_model_call_is_a_row_with_its_tokens_its_times_and_the_relay_s_timings(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.begin("ses_root", at=1_000, done=9_000)
    t.tool("ses_root", "bash")
    t.tool("ses_root", "read")
    t.step("ses_root", input=200, cached=1000, output=100, reasoning=200)
    t.patch("ses_root", ["/testbed/a.py", "/testbed/b.py"])
    t.begin("ses_root", at=9_100, done=12_000)
    t.step("ses_root", input=30, cached=1300, output=20, reasoning=0, reason="stop")
    t.request("ses_root", prompt=1200, cached=1000, completion=300, reasoning=200, start=1_050, seconds=4.5,
              queue_ms=700.0)  # fmt: skip
    t.request("ses_root", prompt=1330, cached=1300, completion=20, reasoning=0, start=9_150, seconds=2.0)

    first, second = read_tables(t.write()).steps

    assert (first.trial, first.step, first.session, first.session_step) == (t.folder.name, 1, "ses_root", 1)
    assert (first.agent, first.opencode_agent, first.handover) == ("frontier", "frontier", None)
    assert (first.start_ms, first.end_ms, first.finish) == (1_000, 9_000, "tool-calls")
    assert (first.input, first.cached_input, first.output, first.reasoning, first.total) == (200, 1000, 100, 200, 1500)
    assert (first.tool_calls, first.changed_files) == (2, "/testbed/a.py\n/testbed/b.py")
    assert (first.request, first.request_start_ms, first.request_ms, first.queue_ms) == (1, 1_050, 4_500, 700.0)
    assert (first.first_token_ms, first.generation_ms) == (250.0, 500.0)
    assert (second.step, second.session_step, second.request, second.finish) == (2, 2, 2, "stop")
    assert (second.tool_calls, second.changed_files, second.total) == (0, "", 1350)


def test_a_stream_openCode_started_again_is_two_model_calls_in_one_message(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.begin("ses_root", at=1_000, done=9_000)
    t.part("ses_root", "frontier", {"type": "step-start"})  # broke off: no step-finish
    t.part("ses_root", "frontier", {"type": "step-start"})
    t.step("ses_root", input=200, cached=0, output=100, reasoning=0)

    broken, whole = read_tables(t.write()).steps

    assert (broken.session_step, broken.finish, broken.total) == (1, "", None)
    assert (whole.session_step, whole.finish, whole.total) == (2, "tool-calls", 300)


def resumed_session(tmp_path) -> MadeFolder:
    """A P4 trial whose second handover continues the first one's session, as job 3486021's did: one call in the
    first handover, two in the second, and one after it."""
    t = MadeFolder(tmp_path, variant="p4")
    t.session("ses_root")
    t.session("ses_sub", agent="test", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=500, done=20_100)
    t.task_call("ses_root", "test", "Write them.", child="ses_sub", returned="Done.", start=1_000, end=20_000)
    t.begin("ses_sub", at=1_100, done=20_000, agent="test")
    t.step("ses_sub", input=900, cached=0, output=80, reasoning=20, agent="test")
    t.begin("ses_root", at=20_200, done=50_100)
    t.task_call("ses_root", "test", "Revise them.", child="ses_sub", returned="Revised.", start=30_000, end=50_000,
                resumed=True)  # fmt: skip
    t.begin("ses_sub", at=30_100, done=40_000, agent="test")
    t.step("ses_sub", input=100, cached=1000, output=50, reasoning=0, agent="test")
    t.begin("ses_sub", at=40_100, done=50_000, agent="test")
    t.step("ses_sub", input=50, cached=1150, output=50, reasoning=0, agent="test")
    t.begin("ses_sub", at=60_000, done=61_000, agent="test")
    t.step("ses_sub", input=7, cached=0, output=0, reasoning=0, agent="test")
    return t


def test_a_resumed_session_s_calls_are_split_between_its_handovers_by_time(tmp_path):
    tables = read_tables(resumed_session(tmp_path).write())

    first, second = tables.handovers
    assert (first.child_session, first.resumed, first.steps, first.total) == ("ses_sub", False, 1, 1000)
    assert (second.child_session, second.resumed, second.steps, second.total) == ("ses_sub", True, 2, 2400)
    assert (second.input, second.cached_input, second.output, second.reasoning) == (150, 2150, 100, 0)
    assert [s.handover for s in tables.steps] == [None, 1, None, 2, 2, None]
    # The call after both is the session's, and the trial's, but no handover's: flagged, not added to one of them.
    assert "1 subagent step outside every handover: step 6 (ses_sub)" in tables.activity.log_flags


def test_a_model_call_without_an_end_or_without_counts_has_empty_counts_and_is_flagged(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.begin("ses_root", at=1_000, done=2_000)
    t.step("ses_root", input=0, cached=0, output=0, reasoning=0)  # how OpenCode stores a call it got no counts for
    t.begin("ses_root", at=2_100, done=3_000, error="APIError")
    t.begin("ses_root", at=3_100, done=None)
    t.text("ses_root", "Let me")  # cut off by the trial's end

    tables = read_tables(t.write())

    assert [(s.finish, s.input, s.cached_input, s.output, s.reasoning, s.total) for s in tables.steps] == [
        ("tool-calls", None, None, None, None, None), ("", None, None, None, None, None),
        ("", None, None, None, None, None)]  # fmt: skip
    assert [(s.end_ms, s.error, s.request) for s in tables.steps] == [
        (2_000, "", None), (3_000, "APIError", None), (None, "", None)]  # fmt: skip
    assert "2 model calls that didn't end: step 2 (APIError), step 3" in tables.activity.log_flags
    assert "1 model call without token counts: step 1" in tables.activity.log_flags


def test_a_tool_call_is_a_row_with_its_step_times_files_and_texts(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_sub", agent="implement", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=1_000, done=9_000)
    command = "pytest test_env.py 2>&1 | tail -5"
    t.tool("ses_root", "bash", call_id="call-b", state={
        "input": {"command": command}, "output": "2 failed, 17 passed\n", "metadata": {"exit": 0},
        "time": {"start": 1_500, "end": 4_500}})  # fmt: skip
    t.task_call("ses_root", "implement", "Fix it.", child="ses_sub", returned="Done.", start=5_000, end=9_000)
    t.begin("ses_sub", at=5_100, done=8_000, agent="implement")
    edit = {"filePath": "lib/env.py", "oldString": "a", "newString": "b"}  # relative: OpenCode takes it from the cwd
    t.tool("ses_sub", "edit", agent="implement", call_id="call-e", state={
        "input": edit, "output": "Edit applied successfully.", "metadata": {"diff": "-a\n+b\n"},
        "time": {"start": 6_000, "end": 6_010}})  # fmt: skip
    t.tool("ses_sub", "grep", agent="implement", state={"input": {"pattern": "env", "path": "/testbed/lib/../bin"}})

    bash, task, change, grep = read_tables(t.write()).tool_calls

    assert (bash.trial, bash.call, bash.session, bash.agent) == (t.folder.name, 1, "ses_root", "frontier")
    assert (bash.opencode_agent, bash.step, bash.handover, bash.call_id) == ("frontier", 1, None, "call-b")
    assert (bash.tool, bash.status, bash.start_ms, bash.end_ms) == ("bash", "completed", 1_500, 4_500)
    assert (bash.path, bash.command, bash.exit_code) == ("", command, 0)
    assert (bash.input, bash.output) == ('{"command": "pytest test_env.py 2>&1 | tail -5"}', "2 failed, 17 passed\n")
    assert (task.tool, task.agent, task.step) == ("task", "frontier", 1)
    assert (change.agent, change.opencode_agent, change.step, change.handover) == ("subagent", "implement", 2, 1)
    assert (change.tool, change.path, change.diff) == ("edit", "/testbed/lib/env.py", "-a\n+b\n")
    assert (change.command, change.exit_code) == ("", None)
    assert (grep.call, grep.path) == (4, "/testbed/bin")


def test_a_handover_names_its_tool_call_and_the_frontier_agent_s_step(tmp_path):
    t = resumed_session(tmp_path)

    first, second = (tables := read_tables(t.write())).handovers

    assert [(c.call, c.call_id, c.step) for c in tables.tool_calls] == [(1, first.call_id, 1), (2, second.call_id, 3)]
    assert [(h.caller_step, h.tool_call) for h in (first, second)] == [(1, 1), (3, 2)]


def test_what_a_tool_call_lacks_is_flagged(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.begin("ses_root", at=1_000, done=9_000)
    t.tool("ses_root", "read", state={"input": {}})
    t.tool("ses_root", "bash", state={"input": {"command": "sleep 9"}, "metadata": {"exit": None}})
    t.tool("ses_root", "edit", state={"status": "running", "input": {"filePath": "/testbed/a.py"},
                                      "time": {"start": 8_000}})  # fmt: skip
    t.tool("ses_root", "grep", state={"status": "pending", "time": {}})

    tables = read_tables(t.write())

    read, bash, edit, grep = tables.tool_calls
    assert (read.path, bash.exit_code) == ("", None)
    assert (edit.start_ms, edit.end_ms, grep.start_ms, grep.end_ms) == (8_000, None, None, None)
    flags = tables.activity.log_flags
    assert "1 read, edit, write or apply_patch call without a file path: call 1 (read)" in flags
    assert "1 completed shell call without an exit code: call 2" in flags
    assert "2 tool calls that didn't end: call 3 (edit, running), call 4 (grep, pending)" in flags


def two_handovers(tmp_path) -> MadeFolder:
    """A P0 trial with an explore handover of 19 s and an implement handover of 30 s, whose subagents' requests waited
    in the server's queue for 1.5 s and 0.4 + 0.1 s. Before and between them, the frontier agent's own requests."""
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_a", agent="explore", parent="ses_root", model=QWEN)
    t.session("ses_b", agent="implement", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=500, done=20_100)
    t.task_call("ses_root", "explore", "Find it.", child="ses_a", returned="There.", start=1_000, end=20_000)
    t.begin("ses_root", at=20_200, done=50_100)
    t.task_call("ses_root", "implement", "Fix it.", child="ses_b", returned="Done.", start=20_500, end=50_500)
    t.request("ses_root", prompt=10, cached=0, completion=1, reasoning=0, start=520, queue_ms=9_000.0)
    t.request("ses_a", prompt=20, cached=0, completion=1, reasoning=0, start=1_100, queue_ms=1_500.0, server="qwen")
    t.request("ses_root", prompt=30, cached=0, completion=1, reasoning=0, start=20_220, queue_ms=9_000.0)
    t.request("ses_b", prompt=40, cached=0, completion=1, reasoning=0, start=20_600, queue_ms=400.0, server="qwen")
    t.request("ses_b", prompt=50, cached=0, completion=1, reasoning=0, start=30_000, queue_ms=100.0, server="qwen")
    return t


def test_a_handover_s_wait_is_its_call_s_time_and_net_of_the_subagent_s_time_in_the_queue(tmp_path):
    tables = read_tables(two_handovers(tmp_path).write())

    a, b = tables.handovers
    assert (a.wait_ms, a.relay_requests, a.queue_ms, a.queue_times_missing, a.wait_net_ms) == (
        19_000, 1, 1_500.0, 0, 17_500.0)  # fmt: skip
    assert (b.wait_ms, b.relay_requests, b.queue_ms, b.queue_times_missing, b.wait_net_ms) == (
        30_000, 2, 500.0, 0, 29_500.0)  # fmt: skip
    trial = tables.activity
    assert (trial.wait_ms, trial.wait_queue_ms, trial.wait_net_ms) == (49_000, 2_000.0, 47_000.0)
    assert (trial.frontier_queue_ms, trial.subagent_queue_ms, trial.queue_times_missing) == (18_000.0, 2_000.0, 0)


def test_without_a_queue_time_the_net_wait_is_empty_and_flagged(tmp_path):
    t = two_handovers(tmp_path)
    t.request("ses_b", prompt=60, cached=0, completion=1, reasoning=0, start=40_000, queue_ms=None, server="qwen")

    tables = read_tables(t.write())

    a, b = tables.handovers
    assert a.wait_net_ms == 17_500.0
    assert (b.wait_ms, b.relay_requests, b.queue_ms, b.queue_times_missing, b.wait_net_ms) == (
        30_000, 3, 500.0, 1, None)  # fmt: skip
    trial = tables.activity
    assert (trial.wait_ms, trial.wait_queue_ms, trial.wait_net_ms) == (49_000, 2_000.0, None)
    assert (trial.subagent_queue_ms, trial.queue_times_missing) == (2_000.0, 1)
    assert "1 relay request without vLLM's queue time: n 6 (ses_b)" in trial.log_flags


def test_without_a_relay_record_every_queue_time_is_empty(tmp_path):
    t = two_handovers(tmp_path)
    t.record = False

    tables = read_tables(t.write())

    waits = [(h.wait_ms, h.relay_requests, h.queue_ms, h.queue_times_missing, h.wait_net_ms) for h in tables.handovers]
    assert waits == [(19_000, None, None, None, None), (30_000, None, None, None, None)]
    trial = tables.activity
    assert (trial.wait_ms, trial.wait_queue_ms, trial.wait_net_ms) == (49_000, None, None)
    assert (trial.frontier_queue_ms, trial.subagent_queue_ms, trial.queue_times_missing) == (None, None, None)
    assert tables.trial.row.flags.startswith("no model-link/requests.jsonl")


def test_a_handover_cut_off_by_the_trial_s_end_has_no_wait_and_is_flagged(tmp_path):
    t = two_handovers(tmp_path)
    t.session("ses_c", agent="implement", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=50_600, done=None)
    t.task_call("ses_root", "implement", "Again.", child="ses_c", start=51_000)

    tables = read_tables(t.write())

    last = tables.handovers[2]
    assert (last.wait_ms, last.queue_ms, last.wait_net_ms) == (None, 0.0, None)
    trial = tables.activity
    assert (trial.wait_ms, trial.wait_queue_ms, trial.wait_net_ms) == (None, 2_000.0, None)
    assert "1 handover without a start or an end, so without its wait: handover 3 (running)" in trial.log_flags


def test_handovers_at_the_same_time_count_once_in_the_trial_s_wait_and_are_flagged(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_a", agent="explore", parent="ses_root", model=QWEN)
    t.session("ses_b", agent="explore", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=500, done=20_100)
    t.task_call("ses_root", "explore", "Find it.", child="ses_a", returned="There.", start=1_000, end=11_000)
    t.task_call("ses_root", "explore", "Find that.", child="ses_b", returned="Here.", start=6_000, end=21_000)
    t.request("ses_a", prompt=20, cached=0, completion=1, reasoning=0, start=1_100, queue_ms=500.0, server="qwen")

    tables = read_tables(t.write())

    assert [h.wait_ms for h in tables.handovers] == [10_000, 15_000]
    # The queue times can't be taken off the 20 s: while one subagent queued, the other may have worked.
    assert (tables.activity.wait_ms, tables.activity.wait_net_ms) == (20_000, None)
    assert "1 handover that began while another ran: handover 2" in tables.activity.log_flags


def test_a_compaction_is_a_row_with_the_call_that_wrote_its_summary(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_sub", agent="implement", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=500, done=90_000)
    t.task_call("ses_root", "implement", "Fix it.", child="ses_sub", returned="Done.", start=1_000, end=90_000)
    t.begin("ses_sub", at=1_100, done=10_000, agent="implement")
    t.step("ses_sub", input=250_000, cached=0, output=500, reasoning=0, agent="implement")
    asked = t.compaction_asked("ses_sub", at=10_100, agent="implement")
    t.begin("ses_sub", at=10_200, done=30_000, agent="compaction", parent=asked)
    t.step("ses_sub", input=250_000, cached=100, output=1_900, reasoning=100, agent="compaction", reason="stop")
    asked = t.compaction_asked("ses_root", at=95_000, overflow=True)
    t.begin("ses_root", at=95_100, done=96_000, agent="compaction", error="ContextOverflowError", parent=asked)

    tables = read_tables(t.write())

    first, failed = tables.compactions
    assert (first.trial, first.compaction, first.session, first.agent) == (t.folder.name, 1, "ses_sub", "subagent")
    assert (first.handover, first.step, first.auto, first.overflow) == (1, 3, True, False)
    assert (first.asked_ms, first.start_ms, first.end_ms, first.error) == (10_100, 10_200, 30_000, "")
    assert (first.input, first.cached_input, first.output, first.reasoning, first.total) == (
        250_000, 100, 1_900, 100, 252_100)  # fmt: skip
    assert (failed.agent, failed.handover, failed.step, failed.overflow) == ("frontier", None, 4, True)
    assert (failed.total, failed.error) == (None, "ContextOverflowError")
    assert tables.handovers[0].compactions == 1
    assert (tables.activity.frontier_compactions, tables.activity.subagent_compactions) == (1, 1)
    assert "1 compaction without a summary: compaction 2 (ContextOverflowError)" in tables.activity.log_flags


def test_a_compaction_the_trial_s_end_came_before_is_a_row_without_a_call(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.compaction_asked("ses_root", at=95_000)

    tables = read_tables(t.write())

    [c] = tables.compactions
    assert (c.agent, c.asked_ms, c.step, c.start_ms, c.total) == ("frontier", 95_000, None, None, None)
    assert "1 compaction without a summary: compaction 1" in tables.activity.log_flags


def test_the_saved_diffs_of_a_handover_and_of_the_frontier_agent_s_calls_are_in_their_rows(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_sub", agent="implement", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=500, done=20_000)
    t.task_call("ses_root", "implement", "Fix it.", child="ses_sub", returned="Done.", start=1_000, end=20_000,
                call_id="chatcmpl-tool-01")  # fmt: skip
    t.tool("ses_root", "bash", call_id="chatcmpl-tool-02", state={"input": {"command": "sed -i s/a/b/ x.py"},
                                                                  "metadata": {"exit": 0}})  # fmt: skip
    t.saved_diff("chatcmpl-tool-01", "before", "")
    t.saved_diff("chatcmpl-tool-01", "after", "+a\n")
    t.saved_diff("chatcmpl-tool-02", "before", "+a\n")
    t.saved_diff("chatcmpl-tool-02", "after", "+b\n")

    tables = read_tables(t.write())

    [h] = tables.handovers
    assert (h.diffs_saved, h.diff_before, h.diff_after) == (True, "", "+a\n")  # empty before: nothing changed yet
    assert [(c.diffs_saved, c.diff_before, c.diff_after) for c in tables.tool_calls] == [
        (True, "", "+a\n"), (True, "+a\n", "+b\n")]  # fmt: skip
    assert "diff" not in tables.activity.log_flags


def test_a_missing_saved_diff_is_flagged_where_one_belongs(tmp_path):
    t = MadeFolder(tmp_path, variant="p4")
    t.session("ses_root")
    for role, sid in (("explore", "ses_e"), ("implement", "ses_i"), ("test", "ses_t"), ("implement", "ses_f")):
        t.session(sid, agent=role, parent="ses_root", model=QWEN)
    t.begin("ses_root", at=500, done=20_000)
    t.task_call("ses_root", "explore", "Find it.", child="ses_e", returned="There.", start=600, end=700)
    t.task_call("ses_root", "implement", "Fix it.", child="ses_i", returned="Done.", start=800, end=900)
    t.task_call("ses_root", "test", "Test it.", child="ses_t", returned="Done.", start=1_000, end=1_100, call_id="half")
    t.task_call("ses_root", "implement", "Again.", child=None, error="another handover is running")  # never ran
    t.task_call("ses_root", "implement", "Again.", child="ses_f", error="Subagent failed", start=1_200, end=1_300)
    t.tool("ses_root", "edit", state={"input": {"filePath": "/testbed/a.py"}})
    t.tool("ses_root", "edit", state={"input": {"filePath": "/testbed/a.py"}, "status": "error", "error": "refused"})
    t.tool("ses_root", "bash", state={"input": {"command": "ls"}, "metadata": {"exit": 0}})  # changed nothing
    t.begin("ses_i", at=850, done=880, agent="implement")
    t.tool("ses_i", "edit", agent="implement", state={"input": {"filePath": "/testbed/a.py"}})  # in its handover's
    t.saved_diff("half", "before", "+t\n")

    tables = read_tables(t.write())

    assert [h.diffs_saved for h in tables.handovers] == [None, False, False, None, False]
    assert (tables.handovers[2].diff_before, tables.handovers[2].diff_after) == ("+t\n", None)
    assert [c.diffs_saved for c in tables.tool_calls if c.tool != "task"] == [False, None, None, None]
    flags = tables.activity.log_flags
    assert "3 implement or test handovers without both saved diffs: handover 2, handover 3, handover 5" in flags
    assert "1 edit, write or apply_patch call of the frontier agent's without both saved diffs: call 6 (edit)" in flags


def test_a_call_id_that_is_no_plain_name_reads_no_file(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.begin("ses_root", at=500, done=20_000)
    t.tool("ses_root", "edit", call_id="../../..", state={"input": {"filePath": "/testbed/a.py"}})
    folder = t.write()
    (folder.parent / "before.diff").write_text("outside the trial folder")

    [c] = read_tables(folder).tool_calls

    assert (c.diffs_saved, c.diff_before, c.diff_after) == (False, None, None)


def test_a_trial_s_row_has_its_times_its_handovers_by_role_and_its_calls(tmp_path):
    t = MadeFolder(tmp_path, variant="p4")
    t.session("ses_root")
    for sid, role in (("ses_a", "explore"), ("ses_b", "implement"), ("ses_c", "implement"), ("ses_d", "test")):
        t.session(sid, agent=role, parent="ses_root", model=QWEN)
    t.begin("ses_root", at=1_000, done=90_000)
    t.task_call("ses_root", "explore", "Find it.", child="ses_a", returned="There.", start=2_000, end=3_000)
    t.task_call("ses_root", "implement", "Fix it.", child="ses_b", error="Subagent failed", start=4_000, end=5_000)
    t.task_call("ses_root", "implement", "Again.", child="ses_c", returned="Done.", start=6_000, end=7_000)
    t.task_call("ses_root", "general", "Look.", child=None, error="Unknown agent type", start=7_500, end=7_501)
    t.task_call("ses_root", "test", "Test it.", child="ses_d", start=8_000)
    t.step("ses_root", input=10, cached=0, output=5, reasoning=0)
    t.begin("ses_b", at=4_100, done=4_900, agent="implement")
    t.tool("ses_b", "bash", agent="implement", state={"metadata": {"exit": 0}})
    t.step("ses_b", input=10, cached=0, output=5, reasoning=0, agent="implement")
    t.agent_minutes = 20

    trial = read_tables(t.write()).activity

    # made.AGENT_START is 2026-11-24 12:27:00 UTC.
    assert (trial.agent_start_ms, trial.agent_end_ms, trial.agent_ms) == (
        1_795_523_220_000, 1_795_524_420_000, 1_200_000)  # fmt: skip
    # The `general` call started no subagent, so it is no handover of any role.
    assert (trial.explore_handovers, trial.implement_handovers, trial.test_handovers, trial.other_handovers) == (
        1, 2, 1, 0)  # fmt: skip
    assert (trial.failed_handovers, trial.unfinished_handovers, trial.unstarted_handovers) == (1, 1, 1)
    assert (trial.frontier_steps, trial.subagent_steps) == (1, 1)
    assert (trial.frontier_tool_calls, trial.subagent_tool_calls) == (5, 1)


def test_a_session_s_row_has_its_first_and_last_time(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root", at=900)
    t.begin("ses_root", at=1_000, done=9_000)
    t.begin("ses_root", at=9_100, done=None)

    [session] = read_tables(t.write()).trial.sessions

    assert (session.start_ms, session.end_ms) == (900, 9_100)


def test_a_trial_without_a_database_has_empty_numbers_not_zeros(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.database = t.agent_times = False
    t.request("ses_root", prompt=10, cached=0, completion=1, reasoning=0)

    tables = read_tables(t.write())

    trial, d, a = tables.trial.row, tables.delegation, tables.activity
    assert (trial.sessions, trial.frontier_input, trial.frontier_total, trial.subagent_total) == (None,) * 4
    assert (d.handovers, d.manipulation_check) == (None, None)
    assert (a.agent_start_ms, a.agent_end_ms, a.agent_ms) == (None, None, None)
    assert (a.explore_handovers, a.implement_handovers, a.test_handovers, a.other_handovers) == (None,) * 4
    assert (a.failed_handovers, a.unfinished_handovers, a.unstarted_handovers) == (None,) * 3
    assert (a.frontier_steps, a.subagent_steps) == (None, None)
    assert (a.frontier_tool_calls, a.subagent_tool_calls, a.frontier_compactions) == (None,) * 3
    assert (a.subagent_compactions, a.wait_ms, a.wait_queue_ms, a.wait_net_ms) == (None,) * 4
    assert (a.frontier_queue_ms, a.subagent_queue_ms, a.queue_times_missing) == (None, None, None)
    assert "no agent/opencode/xdg-data/opencode/opencode.db" in trial.flags
    assert "no start or end of the agent in result.json" in a.log_flags
    assert "p0 trial without a handover" not in d.delegation_flags  # nobody knows


def test_a_model_call_missing_from_the_relay_s_record_leaves_the_net_wait_empty(tmp_path):
    # A record cut off halfway: the second handover's call is in opencode.db only, so how long it queued is unknown.
    t = two_handovers(tmp_path)
    t.begin("ses_a", at=1_100, done=2_000, agent="explore")
    t.step("ses_a", input=20, cached=0, output=1, reasoning=0, agent="explore")
    t.begin("ses_b", at=20_600, done=21_000, agent="implement")
    t.step("ses_b", input=77, cached=0, output=1, reasoning=0, agent="implement")
    t.requests = t.requests[:3]

    tables = read_tables(t.write())

    a, b = tables.handovers
    assert (a.relay_requests, a.queue_times_missing, a.wait_net_ms) == (1, 0, 17_500.0)
    assert (b.relay_requests, b.queue_ms, b.queue_times_missing, b.wait_net_ms) == (0, 0.0, 1, None)
    assert (tables.activity.queue_times_missing, tables.activity.wait_net_ms) == (1, None)
    assert "1 model call missing from the relay's record: step 4 (ses_b)" in tables.activity.log_flags


def test_a_rejected_call_is_no_handover_that_ran(tmp_path):
    # The plugin refuses a second handover while one is running: the call ends at once and starts no session.
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_a", agent="explore", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=500, done=20_100)
    t.task_call("ses_root", "explore", "Find it.", child="ses_a", returned="There.", start=1_000, end=11_000)
    t.task_call("ses_root", "explore", "And that.", child=None, error="one at a time", start=2_000, end=2_010)
    t.begin("ses_a", at=1_100, done=10_900, agent="explore")
    t.step("ses_a", input=20, cached=0, output=1, reasoning=0, agent="explore")
    t.request("ses_a", prompt=20, cached=0, completion=1, reasoning=0, start=1_200, queue_ms=500.0, server="qwen")

    tables = read_tables(t.write())

    trial = tables.activity
    assert (trial.wait_ms, trial.wait_net_ms) == (10_000, 9_500.0)
    assert (trial.explore_handovers, trial.failed_handovers, trial.unstarted_handovers) == (1, 0, 1)
    assert "began while another ran" not in trial.log_flags
    assert [(h.started, h.error) for h in tables.handovers] == [(True, ""), (False, "one at a time")]


def test_a_p_trial_whose_only_call_was_rejected_is_flagged_as_without_a_handover(tmp_path):
    t = MadeFolder(tmp_path, variant="p2")
    t.session("ses_root")
    t.task_call("ses_root", "implement", "Fix it.", child=None, error="the brief has no Goal section")

    assert "p2 trial without a handover" in read_tables(t.write()).delegation.delegation_flags


def test_a_task_call_of_a_subagent_is_no_handover_and_flagged(tmp_path):
    t = resumed_session(tmp_path)
    t.begin("ses_sub", at=40_500, done=41_000, agent="test")
    t.task_call("ses_sub", "explore", "Help me.", child=None, error="denied", start=40_600, end=40_601)

    tables = read_tables(t.write())

    assert len(tables.handovers) == 2
    assert "1 `task` call by a subagent: call 3" in tables.activity.log_flags


def test_a_started_handover_without_a_finished_model_call_has_unknown_tokens_and_net_wait(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_a", agent="explore", parent="ses_root", model=QWEN)
    t.session("ses_b", agent="explore", parent="ses_root", model=QWEN)
    t.begin("ses_root", at=500, done=20_100)
    t.task_call("ses_root", "explore", "Find it.", child="ses_a", returned="There.", start=1_000, end=2_000)
    t.task_call("ses_root", "explore", "Find it.", child="ses_b", error="aborted", start=3_000, end=4_000)
    t.begin("ses_b", at=3_100, done=None, agent="explore")  # neither finished nor in the relay's record

    tables = read_tables(t.write())

    assert [(h.steps, h.total, h.wait_ms, h.wait_net_ms) for h in tables.handovers] == [
        (0, None, 1_000, None), (0, None, 1_000, None)]  # fmt: skip
    assert "2 handovers without a finished model call: handover 1, handover 2" in tables.activity.log_flags
    assert tables.activity.wait_net_ms is None


def test_a_handover_whose_calls_all_lack_counts_has_unknown_tokens(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_a", agent="explore", parent="ses_root", model=QWEN)
    t.task_call("ses_root", "explore", "Find it.", child="ses_a", returned="There.", start=0, end=2_000)
    t.begin("ses_a", at=100, done=1_900, agent="explore")
    t.step("ses_a", input=0, cached=0, output=0, reasoning=0, agent="explore")

    [h] = read_tables(t.write()).handovers

    assert (h.steps, h.input, h.total) == (1, None, None)


def test_a_handover_whose_session_is_missing_has_no_counts_at_all(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.task_call("ses_root", "explore", "Find it.", child="ses_gone", returned="There.", start=0, end=2_000)

    [h] = read_tables(t.write()).handovers

    assert (h.steps, h.total, h.tool_calls, h.compactions, h.wait_ms, h.wait_net_ms) == (
        None, None, None, None, 2_000, None)  # fmt: skip


def test_an_ungraded_trial_is_flagged_with_its_error(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.reward = None
    t.error = ("VerifierTimeoutError", "Verifier execution timed out")

    tables = read_tables(t.write())

    assert tables.trial.row.reward is None
    assert "no reward in result.json (VerifierTimeoutError)" in tables.activity.log_flags


def test_a_step_without_a_snapshot_has_unknown_changed_files(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.begin("ses_root", at=1_000, done=2_000)
    t.step("ses_root", input=20, cached=0, output=1, reasoning=0, snapshot="")

    tables = read_tables(t.write())

    assert tables.steps[0].changed_files is None
    assert "1 model call without a snapshot, so without its changed files: step 1" in tables.activity.log_flags


def test_a_step_that_changed_files_by_the_shell_alone_is_flagged_without_saved_diffs(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    for i, call_id in enumerate(("sed", "cat")):
        t.begin("ses_root", at=1_000 + i, done=2_000)
        t.tool("ses_root", "bash", call_id=call_id, state={"input": {"command": call_id}, "metadata": {"exit": 0}})
        t.step("ses_root", input=20 + i, cached=0, output=1, reasoning=0)
        t.patch("ses_root", ["/testbed/a.py"])
    t.begin("ses_root", at=1_100, done=2_000)  # a step that only read
    t.tool("ses_root", "bash", state={"input": {"command": "ls"}, "metadata": {"exit": 0}})
    t.step("ses_root", input=30, cached=0, output=1, reasoning=0)
    t.saved_diff("cat", "before", "")
    t.saved_diff("cat", "after", "+a\n")

    flags = read_tables(t.write()).activity.log_flags

    assert "1 step of the frontier agent's that changed files by the shell alone without saved diffs: step 1" in flags


def test_a_saved_diff_comes_back_byte_for_byte(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    t.tool("ses_root", "edit", call_id="call1", state={"input": {"filePath": "/testbed/a.py"}})
    folder = t.write()
    (folder / "agent/diffs/call1").mkdir(parents=True)
    (folder / "agent/diffs/call1/before.diff").write_bytes(b"")
    (folder / "agent/diffs/call1/after.diff").write_bytes(b"+dos\r\n+old mac\r+latin \xe9\n")

    [c] = read_tables(folder).tool_calls

    assert c.diff_after == "+dos\r\n+old mac\r+latin \\xe9\n"  # a byte that is no UTF-8 as its escape


def test_an_apply_patch_call_names_every_file_it_changed(tmp_path):
    t = MadeFolder(tmp_path)
    t.session("ses_root")
    files = [{"filePath": "/testbed/a.py"}, {"filePath": "/testbed/b.py", "movePath": "/testbed/c.py"}]
    t.tool("ses_root", "apply_patch", state={"input": {"patchText": "*** Begin Patch"}, "metadata": {"files": files}})

    tables = read_tables(t.write())

    assert tables.tool_calls[0].path == "/testbed/a.py\n/testbed/b.py\n/testbed/c.py"
    assert "without a file path" not in tables.activity.log_flags
