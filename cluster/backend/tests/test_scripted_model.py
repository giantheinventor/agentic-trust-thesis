"""The scripted stand-in model of the plugin's cluster check (scripted_model.py, ticket 17): what it answers, that its
stream reads as vLLM's does, and that a trial's model link reaches it through its own address files."""

import asyncio
import json
import re
import subprocess
from pathlib import Path

import aiohttp
import pytest

from backend.relay import AnswerScanner
from backend.tests.model_fakes import free_port, new_link
from backend.tests.scripted_model import (DONE, LOCK, MISPLACED, MISPLACED_RETURN, NO_TEXT_MESSAGE, ONE_AT_A_TIME, P4,
                                          PAIR, REPROMPT_START, RETURNS, SAME_SESSION, SCENARIO_OF, SCENARIOS,
                                          ScriptedModel, at_once, explores_at_once, frontier_answer, message, return_of,
                                          root_session, spec_of, stream, subagent_answer, subagent_error)  # fmt: skip
from bundle.variant_configs import BRIEF_SECTIONS, RESULT_FILE, RETURN_SCHEMAS, ROLES, STRUCTURED, VARIANTS

SYSTEM = {"role": "system", "content": "the variant's prompt"}
BUNDLE = Path(__file__).resolve().parents[2] / "bundle"


def structured(role: str) -> dict:
    """A role's system message in P2-P4: its prompt with the schema its return is checked with, as OpenCode sends it."""
    parts = [f"{role}-result-file.md", RETURN_SCHEMAS[role], "result-file-end.md"]
    return {"role": "system", "content": "\n\n".join((BUNDLE / "prompts" / p).read_text().strip() for p in parts)}


