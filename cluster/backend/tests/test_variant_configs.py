"""The six variant configs (ticket 16), as the template bundle/variant_configs.py makes them, against decisions.md.

Each variant's config is evaluated the way OpenCode 1.19.5 evaluates permission rules (opencode_rules.py): who the
frontier agent may call, each agent's tool list, which paths each agent may edit, and which commands the test role's
shell may run. The expected values come from decisions.md ("Variants", "Agents and tools", "Constants"), the model
servers in serve/serve.sh and the model link. They are this test's own statement of every variant's rules, not taken
from the template: taken from it, the test would agree with whatever the template does (deepening/09). Whether OpenCode
reads every key as meant shows only inside a container (check_config.py, the ticket 16 cluster check). Last, the
printout of the primary comparisons in bundle/README.md is the template's.
"""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from backend.enroot import FORWARDER_PORT, with_bundle
from backend.relay import ALLOWED_ROUTE
from backend.tests.opencode_rules import EDIT_TOOLS, callable_subagents, decision, hidden
from bundle.variant_configs import (BASELINE_VARIANT, SUBAGENT_MODEL, TEST_APPROVAL, VARIANTS, comparison, config,
                                    render)  # fmt: skip
from tasks.testfiles import read_patterns

TEST_FILE_PATTERNS = read_patterns()  # tasks/test-files.tsv (decisions.md, "Agents and tools")

CLUSTER = Path(__file__).resolve().parents[2]
VARIANTS_DIR = CLUSTER / "bundle" / "variants"  # bundle/variants/, built into /opt/bundle/variants
BUNDLE_README = CLUSTER / "bundle" / "README.md"
SERVE_SH = CLUSTER / "serve" / "serve.sh"
# OpenCode's own output cap as the bundle sets it for every command (bundle/offline.env). It sends the smaller of it and
# limit.output (provider/transform.ts), so the two must be equal (decisions.md, "Constants").
OFFLINE_ENV = with_bundle({}, (CLUSTER / "bundle" / "offline.env").read_text())
OUTPUT_TOKEN_MAX = int(OFFLINE_ENV["OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX"])

# decisions.md, "Agents and tools": who the frontier agent may call (permission.task).
CALLS = {"b": [], "p0": ["explore", "implement"], "p1": ["explore", "implement"], "p2": ["explore", "implement"],
         "p3": ["explore", "implement"], "p4": ["explore", "implement", "test"]}  # fmt: skip


def test_there_are_the_six_variants() -> None:
    assert list(VARIANTS) == ["b", "p0", "p1", "p2", "p3", "p4"]


@pytest.mark.parametrize("variant", CALLS)
def test_each_variant_s_frontier_agent_may_hand_work_to_exactly_its_roles(variant: str) -> None:
    assert callable_subagents(config(variant), "frontier") == CALLS[variant]


# The measures and the plugin check ask these two names, not the variants' own (ticket deepening/07).
def test_the_baseline_variant_is_the_one_whose_frontier_agent_hands_work_to_nobody() -> None:
    # GLOSSARY.md, "Baseline variant".
    assert [v for v in CALLS if not CALLS[v]] == [BASELINE_VARIANT]


def test_test_approval_is_p4_s_alone() -> None:
    # GLOSSARY.md, "Test approval".
    assert TEST_APPROVAL == {"p4"}


# context/variants/prompt-reference.md, "Files": each P variant's prompt is its parent's, byte for byte, and then its
# own block, so a comparison changes only what the child's block adds (decisions.md, "Protocol enforcement").
PARENT_PROMPTS = {"p0.md": "base.md", "p1.md": "p0.md", "p2.md": "p0.md", "p3.md": "p2.md", "p4.md": "p2.md"}


@pytest.mark.parametrize(("prompt", "parent"), PARENT_PROMPTS.items())
def test_each_variant_s_prompt_starts_with_its_parent_s_byte_for_byte_and_adds_a_block(prompt, parent) -> None:
    prompts = CLUSTER / "bundle" / "prompts"
    text, start = (prompts / prompt).read_bytes(), (prompts / parent).read_bytes()
    assert text.startswith(start)
    assert text[len(start) :].strip()


