"""Tickets 11 and 16 check, part 1: a variant's config as OpenCode 1.19.5 resolves it inside a sealed task container.

Run by check-trial.sh and, for all six variants, check-variants.sh in a CPU job (backend/README.md has the commands):

    python backend/tests/check_config.py TASK FRONTIER_MODEL VARIANT_CONFIG OUT_DIR

The same start as ticket 09's check_b_config.py, for any variant: one trial container through the backend, Harbor's own
config file written by Harbor's own code, and OpenCode from the bundle with OPENCODE_CONFIG set, as the trial will have
it. Then:
- `opencode debug config`: every key of the variant config is there with its value, so OpenCode ignored none, each
  {file:...} became the file's text, and the protocol plugin's path (P0-P4, ticket 17) became the bundle's file;
- the frontier agent is the primary and default agent, and `general` and the title call are off;
- `opencode agent list` and `opencode debug agent frontier`: the task tool offers exactly the roles the variant config
  allows, evaluated on OpenCode's own merged rules;
- `opencode debug agent <name>` for the frontier agent and every role: each tool OpenCode lists is on or off as the
  variant config's rules say (opencode_rules.py, the laptop tests' model of OpenCode's rules), and OpenCode's merged
  rules decide an edit of a source file, a test file, a file outside the repo, the result file and a handover's own
  as the config's do;
  every agent has its step cap; every role is a subagent on its own model with its prompt file's text;
- `opencode debug agent <name> --tool write` (ticket 16): OpenCode's own write tool, run as each agent, writes or
  refuses a source file, a test file, two files in /tmp (one with a test file's name), the result file, a handover's
  own and a file in /logs as the config's rules say;
  for P4's test role, `--tool bash` runs pytest and refuses every other command and any redirection. No model is
  needed: OpenCode runs the tool itself, under the agent's merged rules (cli/cmd/debug/agent.handler.ts), without the
  plugins' hooks, so the frontier agent's edit lock doesn't show here (check_plugin.py, ticket 17);
- `opencode models` knows the frontier model and every role's model.
The agent's end with processes left over is check_b_config.py's; it doesn't depend on the variant.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check, saves what OpenCode printed to OUT_DIR, and exits 1
if any check fails.
"""

import asyncio
import json
import os
import posixpath
import re
import shlex
import sys
import tempfile
import traceback
from pathlib import Path

from harbor.agents.installed.opencode import OpenCode
from harbor.models.task.task import Task
from harbor.models.trial.paths import TrialPaths

from backend.enroot import BUNDLE_MOUNT, PROJ, EnrootEnvironment
from backend.tests.check_b_config import OPENCODE_VERSION, differences, expected_config, run
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.tests.opencode_rules import callable_subagents, decision, evaluate, hidden
from backend.trial_repo import REPO

AGENT_LINE = re.compile(r"(\S+) \((primary|subagent|all)\)")  # `opencode agent list`: "<name> (<mode>)"
# As the edit tools ask: relative to the repo (tool/edit.ts): a source file, a test file, a file outside the repo, the
# result file P2-P4's prompts name, and a handover's own one, which the plugin puts in its place (decisions.md,
# "Returns"; ticket 34).
EDIT_PATHS = ["src/module.py", "tests/test_contract.py", "../tmp/repro.py", "../handover/result.json",
              "../handover/call_at_check-result.json"]  # fmt: skip
# The files each agent's write tool tries, through OpenCode itself: the same five, a test file's name outside the repo
# (which a test-file pattern alone would match), and one in /logs, which the file tools must not reach (decisions.md,
# "What a container can reach").
WRITES = [f"{REPO}/at_check_source.py", f"{REPO}/tests/test_at_check.py", "/tmp/at_check.py", "/tmp/test_at_check.py",
          "/handover/result.json", "/handover/call_at_check-result.json", "/logs/agent/at_check.txt"]  # fmt: skip
