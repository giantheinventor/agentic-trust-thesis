"""The plugin check's reading of a trial (check_plugin.py, tickets 17, 18, 19, 30, 33 and 34), on hand-made trial
folders (trial_folder/tests/made.py) read through the trial-folder module, as the check reads its runs (deepening/05): a
trial that played its scenario as the plugin should passes every check; one thing wrong fails the check that names it.
Each test changes the folder in the making, before it is written and read.
"""

import json
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from backend.tests import checks
from backend.tests.check_plugin import (DENIED_BY_OPENCODE, REFUSED_BY_PLUGIN, ROLE_LIST, check_approval_rounds,
                                        check_calls, check_contract_tests_first, check_contract_tests_saved,
                                        check_diffs, check_explores_at_once, check_failed_handovers,
                                        check_no_result_file_in_the_repo, check_output_cap, check_own_result_files,
                                        check_plugin_loaded, check_refusals_logged, check_reprompts, check_resumes,
                                        check_result_file_shown, check_returns, check_subagent_edits,
                                        check_subagent_sessions, check_test_shell, check_tool_list,
                                        check_tool_lists_alike, neutral_description, own_result_file, prompt_text,
                                        root_session, sha256)  # fmt: skip
from backend.tests.scripted_model import (DONE, FAILED, INVALID_RETURN, NEW_TEST_FUNCTIONS, NO_TEXT_MESSAGE, REPO,
                                          REPORT_FAILURE_TEXT, REPROMPT_START, RETURNS, SCENARIO_OF, SCENARIOS,
                                          SESSION_REF, TEST_RUN_TO_FILE, TEST_RUN_ERRORS_TO_OUTPUT, Call, at_once,
                                          expected_outcomes, return_of, shell_return, spec_of)  # fmt: skip
from bundle.variant_configs import OUTPUT, RESULT_FILE, RETURN_SCHEMAS, ROLES, STRUCTURED, TEST_FILES, plugin_options
from parser.diffs import DIFF_ROLES
from tasks.testfiles import is_test_file
from trial_folder import PIECES, PROMPTS, SHELL, TrialFolder
from trial_folder.tests.made import QWEN, MadeFolder

BUNDLE = Path(__file__).resolve().parents[2] / "bundle"
NEUTRAL = neutral_description(BUNDLE)
ROOT = "ses_root"
SHELL_WRITES, SHELL_REMOVES = re.compile(r"> (/\S+)$"), re.compile(r"rm (/\S+)$")  # the file a shell command names
# P4's scenario as the plugin logs its rounds: t1's tests sent back by t3 (t2 was refused), t3's approved by t4.
P4_ROUNDS = [[1, "call_t1", "sent-back", "call_t3"], [2, "call_t3", "approved", "call_t4"]]


def tools_sent(variant: str, description: str | None = None) -> list[dict]:
    """The frontier agent's tool list as the relay stores it: the neutral description with OpenCode's role list."""
    roles = "\n".join(f"- {r}: what {r} does" for r in sorted(ROLES[variant]))
    task = description or f"{NEUTRAL}\n{ROLE_LIST}\n{roles}"
    names = ["bash", "read", "edit", "write"] + (["task"] if ROLES[variant] else [])
    empty = {"type": "object", "properties": {}}
    return [{"type": "function", "function": {"name": n, "description": task if n == "task" else f"the {n} tool",
                                              "parameters": empty}} for n in names]  # fmt: skip


def loaded_fields(variant: str) -> dict:
    """What the plugin's loaded line says besides its event: the variant's options."""
    options = plugin_options(variant)
    return {"edit_lock": options["edit_lock"], "lock_exempt": options.get("lock_exempt", []),
            "separate_sessions": options.get("separate_sessions", []), "test_files": options["test_files"],
            "tests_first": options.get("tests_first", False), "tests_from": options.get("tests_from", []),
            "brief_sections": options.get("brief_sections", []), "result_file": options.get("result_file", ""),
            "return_schemas": {r: sha256(prompt_text(BUNDLE, RETURN_SCHEMAS[r]))
                               for r in options.get("return_schemas", {})},
            "problems": [], "task_description_sha256": sha256(NEUTRAL if ROLES[variant] else "")}  # fmt: skip


def relative(path: str) -> str:
    return posixpath.relpath(path, REPO)


def lines(values: list[dict]) -> str:
    """JSON lines, as the relay's prompt store writes them."""
    return "".join(json.dumps(v) + "\n" for v in values)


def stored(trial: MadeFolder, file: Path) -> list[dict]:
    """A file of the relay's prompt store in the making (PROMPTS or PIECES), its lines to change."""
    return [json.loads(line) for line in str(trial.files[file]).splitlines()]


REQUEST_PARAMS = {"max_tokens": OUTPUT, "stream": True}  # what OpenCode sends besides the messages and tools


@dataclass
class Turn:
    """A subagent's turn (its brief's, or a re-prompt's) as the relay stores the request that carries its last answer:
    its session, its user message, whether it offered tools, and the calls the turn made, each (call id, tool, args) as
    the model wrote them."""

    session: str
    message: str
    tools: bool
    calls: list[tuple[str, str, dict]] = field(default_factory=list)