def user(text: str) -> dict:
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def answered(calls: list[tuple[str, str, dict]], results: dict[str, str]) -> list[dict]:
    """An answer with tool calls as OpenCode sends it back, then each call's result."""
    tool_calls = [{"id": i, "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                  for i, n, a in calls]  # fmt: skip
    return [{"role": "assistant", "content": "", "tool_calls": tool_calls},
            *({"role": "tool", "tool_call_id": i, "content": results.get(i, "done")} for i, _, _ in calls)]  # fmt: skip


def test_every_variant_plays_a_scenario_whose_tools_and_roles_it_has() -> None:
    assert set(SCENARIO_OF) == set(VARIANTS)
    for variant, name in SCENARIO_OF.items():
        for step in SCENARIOS[name]:
            for call in step:
                assert call.tool in ("write", "edit", "bash", "task"), call
                assert call.tool != "task" or call.args["subagent_type"] in ROLES[variant], (variant, call)


def test_the_frontier_agent_plays_its_scenario_step_by_step_then_ends_in_text() -> None:
    messages = [SYSTEM, user(message("p0"))]
    for step in SCENARIOS["lock"]:
        text, calls = frontier_answer(messages)
        assert text == ""
        assert [c[0] for c in calls] == [c.id for c in step]
        messages += answered(calls, {})
    assert frontier_answer(messages) == (DONE, [])


def test_a_resume_names_the_session_an_earlier_task_call_started() -> None:
    started = '<task id="ses_test1" state="completed">\n<task_result>\ntests written\n</task_result>\n</task>'
    messages = [SYSTEM, user(message("p4"))]
    for _ in range([[c.label for c in step] for step in P4].index(["t2"])):  # the steps before t2
        messages += answered(frontier_answer(messages)[1], {"call_t1": started})
    _, [(call, tool, args)] = frontier_answer(messages)
    assert (call, tool, args["subagent_type"], args["task_id"]) == ("call_t2", "task", "implement", "ses_test1")


def test_the_frontier_agent_s_own_session_comes_from_the_relay_s_record(tmp_path) -> None:
    record = tmp_path / "requests.jsonl"
    assert root_session(record) is None  # no request yet
    entries = [{"n": 2, "session": "ses_child", "parent_session": "ses_root"}, {"n": 3, "session": "ses_root"},
               {"n": 1, "session": "ses_root", "parent_session": None}, {"n": 4, "refused": "GET /x"}]  # fmt: skip
    record.write_text("".join(json.dumps(e) + "\n" for e in entries))
    assert root_session(record) == "ses_root"

    messages = [SYSTEM, user(message("p0"))]
    for step in LOCK:
        _, calls = frontier_answer(messages, "ses_root")
        messages += answered(calls, {})
        if [c.label for c in step] == ["t6"]:
            assert calls[0][2]["task_id"] == "ses_root"


def test_a_subagent_writes_first_if_its_brief_says_so_and_then_replies() -> None:
    brief = user('AT-SUBAGENT {"reply": "implemented", "write": "/testbed/x.py", "delay": 3}')
    text, [(_, tool, args)], delay = subagent_answer([SYSTEM, brief])
    assert (text, tool, args["filePath"], delay) == ("", "write", "/testbed/x.py", 3.0)
    text, calls, delay = subagent_answer([SYSTEM, brief, *answered([("call_sub_1", "write", args)], {})])
    assert (text, calls, delay) == ("implemented", [], 0.0)


def test_what_a_subagent_writes_is_its_brief_s_content_or_a_comment() -> None:
    plain = user('AT-SUBAGENT {"reply": "x", "write": "/testbed/x.py"}')
    given = user('AT-SUBAGENT {"reply": "x", "write": "/testbed/x.py", "content": "def test_x(): pass\\n"}')
    contents = [subagent_answer([SYSTEM, brief])[1][0][2]["content"] for brief in (plain, given)]
    assert contents[0].startswith("#") and "def " not in contents[0]
    assert contents[1] == "def test_x(): pass\n"


def test_a_subagent_told_to_fail_writes_first_if_its_brief_says_so_and_then_fails() -> None:
    brief = user('AT-SUBAGENT {"reply": "x", "write": "/testbed/half.py", "fail": "failing on purpose"}')
    assert subagent_error([SYSTEM, brief]) is None
    _, [(_, tool, args)], _ = subagent_answer([SYSTEM, brief])
    assert subagent_error([SYSTEM, brief, *answered([("call_sub_1", tool, args)], {})]) == "failing on purpose"
    assert subagent_error([SYSTEM, user('AT-SUBAGENT {"reply": "x", "fail": "at once"}')]) == "at once"
    assert subagent_error([SYSTEM, user('AT-SUBAGENT {"reply": "x"}')]) is None


def test_a_failing_subagent_gets_an_error_opencode_does_not_retry() -> None:
    async def go() -> tuple[int, dict]:
        model = ScriptedModel()
        await model.start()
        brief = user('AT-SUBAGENT {"reply": "x", "fail": "on purpose"}')
        chat = {"model": "x", "stream": True, "messages": [SYSTEM, brief]}
        try:
            async with aiohttp.ClientSession() as client:
                async with client.post(f"{model.url}/qwen/v1/chat/completions", json=chat) as r:
                    return r.status, await r.json()
        finally:
            await model.stop()

    status, body = asyncio.run(go())
    # OpenCode retries 5xx, 429 and errors whose text sounds passing (session/retry.ts); a 400 with this text it
    # doesn't.
    passing = r"429|500|502|503|504|524|rate|overloaded|unavailable|timeout|try again"
    assert status == 400
    assert body["error"]["message"] == "on purpose"
    assert not re.search(passing, json.dumps(body), re.I)


@pytest.mark.parametrize("variant", sorted(STRUCTURED))
def test_every_brief_has_the_template_s_headings_but_those_the_check_rejects(variant: str) -> None:
    for step in SCENARIOS[SCENARIO_OF[variant]]:
        for call in (c for c in step if c.tool == "task"):
            parts = [part.partition("\n") for part in re.split(r"\n\n(?=## )", call.args["prompt"])]
            whole = [p[0] for p in parts] == [f"## {s}" for s in BRIEF_SECTIONS] and all(p[2].strip() for p in parts)
            assert whole == (call.expect != "brief-template"), call


@pytest.mark.parametrize(("role", "fields"), [("explore", ["status", "findings", "relevant_files", "open_problems"]),
                                              ("implement", ["status", "summary", "files_changed", "commands",
                                                             "open_problems"])])  # fmt: skip
def test_in_p2_to_p4_a_subagent_writes_its_role_s_return_to_the_result_file_before_it_replies(role, fields) -> None:
    brief = [structured(role), user('AT-SUBAGENT {"reply": "done", "write": "/testbed/x.py"}')]
    _, [(_, _, first)], _ = subagent_answer(brief)
    wrote = answered([("call_sub_1", "write", first)], {})
    text, [(_, tool, second)], _ = subagent_answer(brief + wrote)
    wrote += answered([("call_sub_2", "write", second)], {})

    assert (text, tool, first["filePath"], second["filePath"]) == ("", "write", "/testbed/x.py", RESULT_FILE)
    assert list(json.loads(second["content"])) == fields
    assert subagent_answer(brief + wrote)[:2] == ("done", [])


def test_a_subagent_told_to_writes_an_invalid_result_file_or_none() -> None:
    def first_call(spec: str) -> list:
        return subagent_answer([structured("implement"), user(f"AT-SUBAGENT {spec}")])[1]

    [(_, _, invalid)] = first_call('{"reply": "x", "result": "invalid"}')
    assert json.loads(invalid["content"]).keys() != json.loads(RETURNS["implement"]).keys()
    assert first_call('{"reply": "x", "result": "none"}') == []


def test_a_re_prompted_subagent_plays_the_turn_its_brief_gives_for_it_and_then_says_nothing() -> None:
    again = [{"calls": [["bash", {"command": "ls"}]], "result": "invalid", "reply": "once more"}, {"result": "valid"}]
    brief = f"AT-SUBAGENT {json.dumps({'reply': 'x', 'result': 'none', 'again': again})}"
    said = [structured("explore"), user(brief), {"role": "assistant", "content": "x"}]
    said.append(user(f"{REPROMPT_START} there is no file at {RESULT_FILE}."))
    _, [(_, tool, _)], _ = subagent_answer(said)
    first = answered([("call_sub_1", tool, {})], {})
    _, [(_, second, _)], _ = subagent_answer(said + first)
    first += answered([("call_sub_2", second, {})], {})

    assert (tool, second) == ("bash", "write")
    assert subagent_answer(said + first)[:2] == ("once more", [])
    said += [*first, {"role": "assistant", "content": "once more"}, user(f"{REPROMPT_START} still wrong")]
    assert subagent_answer(said)[1][0][2]["content"] == RETURNS["explore"]
    said += [{"role": "assistant", "content": ""}, user(f"{REPROMPT_START} still wrong")]
    assert subagent_answer(said)[:2] == ("", [])  # the brief gives no third turn


def test_p2_s_subagents_put_their_return_into_the_repo_as_the_first_real_ones_did() -> None:
    by_label = {c.label: c for step in SCENARIOS["p2"] for c in step}

    def played(label: str) -> list[tuple[str, str]]:
        said = [structured("implement"), user(by_label[label].args["prompt"])]
        writes = []
        while (answer := subagent_answer(said))[1]:
            [(call_id, tool, args)] = answer[1]
            writes.append((args["filePath"], args["content"]))
            said += answered([(call_id, tool, args)], {call_id: "Wrote file successfully."})
        said += [{"role": "assistant", "content": answer[0]}, user(f"{REPROMPT_START} there is no file.")]
        return writes + [(a["filePath"], a["content"]) for _, _, a in subagent_answer(said)[1]]

    assert played("r4") == [(MISPLACED[0], MISPLACED_RETURN), (RESULT_FILE, RETURNS["implement"])]
    assert played("r5")[:2] == [(MISPLACED[1], MISPLACED_RETURN), (RESULT_FILE, RETURNS["implement"])]
    assert MISPLACED == ("/testbed/handover/result.json", "/testbed/result.json")


def test_a_subagent_s_return_carries_its_brief_s_note_so_two_written_at_once_tell_apart() -> None:
    for role, field in (("explore", "findings"), ("implement", "summary")):
        brief = [structured(role), user('AT-SUBAGENT {"reply": "x", "note": "found by x1"}')]
        [(_, _, args)] = subagent_answer(brief)[1]
        assert json.loads(args["content"])[field] == "found by x1"
        assert args["content"] == return_of(role, "found by x1")
    assert [return_of(role) for role in ("explore", "implement", "test")] == [RETURNS["explore"], RETURNS["implement"],
                                                                              RETURNS["implement"]]  # fmt: skip


def test_a_subagent_waits_before_its_first_answer_and_before_its_reply_as_its_brief_says() -> None:
    spec = 'AT-SUBAGENT {"reply": "x", "delay": 1, "wait": 4}'
    brief = [structured("explore"), user(spec)]
    _, [(_, tool, args)], first = subagent_answer(brief)
    text, calls, last = subagent_answer(brief + answered([("call_sub_1", tool, args)], {}))
    assert (tool, first, text, calls, last) == ("write", 1.0, "x", [], 4.0)
    assert subagent_answer([SYSTEM, user(spec)])[::2] == ("x", 5.0)  # P0, P1: the reply is its first answer
    re_prompted = [*brief, {"role": "assistant", "content": "x"}, user(f"{REPROMPT_START} there is no file.")]
    assert subagent_answer(re_prompted)[2] == 0.0  # a re-prompt's turn waits for nothing


def test_an_implement_subagent_told_to_writes_its_return_through_its_shell_where_its_prompt_says(tmp_path) -> None:
    brief = [structured("implement"), user('AT-SUBAGENT {"reply": "x", "result_by": "shell", "note": "it\'s done"}')]
    [(_, tool, args)] = subagent_answer(brief)[1]
    command = args["command"].replace(RESULT_FILE, str(tmp_path / "result.json"))
    subprocess.run(["sh", "-c", command], check=True)

    assert tool == "bash" and RESULT_FILE in args["command"]
    assert (tmp_path / "result.json").read_text() == return_of("implement", "it's done")


@pytest.mark.parametrize("variant", ["p0", "p1", "p2", "p3", "p4"])
def test_every_p_variant_s_scenario_has_two_explore_handovers_that_run_at_once(variant: str) -> None:
    steps = [step for step in SCENARIOS[SCENARIO_OF[variant]] if at_once(step)]
    assert steps == [explores_at_once(("x1", "x2"))]
    first, second = steps[0]
    first_spec, second_spec = spec_of(first.args["prompt"]), spec_of(second.args["prompt"])
    assert first_spec and second_spec and first_spec["note"] != second_spec["note"]
    # The first writes its return, then waits while the second writes its own and returns: one shared file would end
    # as the second's.
    assert first_spec.get("wait", 0) > second_spec.get("delay", 0) > first_spec.get("delay", 0)


def test_the_pairs_the_ticket_names_run_one_and_refuse_the_other_in_its_words() -> None:
    def pairs(scenario: str) -> set[tuple[str, ...]]:
        return {tuple(c.args["subagent_type"] for c in step) for step in SCENARIOS[scenario]
                if any(c.expect == PAIR for c in step) and not any("task_id" in c.args for c in step)}  # fmt: skip

    assert pairs("lock") >= {("implement", "explore"), ("explore", "implement"), ("implement", "implement")}
    assert pairs("p3") == {("implement", "explore")}  # while its contract check waits for git
    assert pairs("p4") >= {("test", "explore"), ("explore", "test"), ("test", "implement"), ("test", "test")}
    paired = [c for steps in SCENARIOS.values() for step in steps for c in step if c.expect == PAIR]
    assert all(c.says == (SAME_SESSION if "task_id" in c.args else ONE_AT_A_TIME) for c in paired)
    same = [step for step in LOCK if all(c.expect == PAIR and "task_id" in c.args for c in step)]
    assert [[c.args["task_id"] for c in step] for step in same] == [["{session:t1}", "{session:t1}"]]


def test_in_p0_and_p1_an_empty_reply_is_re_prompted_with_the_fixed_message_and_answered_as_the_brief_says() -> None:
    brief = [SYSTEM, user('AT-SUBAGENT {"reply": "", "again": [{"reply": "found after all"}]}')]
    assert subagent_answer(brief)[:2] == ("", [])
    asked = [*brief, {"role": "assistant", "content": ""}, user(NO_TEXT_MESSAGE)]
    assert subagent_answer(asked)[:2] == ("found after all", [])
    # A resumed session's new brief starts from its first turn again.
    asked += [{"role": "assistant", "content": "found after all"}, user('AT-SUBAGENT {"reply": "resumed"}')]
    assert subagent_answer(asked)[:2] == ("resumed", [])


def test_an_answer_without_text_still_has_reasoning_as_a_model_s_would() -> None:
    sent = b"".join(stream("m", "", []))
    assert b'"reasoning"' in sent and b'"finish_reason": "stop"' in sent
    assert b'"reasoning"' not in b"".join(stream("m", "text", []))


def test_a_scenario_s_brief_gives_back_what_its_subagent_is_told() -> None:
    briefs = [c.args["prompt"] for step in LOCK for c in step if c.tool == "task"]
    assert [(spec_of(b) or {}).get("reply") for b in briefs][:2] == ["explored", "implemented"]
    assert spec_of("a brief with nothing for the stand-in") is None


def test_a_resumed_subagent_answers_its_newest_brief() -> None:
    first = [SYSTEM, user('AT-SUBAGENT {"reply": "explored"}'), {"role": "assistant", "content": "explored"}]
    text, calls, _ = subagent_answer([*first, user('AT-SUBAGENT {"reply": "resumed"}')])
    assert (text, calls) == ("resumed", [])


def test_the_stream_reads_as_vllm_s_with_the_relay_s_own_reader() -> None:
    scanner = AnswerScanner(streamed=True)
    for piece in stream("m", "", [("call_a", "write", {"filePath": "/x"}), ("call_b", "task", {"prompt": "p"})]):
        scanner.feed(piece)
    scanner.finish()
    answer = scanner.answer()
    assert scanner.ended and scanner.finish_reason == "tool_calls" and answer is not None
    assert [(c["id"], c["function"]["name"], json.loads(c["function"]["arguments"])) for c in answer["tool_calls"]] == [
        ("call_a", "write", {"filePath": "/x"}), ("call_b", "task", {"prompt": "p"})]  # fmt: skip


def test_a_trial_s_model_link_reaches_it_through_its_own_address_files(folder) -> None:
    async def go() -> tuple[int, str, int]:
        (folder / "key").write_text("test-key\n")
        model = ScriptedModel()
        await model.start()
        model.write_addresses(folder / "serve", "1")
        port = free_port()
        link = new_link(folder, port)
        try:
            await link.start_relay()
            await link.start_forwarder()
            chat = {"model": "x", "stream": True, "messages": [SYSTEM, user(message("b"))]}
            async with aiohttp.ClientSession() as client:
                async with client.post(f"http://127.0.0.1:{port}/glm/v1/chat/completions", json=chat) as r:
                    status, body = r.status, await r.read()
        finally:
            await link.stop()
            await model.stop()
        scanner = AnswerScanner(streamed=True)
        scanner.feed(body)
        scanner.finish()
        calls = (scanner.answer() or {}).get("tool_calls") or []
        return status, calls[0]["id"] if calls else "", len(model.requests)

    assert asyncio.run(go()) == (200, "call_w1", 1)
