"""Ticket 09 check, part 1: the B config as OpenCode 1.19.5 resolves it inside a sealed task container.

Run by check-b-trial.sh in a CPU job (backend/README.md has the command):

    python backend/tests/check_b_config.py TASK FRONTIER_MODEL VARIANT_CONFIG OUT_DIR

It starts one trial container through the backend, as Harbor does for a trial, writes Harbor's own config file
(~/.config/opencode/opencode.json) with Harbor's own code, and runs OpenCode from the bundle with OPENCODE_CONFIG set,
as the trial will. Then:
- `opencode debug config` prints the resolved config: every key of the variant config is there with its value, so
  OpenCode ignored none, and the {file:...} prompt became the prompt's text;
- `opencode models` knows the model Harbor passes as --model;
- `opencode` on PATH is the bundle's, version 1.19.5, and the offline flags are set;
- the agent's end, with processes left running: when Harbor copies the agent's logs out, the backend first kills
  everything in the container but pid 1, and stops the forwarder.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check, saves the resolved config to OUT_DIR, and exits 1 if
any check fails.
"""

import asyncio
import json
import os
import re
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

from harbor.agents.installed.opencode import OpenCode
from harbor.models.task.task import Task
from harbor.models.trial.paths import EnvironmentPaths, TrialPaths

from backend.enroot import BUNDLE_MOUNT, OFFLINE_ENV, PROJ, EnrootEnvironment, with_bundle
from backend.tests.checks import check, check_nothing_left_in, finish

OPENCODE_VERSION = "1.19.5"
AGENT_LOG = "check.txt"  # the file agent_end puts in /logs/agent to copy out


def differences(expected: Any, resolved: Any, path: str = "") -> list[str]:
    """Where resolved lacks or changes something of expected; extra keys in resolved are fine (OpenCode's defaults,
    Harbor's file)."""
    if isinstance(expected, dict):
        if not isinstance(resolved, dict):
            return [f"{path or '/'}: {json.dumps(resolved)[:80]} instead of an object"]
        return [d for k, v in expected.items() for d in differences(v, resolved.get(k, MISSING), f"{path}/{k}")]
    if resolved is MISSING:
        return [f"{path}: missing"]
    if expected == resolved:
        return []
    return [f"{path}: {json.dumps(resolved)[:80]} instead of {json.dumps(expected)[:80]}"]


MISSING = object()


def expected_config(config_file: Path) -> dict:
    """The variant config with each {file:...} replaced by that file's text, trimmed, as OpenCode does
    (config/variable.ts)."""

    def text(match: re.Match[str]) -> str:
        return json.dumps((config_file.parent / match[1]).read_text().strip())[1:-1]

    return json.loads(re.sub(r"\{file:([^}]+)\}", text, config_file.read_text()))


async def run(env: EnrootEnvironment, command: str, extra: dict[str, str]) -> tuple[int, str, str]:
    r = await env.exec(command, env=extra, timeout_sec=90)
    return r.return_code, r.stdout or "", r.stderr or ""


def container_processes(env: EnrootEnvironment) -> dict[int, str]:
    """The container's processes, node pid → command line, without pid 1 and its idle sleep."""
    pidns = env._pidns  # noqa: SLF001 (a check script may look inside)
    found = {}
    for p in Path("/proc").iterdir():
        try:
            if not p.name.isdigit() or os.readlink(p / "ns/pid") != pidns:
                continue
            if not env._init_or_zombie(int(p.name)):  # noqa: SLF001
                found[int(p.name)] = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            pass
    return found


async def agent_end(env: EnrootEnvironment, out: Path) -> None:
    """The agent's end (decisions.md, "One trial", step 8) with something left running, which a trial whose agent
    ends cleanly doesn't show: two background processes, one detached from its shell, then Harbor's copy of the
    agent's logs, which ends the agent first. In a trial, Harbor's mounts make /logs/agent and OpenCode writes into
    it; here the check makes it, with one file to copy out."""
    agent_dir = EnvironmentPaths().agent_dir
    await env.exec(f"mkdir -p {agent_dir} && echo 'written by check_b_config.py' > {agent_dir}/{AGENT_LOG}")
    await env.exec("sleep 900 > /dev/null 2>&1 < /dev/null & setsid sleep 901 > /dev/null 2>&1 < /dev/null &")
    await asyncio.sleep(0.5)
    before = container_processes(env)
    await env.download_dir(str(agent_dir), out / "agent-logs")
    after = container_processes(env)
    pid1_alive = (await env.exec("true")).return_code == 0
    check("agent-end-kills-what-is-left", any("sleep 900" in c for c in before.values())
          and any("sleep 901" in c for c in before.values()) and not after and pid1_alive
          and env.model_link.forwarder_pid is None,
          f"running before: {sorted(set(before.values()))}; after: {sorted(set(after.values())) or 'nothing'}; "
          f"pid 1 still up: {pid1_alive}; forwarder stopped: {env.model_link.forwarder_pid is None}")  # fmt: skip
    check("agent-logs-copied-out", (out / "agent-logs" / AGENT_LOG).is_file(),
          f"{agent_dir}/{AGENT_LOG} in {out / 'agent-logs'}")  # fmt: skip