class Subagents:
    """What the subagents' sessions hold in a trial that plays as the plugin should: each handover's turns (the brief's
    own, then one per re-prompt) as OpenCode stores their messages and tool calls, the plugin's log lines and saved
    returns, and the relay's requests, one per turn."""

    def __init__(self, trial: MadeFolder, variant: str):
        self.trial, self.structured = trial, variant in STRUCTURED
        self.turns: list[Turn] = []  # the last is the one under way, whose calls tool() adds

    def turn(self, child: str, text: str, tools: bool) -> None:
        self.turns.append(Turn(child, text, tools))

    def tool(self, child: str, role: str, tool: str, args: dict, clock: int, refused: bool = False,
             handover: str = "") -> None:  # fmt: skip
        """A call of the subagent's in its session. One naming the result file the plugin renamed (ticket 34), and
        OpenCode stores it renamed; the model is shown the path it wrote (ticket 24). OpenCode's own rules refuse the
        test run into a file (bundle/variant_configs.py, REDIRECTION)."""
        call = f"call_sub_{len(self.trial.parts)}"
        stored = args
        if self.structured and tool in ("read", "write", "edit") and args.get("filePath") == RESULT_FILE:
            self.trial.log("result-file-call", session=child, callID=call, tool=tool, handover=handover,
                           asked=RESULT_FILE, file=own_result_file(handover))  # fmt: skip
            stored = args | {"filePath": own_result_file(handover)}
        state: dict = {"input": stored, "time": {"start": clock + 1, "end": clock + 2}}
        if refused:
            message = f"{REFUSED_BY_PLUGIN} you can only write your return now."
            state |= {"status": "error", "error": f"Error: {message}"}
            self.trial.log("refused", rule="re-prompt-result-file-only", callID=call, message=message)
        elif tool == SHELL and args.get("command") == TEST_RUN_TO_FILE:
            state |= {"status": "error", "error": f"{DENIED_BY_OPENCODE} Here are some of the relevant rules []"}
        self.turns[-1].calls.append((call, tool, args))
        self.trial.tool(child, tool, agent=role, state=state, call_id=call)

    def asked(self, child: str, role: str, text: str, clock: int) -> str:
        """A user message in the subagent's session, a brief or a re-prompt, and the answer to it begun; its id."""
        message = self.trial.begin(child, clock, None, agent=role, role="user")
        self.trial.text(child, text, agent=role)
        self.trial.begin(child, clock, clock, agent=role, parent=message)
        return message

    def reprompts(self, call: Call, child: str, role: str, clock: int) -> str:
        """The handover's re-prompts; what the frontier agent gets back."""
        spec = spec_of(call.args["prompt"]) or {}
        line = {"callID": call.id, "role": role, "child_session": child}
        turns = [spec, *(spec.get("again") or [])]
        turns += [{"result": "none"}] * (4 - len(turns))
        texts: list[str] = []
        error = ""
        for n, turn in enumerate(turns):
            if n:
                message = f"{REPROMPT_START} {error}" if self.structured else NO_TEXT_MESSAGE
                asked = self.asked(child, role, message, clock)
                self.turn(child, message, self.structured)
                for tool, args in turn.get("calls") or []:
                    self.tool(child, role, tool, args, clock, refused=tool != "read", handover=call.id)
                self.trial.log("re-prompt-started", number=n, message=message, **line)
                self.trial.log("re-prompt-ended", number=n, message_id=asked, ms=5, error=None, **line)
            else:
                self.turn(child, call.args["prompt"], True)
                for tool, args in turn.get("calls") or []:
                    self.tool(child, role, tool, args, clock, handover=call.id)
            texts += [turn["reply"]] if turn.get("reply") else []
            result = turn.get("result", "valid")
            if self.structured and result != "none":
                note = turn.get("note", spec.get("note"))
                content = INVALID_RETURN if result == "invalid" else return_of(role, note)
                if turn.get("result_by") == "shell":
                    self.tool(child, role, SHELL, {"command": shell_return(content)}, clock)
                else:
                    self.tool(child, role, "write", {"filePath": RESULT_FILE, "content": content}, clock,
                              handover=call.id)  # fmt: skip
            usable = result == "valid" if self.structured else bool(turn.get("reply"))
            if usable:
                self.trial.log("return-usable", reprompts=n, **line)
                if self.structured:
                    self.trial.saved_return(call.id, "result.json", content)
                return content if self.structured else turn["reply"]
            error = f"what is wrong after {n} re-prompts"
            self.trial.log("unusable-return", reprompts=n, problem="x", error=error, **line)
        self.trial.log("report-failure", reprompts=3, **line)
        return REPORT_FAILURE_TEXT + (f"\n\nIts last text:\n\n{texts[-1]}" if texts else "")

    def prompt_store(self) -> tuple[list[dict], list[dict]]:
        """The relay's prompts and pieces for the subagents' requests, n from 2 on: the turn's user message, then its
        calls and their results, as OpenCode sends them back (OpenAI's tool_calls)."""
        prompts: list[dict] = []
        pieces: list[dict] = [{"hash": "sub-tools", "piece": [{"type": "function", "function": {"name": "read"}}]}]
        for i, turn in enumerate(self.turns):
            pieces.append({"hash": f"m{i}", "piece": {"role": "user", "content": turn.message}})
            messages = [f"m{i}"]
            if turn.calls:
                asked = [{"id": c, "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}
                         for c, tool, args in turn.calls]  # fmt: skip
                pieces.append({"hash": f"a{i}", "piece": {"role": "assistant", "content": "", "tool_calls": asked}})
                pieces += [{"hash": f"r{i}-{c}", "piece": {"role": "tool", "tool_call_id": c, "content": "done"}}
                           for c, _, _ in turn.calls]  # fmt: skip
                messages += [f"a{i}", *(f"r{i}-{c}" for c, _, _ in turn.calls)]
            prompts.append({"n": i + 2, "messages": messages, "tools": "sub-tools" if turn.tools else None,
                            "params": REQUEST_PARAMS})  # fmt: skip
        return prompts, pieces


def played(root: Path, variant: str, *, change: dict[str, str] | None = None, unlogged: str = "",
           description: str | None = None, extra_session: bool = False) -> MadeFolder:
    """The check's run of a variant, as a trial folder in the making, in which the frontier agent played its scenario,
    each call ending as expected unless change says otherwise (label → "ran" or a rule); the pair's first call runs. The plugin's log and
    its diffs are as the plugin writes them: the repo's change so far, here the files changed and by which call, around
    each implement and test handover, each edit that ran, and each shell call the scenario says changes the repo; in P3
    and P4, the first implement handover that ran met contract tests first, with the scenario's new test functions so
    far. unlogged: a refusal left out of the plugin's log. extra_session: a subagent session that no call that ran
    accounts for."""
    change = change or {}
    trial = MadeFolder(root, name=variant, variant=variant)
    trial.session(ROOT)
    trial.log("loaded", **loaded_fields(variant))
    trial.log("diffs-ready", start_commit="c0ffee", ms=5, base_is_start_commit=True, ignored_test_files=0)
    changed: dict[str, str] = {}  # file → the call that wrote it last
    clock = 0

    def log_has(event: str) -> bool:
        return bool(trial.logged(event))

    def diff(call_id: str, when: str) -> None:
        files = [f"diff --git a/{f} b/{f}\n+{by}\n" for f, by in sorted(changed.items())]
        trial.saved_diff(call_id, when, "".join(files))

    subagents = Subagents(trial, variant)
    started: dict[str, str] = {}
    for step in SCENARIOS[SCENARIO_OF[variant]]:
        began = clock + 10
        for call, expect in zip(step, expected_outcomes(step)):
            clock += 10
            got = change.get(call.label, expect)
            # Explore handovers at once (ticket 34) all begin with the answer and end after the last has begun.
            times = {"time": {"start": began, "end": began + 10 * len(step)} if at_once(step) else
                     {"start": clock, "end": clock + 5}}  # fmt: skip
            if got not in ("ran", FAILED):
                message = call.says or f"{REFUSED_BY_PLUGIN} {got}, as the plugin says it."
                trial.tool(ROOT, call.tool, state={"status": "error", "error": f"Error: {message}", **times},
                           call_id=call.id)  # fmt: skip
                if call.label != unlogged:
                    trial.log("refused", rule=got, callID=call.id, message=message)
                continue
            if call.tool != "task":
                if call.diffs is not False:
                    diff(call.id, "before")
                removed = SHELL_REMOVES.match(call.args.get("command", ""))
                written = SHELL_WRITES.search(call.args.get("command", ""))
                if removed:
                    del changed[relative(removed[1])]
                else:
                    target = call.args["filePath"] if "filePath" in call.args else written and written[1]
                    changed[relative(target) if target else f"shell-{call.label}"] = call.label
                if call.diffs is not False:
                    diff(call.id, "after")
                trial.tool(ROOT, call.tool, state={"input": call.args, **times}, call_id=call.id)
                continue
            role, brief = call.args["subagent_type"], spec_of(call.args["prompt"]) or {}
            named = SESSION_REF.search(call.args.get("task_id", ""))
            child = started[named[1]] if named else f"ses_{call.label}"
            started[call.label] = child
            tests_first = plugin_options(variant).get("tests_first")
            if role == "implement" and tests_first and not log_has("contract-tests-met"):
                functions = {f: names for f, names in NEW_TEST_FUNCTIONS[variant].items() if f in changed}
                files = [f for f in sorted(changed) if is_test_file(f, TEST_FILES)]
                trial.log("contract-tests-met", callID=call.id, changed_test_files=files, new_test_functions=functions)
            trial.log("handover-started", callID=call.id, role=role)
            trial.log("subagent-session", callID=call.id, role=role, child_session=child,
                      via="task_id" if named else "event")  # fmt: skip
            if role in DIFF_ROLES:
                diff(call.id, "before")
            if not named:
                trial.session(child, agent=role, parent=ROOT, model=QWEN)
            subagents.asked(child, role, call.args["prompt"], clock)
            if brief.get("write"):
                trial.tool(child, "write", agent=role, call_id=f"call_sub_{call.label}",
                           state={"input": {"filePath": brief["write"]},
                                  "time": {"start": clock + 1, "end": clock + 2}})  # fmt: skip
                changed[relative(brief["write"])] = call.label
            back = "" if got == FAILED else subagents.reprompts(call, child, role, clock)
            if call.moved:  # out of the repo, before its after.diff
                place = relative(brief["write"])
                name = f"misplaced-{place.replace('/', '-')}"
                trial.saved_return(call.id, name, brief["content"])
                trial.log("result-file-moved", callID=call.id, path=place, name=name)
                del changed[place]
            if role in DIFF_ROLES:
                diff(call.id, "after")
            if got == FAILED:
                error = f"Error: Subagent failed (task_id: {child}): {brief.get('fail')}"
                trial.task_call(ROOT, role, call.args["prompt"], child, error=error, start=times["time"]["start"],
                                end=times["time"]["end"], call_id=call.id)  # fmt: skip
                trial.log("handover-failed", callID=call.id, role=role, error=error)
                continue
            trial.task_call(ROOT, role, call.args["prompt"], child, returned=back, resumed=bool(named),
                            start=times["time"]["start"], end=times["time"]["end"], call_id=call.id)  # fmt: skip
    if "test" in ROLES[variant]:
        for number, tests, verdict, by in P4_ROUNDS:
            trial.log("approval-round", round=number, test_call=tests, verdict=verdict, callID=by)
    if extra_session:
        trial.session("ses_extra", agent="implement", parent=ROOT, model=QWEN)
    trial.text(ROOT, DONE)
    trial.request(ROOT, 100, 0, 10, 0)
    for turn in subagents.turns:
        trial.request(turn.session, 100, 0, 10, 0, parent=ROOT, server="qwen")
    prompts, pieces = subagents.prompt_store()
    pieces.append({"hash": "t1", "piece": tools_sent(variant, description)})
    prompts.append({"n": 1, "messages": [], "tools": "t1", "params": REQUEST_PARAMS})
    trial.file(PIECES, lines(pieces))
    trial.file(PROMPTS, lines(prompts))
    return trial


def written(trial: MadeFolder) -> TrialFolder:
    """The trial folder written, as the check reads it."""
    return TrialFolder(trial.write())


def failed_checks(trial: MadeFolder, out: Path) -> list[str]:
    t, v = written(trial), str(trial.variant)
    checks.FAILED.clear()
    check_plugin_loaded(t, v, BUNDLE)
    check_calls(t, v)
    check_resumes(t, v)
    check_subagent_sessions(t, v)
    check_subagent_edits(t, v)
    check_refusals_logged(t, v)
    check_diffs(t, v)
    check_failed_handovers(t, v)
    check_approval_rounds(t, v)
    check_contract_tests_saved(t, v)
    check_contract_tests_first(t, v, NEW_TEST_FUNCTIONS.get(v))
    check_returns(t, v, BUNDLE)
    check_reprompts(t, v)
    check_no_result_file_in_the_repo(t, v)
    check_explores_at_once(t, v)
    check_own_result_files(t, v)
    check_result_file_shown(t, v)
    check_test_shell(t, v)
    check_output_cap(t, v)
    check_tool_list(t, v, out, BUNDLE)
    return list(checks.FAILED)


def log_of(trial: MadeFolder) -> list[dict]:
    """The plugin's log in the making."""
    return trial.protocol_log or []


def lines_of(trial: MadeFolder, event: str, call_id: str | None = None, **fields: object) -> list[dict]:
    """The log lines of that kind in the making: the call's, if one is named, and those with the fields given."""
    return trial.logged(event, **fields) if call_id is None else trial.logged(event, callID=call_id, **fields)


def with_line(trial: MadeFolder, event: str, call_id: str | None = None, **changes: object) -> MadeFolder:
    """The run with each of its log lines of that kind changed: the call's, if one is named."""
    for line in lines_of(trial, event, call_id):
        line |= changes
    return trial


def without_line(trial: MadeFolder, event: str, call_id: str | None = None, **fields: object) -> MadeFolder:
    """The run without its log lines of that kind: the call's, if one is named, and those with the fields given."""
    dropped = lines_of(trial, event, call_id, **fields)
    trial.protocol_log = [line for line in log_of(trial) if line not in dropped]
    return trial


def part_of(trial: MadeFolder, call_id: str) -> dict:
    """A tool call as OpenCode stores it, to change."""
    return next(p for _, _, p in trial.parts if p.get("callID") == call_id)


def saved(trial: MadeFolder, call_id: str, when: str) -> str:
    """A call's diff, as the plugin saved it."""
    return next(str(diff) for call, saved_when, diff in trial.saved_diffs if (call, saved_when) == (call_id, when))


def save(trial: MadeFolder, call_id: str, when: str, diff: str | None) -> None:
    """The call's diff replaced; None: not saved."""
    trial.saved_diffs = [d for d in trial.saved_diffs if d[:2] != (call_id, when)]
    if diff is not None:
        trial.saved_diff(call_id, when, diff)


def saved_return(trial: MadeFolder, call_id: str, name: str) -> str:
    return next(str(text) for call, saved_name, text in trial.saved_returns if (call, saved_name) == (call_id, name))


def save_return(trial: MadeFolder, call_id: str, name: str | None, text: str | None = None) -> None:
    """The handover's saved return file replaced; text None: not saved; name None: none of its files saved."""
    trial.saved_returns = [r for r in trial.saved_returns if r[0] != call_id or name not in (None, r[1])]
    if name is not None and text is not None:
        trial.saved_return(call_id, name, text)


@pytest.mark.parametrize("variant", ["b", "p0", "p1", "p2", "p3", "p4"])
def test_a_run_that_plays_its_scenario_as_the_plugin_should_passes(tmp_path: Path, variant: str) -> None:
    trial = played(tmp_path, variant)
    assert failed_checks(trial, tmp_path) == []
    assert root_session(TrialFolder(trial.folder)) == ROOT
    assert (tmp_path / f"tools-{variant}.json").is_file()


def test_an_edit_that_ran_during_the_lock_fails_its_check(tmp_path: Path) -> None:
    assert failed_checks(played(tmp_path, "p0", change={"w2": "ran"}), tmp_path) == ["p0-w2"]


def test_a_refusal_by_another_rule_than_the_scenario_s_fails_its_check(tmp_path: Path) -> None:
    assert failed_checks(played(tmp_path, "p4", change={"t2": "edit-lock"}), tmp_path) == ["p4-t2"]


def test_both_of_two_simultaneous_handovers_running_fails_the_pair(tmp_path: Path) -> None:
    assert failed_checks(played(tmp_path, "p0", change={"t3": "ran"}), tmp_path) == ["p0-t2-t3"]


def test_a_subagent_session_no_call_that_ran_accounts_for_fails(tmp_path: Path) -> None:
    assert failed_checks(played(tmp_path, "p4", extra_session=True), tmp_path) == ["p4-subagent-sessions"]


def test_a_refusal_missing_from_the_log_fails_the_logging_check(tmp_path: Path) -> None:
    failed = failed_checks(played(tmp_path, "p3", unlogged="w3"), tmp_path)
    assert "p3-refusals-logged" in failed


def test_opencode_s_own_task_description_fails_the_tool_list(tmp_path: Path) -> None:
    trial = played(tmp_path, "p0", description="Launch a new agent.\nThe agent's outputs should generally be trusted")
    assert failed_checks(trial, tmp_path) == ["p0-tool-list"]


def test_a_variant_without_the_plugin_s_loaded_line_fails_and_b_with_its_lock_on_fails_too(tmp_path: Path) -> None:
    p0 = without_line(played(tmp_path / "a", "p0"), "loaded")
    b = with_line(played(tmp_path / "b", "b"), "loaded", edit_lock=True)
    checks.FAILED.clear()
    check_plugin_loaded(written(p0), "p0", BUNDLE)
    check_plugin_loaded(written(b), "b", BUNDLE)
    assert checks.FAILED == ["p0-plugin", "b-plugin"]


def test_an_implement_handover_without_its_after_diff_fails_the_diffs(tmp_path: Path) -> None:
    trial = played(tmp_path, "p3")
    save(trial, "call_t1", "after", None)
    assert failed_checks(trial, tmp_path) == ["p3-diffs"]


def test_a_shell_call_that_changed_nothing_but_kept_its_diffs_fails_the_diffs(tmp_path: Path) -> None:
    trial = played(tmp_path, "b")
    save(trial, "call_s1", "after", saved(trial, "call_s1", "before"))
    assert failed_checks(trial, tmp_path) == ["b-diffs"]


def test_a_shell_call_with_diffs_the_scenario_says_it_has_none_fails_its_own_check(tmp_path: Path) -> None:
    trial = played(tmp_path, "b")
    for when in ("before", "after"):
        save(trial, "call_s2", when, when)
    assert failed_checks(trial, tmp_path) == ["b-s2"]


def test_diffs_of_a_subagent_s_call_or_no_starting_state_or_two_fail_the_diffs(tmp_path: Path) -> None:
    stray = played(tmp_path / "a", "p0")
    for when in ("before", "after"):
        save(stray, "call_sub_t2", when, saved(stray, "call_t2", when))
    unavailable = without_line(played(tmp_path / "b", "b"), "diffs-ready")
    twice = played(tmp_path / "c", "p2")
    for line in twice.logged("diffs-ready"):  # loaded again
        twice.log(**line)
    assert failed_checks(stray, tmp_path) == ["p0-diffs"]
    assert failed_checks(unavailable, tmp_path) == ["b-diffs"]
    assert failed_checks(twice, tmp_path) == ["p2-diffs"]


def test_a_failed_handover_missing_from_the_log_or_its_file_from_its_after_diff_fails(tmp_path: Path) -> None:
    unlogged = without_line(played(tmp_path / "a", "p0"), "handover-failed")
    lost = played(tmp_path / "b", "p1")
    save(lost, "call_t7", "after", saved(lost, "call_t7", "before"))
    assert failed_checks(unlogged, tmp_path) == ["p0-failed-handovers"]
    assert failed_checks(lost, tmp_path) == ["p1-failed-handovers"]


def test_an_approval_round_missing_from_the_log_fails(tmp_path: Path) -> None:
    trial = played(tmp_path, "p4")
    trial.protocol_log = [line for line in log_of(trial) if line.get("round") != 2]
    assert failed_checks(trial, tmp_path) == ["p4-approval-rounds"]


def test_a_contract_test_in_an_ignored_folder_missing_from_the_first_implement_before_diff_fails(
        tmp_path: Path) -> None:  # fmt: skip
    trial = played(tmp_path, "p3")
    before = saved(trial, "call_x3", "before")  # the first implement handover: here the pair's first runs
    save(trial, "call_x3", "before", "".join(line for line in before.splitlines(keepends=True)
                                             if "at_ignored" not in line))  # fmt: skip
    assert failed_checks(trial, tmp_path) == ["p3-contract-tests-saved"]


def test_an_implement_handover_let_through_before_any_new_test_function_fails(tmp_path: Path) -> None:
    assert failed_checks(played(tmp_path, "p3", change={"c1": "ran"}), tmp_path) == ["p3-c1",
                                                                                     "p3-contract-tests-first"]


def met_with(trial: MadeFolder, functions: dict[str, list[str]]) -> MadeFolder:
    return with_line(trial, "contract-tests-met", "call_t4", new_test_functions=functions)


def test_contract_tests_first_met_without_a_test_function_or_with_others_than_the_scenario_s_fails(
        tmp_path: Path) -> None:  # fmt: skip
    without = met_with(played(tmp_path / "a", "p4"), {})
    others = met_with(played(tmp_path / "b", "p4"), {"test_at_plugin_contract.py": ["test_contract", "test_shell"]})
    assert failed_checks(without, tmp_path) == ["p4-contract-tests-first"]
    assert failed_checks(others, tmp_path) == ["p4-contract-tests-first"]


def test_in_a_real_trial_any_new_test_function_in_a_changed_test_file_meets_the_rule(tmp_path: Path) -> None:
    def failed(root: str, functions: dict[str, list[str]]) -> list[str]:
        trial = met_with(played(tmp_path / root, "p4"), functions)
        checks.FAILED.clear()
        check_contract_tests_first(written(trial), "p4")
        return list(checks.FAILED)

    assert failed("a", {"test_at_plugin_contract.py": ["test_other"]}) == []
    assert failed("b", {"tests/test_unchanged.py": ["test_x"]}) == ["p4-contract-tests-first"]
    assert failed("c", {}) == ["p4-contract-tests-first"]


def test_a_refusal_in_other_words_than_the_scenario_fixes_fails_its_check(tmp_path: Path) -> None:
    trial = with_line(played(tmp_path, "p4"), "refused", "call_c2", message=f"{REFUSED_BY_PLUGIN} wait.")
    part_of(trial, "call_c2")["state"]["error"] = f"Error: {REFUSED_BY_PLUGIN} wait."
    assert failed_checks(trial, tmp_path) == ["p4-c2"]


def test_a_p3_plugin_loaded_without_contract_tests_first_fails_its_plugin_check(tmp_path: Path) -> None:
    trial = with_line(played(tmp_path, "p3"), "loaded", tests_first=False)
    assert failed_checks(trial, tmp_path) == ["p3-plugin"]


def test_a_p2_plugin_loaded_without_its_brief_check_or_with_another_schema_fails_its_plugin_check(tmp_path) -> None:
    unchecked = with_line(played(tmp_path / "a", "p2"), "loaded", brief_sections=[])
    other = played(tmp_path / "b", "p2")
    schemas = other.logged("loaded")[0]["return_schemas"]
    with_line(other, "loaded", return_schemas=schemas | {"explore": "0" * 64})
    assert failed_checks(unchecked, tmp_path) == ["p2-plugin"]
    assert failed_checks(other, tmp_path) == ["p2-plugin"]


def test_a_brief_the_check_should_have_rejected_fails_its_call(tmp_path: Path) -> None:
    assert "p2-b1" in failed_checks(played(tmp_path, "p2", change={"b1": "ran"}), tmp_path)


def test_a_return_that_isn_t_the_saved_copy_or_has_none_fails_the_returns(tmp_path: Path) -> None:
    other = played(tmp_path / "a", "p3")
    save_return(other, "call_t1", "result.json", RETURNS["explore"])
    missing = played(tmp_path / "b", "p4")
    save_return(missing, "call_t1", None)
    assert failed_checks(other, tmp_path) == ["p3-returns"]
    assert failed_checks(missing, tmp_path) == ["p4-returns"]


def test_a_return_against_the_role_s_schema_fails_the_returns_even_if_it_is_the_saved_copy(tmp_path: Path) -> None:
    trial = played(tmp_path, "p3")
    save_return(trial, "call_t1", "result.json", INVALID_RETURN)
    part = part_of(trial, "call_t1")
    part["state"]["output"] = part["state"]["output"].replace(RETURNS["implement"], INVALID_RETURN)
    assert failed_checks(trial, tmp_path) == ["p3-returns"]


def test_an_empty_return_that_reached_the_frontier_agent_fails_the_returns_and_its_call(tmp_path: Path) -> None:
    trial = played(tmp_path, "p0")
    part = part_of(trial, "call_r1")
    part["state"]["output"] = part["state"]["output"].replace("found after all", "")
    assert failed_checks(trial, tmp_path) == ["p0-r1", "p0-returns"]


@pytest.mark.parametrize(("kind", "call_id"), [("return-usable", "call_r1"), ("report-failure", "call_r2"),
                                               ("unusable-return", "call_r2"), ("re-prompt-started", "call_r1")])  # fmt: skip
def test_a_return_s_line_missing_from_the_log_fails_the_returns(tmp_path: Path, kind: str, call_id: str) -> None:
    assert "p1-returns" in failed_checks(without_line(played(tmp_path, "p1"), kind, call_id), tmp_path)


def test_a_re_prompt_whose_message_isn_t_in_the_subagent_s_session_fails(tmp_path: Path) -> None:
    unknown = with_line(played(tmp_path / "a", "p0"), "re-prompt-ended", "call_r1", message_id="msg_none")
    other_text = with_line(played(tmp_path / "b", "p0"), "re-prompt-started", "call_r1", message="something else")
    assert failed_checks(unknown, tmp_path) == ["p0-re-prompts"]
    assert failed_checks(other_text, tmp_path) == ["p0-re-prompts"]


def test_a_re_prompt_without_the_checker_s_error_fails(tmp_path: Path) -> None:
    trial = with_line(played(tmp_path, "p2"), "unusable-return", "call_r1", error="something its message doesn't have")
    assert failed_checks(trial, tmp_path) == ["p2-re-prompts"]


def test_a_re_prompted_subagent_that_never_tried_to_do_further_work_shows_no_limit_and_fails(tmp_path: Path) -> None:
    trial = played(tmp_path, "p2")
    tried = next(i for i, (sid, _, p) in enumerate(trial.parts) if sid != ROOT and p.get("tool") == "bash"
                 and REFUSED_BY_PLUGIN in str((p.get("state") or {}).get("error")))  # fmt: skip
    call_id = trial.parts[tried][2]["callID"]
    del trial.parts[tried], trial.in_message[tried]  # each part goes with its place in a message
    trial.protocol_log = [line for line in log_of(trial) if line.get("callID") != call_id]
    assert failed_checks(trial, tmp_path) == ["p2-r1"]


def test_a_re_prompt_that_the_trial_s_end_cut_off_is_no_failure(tmp_path: Path) -> None:
    def failed(returned: bool) -> list[str]:
        trial = played(tmp_path / str(returned), "p0")
        started = trial.logged("re-prompt-started")[0]
        trial.log(**started | {"callID": "call_cut_off"})
        if returned:
            trial.log("handover-returned", callID="call_cut_off")
        checks.FAILED.clear()
        check_reprompts(written(trial), "p0")
        return list(checks.FAILED)

    assert failed(returned=False) == []
    assert failed(returned=True) == ["p0-re-prompts"]


def set_tools(trial: MadeFolder, message: str, tools: str | None, last_only: bool = False) -> None:
    """Change whether the requests with that last user message offered tools, in the relay's prompt store."""
    pieces = {p["hash"]: p["piece"] for p in stored(trial, PIECES)}
    prompts = stored(trial, PROMPTS)
    mine = [p for p in prompts if p["messages"] and message in pieces[p["messages"][0]]["content"]]
    for prompt in mine[-1:] if last_only else mine:
        prompt["tools"] = tools
    trial.file(PROMPTS, lines(prompts))


def test_a_p0_re_prompt_that_offered_tools_fails_and_so_does_a_p2_one_that_offered_none(tmp_path: Path) -> None:
    p0, p2 = played(tmp_path / "a", "p0"), played(tmp_path / "b", "p2")
    set_tools(p0, NO_TEXT_MESSAGE, "sub-tools")
    set_tools(p2, REPROMPT_START, None)
    assert failed_checks(p0, tmp_path) == ["p0-re-prompts"]
    assert failed_checks(p2, tmp_path) == ["p2-re-prompts"]


@pytest.mark.parametrize("variant", ["p0", "p2"])
def test_a_session_whose_tools_stay_off_when_it_is_resumed_after_a_re_prompt_fails(tmp_path, variant) -> None:
    trial = played(tmp_path, variant)
    set_tools(trial, '"reply": "resumed"', None, last_only=True)  # r3, which resumes r1's session
    assert failed_checks(trial, tmp_path) == [f"{variant}-re-prompts"]


def test_a_re_prompted_subagent_s_write_or_shell_call_that_ran_fails(tmp_path: Path) -> None:
    for tool in ("write", "bash"):
        trial = played(tmp_path / tool, "p2")
        refused = next(p for sid, _, p in trial.parts if sid != ROOT and p.get("tool") == tool
                       and REFUSED_BY_PLUGIN in str((p.get("state") or {}).get("error")))  # fmt: skip
        refused["state"]["status"] = "completed"
        assert "p2-re-prompts" in failed_checks(trial, tmp_path), tool


def test_a_file_a_re_prompted_subagent_was_refused_that_changed_all_the_same_fails(tmp_path: Path) -> None:
    trial = played(tmp_path, "p2")
    after = saved(trial, "call_r1", "after")
    save(trial, "call_r1", "after", after + "diff --git a/at_plugin_reprompt.py b/at_plugin_reprompt.py\n")
    assert failed_checks(trial, tmp_path) == ["p2-re-prompts"]


@pytest.mark.parametrize("place", ["result.json", "handover/result.json", "lib/spack/result.json"])
@pytest.mark.parametrize("when", ["before", "after"])
def test_a_result_file_in_a_saved_diff_fails_wherever_in_the_repo_it_is(tmp_path: Path, place: str, when: str) -> None:
    trial = played(tmp_path, "p3")
    save(trial, "call_t1", when, saved(trial, "call_t1", when) + f"diff --git a/{place} b/{place}\n+x\n")

    assert failed_checks(trial, tmp_path) == ["p3-no-result-file-in-the-repo"]


@pytest.mark.parametrize("header", ["a/my docs/result.json b/my docs/result.json",
                                    '"a/caf\\303\\251/result.json" "b/caf\\303\\251/result.json"'])  # fmt: skip
def test_a_result_file_in_a_folder_git_quotes_or_with_a_space_fails_too(tmp_path: Path, header: str) -> None:
    trial = played(tmp_path, "p3")
    save(trial, "call_t1", "after", saved(trial, "call_t1", "after") + f"diff --git {header}\n+x\n")

    assert failed_checks(trial, tmp_path) == ["p3-no-result-file-in-the-repo"]


@pytest.mark.parametrize("place", ["lib/my-result.json", "result.json.md", "result.json/x.py"])
def test_a_file_of_another_name_is_no_result_file(tmp_path: Path, place: str) -> None:
    trial = played(tmp_path, "p3")
    save(trial, "call_t1", "after", saved(trial, "call_t1", "after") + f"diff --git a/{place} b/{place}\n+x\n")

    assert failed_checks(trial, tmp_path) == []


def test_a_failed_handover_s_result_file_that_the_plugin_moved_is_not_missing_from_its_after_diff(
    tmp_path: Path,
) -> None:
    trial = played(tmp_path, "p2")
    child = next(p for sid, _, p in trial.parts if sid == "ses_t7" and p.get("tool") == "write")
    child["state"]["input"]["filePath"] = f"{REPO}/handover/result.json"
    name = "misplaced-handover-result.json"
    trial.log("result-file-moved", callID="call_t7", path="handover/result.json", name=name)
    trial.saved_return("call_t7", name, RETURNS["implement"])

    assert "p2-failed-handovers" not in failed_checks(trial, tmp_path)


def test_in_p0_which_has_no_result_file_a_file_of_that_name_is_any_file(tmp_path: Path) -> None:
    trial = played(tmp_path, "p0")
    save(trial, "call_t2", "after", saved(trial, "call_t2", "after") + "diff --git a/result.json b/result.json\n+x\n")

    assert failed_checks(trial, tmp_path) == []


def test_a_moved_result_file_without_its_copy_fails_and_so_does_one_that_could_not_be_moved(tmp_path: Path) -> None:
    lost = played(tmp_path / "a", "p2")
    save_return(lost, "call_r4", "misplaced-handover-result.json")
    stuck = played(tmp_path / "b", "p2")
    stuck.log("result-file-not-moved", callID="call_t2", path="result.json", error="no room")

    assert failed_checks(lost, tmp_path) == ["p2-no-result-file-in-the-repo"]
    assert failed_checks(stuck, tmp_path) == ["p2-no-result-file-in-the-repo"]


def test_a_result_file_the_plugin_did_not_move_fails_its_call_even_if_no_diff_shows_it(tmp_path: Path) -> None:
    trial = without_line(played(tmp_path, "p2"), "result-file-moved", "call_r5")

    assert failed_checks(trial, tmp_path) == ["p2-r5"]


def test_the_variants_tool_lists_differ_only_in_the_roles_listed(tmp_path: Path) -> None:
    lists = {v: check_tool_list(written(played(tmp_path / v, v)), v, tmp_path, BUNDLE) for v in ("p0", "p3", "p4")}
    checks.FAILED.clear()
    check_tool_lists_alike(lists)
    lists["p3"]["task"] = {**lists["p3"]["task"], "description": "something else"}
    check_tool_lists_alike(lists)
    assert checks.FAILED == ["tool-lists-alike"]


# Ticket 34: explore handovers at once, one result file per handover.


def test_explore_handovers_of_one_answer_that_ran_one_after_the_other_fail_at_once(tmp_path: Path) -> None:
    trial = played(tmp_path, "p1")
    ended = part_of(trial, "call_x1")["state"]["time"]["end"]
    part_of(trial, "call_x2")["state"]["time"] = {"start": ended + 1, "end": ended + 5}

    assert failed_checks(trial, tmp_path) == ["p1-explores-at-once"]


@pytest.mark.parametrize("variant", ["p0", "p3"])
def test_explore_handovers_of_one_answer_that_got_each_other_s_return_fail_at_once(tmp_path: Path, variant) -> None:
    trial = played(tmp_path, variant)
    first, second = part_of(trial, "call_x1")["state"], part_of(trial, "call_x2")["state"]
    first["output"], second["output"] = second["output"], first["output"]
    if variant in STRUCTURED:  # one result file for both: the copies are each other's too
        texts = [saved_return(trial, call, "result.json") for call in ("call_x1", "call_x2")]
        save_return(trial, "call_x1", "result.json", texts[1])
        save_return(trial, "call_x2", "result.json", texts[0])

    assert failed_checks(trial, tmp_path) == [f"{variant}-explores-at-once"]


def test_a_subagent_s_call_of_the_result_file_that_the_plugin_did_not_rename_fails(tmp_path: Path) -> None:
    trial = without_line(played(tmp_path, "p2"), "result-file-call", handover="call_x2")

    assert failed_checks(trial, tmp_path) == ["p2-own-result-files"]


def test_a_call_renamed_to_another_handover_s_result_file_fails(tmp_path: Path) -> None:
    trial = played(tmp_path, "p4")
    line = trial.logged("result-file-call", handover="call_x2")[0]
    line |= {"handover": "call_x1", "file": own_result_file("call_x1")}

    assert failed_checks(trial, tmp_path) == ["p4-own-result-files"]


def test_a_call_in_a_resumed_session_that_reached_an_earlier_handover_s_result_file_fails(tmp_path: Path) -> None:
    trial = played(tmp_path, "p2")  # t1's explore session, resumed by t4 and by x7 and t5
    line = trial.logged("result-file-call", handover="call_t5")[0]
    line |= {"handover": "call_t1", "file": own_result_file("call_t1")}

    assert failed_checks(trial, tmp_path) == ["p2-own-result-files"]


def test_the_check_s_name_for_a_handover_s_own_result_file() -> None:
    assert own_result_file("chatcmpl-tool-802ce857ded9e33c") == "/handover/chatcmpl-tool-802ce857ded9e33c-result.json"
    assert own_result_file("../é") == "/handover/____-result.json"  # as the plugin's: a letter, digit, _ or - stays


def test_one_of_two_handovers_refused_in_other_words_than_the_ticket_s_fails_the_pair(tmp_path: Path) -> None:
    trial = with_line(played(tmp_path, "p4"), "refused", "call_y2", message=REFUSED_BY_PLUGIN)

    assert failed_checks(trial, tmp_path) == ["p4-y1-y2"]


def shell_part(trial: MadeFolder, command: str) -> dict:
    """A subagent's shell call, by its command, to change."""
    return next(p for _, _, p in trial.parts
                if p.get("tool") == SHELL and p["state"]["input"].get("command") == command)  # fmt: skip


def test_a_test_run_with_its_errors_in_its_output_that_opencode_refused_fails(tmp_path: Path) -> None:
    trial = played(tmp_path, "p4")
    shell_part(trial, TEST_RUN_ERRORS_TO_OUTPUT)["state"] |= {"status": "error", "error": DENIED_BY_OPENCODE}

    assert failed_checks(trial, tmp_path) == ["p4-test-shell"]


def test_a_test_run_into_a_file_that_ran_fails(tmp_path: Path) -> None:
    trial = played(tmp_path, "p4")
    shell_part(trial, TEST_RUN_TO_FILE)["state"] |= {"status": "completed", "error": None}

    assert failed_checks(trial, tmp_path) == ["p4-test-shell"]


@pytest.mark.parametrize("variant", ["p2", "p3", "p4"])
def test_a_subagent_request_that_shows_a_handover_s_own_result_file_fails(tmp_path: Path, variant: str) -> None:
    trial = played(tmp_path, variant)
    pieces = stored(trial, PIECES)
    line = trial.logged("result-file-call")[0]
    shown = next(p for p in pieces if line["callID"] in json.dumps(p["piece"]) and p["piece"].get("tool_calls"))
    shown["piece"] = json.loads(json.dumps(shown["piece"]).replace(RESULT_FILE, line["file"]))
    trial.file(PIECES, lines(pieces))

    assert failed_checks(trial, tmp_path) == [f"{variant}-result-file-shown"]


def test_a_renamed_call_that_opencode_db_keeps_with_the_path_the_prompt_names_fails(tmp_path: Path) -> None:
    trial = played(tmp_path, "p2")
    line = trial.logged("result-file-call")[0]
    part_of(trial, line["callID"])["state"]["input"]["filePath"] = RESULT_FILE

    assert failed_checks(trial, tmp_path) == ["p2-result-file-shown"]


@pytest.mark.parametrize("variant", ["b", "p4"])
def test_a_request_that_asked_for_another_output_cap_fails(tmp_path: Path, variant: str) -> None:
    trial = played(tmp_path, variant)
    prompts = stored(trial, PROMPTS)
    prompts[-1]["params"] = REQUEST_PARAMS | {"max_tokens": OUTPUT - 1}
    trial.file(PROMPTS, lines(prompts))

    assert failed_checks(trial, tmp_path) == [f"{variant}-output-cap"]

