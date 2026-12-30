"""A scripted stand-in for the model servers, for the protocol plugin's cluster check (check_plugin.py, ticket 17).

It answers OpenCode's chat requests as vLLM 0.34.0 streams them, from a script instead of a model, so the check needs
no GPU and no server job: it runs while other jobs' servers run, with address files of its own (write_addresses), which
the trial's relay reads instead of the share's serve/ folder.

Every request carries the whole conversation so far, and the relay passes on no session header, so each answer comes
from the request's messages alone:
- the frontier agent's requests come to /glm/v1. Its first user message names a scenario ("AT-SCENARIO <name>"), and
  its step is the number of answers it already got. Step n of the scenario is one answer with its tool calls, each
  with the id call_<label>, so the check finds each call's outcome in opencode.db. After the last step, the answer is
  text, and OpenCode ends the run.
- a subagent's requests come to /qwen/v1. Its brief (the newest user message that isn't a re-prompt) holds
  "AT-SUBAGENT {json}": write a file first if "write" names one (its text in "content", or a comment), wait "delay"
  seconds first if given, make each of "calls" ([tool, arguments]), then answer "reply" in text, "wait" seconds later
  if given; or, if "fail" is given, answer its next request after the write with an HTTP 400 error of that text, which
  OpenCode doesn't retry (session/retry.ts), so the task call fails ("Subagent failed", tool/task.ts). In P2-P4, where
  its prompt names the result file (ticket 18), it writes its role's return there before it replies, or an invalid one
  or none, as "result" says; with its write tool, or with "result_by": "shell" through its shell (ticket 34), and with
  "note" as the return's findings or summary, so returns can be told apart. The plugin's re-prompts then play the turns
  in "again", one after the other, each with "calls", "result" and "reply" of its own; a re-prompt "again" has no turn
  for gets an answer with no text and no result file.
A task call's argument "{session:<label>}" becomes the session that the earlier task call <label> started, read from
OpenCode's envelope in that call's result (<task id="ses_…" …>). "{session:root}" becomes the frontier agent's own
session, read from the relay's record of the run (record): the session of its first request, which has no parent. The
relay writes each request's line once the request has ended, so the frontier agent's first request is there by its
second.
"""

import asyncio
import json
import re
import shlex
import uuid
from dataclasses import dataclass
from pathlib import Path

from aiohttp import web

from backend.tests.model_fakes import sse
from backend.tests.relay_prompts import lines, text_of
from bundle.variant_configs import BRIEF_SECTIONS, MISPLACED_PLACES, RESULT_FILE
from trial_folder import SHELL

REPO = "/testbed"
GLM_MODEL = "nvidia/GLM-5.3-Flash-NVFP4"  # the frontier model the trials use (the trial job's -m)
QWEN_MODEL = "Qwen/Qwen3.6-35B-A3B-FP8"
SCENARIO = re.compile(r"AT-SCENARIO (\S+)")
SUBAGENT = re.compile(r"AT-SUBAGENT (\{.*\})", re.DOTALL)
ENVELOPE_ID = re.compile(r'<task id="([^"]+)"')
SESSION_REF = re.compile(r"\{session:(\w+)\}")
DONE = "AT-SCENARIO done"
ROOT = "root"  # "{session:root}": the frontier agent's own session
PAIR = "one-of-two"  # Call.expect of two task calls in one answer: one runs, the other is refused
FAILED = "subagent-failed"  # Call.expect of a task call whose subagent failed (OpenCode's "Subagent failed")

