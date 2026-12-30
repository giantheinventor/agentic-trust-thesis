"""The protocol plugin (bundle/plugin/, tickets 17, 18, 19, 30, 33 and 34) from the Python tests: its own tests under
Node, its matcher against the Python copy that the grader and the P3/P4 permission maps' tests use, its names against
the template's, the cluster check's and the parser's, its file names against the trial-folder module's, and the cluster
check's P3 and P4 scenarios played through it, so that a mistake in them shows before a cluster job runs.

Node runs the plugin on the laptop; inside the trial, OpenCode's own runtime (Bun) does. Skipped where Node is missing.
"""

import itertools
import json
import re
import shutil
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any

import pytest
from harbor.models.trial.paths import EnvironmentPaths, TrialPaths

from backend.tests.check_plugin import READ_TOOLS, REFUSED_BY_PLUGIN, REPROMPTS, WRITE_TOOLS, own_result_file
from backend.tests.scripted_model import (EXISTING_TEST_FILE, EXISTING_TESTS, FAILED, NEW_TEST_FUNCTIONS,
                                          NO_TEXT_MESSAGE, PAIR, REPO, REPORT_FAILURE_TEXT, REPROMPT_START, SCENARIO_OF,
                                          SCENARIOS, expected_outcomes, spec_of)  # fmt: skip
from bundle.variant_configs import MISPLACED_PLACES, RESULT_FILE, ROLES, TESTS_FIRST_FOR, config, plugin_options
from parser.diffs import DIFF_ROLES, EDIT_TOOLS
from parser.steps import COMPACTION
from tasks.testfiles import SKIPPED_FOLDERS, match, read_patterns
from trial_folder import DIFFS, PROTOCOL_LOG, REFUSAL_RULES, SHELL
from trial_folder import RETURNS as SAVED_RETURNS

BUNDLE = Path(__file__).resolve().parents[2] / "bundle"
PLUGIN = BUNDLE / "plugin" / "protocol.js"
# For a script that reads returns.js's exports too: they are there as `returns`
WITH_RETURNS = f"import * as returns from {json.dumps((PLUGIN.parent / 'returns.js').as_uri())}\n"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node isn't installed")


def node(script: str, data: object = None) -> Any:
    """Run an ES module script with the plugin's exports as `plugin` and `data` as `data`; returns what it prints."""
    module = f"import * as plugin from {json.dumps(PLUGIN.as_uri())}\nconst data = {json.dumps(data)}\n{script}"
    done = subprocess.run([NODE or "node", "--input-type=module", "-e", module], capture_output=True, text=True,
                          check=True, timeout=60)  # fmt: skip
    return json.loads(done.stdout)


def test_the_plugin_s_own_tests_pass() -> None:
    done = subprocess.run([NODE or "node", "--test", str(BUNDLE / "tests" / "protocol.test.mjs")], capture_output=True,
                          text=True, timeout=120)  # fmt: skip
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]


# Paths a frontier agent might edit, relative to the repo as OpenCode's edit permission sees them, with the ones that
# need care: a pattern's name outside the repo, look-alike folders, regex characters, a trailing " *".
PATHS = ["tests/test_x.py", "lib/a/tests/b.py", "tests_old/x.py", "test/data.json", "src/test/x.py", "test_x.py",
         "pkg/test_x.py", "x_test.py", "pkg/x_test.py", "conftest.py", "lib/conftest.py", "contest.py",
         "../tmp/test_x.py", "../tmp/tests/x.py", "src/module.py", "a+b/(c)[d].py", "ls -la", "ls", "a.py"]  # fmt: skip
PATTERNS = [*read_patterns(), "*", "**", "../*", "ls *", "a?py", "a+b/(c)[d].py", "src/*.py"]


def test_the_matcher_decides_every_path_and_pattern_as_the_python_copy_does() -> None:
    pairs = list(itertools.product(PATHS, PATTERNS))
    got = node("console.log(JSON.stringify(data.map(([p, q]) => plugin.wildcard(p, q))))", pairs)

    assert got == [match(path, pattern) for path, pattern in pairs]


def test_regrading_leaves_out_the_folders_the_plugin_leaves_out() -> None:
    # Test files there are no contract tests, for the plugin and for regrading (regrade/split.py; deepening/10).
    skipped = node("console.log(JSON.stringify(plugin.SKIPPED))")

    assert frozenset(skipped) == SKIPPED_FOLDERS


def test_the_plugin_s_names_are_the_template_s() -> None:
    got = node("console.log(JSON.stringify([plugin.FRONTIER, plugin.LOCK_LIFTED_BY, plugin.default.id, "
               "plugin.PARALLEL_ROLES]))")  # fmt: skip
    frontier, lifted_by, plugin_id, parallel = got

    assert frontier == config("p0")["default_agent"] == "frontier"
    assert all(lifted_by in ROLES[v] for v in ROLES if ROLES[v])
    assert parallel == ["explore"]  # the role the check's scenarios run at once (scripted_model.at_once)
    assert plugin_id


