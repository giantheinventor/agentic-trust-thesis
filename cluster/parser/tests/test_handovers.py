"""parser/handovers.py: each trial's handovers from opencode.db, and the manipulation check (ticket 11).

Each test builds a trial folder laid out as Harbor and the backend leave it (trial_folder/tests/made.py): the frontier
agent's `task` calls are its handovers, and every other session is a subagent's."""

import pytest

from parser import handovers
from parser.tables import read_tables
from trial_folder import TrialFolder
from trial_folder.tests.made import GLM, QWEN, MadeFolder

BRIEF = "Find where `spack containerize` builds the environment's packages list. Report the files and functions."
RETURN = "The list is built in lib/spack/spack/container/writers.py, `PathContext.specs`, from the environment's roots."


def read(t: MadeFolder) -> tuple[handovers.Delegation, list[handovers.HandoverRow]]:
    tables = read_tables(t.write())
    return tables.delegation, tables.handovers


def test_a_handover_lists_its_child_session_role_model_tokens_brief_and_return(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_sub", agent="explore", parent="ses_root", model=QWEN)
    t.step("ses_root", input=300, cached=0, output=50, reasoning=150)
    t.task_call("ses_root", "explore", BRIEF, child="ses_sub", returned=RETURN, start=5000, end=65000)
    t.begin("ses_sub", at=5100, done=30000, agent="explore")
    t.step("ses_sub", input=900, cached=0, output=80, reasoning=20, agent="explore")
    t.begin("ses_sub", at=30100, done=65000, agent="explore")
    t.step("ses_sub", input=40, cached=900, output=60, reasoning=0, agent="explore")

    _, [h] = read(t)

    assert (h.trial, h.handover, h.caller, h.status) == ("spack__spack-52244__sU9PqNG", 1, "ses_root", "completed")
    assert (h.child_session, h.role, h.child_session_agent) == ("ses_sub", "explore", "explore")
    assert h.model == "qwen/Qwen/Qwen3.6-35B-A3B-FP8"
    assert (h.steps, h.input, h.cached_input, h.output, h.reasoning, h.total) == (2, 940, 900, 140, 20, 2000)
    assert (h.brief, h.return_text, h.error) == (BRIEF, RETURN, "")
    assert (h.brief_chars, h.return_chars) == (len(BRIEF), len(RETURN))
    assert (h.start_ms, h.end_ms) == (5000, 65000)


def p_trial(tmp_path, child_model=QWEN, role: str = "implement", variant: str = "p0") -> MadeFolder:
    """A trial of a P variant, P0 unless given, with two handovers: explore, then the given role, its subagent on the
    given model."""
    t = MadeFolder(tmp_path, variant=variant)
    t.session("ses_root")
    t.session("ses_a", agent="explore", parent="ses_root", model=QWEN)
    t.session("ses_b", agent=role, parent="ses_root", model=child_model)
    t.task_call("ses_root", "explore", BRIEF, child="ses_a", returned=RETURN)
    t.task_call("ses_root", role, "Make `spack containerize` group-aware.", child="ses_b", returned="Done.")
    return t


def test_a_p0_trial_whose_subagents_all_run_on_qwen_passes_the_manipulation_check(tmp_path):
    delegation, rows = read(p_trial(tmp_path))

    assert [r.role for r in rows] == ["explore", "implement"]
    assert (delegation.variant, delegation.root_agent, delegation.handovers) == ("p0", "frontier", 2)
    assert delegation.child_sessions == ("explore on qwen/Qwen/Qwen3.6-35B-A3B-FP8: 1; "
                                         "implement on qwen/Qwen/Qwen3.6-35B-A3B-FP8: 1")  # fmt: skip
    assert delegation.manipulation_check is True
    assert delegation.delegation_flags == ""


def test_a_b_trial_passes_without_child_sessions_and_fails_with_one(tmp_path):
    alone = MadeFolder(tmp_path / "alone", variant="b")
    alone.session("ses_root")
    helped = MadeFolder(tmp_path / "helped", variant="b")
    helped.session("ses_root")
    helped.session("ses_sub", agent="explore", parent="ses_root", model=QWEN)

    (ok, _), (bad, _) = read(alone), read(helped)

    assert (ok.variant, ok.child_sessions, ok.handovers, ok.manipulation_check) == ("b", "", 0, True)
    assert bad.manipulation_check is False
    assert bad.delegation_flags == ("manipulation check: b has a child session: ses_sub "
                                    "(explore on qwen/Qwen/Qwen3.6-35B-A3B-FP8); "
                                    "child session ses_sub (explore) was started by no `task` tool call")  # fmt: skip


def test_a_p0_subagent_on_another_model_than_qwen_fails_the_check(tmp_path):
    delegation, _ = read(p_trial(tmp_path, child_model=GLM))

    assert delegation.manipulation_check is False
    assert delegation.delegation_flags == (
        "manipulation check: child session ses_b (implement) runs on glm/nvidia/GLM-5.3-Flash-NVFP4, "
        "not qwen/Qwen/Qwen3.6-35B-A3B-FP8")  # fmt: skip


def test_a_p0_subagent_in_a_role_p0_has_not_got_fails_the_check(tmp_path):
    delegation, _ = read(p_trial(tmp_path, role="test"))

    assert delegation.manipulation_check is False
    assert delegation.delegation_flags == ("manipulation check: child session ses_b has agent test, not a role of "
                                           "p0 (explore, implement)")  # fmt: skip


@pytest.mark.parametrize("variant", ["p1", "p2", "p3", "p4"])
def test_p1_to_p4_trials_whose_subagents_all_run_on_qwen_pass_the_manipulation_check(tmp_path, variant):
    delegation, _ = read(p_trial(tmp_path, variant=variant))

    assert (delegation.variant, delegation.manipulation_check, delegation.delegation_flags) == (variant, True, "")


def test_a_test_subagent_passes_the_check_in_p4_and_fails_it_in_p3(tmp_path):
    # Only P4's frontier agent may call a test subagent (decisions.md, "Agents and tools"; ticket 16's configs).
    (p4, _) = read(p_trial(tmp_path / "p4", role="test", variant="p4"))
    (p3, _) = read(p_trial(tmp_path / "p3", role="test", variant="p3"))

    assert p4.manipulation_check is True
    assert p3.manipulation_check is False
    assert p3.delegation_flags == ("manipulation check: child session ses_b has agent test, not a role of "
                                   "p3 (explore, implement)")  # fmt: skip


def test_a_root_session_of_another_agent_than_the_frontier_agent_fails_the_check(tmp_path):
    t = MadeFolder(tmp_path, variant="b")
    t.session("ses_root", agent="build")  # OpenCode's own default agent: the config's default_agent didn't apply

    delegation, _ = read(t)

    assert (delegation.root_agent, delegation.manipulation_check) == ("build", False)
    assert delegation.delegation_flags == "manipulation check: root session ses_root has agent build, not frontier"


def test_without_a_known_variant_the_check_is_left_open_and_flagged(tmp_path):
    t = MadeFolder(tmp_path, variant=None)
    t.session("ses_root")

    delegation, _ = read(t)

    assert (delegation.variant, delegation.manipulation_check) == ("", None)
    assert delegation.delegation_flags == "no manipulation check: no variant config in result.json"


def test_a_failed_handover_keeps_its_child_and_error_and_one_cut_off_by_the_trial_s_end_has_no_end(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_a", agent="implement", parent="ses_root", model=QWEN)
    t.session("ses_b", agent="implement", parent="ses_root", model=QWEN)
    failed = "Subagent failed (task_id: ses_a): The operation was aborted."
    t.task_call("ses_root", "implement", "Fix it.", child="ses_a", error=failed, start=10, end=20)
    t.task_call("ses_root", "implement", "Fix it again.", child="ses_b", start=30)  # still running at the end

    delegation, [a, b] = read(t)

    assert (a.status, a.child_session, a.error, a.return_text, a.end_ms) == ("error", "ses_a", failed, "", 20)
    assert (b.status, b.child_session, b.error, b.return_text) == ("running", "ses_b", "", "")
    assert (b.start_ms, b.end_ms) == (30, None)
    assert delegation.delegation_flags == ""


def test_a_call_that_started_no_session_has_no_child(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.task_call("ses_root", "general", "Look around.", child=None,
                error="Unknown agent type: general is not a valid agent type")  # fmt: skip

    delegation, [h] = read(t)

    assert (h.status, h.role) == ("error", "general")
    assert (h.child_session, h.child_session_agent, h.model, h.total) == ("", "", "", 0)
    assert (delegation.handovers, delegation.child_sessions, delegation.manipulation_check) == (1, "", True)


def test_a_child_session_no_call_started_and_a_call_whose_session_is_missing_are_flagged(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_orphan", agent="explore", parent="ses_root", model=QWEN)
    t.task_call("ses_root", "explore", BRIEF, child="ses_gone", returned=RETURN)

    delegation, [h] = read(t)

    assert (h.child_session, h.child_session_agent, h.steps, h.total) == ("ses_gone", "", None, None)  # not 0: unknown
    assert delegation.manipulation_check is True  # the session that is there runs on Qwen in a P0 role
    assert delegation.delegation_flags == (
        "handover 1 (prt0000): its session ses_gone isn't in opencode.db; "
        "child session ses_orphan (explore) was started by no `task` tool call")  # fmt: skip


def test_a_resumed_session_and_a_role_other_than_its_session_s_agent_are_flagged(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_sub", agent="implement", parent="ses_root", model=QWEN)
    t.task_call("ses_root", "implement", "Fix it.", child="ses_sub", returned="Done.")
    t.task_call("ses_root", "explore", "Go on.", child="ses_sub", returned="Done too.")  # task_id: the same session

    delegation, rows = read(t)

    assert [r.child_session for r in rows] == ["ses_sub", "ses_sub"]
    assert delegation.delegation_flags == ("handover 2 (prt0001): role explore, but its session ses_sub has agent "
                                           "implement; handovers 1, 2 share the child session ses_sub (resumed with "
                                           "task_id): each row has the tokens of its own time")  # fmt: skip


def test_a_return_outside_opencodes_envelope_is_kept_whole_and_flagged(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")
    t.session("ses_sub", agent="explore", parent="ses_root", model=QWEN)
    t.task_call("ses_root", "explore", BRIEF, child="ses_sub", returned=RETURN)
    t.parts[-1][2]["state"]["output"] = "no envelope"  # as a plugin's tool.execute.after might leave it

    delegation, [h] = read(t)

    assert (h.return_text, h.return_chars) == ("no envelope", 11)
    assert delegation.delegation_flags == "handover 1 (prt0000): the return isn't in OpenCode's <task> envelope"


def test_a_p_variant_trial_without_a_handover_is_flagged_but_passes_the_check(tmp_path):
    t = MadeFolder(tmp_path, variant="p0")
    t.session("ses_root")

    delegation, rows = read(t)

    assert (rows, delegation.manipulation_check) == ([], True)
    assert delegation.delegation_flags == "p0 trial without a handover"


def test_the_files_each_step_changed_come_by_session_and_time_written(tmp_path):
    # The record covers every tool, the shell included, so it shows edits the frontier agent's edit tools didn't make.
    t = p_trial(tmp_path)
    t.patch("ses_root", ["/testbed/lib/spack/spack/container/writers.py"])
    t.patch("ses_b", ["/testbed/lib/spack/spack/cmd/containerize.py", "/testbed/repro.py"], agent="implement")
    folder = t.write()

    changes = handovers.changed_files(TrialFolder(folder))

    assert [(session, files) for session, _, files in changes] == [
        ("ses_root", ["/testbed/lib/spack/spack/container/writers.py"]),
        ("ses_b", ["/testbed/lib/spack/spack/cmd/containerize.py", "/testbed/repro.py"])]  # fmt: skip
    assert changes[0][1] < changes[1][1]
    assert handovers.changed_files(TrialFolder(tmp_path / "no-trial")) == []