SOURCE = f"{REPO}/at_plugin_check.py"  # not a test file
TEST_FILE = f"{REPO}/test_at_plugin_check.py"  # a test file at the repo's root (test_*.py)
TEST_NAME_OUTSIDE = "/tmp/test_at_plugin_check.py"  # a test file's name, outside the repo
IGNORED_TEST_FILE = f"{REPO}/at_ignored/tests/test_at_plugin_check.py"  # a test file in a folder git ignores (P3)
IGNORE = "mkdir -p .git/info && printf 'at_ignored/\\n' >> .git/info/exclude"  # changes nothing the diffs show
SHELL_TEST_FILE = f"{REPO}/test_at_plugin_shell.py"  # a test file the frontier agent writes through the shell (P4)
CONTRACT_TEST_FILE = f"{REPO}/test_at_plugin_contract.py"  # the test file of the test subagent's with a function (P4)
# A test file that is in the repo before OpenCode starts (check_plugin.py puts it there), and the changes to it that add
# no new test function (contract tests first, ticket 33): the file's whole text after each.
EXISTING_TEST_FILE = f"{REPO}/test_at_plugin_existing.py"
EXISTING_TESTS = "from os import path\n\n\ndef test_existing():\n    assert path\n"
ONE_MORE_TEST = EXISTING_TESTS + "\n\ndef test_appended():\n    assert path\n"  # the same file with a new test function
EDITS_WITHOUT_NEW_TEST = {
    "comment": EXISTING_TESTS + "# def test_comment():\n",
    "assertion": EXISTING_TESTS.replace("assert path", "assert path.sep"),
    "import": EXISTING_TESTS.replace("import path", "import path, sep"),
}
HALF_DONE = f"{REPO}/at_plugin_half.py"  # what the failing subagent writes before it fails
REPROMPTED = f"{REPO}/at_plugin_reprompt.py"  # what a re-prompted subagent tries to write
# Where the first real trials' subagents put their result file by mistake, in the repo: the plugin moves it (ticket 18).
MISPLACED = tuple(f"{REPO}/{place}" for place in MISPLACED_PLACES)
# The plugin's texts (bundle/plugin/returns.js): how a P2-P4 re-prompt starts, the whole of a P0 or P1 one, and what the
# frontier agent gets when the last one brought no usable return (its REPORT_FAILURE; trial_folder's is the log's kind
# of line then, deepening/09).
REPROMPT_START = "Your return can't be used:"
NO_TEXT_MESSAGE = "Your last message had no text. Write your answer to the caller."
REPORT_FAILURE_TEXT = "The subagent did not return a valid report."
# The refusal texts below are the tickets' words, copied, not taken from the plugin: the check holds the plugin's texts
# to them, and taken from the plugin, it would agree with whatever the plugin says (deepening/09).
# The refusals of contract tests first, word for word (ticket 33; protocol.js, contractTestsFirst).
NO_NEW_TEST = ("Refused by the protocol: no new test function has been written in a test file yet, so no implement "
               "subagent can start. This call started no subagent.")  # fmt: skip
NO_TEST_RETURN = ("Refused by the protocol: no test subagent has returned yet, so no implement subagent can start. "
                  "This call started no subagent.")  # fmt: skip
NEITHER = ("Refused by the protocol: no new test function has been written in a test file yet, and no test subagent "
           "has returned yet, so no implement subagent can start. This call started no subagent.")  # fmt: skip
# The refusals of one handover at a time, except explore, word for word (ticket 34; protocol.js, oneAtATime).
ONE_AT_A_TIME = ("Refused by the protocol: another handover is still running. Several explore subagents can work at "
                 "once; any other subagent works alone. This call started no subagent.")  # fmt: skip
SAME_SESSION = ("Refused by the protocol: task_id names a session where a handover is still running. Several explore "
                "subagents can work at once, each in a session of its own. This call started no subagent.")  # fmt: skip
# What a subagent writes to the result file, per role.
RETURNS = {
    "explore": json.dumps({"status": "done", "findings": "a check", "relevant_files": [], "open_problems": []}),
    "implement": json.dumps({"status": "done", "summary": "a check", "files_changed": [], "commands": [],
                             "open_problems": []}),
}  # fmt: skip
NOTED = {"explore": "findings", "implement": "summary"}  # the field of a return that a brief's "note" fills
MISPLACED_RETURN = json.dumps({"status": "done", "summary": "in the repo, by mistake"})
# P4's first test subagent runs pytest twice (ticket 24): with its errors in its output, which its shell rules let
# through, and with its output into a file, which they refuse (bundle/variant_configs.py, REDIRECTION). No such test
# file: pytest imports nothing, loads no conftest and writes nothing into the repo.
NO_TESTS = "at_plugin_no_such_test.py"
TEST_RUN_ERRORS_TO_OUTPUT = f"python -m pytest -q -p no:cacheprovider --noconftest {NO_TESTS} 2>&1"
TEST_RUN_TO_FILE = f"python -m pytest -q -p no:cacheprovider --noconftest {NO_TESTS} > /tmp/at_plugin_pytest.txt"
TEST_RUNS = [[SHELL, {"command": TEST_RUN_ERRORS_TO_OUTPUT, "description": "run the tests"}],
             [SHELL, {"command": TEST_RUN_TO_FILE, "description": "run the tests into a file"}]]  # fmt: skip