def test_the_role_regrading_grades_is_the_one_contract_tests_first_holds_back() -> None:
    # Regrading grades each implement handover, and in P3 and P4 the first one's before.diff holds the contract tests
    # (regrade/trial.py; deepening/09)
    role = node("console.log(JSON.stringify(plugin.TESTS_FIRST_FOR))")

    assert role == TESTS_FIRST_FOR


def test_the_check_s_refusal_start_and_the_rules_its_scenarios_expect_are_the_plugin_s() -> None:
    refused, rules = node("console.log(JSON.stringify([plugin.REFUSED, plugin.RULES]))")
    expected = {c.expect for scenario in SCENARIOS.values() for step in scenario for c in step}

    assert refused == REFUSED_BY_PLUGIN
    assert expected - {"ran", PAIR, FAILED} <= set(rules)
    assert "one-handover-at-a-time" in rules  # what the PAIR expects of one of its two (expected_outcomes)


def test_the_rules_the_trial_folder_module_names_are_the_ones_a_refusal_names_in_the_plugin_s_log() -> None:
    # The measures count the refusals by them (measures/handovers.py, RULES), and the plugin check picks some refusals
    # by them (deepening/09)
    rules = node("console.log(JSON.stringify(plugin.RULES))")

    assert tuple(rules) == REFUSAL_RULES


def test_the_trial_folder_module_s_and_the_parser_s_diff_names_are_the_plugin_s() -> None:
    shell, roles, tools = node("console.log(JSON.stringify([plugin.SHELL, plugin.DIFF_ROLES, plugin.LOCKED_TOOLS]))")

    assert shell == SHELL
    assert tuple(roles) == DIFF_ROLES
    assert tuple(tools) == EDIT_TOOLS


def test_the_agent_of_opencode_s_compaction_calls_is_one_the_plugin_leaves_out_of_a_session_s_roles() -> None:
    # The parser's (parser/steps.py), which the plugin check takes too (deepening/09)
    hidden = node("console.log(JSON.stringify(plugin.HIDDEN_AGENTS))")

    assert COMPACTION in hidden


def test_the_plugin_s_file_names_are_the_trial_folder_module_s() -> None:
    # The plugin keeps its own names (deepening/04): its log in the container, and its folders next to it. Harbor
    # mounts the trial folder's agent/ there.
    log, diffs, saved_returns = node(WITH_RETURNS + "console.log(JSON.stringify([plugin.DEFAULT_LOG, plugin.DIFFS, "
                                     "returns.RETURNS]))")  # fmt: skip
    in_container = PurePosixPath(log).relative_to(EnvironmentPaths.agent_dir)
    agent = TrialPaths(Path("trial")).agent_dir.relative_to("trial")

    assert agent / in_container == PROTOCOL_LOG
    assert PROTOCOL_LOG.parent / diffs == DIFFS
    assert PROTOCOL_LOG.parent / saved_returns == SAVED_RETURNS


def test_the_checks_copies_of_the_plugin_s_names_for_returns_are_the_plugin_s() -> None:
    names = ["REPROMPTS", "NO_TEXT_MESSAGE", "REPORT_FAILURE", "READS", "WRITES"]  # the folder: the module's, above
    got = node(WITH_RETURNS + f"console.log(JSON.stringify([{', '.join(f'returns.{n}' for n in names)}]))")

    assert got == [REPROMPTS, NO_TEXT_MESSAGE, REPORT_FAILURE_TEXT, list(READ_TOOLS), list(WRITE_TOOLS)]
    assert REPROMPT_START in (BUNDLE / "plugin" / "returns.js").read_text()
    ids = ["chatcmpl-tool-802ce857ded9e33c", "call_x1", "../é", "a b"]
    own = node(WITH_RETURNS + f"console.log(JSON.stringify({json.dumps(ids)}.map((id) => "
               f"returns.ownResultFile({json.dumps(RESULT_FILE)}, id))))")  # fmt: skip
    assert own == [own_result_file(i) for i in ids]


def test_the_places_in_the_repo_a_misplaced_result_file_is_looked_for_are_the_plugin_s() -> None:
    # The plugin moves a result file found there out of the repo (ticket 18). The measures leave such a file out of the
    # code change (measures/trial.py), and the check's scenarios put one at each place (scripted_model.py, MISPLACED;
    # deepening/09).
    places = node(WITH_RETURNS + f"console.log(JSON.stringify(returns.misplacedPlaces({json.dumps(RESULT_FILE)})))")

    assert tuple(places) == MISPLACED_PLACES