# The tools OpenCode 1.19.5 has for these models (tool/registry.ts; apply_patch only for GPT models, lsp and plan only
# behind experimental flags), with "invalid", OpenCode's answer to a call of a tool the agent hasn't got.
TOOLS = ["invalid", "question", "bash", "read", "glob", "grep", "edit", "write", "apply_patch", "task", "webfetch",
         "todowrite", "websearch", "skill", "lsp", "plan_exit"]  # fmt: skip


def permission(variant: str, agent: str) -> dict:
    """The agent's permission map in the variant's config."""
    return config(variant)["agent"][agent]["permission"]


def tool_list(variant: str, agent: str) -> list[str]:
    return [t for t in TOOLS if not hidden(permission(variant, agent), t)]


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_frontier_agent_keeps_every_tool_but_the_web_and_waiting_for_a_person(variant: str) -> None:
    # decisions.md, "Agents and tools": the frontier agent keeps every tool in every variant, so it can always check or
    # redo the subagent's work; B hands over to nobody, so its task tool goes. No web tools ("What a container can
    # reach"). OpenCode denies question and plan_* by default, and "*": "allow" would turn them back on: no one answers
    # a question in a trial, and plan mode would swap the frontier agent for OpenCode's read-only plan agent.
    rules = permission(variant, "frontier")
    task = ["task"] if CALLS[variant] else []

    assert tool_list(variant, "frontier") == ["invalid", "bash", "read", "glob", "grep", "edit", "write", "apply_patch",
                                              *task, "todowrite", "skill", "lsp"]  # fmt: skip
    for tool in ("question", "plan_enter", "plan_exit"):
        assert decision(rules, tool) == "deny", tool


# Paths as the edit tools ask them: relative to the repo, or leading out of it (tool/edit.ts, tool/write.ts).
SOURCE = ["lib/spack/spack/cmd/style.py", "repro.py", "src/pkg/testing.py", "contest.py"]
TESTS = ["tests/test_x.py", "lib/spack/spack/test/cmd/style.py", "test_x.py", "pkg/x_test.py", "conftest.py",
         "lib/conftest.py", "test/data/in.json"]  # fmt: skip
# Outside the repo, test-file names too: "*/test_*.py" would match "../tmp/test_x.py", so the patterns alone would
# reach outside.
OUTSIDE = ["../tmp/repro.py", "../root/notes.md", "../tmp/test_repro.py", "../tmp/tests/x.py", "../root/conftest.py"]
RESULT = "../handover/result.json"  # /handover/result.json from /testbed (decisions.md, "Returns")
# Each handover's own result file, /handover/<call id>-result.json, as the plugin names it in the subagent's calls
# before OpenCode checks them (ticket 34): with an id of vLLM's, and one of the plugin check's scripted model.
OWN_RESULTS = ["../handover/chatcmpl-tool-802ce857ded9e33c-result.json", "../handover/call_sub_3f2a9c1b-result.json"]
IN_HANDOVER = ["../handover/notes.json", "../handover/result.json.bak"]  # beside them: no result file


def edits(variant: str, agent: str, paths: list[str]) -> set[str | None]:
    """What the agent's rules decide for an edit of each path, by every edit tool."""
    rules = permission(variant, agent)
    return {decision(rules, tool, path) for path in paths for tool in EDIT_TOOLS}


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_frontier_agent_s_rules_let_it_edit_anywhere_outside_logs_since_its_lock_is_the_plugin_s(variant) -> None:
    # The edit lock lifts after the first implement return (decisions.md, "Agents and tools"), which no permission rule
    # can do: the plugin keeps it (ticket 17). Ticket 11's rule, which refused every edit for the whole trial, is gone.
    assert edits(variant, "frontier", SOURCE + TESTS + OUTSIDE + [RESULT]) == {"allow"}