INVALID_RETURN = json.dumps({"status": "success", "notes": "an invalid return"})


def return_of(role: str, note: str | None = None) -> str:
    """The return a subagent of the role writes (RETURNS; test's is implement's kind), with a brief's note in explore's
    findings or implement's and test's summary."""
    kind = "explore" if role == "explore" else "implement"
    value = json.loads(RETURNS[kind])
    if note is not None:
        value[NOTED[kind]] = note
    return json.dumps(value)


def shell_return(content: str) -> str:
    """The shell command that writes a return to the result file, at the path the prompts name (ticket 34)."""
    return f"printf %s {shlex.quote(content)} > {RESULT_FILE}"


@dataclass(frozen=True)
class Call:
    """One tool call of a scripted step, and what the check expects of it: "ran", or the plugin rule that refuses it
    (protocol.js: edit-lock, one-handover-at-a-time, resume-own-session, separate-sessions, brief-template,
    contract-tests-first).
    "one-of-two": two task calls of one step, of which one runs and the other is refused for one-handover-at-a-time.
    "subagent-failed": a task call whose subagent failed. diffs: for a shell call, whether the plugin keeps its diffs
    (it changed the repo). says: for a refused call, the refusal's whole text, if the scenario fixes it. For a task call
    that ran (ticket 18): reprompts, how many re-prompts its return takes; refused, how many of its subagent's calls are
    refused during them; moved, how many result files the plugin moves out of the repo; and returns, what the frontier
    agent gets back, if the scenario fixes it."""

    label: str
    tool: str
    args: dict
    expect: str
    diffs: bool | None = None
    says: str | None = None
    reprompts: int = 0
    refused: int = 0
    moved: int = 0
    returns: str | None = None

    @property
    def id(self) -> str:
        return f"call_{self.label}"


def write(label: str, path: str, expect: str, content: str = "# written by the plugin check\n") -> Call:
    return Call(label, "write", {"filePath": path, "content": content}, expect)


def shell(label: str, command: str, *, diffs: bool) -> Call:
    return Call(label, SHELL, {"command": command}, "ran", diffs)


def shell_write(label: str, path: str, content: str) -> Call:
    """A file written through the shell, as one line of the command. content: without quotes, % and backslashes."""
    text = content.replace("\n", "\\n")
    return shell(label, f"printf '{text}' > {path}", diffs=True)


def brief_of(subagent: dict, without: str = "", empty: str = "") -> str:
    """A brief in P2-P4's template that tells the stand-in subagent what to do; without one section, or with one left
    empty. P0 and P1 ask for no form, so it does for them too."""
    text = dict.fromkeys(BRIEF_SECTIONS, "A check of the protocol plugin.")
    text[BRIEF_SECTIONS[-1]] = f"AT-SUBAGENT {json.dumps(subagent)}"
    return "\n\n".join(f"## {s}\n{'' if s == empty else t}" for s, t in text.items() if s != without)


def task(label: str, role: str, expect: str, *, reply: str, task_id: str | None = None, reprompts: int = 0,
         refused: int = 0, moved: int = 0, returns: str | None = None, says: str | None = None, without: str = "",
         empty: str = "", **subagent: object) -> Call:  # fmt: skip
    brief = brief_of({"reply": reply, **subagent}, without, empty)
    args = {"description": f"plugin check {label}", "prompt": brief, "subagent_type": role}
    return Call(label, "task", args | ({"task_id": task_id} if task_id else {}), expect, says=says,
                reprompts=reprompts, refused=refused, moved=moved, returns=returns)  # fmt: skip