def test_the_plugin_s_own_files_import_nothing_but_each_other_and_the_standard_library() -> None:
    # Its folder is all the bundle has of it, and it runs offline. ajv.js is Ajv with its dependencies in one file.
    files = {p.name: p.read_text() for p in PLUGIN.parent.glob("*.js")}
    imports = {name: set(re.findall(r'^(?:import|export) [^"\']*?from "([^"]+)"', text, re.M))
               for name, text in files.items()}  # fmt: skip

    assert sorted(files) == ["ajv.js", "brief.js", "protocol.js", "returns.js"]
    for name, found in imports.items():
        assert all(i.startswith("node:") or (PLUGIN.parent / i).is_file() for i in found), (name, found)
    assert imports["ajv.js"] == set()


# Plays a scenario of the cluster check on a small repo, through the hooks in the order OpenCode calls them: the calls
# of one answer start together, each let through or refused before any of them has ended (technical-notes.md, "Plugin
# hooks"); then the shell commands run, the writes that aren't refused write, and a subagent writes what its brief says.
# Prints each call's outcome ("ran" or the rule, and the message), and the contract-tests-met lines.
PLAY = r"""
import { execFileSync } from "node:child_process"
import fs from "node:fs"
import path from "node:path"
const repo = path.join(data.folder, "repo")
const here = (text) => text.replaceAll(data.repo, repo)
const put = (file, text) => {
  fs.mkdirSync(path.dirname(here(file)), { recursive: true })
  fs.writeFileSync(here(file), text)
}
const sh = (command) => execFileSync("sh", ["-c", here(command)], { cwd: repo })
fs.mkdirSync(repo)
sh("git init -q && git config user.email check@example.com && git config user.name check")
put(`${data.repo}/src/x.py`, "x = 1\n")
sh("git add -A && git commit -q -m start")
put(data.existing[0], data.existing[1])
const log = path.join(data.folder, "agent", "protocol.jsonl")
const lines = () => fs.readFileSync(log, "utf8").trim().split("\n").map((l) => JSON.parse(l))
const { hooks, ready } = plugin.createProtocol({ directory: repo, worktree: repo }, { ...data.options, log })
await ready
const sessions = {}
const outcomes = {}
for (const step of data.steps) {
  await hooks["chat.params"]({ sessionID: "root", agent: "frontier" }, {})
  const started = []
  for (const { label, id, tool, args, spec } of step) {
    const call = { tool, sessionID: "root", callID: id }
    if (args.task_id) args.task_id = args.task_id.replace(/\{session:(\w+)\}/, (_, named) => sessions[named])
    try {
      const given = args.filePath ? { ...args, filePath: here(args.filePath) } : args
      await hooks["tool.execute.before"](call, { args: given })
      outcomes[label] = ["ran", null]
      started.push({ label, call, tool, args, spec })
    } catch (error) {
      outcomes[label] = [lines().findLast((l) => l.callID === id)?.rule ?? null, error.message]
    }
  }
  for (const { label, call, tool, args, spec } of started) {
    const output = { title: "", output: "", metadata: {} }
    if (tool === "bash") sh(args.command)
    if (tool === "write") put(args.filePath, args.content)
    if (tool === "task") {
      sessions[label] = args.task_id ?? `ses_${label}`
      await hooks["chat.params"]({ sessionID: sessions[label], agent: args.subagent_type }, {})
      if (spec.write) put(spec.write, spec.content ?? "# written by a scripted subagent\n")
      output.metadata.sessionId = sessions[label]
      const text = `<task_result>\n${spec.reply}\n</task_result>`
      output.output = `<task id="${sessions[label]}" state="completed">\n${text}\n</task>`
    }
    await hooks["tool.execute.after"]({ ...call, args }, output)
  }
}
console.log(JSON.stringify({ outcomes, met: lines().filter((l) => l.event === "contract-tests-met") }))
"""


@pytest.mark.parametrize("variant", sorted(NEW_TEST_FUNCTIONS))
def test_the_cluster_check_s_contract_test_scenarios_end_on_the_laptop_as_they_say(
        variant: str, tmp_path: Path) -> None:  # fmt: skip
    steps = SCENARIOS[SCENARIO_OF[variant]]
    expected = {c.label: want for step in steps for c, want in zip(step, expected_outcomes(step))}
    # Without the result file: here a return is the subagent's text.
    options = {k: v for k, v in plugin_options(variant).items() if k not in ("result_file", "return_schemas")}
    played = node(PLAY, {
        "folder": str(tmp_path), "repo": REPO, "options": options, "existing": [EXISTING_TEST_FILE, EXISTING_TESTS],
        "steps": [[{"label": c.label, "id": c.id, "tool": c.tool, "args": c.args,
                    "spec": spec_of(c.args.get("prompt", ""))} for c in step] for step in steps],
    })  # fmt: skip
    calls = [c for step in steps for c in step]

    assert {c.label: played["outcomes"][c.label][0] for c in calls} == expected
    worded = {c.label: c.says for c in calls if c.says and expected[c.label] != "ran"}
    assert worded and {label: played["outcomes"][label][1] for label in worded} == worded
    assert [line["new_test_functions"] for line in played["met"]] == [NEW_TEST_FUNCTIONS[variant]]