# The protocol plugin's options per variant (decisions.md, "Agents and tools" and "Protocol enforcement"): the neutral
# task description in P0-P4, the edit lock in P0-P4, the lock's exemption for test files in P3, in P4 test and
# implement in separate sessions, and in P3 and P4 contract tests before the first implement handover, in P4 from a
# test handover that returned (tickets 30, 33). In P2-P4 the brief template and the result file, with each role's schema
# (ticket 18). Every variant, B included, saves diffs with the git-ignored test files in them (ticket 19), so all six
# carry the same overhead.
EXPLORE_SCHEMA = "{file:../prompts/explore-return.schema.json}"
SCHEMA = "{file:../prompts/return.schema.json}"
STRUCTURE = {"brief_sections": ["Goal", "Relevant files", "Constraints", "Done when"],
             "result_file": "/handover/result.json",
             "return_schemas": {"explore": EXPLORE_SCHEMA, "implement": SCHEMA}}  # fmt: skip
P_OPTIONS = {
    "p0": {}, "p1": {}, "p2": STRUCTURE,
    "p3": STRUCTURE | {"lock_exempt": TEST_FILE_PATTERNS, "tests_first": True},
    "p4": STRUCTURE | {"separate_sessions": ["test", "implement"], "tests_first": True, "tests_from": ["test"],
                       "return_schemas": {"explore": EXPLORE_SCHEMA, "implement": SCHEMA, "test": SCHEMA}},
}  # fmt: skip


@pytest.mark.parametrize("variant", VARIANTS)
def test_every_variant_loads_the_protocol_plugin_from_the_bundle(variant: str) -> None:
    [[path, options]] = config(variant)["plugin"]

    assert (VARIANTS_DIR / path).resolve() == CLUSTER / "bundle" / "plugin" / "protocol.js"
    assert options["test_files"] == TEST_FILE_PATTERNS


def test_b_s_plugin_locks_nothing_and_describes_no_task_tool() -> None:
    [[_, options]] = config("b")["plugin"]

    assert options == {"edit_lock": False, "test_files": TEST_FILE_PATTERNS}


@pytest.mark.parametrize("variant", P_OPTIONS)
def test_every_p_variant_s_plugin_has_its_options(variant: str) -> None:
    [[_, options]] = config(variant)["plugin"]
    every_p = {"task_description": "{file:../prompts/task.md}", "edit_lock": True, "lock_exempt": [],
               "separate_sessions": [], "tests_first": False, "tests_from": [], "brief_sections": [],
               "result_file": "", "return_schemas": {}, "test_files": TEST_FILE_PATTERNS}

    assert options == every_p | P_OPTIONS[variant]


@pytest.mark.parametrize("variant", ["p2", "p3", "p4"])
def test_the_brief_check_asks_for_the_headings_the_frontier_agent_s_prompt_names(variant: str) -> None:
    [[_, options]] = config(variant)["plugin"]
    prompt = (VARIANTS_DIR / f"../prompts/{variant}.md").read_text()
    headings = [line.removeprefix("## ") for line in prompt.splitlines() if line.startswith("## ")]

    assert options["brief_sections"] == headings


def serve_setting(name: str) -> str:
    """A setting of the model servers' job: NAME=value, or its default in NAME="${NAME:-value}"."""
    text = SERVE_SH.read_text()
    found = re.search(rf'^{name}="\$\{{{name}:-([^}}]*)\}}"', text, re.M) or re.search(rf"^{name}=(\S+)", text, re.M)
    assert found, f"{name} isn't set in serve.sh"
    return found[1]


ROLE_CASES = [(variant, role) for variant, roles in CALLS.items() for role in roles]


@pytest.mark.parametrize(("variant", "role"), ROLE_CASES)
def test_every_role_is_a_subagent_on_the_qwen_server_with_its_own_prompt_and_description(variant, role) -> None:
    agent = config(variant)["agent"][role]
    files = [re.fullmatch(r"\{file:(\.\./prompts/[\w.-]+)\}", part) for part in agent["prompt"].split("\n\n")]

    assert agent["mode"] == "subagent"
    assert agent["model"] == f"qwen/{serve_setting('QWEN_MODEL')}"  # a subagent's own model wins over its caller's
    assert all(file and (VARIANTS_DIR / file[1]).resolve().read_text().strip() for file in files)
    assert agent["description"].strip()  # the line the frontier agent's task tool shows for the role