# P4's test role: its shell runs pytest, and nothing else (decisions.md, "Agents and tools").
TEST_SHELL = [("pytest --version", "ran"), ("python -m pytest --version", "ran"),
              ("pytest --version > /tmp/at_check.txt", "refused"), ("pytest --version | tail -n 1", "refused"),
              ("touch at_check.txt", "refused"), ("pytest --version; touch at_check.txt", "refused")]  # fmt: skip
REFUSAL = "prevents you from using this specific tool call"  # OpenCode's refusal (PermissionV1.DeniedError)


def resolved_plugins(expected: dict, variant_config: str) -> dict:
    """The config's plugins as OpenCode resolves them: a relative path from the config's folder, as a file URL
    (config/plugin.ts, resolvePluginSpec)."""
    if "plugin" not in expected:
        return expected
    folder = posixpath.dirname(variant_config)
    plugins = [[f"file://{posixpath.normpath(posixpath.join(folder, spec))}", options]
               for spec, options in expected["plugin"]]  # fmt: skip
    return expected | {"plugin": plugins}


def merged_rules(shown: dict) -> list[tuple[str, str, str]]:
    """An agent's rules as `opencode debug agent` prints them: OpenCode's defaults, then the config's, in OpenCode's
    order (cli/cmd/debug/agent.handler.ts, agent.permission)."""
    return [(r["permission"], r["pattern"], r["action"]) for r in shown.get("permission", [])]


def offered_by_task(modes: dict[str, str], rules: list[tuple[str, str, str]]) -> list[str]:
    """The agents a task tool offers, from OpenCode's agent list and the caller's merged rules as `opencode debug
    agent` prints them: the agents not in primary mode that the last matching task rule doesn't deny
    (ToolRegistry.describeTask, Permission.evaluate)."""
    return sorted(name for name, mode in modes.items()
                  if mode != "primary" and evaluate(rules, "task", name) != "deny")  # fmt: skip


async def check_agent(env: EnrootEnvironment, name: str, config: dict, expected: dict, trial_env: dict,
                      out: Path) -> dict:  # fmt: skip
    """`opencode debug agent <name>`: its tools against the config's rules; for a role, its mode, model and prompt.
    Returns what OpenCode printed, parsed."""
    rc, so, err = await run(env, f"opencode debug agent {name}", trial_env)
    (out / f"agent-{name}.json").write_text(so)
    try:
        shown = json.loads(so)
    except ValueError:
        check(f"agent-{name}", False, f"exit {rc}: {(err or so).strip()[-200:]}")
        return {}
    cap = config["agent"][name].get("steps")
    check(f"agent-{name}-steps", shown.get("steps") == cap, f"step cap {shown.get('steps')}"
          + ("" if shown.get("steps") == cap else f", the config's is {cap}"))  # fmt: skip
    tools = shown.get("tools", {})
    permission = config["agent"][name].get("permission", {})
    wrong = sorted(t for t, on in tools.items() if on == hidden(permission, t))
    on = sorted(t for t, v in tools.items() if v)
    check(f"agent-{name}-tools", rc == 0 and bool(tools) and not wrong,
          f"on: {', '.join(on) or 'none'}; off: {', '.join(sorted(set(tools) - set(on))) or 'none'}"
          + (f"; not as the config's rules say: {', '.join(wrong)}" if wrong else ""))  # fmt: skip
    edits = {path: (evaluate(merged_rules(shown), "edit", path), decision(permission, "edit", path))
             for path in EDIT_PATHS}  # fmt: skip
    check(f"agent-{name}-edits", all(got == want for got, want in edits.values()),
          "; ".join(f"{path}: {got}" + ("" if got == want else f", the config's rules say {want}")
                    for path, (got, want) in edits.items()))  # fmt: skip
    if name != "frontier":
        want = config["agent"][name]
        provider, _, model_id = want["model"].partition("/")
        model = shown.get("model") or {}
        check(f"agent-{name}-role", shown.get("mode") == "subagent" and model.get("providerID") == provider
              and model.get("modelID") == model_id and shown.get("prompt") == expected["agent"][name]["prompt"],
              f"mode {shown.get('mode')}, model {model.get('providerID')}/{model.get('modelID')}, prompt "
              f"{len(shown.get('prompt') or '')} characters "
              f"({'the file' if shown.get('prompt') == expected['agent'][name]['prompt'] else 'NOT the file'})")
    return shown