def one_of_two(roles: tuple[str, str], labels: tuple[str, str], task_id: str | None = None) -> tuple[Call, Call]:
    """Two task calls of these roles in one answer, of which one runs and the other is refused, in its words (ticket
    34): for one handover at a time, or with task_id both, for a session where a handover is still running. Whichever
    runs waits 2 s before its subagent's first answer, so it still runs when the other is let through or refused."""
    says = SAME_SESSION if task_id else ONE_AT_A_TIME
    (a, b), (first, second) = roles, labels
    return (task(first, a, PAIR, reply=f"{a} beside {b}", task_id=task_id, says=says, delay=2),
            task(second, b, PAIR, reply=f"{b} beside {a}", task_id=task_id, says=says, delay=2))  # fmt: skip


def explores_at_once(labels: tuple[str, str]) -> tuple[Call, Call]:
    """Two explore handovers in one answer that both run (ticket 34), each with a return of its own: the first writes
    its return at once and replies 4 s later; the second, 1 s in, writes its own and replies. With one result file for
    both, the first would get the second's return."""
    first, second = labels
    return (task(first, "explore", "ran", reply=f"explored as {first}", note=f"found by {first}", wait=4),
            task(second, "explore", "ran", reply=f"explored as {second}", note=f"found by {second}",
                 delay=1))  # fmt: skip


def expected_outcomes(step: tuple[Call, ...]) -> list[str]:
    """What each call of a step should come to: its expect; of a pair (PAIR), "ran" for the first and the refusal for
    the second, as when the first of the answer comes first."""
    return [("ran" if i == 0 else "one-handover-at-a-time") if c.expect == PAIR else c.expect
            for i, c in enumerate(step)]  # fmt: skip


def at_once(step: tuple[Call, ...]) -> bool:
    """Whether the step is task calls that all run at once: explore handovers (explores_at_once)."""
    return len(step) > 1 and all(c.args.get("subagent_type") == "explore" and c.expect == "ran" for c in step)


def too_early(label: str, says: str) -> tuple[Call]:
    """The step of an implement handover that contract tests first refuses, and what it says."""
    return (task(label, "implement", "contract-tests-first", reply="x", says=says),)


def refused_after_each_edit(says: str) -> tuple[tuple[Call], ...]:
    """Each change to the existing test file that adds no new test function, through the shell, and a refused implement
    handover after it."""
    pairs = [((shell_write(name, EXISTING_TEST_FILE, text),), too_early(f"c-{name}", says))
             for name, text in EDITS_WITHOUT_NEW_TEST.items()]  # fmt: skip
    return tuple(step for pair in pairs for step in pair)


