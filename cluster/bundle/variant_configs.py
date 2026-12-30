"""The OpenCode configs of the six variants, B and P0-P4, from one template (ticket 16).

Written against OpenCode 1.19.5's source (tag v1.19.5, commit 810c0eb), not the live docs. bundle/README.md, "The
variant configs", says what each key does and why. From cluster/:

    uv run python -m bundle.variant_configs

writes bundle/variants/<variant>.json for all six, which setup/build-bundle.sh copies into the bundle, and prints how
the configs differ in each primary comparison (decisions.md, "Variants"). Standard library only.
"""

import json
import posixpath
from pathlib import Path

from tasks.testfiles import read_patterns

VARIANTS = ("b", "p0", "p1", "p2", "p3", "p4")
# The baseline variant: the frontier agent works alone (GLOSSARY.md). Not called BASELINE, which in regrade/runs.py is
# the run of the contract tests on the original code.
BASELINE_VARIANT = "b"
VARIANTS_FOLDER = Path(__file__).parent / "variants"
# The primary comparisons (decisions.md, "Variants"): the variant, the one it's compared with, what that shows.
COMPARISONS = (
    ("p0", "b", "delegating at all"),
    ("p1", "p0", "the reliance instruction"),
    ("p2", "p0", "structure: the brief template and its check, the result file and its re-prompts"),
    ("p3", "p2", "a test contract written by the frontier agent"),
    ("p4", "p3", "who writes the contract tests"),
)

# The roles each variant's frontier agent may call (decisions.md, "Agents and tools": permission.task).
ROLES: dict[str, tuple[str, ...]] = {
    "b": (),
    "p0": ("explore", "implement"),
    "p1": ("explore", "implement"),
    "p2": ("explore", "implement"),
    "p3": ("explore", "implement"),
    "p4": ("explore", "implement", "test"),
}
# Test approval (GLOSSARY.md): the frontier agent's verdict on the test subagent's contract tests, so the variants with
# a test role have it. The plugin finds the approval rounds from the test handovers, with no option (deepening/07).
TEST_APPROVAL = {v for v, roles in ROLES.items() if "test" in roles}
# P3's frontier agent writes the contract tests itself: test files are exempt from its edit lock (decisions.md).
FRONTIER_WRITES_TESTS = {"p3"}
# P4: a separate implement subagent makes the test subagent's tests pass, so the two never share a session; resuming
# is otherwise allowed (decisions.md, "Protocol enforcement"; your choice, 2026-11-30).
SEPARATE_SESSIONS: dict[str, tuple[str, ...]] = {"p4": ("test", "implement")}
# In P3 and P4, implement can't change the contract tests (decisions.md, "Agents and tools").
TESTS_CLOSED_TO_IMPLEMENT = {"p3", "p4"}
# P3, P4: no implement handover until a test file has a new test function; in P4 a handover of these roles must have
# returned as well (decisions.md, "Protocol enforcement", "Contract tests first"; tickets 30 and 33).
TESTS_FIRST: dict[str, tuple[str, ...]] = {"p3": (), "p4": ("test",)}
# The role whose handovers wait for the contract tests (protocol.js, TESTS_FIRST_FOR, which a laptop test holds this
# to; deepening/09)
TESTS_FIRST_FOR = "implement"
# P2-P4: the brief template, which the plugin checks every brief against, and the result file every subagent writes its
# return to, which it checks against the role's schema (decisions.md, "Protocol enforcement", "Returns"; ticket 18).
STRUCTURED = {"p2", "p3", "p4"}
BRIEF_SECTIONS = ("Goal", "Relevant files", "Constraints", "Done when")
RETURN_SCHEMAS = {"explore": "explore-return.schema.json", "implement": "return.schema.json",
                  "test": "return.schema.json"}  # fmt: skip