async def tool_run(env: EnrootEnvironment, agent: str, tool: str, params: dict, trial_env: dict) -> str:
    """One call of the tool, run by OpenCode itself as the agent, with no model (`opencode debug agent --tool`): "ran",
    "refused" (by a permission rule), "not offered" (the agent hasn't got the tool), or what went wrong otherwise."""
    command = f"opencode debug agent {agent} --tool {tool} --params {shlex.quote(json.dumps(params))}"
    rc, so, err = await run(env, command, trial_env)
    text = f"{so}\n{err}"
    if REFUSAL in text:
        return "refused"
    if f"Tool {tool} is disabled for agent" in text or f"Tool {tool} not found for agent" in text:
        return "not offered"
    if rc == 0 and '"result"' in so:
        return "ran"
    return f"exit {rc}: {' '.join(text.split())[-160:]}"


def expected_write(permission: dict, path: str) -> str:
    """What the agent's config rules say OpenCode does with a write of the file: the edit permission on the path
    relative to the repo, and for a file outside it, external_directory on its folder (tool/write.ts)."""
    if hidden(permission, "write"):
        return "not offered"
    relative = posixpath.relpath(path, REPO)
    outside = relative.startswith("../")
    if outside and decision(permission, "external_directory", f"{posixpath.dirname(path)}/*") == "deny":
        return "refused"
    return "refused" if decision(permission, "edit", relative) == "deny" else "ran"


async def check_tool_runs(env: EnrootEnvironment, name: str, config: dict, trial_env: dict) -> None:
    """The agent's write tool on each of WRITES, and for the test role its shell, run by OpenCode itself."""
    permission = config["agent"][name].get("permission", {})
    writes = {path: (await tool_run(env, name, "write", {"filePath": path, "content": "# at check\n"}, trial_env),
                     expected_write(permission, path)) for path in WRITES}  # fmt: skip
    check(f"agent-{name}-writes", all(got == want for got, want in writes.values()),
          "; ".join(f"{path}: {got}" + ("" if got == want else f", the config's rules say {want}")
                    for path, (got, want) in writes.items()))  # fmt: skip
    if name == "test":
        runs = {command: (await tool_run(env, name, "bash", {"command": command, "description": "at check"},
                                         trial_env), want) for command, want in TEST_SHELL}  # fmt: skip
        check("agent-test-shell", all(got == want for got, want in runs.values()),
              "; ".join(f"{command!r}: {got}" + ("" if got == want else f", should be {want}")
                        for command, (got, want) in runs.items()))  # fmt: skip