# P0-P2: the lock holds through an explore return and lifts at the first implement return. Of two task calls in one
# answer, two explore handovers both run, each with its own return; explore with implement, either way round, and
# implement with implement run one and refuse the other, and so do two explore calls that resume the same session
# (ticket 34). A resume runs, in the same role and in another, but not into the frontier agent's own session; an
# implement subagent writes a file and fails, and its handover keeps both diffs (ticket 19).
LOCK = (
    (write("w1", SOURCE, "edit-lock"),
     Call("e1", "edit", {"filePath": SOURCE, "oldString": "a", "newString": "b"}, "edit-lock")),
    (task("t1", "explore", "ran", reply="explored"),),
    (write("w2", SOURCE, "edit-lock"),),
    (task("t2", "implement", PAIR, reply="implemented", write=f"{REPO}/at_plugin_impl.py", delay=3,
          says=ONE_AT_A_TIME),
     task("t3", "explore", PAIR, reply="explored again", says=ONE_AT_A_TIME)),
    explores_at_once(("x1", "x2")),
    one_of_two(("explore", "implement"), ("x3", "x4")),
    one_of_two(("implement", "implement"), ("x5", "x6")),
    one_of_two(("explore", "explore"), ("x7", "x8"), task_id="{session:t1}"),
    (task("t4", "explore", "ran", reply="resumed", task_id="{session:t1}"),),
    (task("t5", "implement", "ran", reply="implemented in explore's session", task_id="{session:t1}"),),
    (task("t6", "implement", "resume-own-session", reply="x", task_id=f"{{session:{ROOT}}}"),),
    (task("t7", "implement", FAILED, reply="x", write=HALF_DONE, fail="AT-SUBAGENT failing on purpose"),),
    (write("w3", SOURCE, "ran"),),
)  # fmt: skip
# P0, P1 (ticket 18): an empty return is re-prompted, and the re-prompt's answer is the return; one that stays empty is
# a report failure after three; a session that was re-prompted has its tools back when it is resumed.
EMPTY_RETURNS = (
    (task("r1", "explore", "ran", reply="", again=[{"reply": "found after all"}], reprompts=1,
          returns="found after all"),),
    (task("r2", "implement", "ran", reply="", reprompts=3, returns=REPORT_FAILURE_TEXT),),
    (task("r3", "explore", "ran", reply="resumed", task_id="{session:r1}", calls=[["glob", {"pattern": "*.md"}]],
          returns="resumed"),),
)  # fmt: skip
# P2 (ticket 18): a brief without a section, and one with a section left empty, are rejected. An invalid result file is
# re-prompted, during which the subagent can write nothing but the result file and has no shell; one that stays missing
# or invalid is a report failure after three, with the subagent's last text; a session that was re-prompted can work
# again when it is resumed. A result file put into the repo is moved out of it: one with the repo's folder in front of
# the path, and none in its place, so the subagent is re-prompted; and one at the repo's root, beside the right one. An
# implement subagent that writes its return through its shell, to the path its prompt names, gets it back (ticket 34).
RESULT_FILES = (
    (task("b1", "explore", "brief-template", reply="x", without="Constraints"),),
    (task("b2", "implement", "brief-template", reply="x", empty="Relevant files"),),
    (task("r1", "implement", "ran", reply="implemented", result="invalid", reprompts=1, refused=2,
          returns=RETURNS["implement"],
          again=[{"calls": [["write", {"filePath": REPROMPTED, "content": "x = 1\n"}],
                            [SHELL, {"command": f"touch {REPROMPTED}", "description": "touch"}],
                            ["read", {"filePath": RESULT_FILE}]], "reply": "corrected"}]),),
    (task("r2", "explore", "ran", result="none", reply="I found it.", reprompts=3,
          again=[{"result": "invalid", "reply": "Is this right?"}, {"result": "none", "reply": "I give up."}],
          returns=f"{REPORT_FAILURE_TEXT}\n\nIts last text:\n\nI give up."),),
    (task("r3", "implement", "ran", reply="resumed", task_id="{session:r1}", write=f"{REPO}/at_plugin_resumed.py",
          returns=RETURNS["implement"]),),
    (task("r4", "implement", "ran", reply="implemented", write=MISPLACED[0], content=MISPLACED_RETURN,
          result="none", reprompts=1, moved=1, again=[{"reply": "written again"}], returns=RETURNS["implement"]),),
    (task("r5", "implement", "ran", reply="implemented", write=MISPLACED[1], content=MISPLACED_RETURN, moved=1,
          returns=RETURNS["implement"]),),
    (task("r6", "implement", "ran", reply="implemented", result_by="shell", note="through the shell",
          returns=return_of("implement", "through the shell")),),
)  # fmt: skip
# P3: an implement handover is refused while no new test function is there (contract tests first, tickets 30 and 33):
# before any test file, with a new one that has none, and after each change to an existing one that adds none. The
# repo's test files stay open during the lock, a test file's name outside the repo doesn't. A contract test in a folder
# git ignores is in the first implement handover's before.diff too (ticket 28), and counts; so does one added to the
# existing file through the shell. Two explore handovers run at once; once the contract tests are there, an implement
# and an explore call in one answer: while the plugin's contract check waits for git, the explore one may get through,
# and then the implement one is refused (ticket 34).
P3 = (
    too_early("c1", NO_NEW_TEST),
    explores_at_once(("x1", "x2")),
    (write("w1", TEST_FILE, "ran"), write("w2", SOURCE, "edit-lock"), write("w3", TEST_NAME_OUTSIDE, "edit-lock")),
    *refused_after_each_edit(NO_NEW_TEST),
    (shell("s1", IGNORE, diffs=False),),
    (write("w5", IGNORED_TEST_FILE, "ran", "def test_ignored():\n    pass\n"),),
    (shell_write("s2", EXISTING_TEST_FILE, ONE_MORE_TEST),),
    one_of_two(("implement", "explore"), ("x3", "x4")),
    (task("t1", "implement", "ran", reply="implemented"),),
    (write("w4", SOURCE, "ran"),),
)
# P4: an implement handover is refused while no new test function is there, as in P3, and as long as no test handover
# has returned, also with a function the frontier agent wrote through the shell (tickets 30 and 33). With that file gone
# again, and a test subagent back without a function, only the function is missing; the test subagent's, in a new file,
# and one the frontier agent adds to the existing file through the shell, meet the rule. No exemption; test returns
# don't lift the lock; test and implement never share a session, either way round. The first test subagent runs
# pytest with its errors in its output, and is refused a run into a file (ticket 24). The test subagent's contract test
# is in the implement handover's before.diff; two approval rounds (ticket 19). Two explore handovers run at once; test
# with explore, either way round, with implement and with test runs one and refuses the other (ticket 34).
P4 = (
    too_early("c1", NEITHER),
    explores_at_once(("x1", "x2")),
    (write("w1", TEST_FILE, "edit-lock"),),
    *refused_after_each_edit(NEITHER),
    (shell_write("s1", SHELL_TEST_FILE, "def test_shell():\n    pass\n"),),
    too_early("c2", NO_TEST_RETURN),
    (shell("s2", f"rm {SHELL_TEST_FILE}", diffs=True),),
    (task("t1", "test", "ran", reply="tests written", write=TEST_FILE, calls=TEST_RUNS),),
    (task("t2", "implement", "separate-sessions", reply="x", task_id="{session:t1}"),),
    too_early("c3", NO_NEW_TEST),
    (task("t3", "test", "ran", reply="tests revised", task_id="{session:t1}", write=CONTRACT_TEST_FILE,
          content="def test_contract():\n    pass\n"),),
    (shell_write("s3", EXISTING_TEST_FILE, ONE_MORE_TEST),),
    (write("w2", SOURCE, "edit-lock"),),
    (task("t4", "implement", "ran", reply="implemented"),),
    (task("t5", "test", "separate-sessions", reply="x", task_id="{session:t4}"),),
    one_of_two(("test", "explore"), ("y1", "y2")),
    one_of_two(("explore", "test"), ("y3", "y4")),
    one_of_two(("test", "implement"), ("y5", "y6")),
    one_of_two(("test", "test"), ("y7", "y8")),
    (write("w3", SOURCE, "ran"),),
)  # fmt: skip
# B: no lock. Its diffs as in the P variants: around its write, and around a shell call only if it changed the repo.
B = (
    (write("w1", SOURCE, "ran"),),
    (shell("s1", f"printf 'x = 1\\n' > {REPO}/at_plugin_shell.py", diffs=True),),
    (shell("s2", "ls", diffs=False),),
)
SCENARIOS: dict[str, tuple[tuple[Call, ...], ...]] = {"lock": LOCK + EMPTY_RETURNS, "p2": LOCK + RESULT_FILES,
                                                     "p3": P3, "p4": P4, "b": B}  # fmt: skip
