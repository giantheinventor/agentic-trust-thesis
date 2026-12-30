"""The trial reader (regrade/trial.py): from a trial folder, which saved diffs the grader grades and where the contract
tests are (ticket 31). The folders are hand-made (trial_folder/tests/made.py), with the plugin's lines and diffs of
tests/calls.py."""

from regrade.tests.calls import edit, handover, refused, trial
from regrade.tests.fake_task import TASK
from regrade.trial import TrialPlan, read_trial
from trial_folder import PROTOCOL_LOG, TrialFolder
from trial_folder.tests.made import MadeFolder


def plan_of(t: MadeFolder) -> TrialPlan:
    return read_trial(TrialFolder(t.write()))


def new_file(path: str, text: str) -> bytes:
    """A diff section adding a file, as git writes it."""
    lines = text.splitlines()
    head = f"diff --git a/{path} b/{path}\nnew file mode 100644\nindex 0000000..1234567\n--- /dev/null\n+++ b/{path}\n"
    return (head + f"@@ -0,0 +1,{len(lines)} @@\n" + "".join(f"+{line}\n" for line in lines)).encode()


TEST = new_file("tests/test_x.py", "def test(): assert 1")
CODE1, CODE2, CODE3 = (new_file("pkg/x.py", f"x = {n}") for n in (1, 2, 3))


def test_p3_every_implement_handover_the_contract_and_the_final_code(tmp_path):
    t = trial(tmp_path, "p3")
    refused(t, "call_c0")
    edit(t, "call_e1", b"", TEST, tool="write")
    handover(t, "call_h1", "implement", TEST, TEST + CODE1, met=True)
    handover(t, "call_x1", "explore", None, None)
    handover(t, "call_h2", "implement", TEST + CODE1, TEST + CODE2, ended="failed")
    edit(t, "call_e2", TEST + CODE2, TEST + CODE3)
    edit(t, "call_s1", TEST + CODE3, TEST + CODE3, tool="bash", kept=False)  # a shell call that changed nothing

    plan = plan_of(t)

    assert (plan.task, plan.variant, plan.reward) == (TASK, "p3", 1.0)
    assert [(h.number, h.call_id, h.ended, h.after) for h in plan.implements] == [
        (1, "call_h1", "returned", TEST + CODE1),
        (2, "call_h2", "failed", TEST + CODE2),
    ]
    assert plan.contract is not None
    assert (plan.contract.call_id, plan.contract.source) == ("call_h1", "contract-tests-met")
    assert plan.contract.tests == TEST
    assert [(f.path, f.change) for f in plan.contract.files] == [("tests/test_x.py", "added")]
    assert plan.final == TEST + CODE3
    assert plan.problems == []


def test_a_trial_from_before_ticket_30_takes_the_first_implement_handover_that_started(tmp_path):
    t = trial(tmp_path, "p4")
    handover(t, "call_t1", "test", b"", TEST)
    handover(t, "call_h1", "implement", TEST, TEST + CODE1)  # no contract-tests-met line before it
    handover(t, "call_h2", "implement", TEST + CODE1, TEST + CODE2, ended="running")

    plan = plan_of(t)

    assert plan.contract is not None
    assert (plan.contract.call_id, plan.contract.source, plan.contract.tests) == ("call_h1", "first implement handover",
                                                                                 TEST)  # fmt: skip
    assert [(h.call_id, h.ended) for h in plan.implements] == [("call_h1", "returned"), ("call_h2", "running")]
    assert plan.final == TEST + CODE1  # the running handover's diffs line never came


def test_p0_has_no_contract_even_with_test_files_in_the_diffs(tmp_path):
    t = trial(tmp_path, "p0")
    handover(t, "call_h1", "implement", TEST, TEST + CODE1)

    plan = plan_of(t)

    assert plan.contract is None and not plan.has_contract_tests
    assert [h.call_id for h in plan.implements] == ["call_h1"]


def test_a_lost_before_diff_leaves_no_contract_and_says_so(tmp_path):
    t = trial(tmp_path, "p3")
    handover(t, "call_h1", "implement", None, CODE1, met=True)

    plan = plan_of(t)

    assert plan.contract is None
    assert plan.problems == ["the contract's handover call_h1 has no before.diff: its contract tests are lost"]


def test_a_trial_without_saved_diffs_has_nothing_to_grade(tmp_path):
    t = trial(tmp_path, "p3", diffs_ready=False)
    handover(t, "call_h1", "implement", None, None)

    plan = plan_of(t)

    assert (plan.implements, plan.contract, plan.final) == ([], None, None)
    assert "no saved diffs" in plan.problems[0]


def test_a_line_of_the_plugin_s_log_that_was_cut_off_is_left_out_and_named_in_the_problems(tmp_path):
    t = trial(tmp_path, "p0")
    handover(t, "call_h1", "implement", b"", CODE1)  # with the trial's first two, the log's lines 3 to 5
    folder = t.write()
    with (folder / PROTOCOL_LOG).open("a") as log:
        log.write('{"time": "2026-11-24T12:40:00.000Z", "ev')  # the agent was killed while the plugin wrote line 6

    plan = read_trial(TrialFolder(folder))

    assert [h.call_id for h in plan.implements] == ["call_h1"]
    assert plan.problems == ["1 unreadable line in agent/protocol.jsonl: line 6, left out: what the plugin logged "
                             "there is missing"]  # fmt: skip


def test_a_plugin_log_that_is_there_but_cant_be_read_is_a_problem_of_its_own(tmp_path):
    folder = MadeFolder(tmp_path, variant="p0").write()
    (folder / PROTOCOL_LOG).mkdir()  # a folder in the log's place: there, and nothing to read

    plan = read_trial(TrialFolder(folder))

    assert plan.implements == []
    assert plan.problems[0].startswith("agent/protocol.jsonl can't be read (")
    assert "no saved diffs" in plan.problems[1]