@pytest.mark.parametrize(("variant", "role"), ROLE_CASES)
def test_every_role_s_map_starts_with_deny_and_answers_calls_of_tools_it_hasn_t_got(variant: str, role: str) -> None:
    # A call of a tool the agent hasn't got is repaired into a call of "invalid", which tells the model so
    # (session/llm.ts). OpenCode never offers it to the model, but hides it like any tool under "*": "deny".
    rules = permission(variant, role)

    assert next(iter(rules.items())) == ("*", "deny")
    assert decision(rules, "invalid") == "allow"


READ_ONLY = ["invalid", "read", "glob", "grep"]
WITH_EDITS = ["invalid", "read", "glob", "grep", "edit", "write", "apply_patch"]
WITH_SHELL = ["invalid", "bash", "read", "glob", "grep", "edit", "write", "apply_patch"]


@pytest.mark.parametrize("variant", ["p0", "p1"])
def test_in_p0_and_p1_explore_can_only_read_and_search(variant: str) -> None:
    # No shell: a shell can write any file (decisions.md, "Agents and tools").
    assert tool_list(variant, "explore") == READ_ONLY


@pytest.mark.parametrize("variant", ["p2", "p3", "p4"])
def test_from_p2_on_explore_also_writes_its_return_to_its_own_result_file_and_nothing_else(variant: str) -> None:
    # P2-P4: every subagent writes its return as /handover/result.json (decisions.md, "Returns"), which the plugin turns
    # into its handover's own file before OpenCode checks the call (ticket 34). The path the prompt names is no longer
    # open: a call the plugin didn't rename would share it with another explore handover running at the same time.
    assert tool_list(variant, "explore") == WITH_EDITS
    assert edits(variant, "explore", OWN_RESULTS) == {"allow"}
    assert edits(variant, "explore", SOURCE + TESTS + OUTSIDE + [RESULT] + IN_HANDOVER) == {"deny"}


@pytest.mark.parametrize("variant", ["p0", "p1", "p2", "p3", "p4"])
def test_implement_edits_and_uses_the_shell_in_and_outside_the_repo(variant: str) -> None:
    # Writes outside the repo stay open (your choice, 2026-11-30): scratch files that can't go to /tmp would land in
    # the repo and enter the code change.
    assert tool_list(variant, "implement") == WITH_SHELL
    assert edits(variant, "implement", SOURCE + OUTSIDE + [RESULT] + OWN_RESULTS) == {"allow"}


@pytest.mark.parametrize(("variant", "expected"), [("p0", "allow"), ("p1", "allow"), ("p2", "allow"),
                                                   ("p3", "deny"), ("p4", "deny")])  # fmt: skip
def test_in_p3_and_p4_implement_can_t_edit_test_files(variant: str, expected: str) -> None:
    assert edits(variant, "implement", TESTS) == {expected}


def test_the_test_role_edits_test_files_and_its_own_result_file_only() -> None:
    assert tool_list("p4", "test") == WITH_SHELL
    assert edits("p4", "test", TESTS + OWN_RESULTS) == {"allow"}
    assert edits("p4", "test", SOURCE + OUTSIDE + [RESULT] + IN_HANDOVER) == {"deny"}


# Each command as OpenCode 1.19.5 asks the bash permission for it: every command of the parsed line on its own, with
# its redirections (tool/shell.ts: source, commands). So "pytest -q | tail -5" asks for "pytest -q" and "tail -5".
TEST_RUNS = ["pytest", "pytest tests/test_x.py -q", "pytest -x -k 'not slow' tests", "python -m pytest tests",
             "python3 -m pytest -q"]  # fmt: skip
# Its errors into its output, which writes no file: the pilot's test subagents had 10-12 such calls refused per P4 trial
# (ticket 24).
TEST_RUNS_ERRORS_TO_OUTPUT = ["pytest 2>&1", "pytest tests/test_x.py -q 2>&1", "python -m pytest tests 2>&1",
                              "python3 -m pytest -q 2>&1"]  # fmt: skip
OTHER = ["pytest tests > out.txt", "pytest -q >> log.txt", "tail -5", "touch src/x.py",
         "rm -rf tests", "python -c 'open(\"x\", \"w\").write(\"\")'", "sed -i s/a/b/ src/x.py", "python repro.py",
         "PYTHONPATH=. pytest", "tee tests/out.txt"]  # fmt: skip