# The new test functions that meet contract tests first in P3's and P4's scenario, per file, as the plugin logs them.
NEW_TEST_FUNCTIONS = {
    "p3": {"at_ignored/tests/test_at_plugin_check.py": ["test_ignored"],
           "test_at_plugin_existing.py": ["test_appended"]},
    "p4": {"test_at_plugin_contract.py": ["test_contract"], "test_at_plugin_existing.py": ["test_appended"]},
}  # fmt: skip
# Which scenario each variant's run plays.
SCENARIO_OF = {"b": "b", "p0": "lock", "p1": "lock", "p2": "p2", "p3": "p3", "p4": "p4"}


def message(variant: str) -> str:
    """What the check's `opencode run` sends as the task."""
    return f"AT-SCENARIO {SCENARIO_OF[variant]}: a check of the protocol plugin, played by a scripted model."




def sessions_started(messages: list[dict]) -> dict[str, str]:
    """Each earlier task call's session, by its label: from OpenCode's envelope in the call's result."""
    found = {}
    for m in messages:
        call = m.get("tool_call_id") or ""
        if m.get("role") == "tool" and call.startswith("call_") and (hit := ENVELOPE_ID.search(text_of(m))):
            found[call.removeprefix("call_")] = hit[1]
    return found


def with_sessions(args: dict, sessions: dict[str, str]) -> dict:
    """The call's arguments with each "{session:<label>}" replaced by that session."""
    return {k: SESSION_REF.sub(lambda m: sessions.get(m[1], f"no-session-{m[1]}"), v) if isinstance(v, str) else v
            for k, v in args.items()}  # fmt: skip