async def main(task_name: str, model: str, variant_config: str, out: Path) -> None:
    host_config = PROJ / "bundle" / variant_config.removeprefix(f"{BUNDLE_MOUNT}/")
    task = Task(PROJ / "tasks/swe-rebench-leaderboard" / task_name)
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-config")
    out.mkdir(parents=True, exist_ok=True)
    env = EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__b-config__env",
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

        rc, so, err = await run(env, "command -v opencode rg && opencode --version", trial_env)
        lines = so.split()
        check("opencode-from-bundle", rc == 0 and lines[:2] == [f"{BUNDLE_MOUNT}/bin/opencode", f"{BUNDLE_MOUNT}/bin/rg"]
              and lines[-1:] == [OPENCODE_VERSION], " ".join(lines) or err.strip())  # fmt: skip

        rc, so, _ = await run(env, "env", trial_env)
        offline = with_bundle({}, (PROJ / "bundle" / OFFLINE_ENV).read_text())  # read as the backend reads it
        flags = [f"{k}={v}" for k, v in offline.items() if k != "PATH"]
        present = set(so.splitlines())
        check("offline-flags-set", rc == 0 and all(f in present for f in flags),
              f"missing: {[f for f in flags if f not in present] or 'none'}")  # fmt: skip

        rc, so, err = await run(env, "opencode debug config", trial_env)
        (out / "resolved-config.json").write_text(so)
        try:
            resolved = json.loads(so)
        except ValueError:
            check("debug-config", False, f"exit {rc}, no JSON: {(err or so).strip()[-300:]}")
            return
        check("debug-config", rc == 0, f"resolved config saved to {out / 'resolved-config.json'}")
        diff = differences(expected_config(host_config), resolved)
        check("every-key-as-in-the-variant-config", not diff, "; ".join(diff[:8]) or
              f"all of {variant_config} is in the resolved config, prompt file included")  # fmt: skip
        frontier = resolved.get("agent", {}).get("frontier", {})
        check("frontier-primary-and-default", resolved.get("default_agent") == "frontier"
              and frontier.get("mode") == "primary", f"default_agent {resolved.get('default_agent')}, "
              f"frontier mode {frontier.get('mode')}, prompt {len(frontier.get('prompt', ''))} characters")  # fmt: skip
        agents = resolved.get("agent", {})
        check("general-and-title-off", agents.get("general", {}).get("disable") is True
              and agents.get("title", {}).get("disable") is True, f"general {agents.get('general')}, "
              f"title {agents.get('title')}")  # fmt: skip
        urls = {name: p.get("options", {}).get("baseURL") for name, p in resolved.get("provider", {}).items()}
        limits = {f"{name}/{m}": v.get("limit") for name, p in resolved.get("provider", {}).items()
                  for m, v in p.get("models", {}).items()}  # fmt: skip
        check("providers-at-the-forwarder", None, json.dumps(urls))
        check("model-limits", None, json.dumps(limits))
        check("not-in-the-variant-config", None, ", ".join(sorted(set(resolved) - set(expected_config(host_config)))))

        rc, so, err = await run(env, "opencode debug agent frontier", trial_env)
        (out / "frontier-agent.json").write_text(so)
        try:
            tools = json.loads(so).get("tools", {})
        except ValueError:
            tools = {}
        # OpenCode lists websearch only for some providers, and question and plan_exit only for some clients; task and
        # webfetch are always there.
        off, on = sorted(t for t, v in tools.items() if not v), sorted(t for t, v in tools.items() if v)
        may_be_off = {"task", "webfetch", "websearch", "question", "plan_enter", "plan_exit"}
        wanted_on = {"bash", "read", "edit", "write", "glob", "grep"}
        check("frontier-tool-list", rc == 0 and {"task", "webfetch"} <= set(off) and set(off) <= may_be_off
              and not may_be_off & set(on) and wanted_on <= set(on),
              f"off: {', '.join(off) or 'none'}; on: {', '.join(on)}" if tools
              else f"exit {rc}: {err.strip()[-200:]}")  # fmt: skip

        rc, so, err = await run(env, "opencode models", trial_env)
        check("opencode-knows-the-model", rc == 0 and model in so.split(), f"{model} in `opencode models`: "
              f"{model in so.split()}" + (f"; {err.strip()[-200:]}" if rc else ""))  # fmt: skip

        await agent_end(env, out)
    except Exception:
        check("no-unexpected-error", False, traceback.format_exc().strip().splitlines()[-1])
        traceback.print_exc()
    finally:
        await env.stop(delete=True)
    check_nothing_left_in(ram)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4])))
    finish()