# A file written all the same, or 2>&1 after a command that isn't a test run.
OTHER_REDIRECTIONS = ["pytest tests > out.txt 2>&1", "pytest -q >out.txt 2>&1", "pytest -q 2>&1 > out.txt",
                      "pytest -q 2>&1 >> log.txt", "pytest -q 2> err.txt", "pytest -q &> out.txt", "pytest -q 2>&1>x",
                      "rm -rf tests 2>&1", "python repro.py 2>&1", "touch src/x.py 2>&1",
                      "sed -i s/a/b/ src/x.py 2>&1"]  # fmt: skip


def test_the_test_role_s_shell_runs_pytest_and_nothing_else() -> None:
    # decisions.md, "Agents and tools": its shell runs exact test commands only, because a general shell can write any
    # file. A redirection would write one too.
    rules = permission("p4", "test")

    assert {c: decision(rules, "bash", c) for c in TEST_RUNS} == dict.fromkeys(TEST_RUNS, "allow")
    assert {c: decision(rules, "bash", c) for c in OTHER} == dict.fromkeys(OTHER, "deny")


def test_the_test_role_s_test_runs_may_send_their_errors_to_their_output() -> None:
    rules = permission("p4", "test")
    runs = TEST_RUNS_ERRORS_TO_OUTPUT

    assert {c: decision(rules, "bash", c) for c in runs} == dict.fromkeys(runs, "allow")


def test_the_test_role_s_shell_writes_no_file_with_2_and_1_nor_runs_anything_else() -> None:
    rules = permission("p4", "test")

    assert {c: decision(rules, "bash", c) for c in OTHER_REDIRECTIONS} == dict.fromkeys(OTHER_REDIRECTIONS, "deny")


FOLDERS = ["/logs/*", "/logs/agent/*", "/logs/agent/opencode/xdg-data/opencode/*", "/logs/verifier/*", "/tmp/*",
           "/root/*", "/opt/conda/envs/testbed/lib/python3.12/site-packages/*", "/logsbook/*",
           "/handover/*"]  # fmt: skip


@pytest.mark.parametrize("variant", VARIANTS)
def test_every_agent_s_file_tools_stay_out_of_logs_and_repeated_calls_are_allowed(variant: str) -> None:
    # OpenCode asks external_directory with the folder of the file outside the repo, as "<folder>/*". Its own default
    # for this and for doom_loop (the same call three times) is "ask", which Harbor answers with yes: "allow" is that
    # behaviour, written out, for every role as for the frontier agent (decisions.md, "Agents and tools").
    for agent in ["frontier", *CALLS[variant]]:
        rules = permission(variant, agent)
        assert {f: decision(rules, "external_directory", f) for f in FOLDERS} == {
            f: "deny" if f.startswith("/logs/") else "allow" for f in FOLDERS}, agent  # fmt: skip
        assert decision(rules, "doom_loop") == "allow", agent


def told(variant: str, role: str) -> str:
    """The role's prompt as OpenCode puts it together: each {file:...} replaced by that file's text, trimmed."""
    return re.sub(r"\{file:([^}]+)\}", lambda m: (VARIANTS_DIR / m[1]).resolve().read_text().strip(),
                  config(variant)["agent"][role]["prompt"])  # fmt: skip


@pytest.mark.parametrize(("variant", "role"), [c for c in ROLE_CASES if c[0] in ("p0", "p1")])
def test_in_p0_and_p1_a_role_s_prompt_says_its_last_message_is_the_return(variant: str, role: str) -> None:
    assert told(variant, role).splitlines()[-1] == (
        "Keep working until the task is done. Your last message is the only thing the caller gets back.")