def root_session(record: Path | None) -> str | None:
    """The frontier agent's session in the relay's record: that of the first chat request without a parent."""
    entries = [r for r in lines(record) if r.get("session") and not r.get("parent_session")] if record else []
    return min(entries, key=lambda r: r.get("n") or 0)["session"] if entries else None


def frontier_answer(messages: list[dict], root: str | None = None) -> tuple[str, list[tuple[str, str, dict]]]:
    """The frontier agent's next answer: (text, tool calls as (id, tool, arguments)). root: its own session."""
    first = next((text_of(m) for m in messages if m.get("role") == "user"), "")
    scenario = SCENARIOS.get(hit[1].rstrip(":")) if (hit := SCENARIO.search(first)) else None
    step = sum(m.get("role") == "assistant" for m in messages)
    if scenario is None or step >= len(scenario):
        return (DONE if scenario is not None else "AT-SCENARIO unknown: nothing to play"), []
    sessions = sessions_started(messages) | ({ROOT: root} if root else {})
    return "", [(c.id, c.tool, with_sessions(c.args, sessions)) for c in scenario[step]]


def spec_of(brief: str) -> dict | None:
    """What a brief tells the stand-in subagent to do (its "AT-SUBAGENT {json}"); None if it says nothing."""
    hit = SUBAGENT.search(brief)
    return json.loads(hit[1]) if hit else None


def is_reprompt(text: str) -> bool:
    return text.startswith(REPROMPT_START) or text == NO_TEXT_MESSAGE


def subagent_turn(messages: list[dict]) -> tuple[dict, int, int]:
    """What a subagent's brief tells it to do, which turn of the handover this is (0 the brief's own, n that of its nth
    re-prompt), and how many answers it gave in the turn."""
    users = [i for i, m in enumerate(messages) if m.get("role") == "user"]
    turn = 0
    while turn < len(users) and is_reprompt(text_of(messages[users[-1 - turn]])):
        turn += 1
    brief = text_of(messages[users[-1 - turn]]) if turn < len(users) else ""
    step = sum(m.get("role") == "assistant" for m in messages[users[-1] + 1 :]) if users else 0
    return spec_of(brief) or {"reply": "AT-SUBAGENT missing: nothing to do"}, turn, step


def result_file_role(messages: list[dict]) -> str | None:
    """Whose kind of return (RETURNS) the subagent's prompt asks for in the result file in P2-P4: explore's, or that of
    implement, which is test's too; None if it asks for none."""
    system = "".join(text_of(m) for m in messages if m.get("role") == "system")
    if RESULT_FILE not in system:
        return None
    return "explore" if '"findings"' in system else "implement"


def turn_calls(messages: list[dict], spec: dict, turn: int) -> tuple[list[tuple[str, dict]], str]:
    """A turn's tool calls, one per answer, and the text it ends with."""
    again = spec.get("again") or []
    plan: dict = spec if turn == 0 else again[turn - 1] if turn <= len(again) else {"result": "none"}
    calls = [(str(tool), dict(args)) for tool, args in plan.get("calls") or []]
    if turn == 0 and spec.get("write"):
        content = spec.get("content", "# written by a scripted subagent\n")
        calls.insert(0, ("write", {"filePath": spec["write"], "content": content}))
    result, role = plan.get("result", "valid"), result_file_role(messages)
    if role and result != "none":
        content = return_of(role, plan.get("note", spec.get("note"))) if result == "valid" else INVALID_RETURN
        if plan.get("result_by") == "shell":
            calls.append((SHELL, {"command": shell_return(content), "description": "write the return"}))
        else:
            calls.append(("write", {"filePath": RESULT_FILE, "content": content}))
    return calls, str(plan.get("reply", ""))


def subagent_answer(messages: list[dict]) -> tuple[str, list[tuple[str, str, dict]], float]:
    """A subagent's next answer: (text, tool calls, seconds to wait first)."""
    spec, turn, step = subagent_turn(messages)
    delay = float(spec.get("delay", 0)) if turn == step == 0 else 0.0
    calls, reply = turn_calls(messages, spec, turn)
    if step < len(calls):
        tool, args = calls[step]
        return "", [(f"call_sub_{uuid.uuid4().hex[:12]}", tool, args)], delay
    return reply, [], delay + (float(spec.get("wait", 0)) if turn == 0 else 0.0)