# The model servers (serve/serve.sh) and their models. The frontier model isn't named: Harbor passes it as --model,
# which wins over a model in the config, so the trial job's -m names it and nothing else does.
GLM_MODELS = {"zai-org/GLM-5.3-Flash": "GLM-5.3-Flash FP8", "nvidia/GLM-5.3-Flash-NVFP4": "GLM-5.3-Flash NVFP4"}
QWEN_MODELS = {"Qwen/Qwen3.6-35B-A3B-FP8": "Qwen3.6-35B-A3B FP8"}
SUBAGENT_MODEL = f"qwen/{next(iter(QWEN_MODELS))}"  # every role's, as provider/model (decisions.md, "Setup")
FORWARDER = "http://127.0.0.1:18900"  # the forwarder in the container (backend/enroot.py, FORWARDER_PORT)
CONTEXT = 262_144  # vLLM's --max-model-len (serve/serve.sh, MAX_MODEL_LEN)
OUTPUT = 96_000  # equal to OpenCode's own output cap, OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX in bundle/offline.env
# OpenCode gives up on an answer whose headers, or whose next streamed chunk, take longer than this, and retries it.
# Its own default is 5 minutes (provider/provider.ts, timeoutFetch), which a long prompt in a busy server's queue can
# pass. Raised to 30 minutes (plan-review.md, Appendix A); the task's time limit stays the safety net.
TIMEOUT_MS = 30 * 60 * 1000
# Reasoning hand-back (decisions.md, "Constants"): each earlier assistant message carries its reasoning back as
# reasoning_content (provider/transform.ts), which vLLM 0.34.0 hands to the chat template as `reasoning`.
HAND_BACK = {"field": "reasoning_content"}
# The step cap, one for the frontier agent and the same per handover for each role (decisions.md, "Constants"):
# 3 x 191, the most steps of a B trial on this config that ended on its own, rounded up to 50 (ticket 14, 2026-11-30).
STEP_CAP = 600
REPO = "/testbed"
RESULT_FILE = "/handover/result.json"
# Where in the repo a subagent may put its result file by mistake, relative to the repo: in a folder named as the result
# file's, and at the repo's root. The plugin moves such a file out of the repo (returns.js, misplacedPlaces, which a
# laptop test holds this to; ticket 18, deepening/09).
MISPLACED_PLACES = (posixpath.join(posixpath.basename(posixpath.dirname(RESULT_FILE)), posixpath.basename(RESULT_FILE)),
                    posixpath.basename(RESULT_FILE))  # fmt: skip
# Each handover's own result file, as the edit tools ask for it: relative to the repo (tool/write.ts), so leading out of
# it. The plugin turns a subagent's calls of RESULT_FILE into /handover/<call id>-result.json before OpenCode checks
# them (ticket 34; decisions.md, "Returns", "One file per handover"), so explore and test may write these, not
# RESULT_FILE itself. OpenCode's * also crosses folders, so a path below /handover that ends so matches too.
OWN_RESULT_FILES = posixpath.join(posixpath.relpath(posixpath.dirname(RESULT_FILE), REPO),
                                  f"*-{posixpath.basename(RESULT_FILE)}")  # fmt: skip
# The test role's shell: pytest only (decisions.md, "Agents and tools"). OpenCode asks the bash permission for each
# command of a line on its own, with its redirections (tool/shell.ts), and "pytest *" also matches a bare "pytest".
# A redirection writes a file, so any is refused, but a test run's errors may go to its output: the pilot's test
# subagents had 10-12 such calls refused per P4 trial (ticket 24). The last rule that matches decides
# (permission/index.ts, evaluate), so the order is: refused with a ">", allowed with " 2>&1" at the end, refused
# again with a second ">" (a file written all the same, as in "> out.txt 2>&1").
TEST_COMMANDS = ("pytest *", "python -m pytest *", "python3 -m pytest *")
REDIRECTION = "*>*"
ERRORS_TO_OUTPUT = " 2>&1"
SECOND_REDIRECTION = "*>*>*"
# "pytest * 2>&1" needs words between, so the forms without arguments come too
TEST_COMMANDS_ERRORS_TO_OUTPUT = tuple(f"{c}{ERRORS_TO_OUTPUT}" for c in TEST_COMMANDS) + tuple(
    f"{c.removesuffix(' *')}{ERRORS_TO_OUTPUT}" for c in TEST_COMMANDS
)