@pytest.mark.parametrize(("variant", "role"), [c for c in ROLE_CASES if c[0] in ("p2", "p3", "p4")])
def test_from_p2_on_a_role_s_prompt_ends_with_the_result_file_and_the_schema_its_return_is_checked_with(
    variant: str, role: str
) -> None:
    [[_, options]] = config(variant)["plugin"]
    schema_file = re.fullmatch(r"\{file:(.+)\}", options["return_schemas"][role])
    assert schema_file
    schema = (VARIANTS_DIR / schema_file[1]).resolve().read_text().strip()
    fields = json.loads(schema)["required"]
    before, pasted, after = told(variant, role).partition(schema)

    assert pasted
    # Your choice, 2026-12-01 (ticket 18): the first real subagents put /testbed in front of the path.
    assert before.endswith(f"Then write your return to {options['result_file']}, as JSON\n"
                           "that matches the schema below. The file is outside the repository: its path starts with\n"
                           "/handover, not with /testbed. The schema:\n\n")  # fmt: skip
    assert after == ("\n\nThe caller gets only this file, not your messages. A return that doesn't match the schema "
                     "is\nrejected, and you'll be asked to write it again.")  # fmt: skip
    assert "last message" not in before
    assert fields[1] == ("findings" if role == "explore" else "summary")


def test_in_p3_and_p4_implement_is_told_it_can_t_change_test_files() -> None:
    # Your choice, 2026-11-30: as p0.md states the edit lock, so the agent doesn't find out by hitting a refusal.
    prompts = {v: told(v, "implement").splitlines() for v in ["p0", "p1", "p2", "p3", "p4"]}
    closed = ["You can't change test files, though: files in a tests/ or test/ folder, and files named test_*.py,",
              "*_test.py or conftest.py."]  # fmt: skip

    assert prompts["p3"] == prompts["p4"]
    assert [line for line in prompts["p3"] if line not in prompts["p2"]] == closed
    assert [line for line in prompts["p2"] if line not in prompts["p3"]] == []
    for v in ["p0", "p1", "p2"]:
        assert not set(closed) & set(prompts[v])


PROMPTS = {"b": "base.md", "p0": "p0.md", "p1": "p1.md", "p2": "p2.md", "p3": "p3.md", "p4": "p4.md"}


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_frontier_agent_is_the_default_agent_in_opencode_s_primary_mode_with_its_variant_s_prompt(variant) -> None:
    c = config(variant)

    assert c["default_agent"] == "frontier"  # Harbor starts OpenCode without --agent
    assert c["agent"]["frontier"]["mode"] == "primary"
    assert c["agent"]["frontier"]["prompt"] == f"{{file:../prompts/{PROMPTS[variant]}}}"


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_built_in_general_subagent_and_the_title_call_are_off(variant: str) -> None:
    agents = config(variant)["agent"]

    assert agents["general"] == {"disable": True}
    assert agents["title"] == {"disable": True}


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_frontier_model_is_named_only_by_the_trial_job(variant: str) -> None:
    # Harbor passes it as --model, which wins over any model in the config; so switching from Qwen to GLM changes one
    # address, the job's -m.
    c = config(variant)

    assert "model" not in c and "small_model" not in c
    assert "model" not in c["agent"]["frontier"]


@pytest.mark.parametrize("variant", VARIANTS)
def test_both_providers_reach_their_server_through_the_forwarder_and_the_relay(variant: str) -> None:
    providers = config(variant)["provider"]

    assert sorted(providers) == ["glm", "qwen"]
    for name, provider in providers.items():
        url = provider["options"]["baseURL"]
        assert url == f"http://127.0.0.1:{FORWARDER_PORT}/{name}/v1"
        route = ALLOWED_ROUTE.fullmatch(urlsplit(url).path + "/chat/completions")
        assert route is not None and route[1] == name
        assert provider["npm"] == "@ai-sdk/openai-compatible"  # built into OpenCode: nothing to install


@pytest.mark.parametrize("variant", VARIANTS)
def test_each_provider_offers_the_models_its_server_serves(variant: str) -> None:
    providers = config(variant)["provider"]

    glm = [serve_setting("GLM_FP8_MODEL"), serve_setting("GLM_NVFP4_MODEL")]

    assert sorted(providers["glm"]["models"]) == sorted(glm)
    assert sorted(providers["qwen"]["models"]) == [serve_setting("QWEN_MODEL")]
    assert SUBAGENT_MODEL == f"qwen/{serve_setting('QWEN_MODEL')}"