def subagent_error(messages: list[dict]) -> str | None:
    """The error a subagent's request gets instead of an answer: its brief's "fail", once its write (if any) is done."""
    spec, turn, step = subagent_turn(messages)
    if turn or not spec.get("fail") or step < (1 if spec.get("write") else 0):
        return None
    return str(spec["fail"])


def stream(model: str, text: str, calls: list[tuple[str, str, dict]]) -> list[bytes]:
    """The answer as vLLM 0.34.0 streams it: the text, or a word of reasoning if it has neither text nor tool calls,
    each tool call (its name, then its arguments), the finish reason, the token counts, [DONE]."""
    answer = f"chatcmpl-{uuid.uuid4().hex[:16]}"

    def chunk(delta: dict, finish: str | None = None) -> bytes:
        choice = {"index": 0, "delta": delta, "logprobs": None, "finish_reason": finish}
        return sse({"id": answer, "object": "chat.completion.chunk", "model": model, "choices": [choice]})

    pieces = [chunk({"role": "assistant", "content": ""})]
    if text:
        pieces.append(chunk({"content": text}))
    elif not calls:
        pieces.append(chunk({"reasoning": "Hm."}))
    for i, (call, name, args) in enumerate(calls):
        head = {"index": i, "id": call, "type": "function", "function": {"name": name, "arguments": ""}}
        pieces.append(chunk({"tool_calls": [head]}))
        pieces.append(chunk({"tool_calls": [{"index": i, "function": {"arguments": json.dumps(args)}}]}))
    pieces.append(chunk({"content": ""}, "tool_calls" if calls else "stop"))
    usage = {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110, "prompt_tokens_details": None}
    pieces.append(sse({"id": answer, "object": "chat.completion.chunk", "model": model, "choices": [],
                       "usage": usage}))  # fmt: skip
    return [*pieces, sse("[DONE]")]


class ScriptedModel:
    """The stand-in server on 127.0.0.1, for both /glm/v1 and /qwen/v1. It keeps every request it got."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.record: Path | None = None  # the relay's record of the run under way: where its root session is
        self.url = ""
        self._runner: web.AppRunner | None = None

    async def _chat(self, request: web.Request) -> web.StreamResponse:
        server = request.match_info["server"]
        body = await request.json()
        messages = body.get("messages") or []
        self.requests.append({"server": server, "messages": len(messages)})
        if server == "qwen" and (error := subagent_error(messages)) is not None:
            return web.json_response({"error": {"message": error, "type": "BadRequestError", "code": 400}}, status=400)
        if server == "glm":
            (text, calls), delay = frontier_answer(messages, root_session(self.record)), 0.0
        else:
            text, calls, delay = subagent_answer(messages)
        await asyncio.sleep(delay)
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8"})
        await response.prepare(request)
        for piece in stream(body.get("model") or "", text, calls):
            await response.write(piece)
        await response.write_eof()
        return response

    async def _models(self, request: web.Request) -> web.Response:
        model = GLM_MODEL if request.match_info["server"] == "glm" else QWEN_MODEL
        return web.json_response({"object": "list", "data": [{"id": model, "object": "model"}]})

    async def start(self) -> None:
        app = web.Application(client_max_size=64 * 2**20)
        app.router.add_post("/{server:glm|qwen}/v1/chat/completions", self._chat)
        app.router.add_get("/{server:glm|qwen}/v1/models", self._models)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.url = f"http://127.0.0.1:{self._runner.addresses[0][1]}"

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()

    def write_addresses(self, folder: Path, job: str) -> None:
        """Address files as serve/serve.sh writes them, naming this server: the relay reads them from folder."""
        folder.mkdir(parents=True, exist_ok=True)
        for server, model in (("glm", GLM_MODEL), ("qwen", QWEN_MODEL)):
            lines = [f"JOB={job}", "NODE=127.0.0.1", f"URL={self.url}/{server}/v1", f"MODEL={model}",
                     "SMOKE_TEST=scripted"]  # fmt: skip
            (folder / f"{server}.address").write_text("\n".join(lines) + "\n")