# The frontier agent's prompt (ticket 02 drafts): B gets the base prompt, each P variant its own.
FRONTIER_PROMPTS = {"b": "base.md", "p0": "p0.md", "p1": "p1.md", "p2": "p2.md", "p3": "p3.md", "p4": "p4.md"}
# The protocol plugin, relative to the config's folder: /opt/bundle/plugin/protocol.js (ticket 17).
PLUGIN = "../plugin/protocol.js"
# The task tool's neutral description, the same in P0-P4 (decisions.md, "Agents and tools"; a ticket 02 draft).
TASK_DESCRIPTION = "task.md"
# The same in every variant, so the configs differ only where decisions.md says. OpenCode shows it to no model: a
# description reaches one only in the task tool's list of roles, which leaves out primary agents (tool/registry.ts).
FRONTIER_DESCRIPTION = "The frontier agent: owns the task, and in the delegating variants hands work to subagents"
# What the frontier agent's task tool shows for each role (ticket 02 drafts).
DESCRIPTIONS = {
    "explore": "Reads and searches the repository and sends back what it finds. It can't change files or run commands.",
    "implement": "Changes the code in the repository. It can read, search and edit files and run commands, "
    "tests included.",
    "test": "Writes and runs tests in the repository. It can read and search files, change test files only, and run "
    "pytest.",
}

# The test-file pattern (decisions.md, "Agents and tools"): the 9 patterns of tasks/test-files.tsv, matched the way
# OpenCode matches the edit permission, on the path relative to the repo.
TEST_FILES = read_patterns()
# A test-file pattern also matches a path outside the repo ("*/test_*.py" matches "../tmp/test_x.py"), so an edit
# rule that names the patterns ends with one rule for everything outside the repo.
OUTSIDE_REPO = "../*"
# Paths outside the repo the file tools must not reach: OpenCode asks external_directory with the folder of the file,
# as "<folder>/*", so "/logs/*" covers everything below /logs.
EXTERNAL_DIRECTORY_RULE = {"*": "allow", "/logs/*": "deny"}


def task_rule(variant: str) -> str | dict[str, str]:
    """Who the frontier agent may call. The task tool offers every agent not in primary mode whose task rule isn't deny
    (tool/registry.ts, describeTask), so everything else is denied; B's plain deny also takes the tool away."""
    roles = ROLES[variant]
    return {"*": "deny", **{role: "allow" for role in roles}} if roles else "deny"


def prompt_file(name: str) -> str:
    """The text of a file in bundle/prompts/, trimmed: OpenCode puts it in (config/variable.ts)."""
    return f"{{file:../prompts/{name}}}"


def plugin_options(variant: str) -> dict:
    """The protocol plugin's options in the variant (tickets 17, 18, 19 and 30; bundle/README.md, "The protocol
    plugin"). Every variant saves diffs, with the git-ignored test files in them (test_files). B hands over to nobody:
    no lock, no task tool to describe, no handover to refuse until tests are there, no brief and no return to check."""
    structured = variant in STRUCTURED
    if not ROLES[variant]:
        return {"edit_lock": False, "test_files": TEST_FILES}
    return {
        "task_description": prompt_file(TASK_DESCRIPTION),
        "edit_lock": True,
        "lock_exempt": TEST_FILES if variant in FRONTIER_WRITES_TESTS else [],
        "separate_sessions": list(SEPARATE_SESSIONS.get(variant, ())),
        "tests_first": variant in TESTS_FIRST,
        "tests_from": list(TESTS_FIRST.get(variant, ())),
        "brief_sections": list(BRIEF_SECTIONS) if structured else [],
        "result_file": RESULT_FILE if structured else "",
        "return_schemas": {r: prompt_file(RETURN_SCHEMAS[r]) for r in ROLES[variant]} if structured else {},
        "test_files": TEST_FILES,
    }