@pytest.mark.parametrize("variant", VARIANTS)
def test_every_model_gets_the_server_s_context_length_opencode_s_output_cap_and_its_reasoning_back(variant) -> None:
    # decisions.md, "Constants". The reasoning goes back in each earlier assistant message's reasoning_content, which
    # vLLM 0.34.0 takes as `reasoning` and hands to the chat template (the model link's README has the details).
    models = [m for p in config(variant)["provider"].values() for m in p["models"].values()]

    for model in models:
        assert model["limit"] == {"context": int(serve_setting("MAX_MODEL_LEN")), "output": OUTPUT_TOKEN_MAX}
        assert model["interleaved"] == {"field": "reasoning_content"}


@pytest.mark.parametrize("variant", VARIANTS)
def test_slow_answers_under_load_get_half_an_hour_before_opencode_gives_up(variant: str) -> None:
    # OpenCode's own limits are 5 minutes for the answer's headers and between two streamed chunks (provider.ts,
    # timeoutFetch); a long prompt waiting in the server's queue could pass them, and OpenCode would retry it.
    for provider in config(variant)["provider"].values():
        assert provider["options"]["headerTimeout"] == provider["options"]["chunkTimeout"] == 30 * 60 * 1000
        assert "timeout" not in provider["options"]  # no limit on a whole answer, as before


def test_every_agent_has_one_and_the_same_step_cap_in_every_variant() -> None:
    # decisions.md, "Constants": one cap for the frontier agent, and per handover the same one for each role.
    caps = {(v, agent): spec.get("steps") for v in VARIANTS for agent, spec in config(v)["agent"].items()
            if agent not in ("general", "title")}  # fmt: skip

    assert len(caps) == 6 + 11  # the frontier agents and the roles
    assert len(set(caps.values())) == 1
    assert isinstance(caps["b", "frontier"], int) and caps["b", "frontier"] > 0


@pytest.mark.parametrize("variant", VARIANTS)
def test_compaction_is_on_without_pruning(variant: str) -> None:
    assert config(variant)["compaction"] == {"auto": True, "prune": False}


@pytest.mark.parametrize("variant", VARIANTS)
def test_every_file_reference_resolves_inside_the_bundle(variant: str) -> None:
    # OpenCode replaces {file:...} with the file's text, relative to the config's folder (config/variable.ts).
    references = re.findall(r"\{file:([^}]+)\}", json.dumps(config(variant)))

    # The frontier agent's prompt and the description (P0-P4); per role its prompt, from P2 on in three parts, and its
    # schema for the plugin.
    per_role = 4 if variant in ("p2", "p3", "p4") else 1
    assert len(references) == 1 + bool(CALLS[variant]) + per_role * len(CALLS[variant])
    for reference in references:
        target = (VARIANTS_DIR / reference).resolve()
        assert target.is_relative_to(CLUSTER / "bundle") and target.is_file(), reference


def test_the_bundle_holds_no_prompt_file_that_no_config_uses() -> None:
    used = {Path(r).name for v in VARIANTS for r in re.findall(r"\{file:([^}]+)\}", json.dumps(config(v)))}

    assert sorted(p.name for p in (CLUSTER / "bundle" / "prompts").iterdir()) == sorted(used)


def test_the_bundle_holds_exactly_the_template_s_six_configs() -> None:
    # What setup/build-bundle.sh copies to /opt/bundle/variants/. After a change to the template:
    # `uv run python -m bundle.variant_configs` from cluster/ writes them anew.
    assert sorted(p.name for p in VARIANTS_DIR.iterdir()) == [f"{v}.json" for v in VARIANTS]
    for variant in VARIANTS:
        assert json.loads((VARIANTS_DIR / f"{variant}.json").read_text()) == config(variant), variant
        assert (VARIANTS_DIR / f"{variant}.json").read_text() == render(config(variant)), variant


def test_the_bundle_readme_shows_what_the_template_prints_for_the_primary_comparisons() -> None:
    # bundle/README.md, "How the variants differ", has the printout pasted in its code block. After a change to the
    # template or to COMPARISONS, paste what `uv run python -m bundle.variant_configs` prints below its "wrote" line
    # and the blank line after it.
    pasted = re.search(r"^### How the variants differ\n.*?^```\n(.*?)^```$", BUNDLE_README.read_text(), re.M | re.S)

    assert pasted, "bundle/README.md has no code block under \"How the variants differ\""
    assert pasted[1].splitlines() == comparison()