async def main(task_name: str, model: str, variant_config: str, out: Path) -> None:
    host_config = PROJ / "bundle" / variant_config.removeprefix(f"{BUNDLE_MOUNT}/")
    config = json.loads(host_config.read_text())
    expected = resolved_plugins(expected_config(host_config), variant_config)
    roles = [name for name, a in config["agent"].items() if a.get("mode") == "subagent"]
    task = Task(PROJ / "tasks/swe-rebench-leaderboard" / task_name)
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-config")
    out.mkdir(parents=True, exist_ok=True)
    env = EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__{host_config.stem}-config__env",
        trial_paths=TrialPaths(out / "trial"),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
    )
    trial_env = {"OPENCODE_CONFIG": variant_config}  # what the trial job passes with --ae
    try:
        await env.start(force_build=False)
        check("start", True, f"{task_name}: container up, forwarder on {env.model_link.listening}")

        with tempfile.TemporaryDirectory() as logs:  # Harbor's config file, written by Harbor's own code
            agent = OpenCode(logs_dir=Path(logs), model_name=model)
            harbor_config_command = agent._build_register_config_command()  # noqa: SLF001 (what Harbor runs)
        rc, _, err = await run(env, harbor_config_command or "true", trial_env)
        check("harbor-config-file", rc == 0, f"~/.config/opencode/opencode.json as Harbor writes it for -m {model}"
              + (f": {err.strip()}" if rc else ""))  # fmt: skip

        rc, so, err = await run(env, "command -v opencode && opencode --version", trial_env)
        lines = so.split()
        check("opencode-from-bundle", rc == 0 and lines[:1] == [f"{BUNDLE_MOUNT}/bin/opencode"]
              and lines[-1:] == [OPENCODE_VERSION], " ".join(lines) or err.strip())  # fmt: skip

        rc, so, err = await run(env, "opencode debug config", trial_env)
        (out / "resolved-config.json").write_text(so)
        try:
            resolved = json.loads(so)
        except ValueError:
            check("debug-config", False, f"exit {rc}, no JSON: {(err or so).strip()[-300:]}")
            return
        check("debug-config", rc == 0, f"resolved config saved to {out / 'resolved-config.json'}")
        diff = differences(expected, resolved)
        check("every-key-as-in-the-variant-config", not diff, "; ".join(diff[:8]) or
              f"all of {variant_config} is in the resolved config, prompt files included")  # fmt: skip
        agents = resolved.get("agent", {})
        check("frontier-primary-and-default", resolved.get("default_agent") == "frontier"
              and agents.get("frontier", {}).get("mode") == "primary", f"default_agent "
              f"{resolved.get('default_agent')}, frontier mode {agents.get('frontier', {}).get('mode')}")  # fmt: skip
        check("general-and-title-off", agents.get("general", {}).get("disable") is True
              and agents.get("title", {}).get("disable") is True, f"general {agents.get('general')}, "
              f"title {agents.get('title')}")  # fmt: skip

        rc, so, err = await run(env, "opencode agent list", trial_env)
        (out / "agent-list.txt").write_text(so)
        modes = {m[1]: m[2] for m in map(AGENT_LINE.fullmatch, so.splitlines()) if m}
        check("agent-list", rc == 0 and "frontier" in modes and "general" not in modes,
              ", ".join(f"{n} ({m})" for n, m in sorted(modes.items())) or f"exit {rc}: {err.strip()[-200:]}")

        frontier = await check_agent(env, "frontier", config, expected, trial_env, out)
        offered = offered_by_task(modes, merged_rules(frontier))
        check("task-offers-the-variant-s-roles", offered == callable_subagents(config, "frontier"),
              f"offered: {', '.join(offered) or 'nobody'}; the config's rules: "
              f"{', '.join(callable_subagents(config, 'frontier')) or 'nobody'}")  # fmt: skip
        for role in roles:
            await check_agent(env, role, config, expected, trial_env, out)
        for agent in ["frontier", *roles]:
            await check_tool_runs(env, agent, config, trial_env)

        rc, so, err = await run(env, "opencode models", trial_env)
        wanted = [model] + sorted({config["agent"][r]["model"] for r in roles})
        missing = [m for m in wanted if m not in so.split()]
        check("opencode-knows-the-models", rc == 0 and not missing, f"{', '.join(wanted)} in `opencode models`"
              + (f"; missing: {', '.join(missing)}" if missing else "") + (f"; {err.strip()[-200:]}" if rc else ""))
    except Exception:
        check("no-unexpected-error", False, traceback.format_exc().strip().splitlines()[-1])
        traceback.print_exc()
    finally:
        await env.stop(delete=True)
    check_nothing_left_in(ram)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4])))
    finish()