def plugin(variant: str) -> list:
    """The config's plugin list: the protocol plugin with its options, by a path relative to the config's folder, as
    OpenCode resolves it (config/plugin.ts)."""
    return [[PLUGIN, plugin_options(variant)]]


def frontier(variant: str) -> dict:
    """The frontier agent: every tool but the web and waiting for a person. Its edit lock is the plugin's, so its rules
    let it edit anywhere but /logs."""
    permission: dict = {"*": "allow", "task": task_rule(variant)}
    permission |= {
        "webfetch": "deny",
        "websearch": "deny",
        "question": "deny",
        "plan_enter": "deny",
        "plan_exit": "deny",
        "doom_loop": "allow",
        "external_directory": EXTERNAL_DIRECTORY_RULE,
    }
    return {
        "mode": "primary",
        "description": FRONTIER_DESCRIPTION,
        "prompt": prompt_file(FRONTIER_PROMPTS[variant]),
        "steps": STEP_CAP,
        "permission": permission,
    }


def role_edit_rule(variant: str, name: str) -> str | dict[str, str] | None:
    """Which files the role's edit tools (edit, write, apply_patch) may change; None for none. Outside the repo:
    implement anything (your choice, 2026-11-30), explore and test only their handover's own result file (decisions.md,
    "Returns"; ticket 34)."""
    if name == "explore":
        return {"*": "deny", OWN_RESULT_FILES: "allow"} if variant in STRUCTURED else None
    if name == "test":  # the repo's test files and its result file (P4 only, so always with it)
        return {"*": "deny"} | {p: "allow" for p in TEST_FILES} | {OUTSIDE_REPO: "deny", OWN_RESULT_FILES: "allow"}
    if variant in TESTS_CLOSED_TO_IMPLEMENT:
        return {"*": "allow"} | {p: "deny" for p in TEST_FILES} | {OUTSIDE_REPO: "allow"}
    return "allow"


def role_prompt(variant: str, name: str) -> str:
    """The role's prompt. In P2-P4 the return is the result file, not the last message: the role's prompt, ending
    "as JSON that matches this schema:", then the schema its return is checked with, then what becomes of the file."""
    if variant not in STRUCTURED:
        return prompt_file(f"{name}.md")
    # In P3 and P4, implement's has a line saying it can't change test files.
    closed = "-no-test-files" if name == "implement" and variant in TESTS_CLOSED_TO_IMPLEMENT else ""
    parts = (f"{name}{closed}-result-file.md", RETURN_SCHEMAS[name], "result-file-end.md")
    return "\n\n".join(prompt_file(part) for part in parts)


def role(variant: str, name: str) -> dict:
    """A subagent role: mode subagent, on Qwen, with its own prompt and description, and rules that start with deny.
    OpenCode has its own explore agent; a config agent of the same name changes it key by key, and its rules come after
    OpenCode's, so the last matching rule is ours (agent/agent.ts)."""
    permission: dict = {"*": "deny", "invalid": "allow", "read": "allow", "glob": "allow", "grep": "allow"}
    if (edit := role_edit_rule(variant, name)) is not None:
        permission["edit"] = edit
    if name == "implement":
        permission["bash"] = "allow"
    elif name == "test":
        permission["bash"] = ({"*": "deny"} | dict.fromkeys(TEST_COMMANDS, "allow") | {REDIRECTION: "deny"}
                              | dict.fromkeys(TEST_COMMANDS_ERRORS_TO_OUTPUT, "allow")
                              | {SECOND_REDIRECTION: "deny"})  # fmt: skip
    permission |= {"doom_loop": "allow", "external_directory": EXTERNAL_DIRECTORY_RULE}
    return {
        "mode": "subagent",
        "model": SUBAGENT_MODEL,
        "description": DESCRIPTIONS[name],
        "prompt": role_prompt(variant, name),
        "steps": STEP_CAP,
        "permission": permission,
    }


def provider(server: str, label: str, models: dict[str, str]) -> dict:
    """A model server, reached through the forwarder and the relay. With `temperature` left out, OpenCode sends none,
    so the server's pinned sampling applies."""
    return {
        "npm": "@ai-sdk/openai-compatible",
        "name": label,
        "options": {"baseURL": f"{FORWARDER}/{server}/v1", "headerTimeout": TIMEOUT_MS, "chunkTimeout": TIMEOUT_MS},
        "models": {
            model: {"name": name, "limit": {"context": CONTEXT, "output": OUTPUT}, "interleaved": HAND_BACK}
            for model, name in models.items()
        },
    }


def config(variant: str) -> dict:
    """The variant's whole config, as bundle/variants/<variant>.json holds it."""
    agents = {"frontier": frontier(variant)} | {name: role(variant, name) for name in ROLES[variant]}
    return {
        "$schema": "https://opencode.ai/config.json",  # OpenCode would write it into the file, which is read-only
        "default_agent": "frontier",  # Harbor starts OpenCode without --agent
        "plugin": plugin(variant),
        "compaction": {"auto": True, "prune": False},
        "agent": agents | {"general": {"disable": True}, "title": {"disable": True}},
        "provider": {
            "glm": provider("glm", "GLM (frontier model)", GLM_MODELS),
            "qwen": provider("qwen", "Qwen (subagent model)", QWEN_MODELS),
        },
    }


def render(variant_config: dict) -> str:
    """The config as its file in bundle/variants/ holds it."""
    return json.dumps(variant_config, indent=2, ensure_ascii=False) + "\n"


MISSING = object()


def by_plugin(plugins: object) -> object:
    """A config's plugin list, [[path, options], ...], as {the plugin's name: its options}."""
    return {Path(spec).stem: options for spec, options in plugins} if isinstance(plugins, list) else plugins


def differences(old: object, new: object, path: tuple[str, ...] = ()) -> list[tuple[str, object, object]]:
    """Where two configs differ: (the setting's path, its value in old, its value in new), MISSING where a config
    hasn't got it. A permission map's entry counts as one setting, since the order of its rules counts too."""
    entry = len(path) >= 2 and path[-2] == "permission"
    if path == ("plugin",):  # each plugin's options compared one by one
        old, new = by_plugin(old), by_plugin(new)
    if isinstance(old, dict) and isinstance(new, dict) and not entry:
        keys = list(old) + [k for k in new if k not in old]
        return [d for k in keys for d in differences(old.get(k, MISSING), new.get(k, MISSING), (*path, k))]
    if old is not MISSING and new is not MISSING and json.dumps(old) == json.dumps(new):
        return []
    return [(".".join(path), old, new)]


def shown(value: object) -> str:
    """A value for the comparison: in full if short, else as its keys."""
    if value is MISSING:
        return "(none)"
    text = json.dumps(value, ensure_ascii=False)
    if len(text) <= 160 or not isinstance(value, dict):
        return text
    return "{" + ", ".join(value) + "}"


def comparison() -> list[str]:
    """The differences of each primary comparison, one line per setting."""
    lines = []
    for variant, reference, shows in COMPARISONS:
        found = differences(config(reference), config(variant))
        count = "1 setting differs" if len(found) == 1 else f"{len(found)} settings differ"
        lines.append(f"{variant.upper()} vs {reference.upper()} ({shows}): {count}")
        lines += [f"  {path}: {shown(old)} -> {shown(new)}" for path, old, new in found]
    return lines


def main() -> None:
    for variant in VARIANTS:
        (VARIANTS_FOLDER / f"{variant}.json").write_text(render(config(variant)))
    print(f"wrote {', '.join(f'{v}.json' for v in VARIANTS)} to {VARIANTS_FOLDER}\n")
    print("\n".join(comparison()))


if __name__ == "__main__":
    main()
