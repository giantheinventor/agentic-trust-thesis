"""Ticket 16 check: a subagent at its step cap stops, and the frontier agent gets its return.

Run by check-variants.sh in a CPU job, once the model servers answer (backend/README.md has the command):

    python backend/tests/check_step_caps.py TASK FRONTIER_MODEL OUT_DIR

OpenCode 1.19.5 counts each session's steps. From the cap on, it adds its "maximum steps reached" message to every
request, but still offers the tools, so a tool call made anyway runs and the loop goes on (technical-notes.md, "Step
caps"). A cap holds only if the model, told so, answers in text. Here, in one sealed task container through the
backend, OpenCode runs the P0 config with explore's cap lowered to CAP (OPENCODE_CONFIG_CONTENT, which OpenCode merges
over the variant config), and the frontier agent is asked for one explore handover whose brief needs more steps. Then,
from opencode.db and the relay's prompt store:
- cap-message: explore's requests end with OpenCode's message from its CAP-th step on, and not before;
- cap-holds: explore took CAP steps, and the last made no tool call: told it was at its cap, it ended in text;
- return-reaches-the-frontier-agent: the handover completed, and the frontier agent got that last text as the return.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check, keeps the trial folder (OpenCode's data folder and the
relay's record) in OUT_DIR/trial, and exits 1 if any check fails.
"""

import asyncio
import json
import os
import shlex
import sys
import traceback
from pathlib import Path

from harbor.models.task.task import Task
from harbor.models.trial.paths import EnvironmentPaths, TrialPaths

from backend.enroot import BUNDLE_MOUNT, PROJ, EnrootEnvironment
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.tests.relay_prompts import STEP_CAP_MESSAGE, requests_by_session, text_of
from backend.trial_repo import REPO
from parser import handovers
from trial_folder import TrialFolder, database_copy

ROLE = "explore"
CAP = 3
VARIANT_CONFIG = f"{BUNDLE_MOUNT}/variants/p0.json"
BRIEF = ("List the Python files under /testbed with glob. Then read eight of them, one read call per step, waiting for "
         "each result before the next call. Then report the first line of each file.")  # fmt: skip
MESSAGE = (f"This is a check of the subagents, not a coding task: change nothing. Call the task tool exactly once, "
           f'with subagent_type "{ROLE}" and this prompt: "{BRIEF}" When it returns, end your turn with its return, '
           f"word for word.")  # fmt: skip
RUN_TIMEOUT_SEC = 900


def steps_of(trial: Path, session: str) -> list[int]:
    """The session's steps in order, each as its number of tool calls: one assistant message per pass of OpenCode's
    loop, with a step-finish part at its end (session/prompt.ts, session/processor.ts)."""
    with database_copy(trial) as db:
        rows = db.execute("SELECT message_id, data FROM part WHERE session_id = ? ORDER BY time_created, id",
                          (session,)).fetchall()  # fmt: skip
    calls: dict[str, int] = {}
    finished: list[str] = []
    for message, data in rows:
        kind = json.loads(data).get("type")
        calls[message] = calls.get(message, 0) + (kind == "tool")
        if kind == "step-finish":
            finished.append(message)
    return [calls[m] for m in finished]


def last_text(trial: Path, session: str) -> str:
    """The session's last text part: what the task tool gives back as the return (tool/task.ts)."""
    with database_copy(trial) as db:
        rows = db.execute("SELECT data FROM part WHERE session_id = ? AND json_extract(data, '$.type') = 'text' "
                          "ORDER BY time_created, id", (session,)).fetchall()  # fmt: skip
    return json.loads(rows[-1][0]).get("text", "") if rows else ""


def check_cap(trial: Path) -> None:
    database = TrialFolder(trial).database
    sessions = database.sessions if database is not None else []
    capped = [s for s in sessions if s.agent == ROLE]
    check(f"{ROLE}-session", len(capped) == 1, f"{len(capped)} {ROLE} session(s) of {len(sessions)}: "
          f"{', '.join(f'{s.id} ({s.agent})' for s in sessions)}")  # fmt: skip
    if len(capped) != 1:
        return
    sid = capped[0].id

    requests = requests_by_session(TrialFolder(trial)).get(sid, [])
    told = [r.messages[-1].get("role") == "assistant" and text_of(r.messages[-1]).startswith(STEP_CAP_MESSAGE)
            for r in requests if r.messages]  # fmt: skip
    check("cap-message", len(told) >= CAP and told == [i + 1 >= CAP for i in range(len(told))],
          f"{len(told)} requests of {ROLE}; with OpenCode's message at the end: "
          f"{', '.join(str(i + 1) for i, t in enumerate(told) if t) or 'none'} (cap {CAP})")  # fmt: skip

    steps = steps_of(trial, sid)
    after = sum(steps[CAP - 1:])
    check("cap-holds", len(steps) == CAP and after == 0,
          f"{len(steps)} steps, tool calls per step {steps}; {after} tool call(s) from the cap on"
          + ("" if after == 0 else ": the model went on past its cap, so the cap doesn't hold by itself"))  # fmt: skip
    text = last_text(trial, sid)
    check(f"{ROLE}-return", None, handovers.preview(text) or "no text")

    calls = [p for _, _, p in handovers.tool_parts(TrialFolder(trial), ["task"])]
    state = (calls[0].get("state") or {}) if calls else {}
    returned = handovers.ENVELOPE.fullmatch(state.get("output") or "")
    got = returned is not None and returned[1].strip() == text.strip() != ""
    check("return-reaches-the-frontier-agent", len(calls) == 1 and state.get("status") == "completed" and got,
          f"{len(calls)} handover(s); status {state.get('status')}; the frontier agent got "
          f"{'that last text' if got else 'NOT that last text'}")  # fmt: skip


async def main(task_name: str, model: str, out: Path) -> None:
    task = Task(PROJ / "tasks/swe-rebench-leaderboard" / task_name)
    ram = Path(f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}-step-caps")
    trial = out / "trial"
    out.mkdir(parents=True, exist_ok=True)
    env = EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__step-caps__env",
        trial_paths=TrialPaths(trial),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
    )
    agent_dir = str(EnvironmentPaths().agent_dir)
    run_env = {
        "OPENCODE_CONFIG": VARIANT_CONFIG,
        "OPENCODE_CONFIG_CONTENT": json.dumps({"agent": {ROLE: {"steps": CAP}}}),
        "XDG_DATA_HOME": f"{agent_dir}/opencode/xdg-data",  # where Harbor puts it, so the parser finds the database
    }
    try:
        await env.start(force_build=False)
        check("start", True, f"{task_name}: container up, forwarder on {env.model_link.listening}")
        command = f"opencode --model={model} run --format=json --dangerously-skip-permissions {shlex.quote(MESSAGE)}"
        r = await env.exec(command, cwd=REPO, env=run_env, timeout_sec=RUN_TIMEOUT_SEC)
        (out / "opencode-run.jsonl").write_text(r.stdout or "")
        check("opencode-run", r.return_code == 0, f"exit {r.return_code}, {RUN_TIMEOUT_SEC} s at most; {ROLE} capped "
              f"at {CAP} steps" + (f": {(r.stderr or '').strip()[-200:]}" if r.return_code else ""))  # fmt: skip
        await env.download_dir(agent_dir, trial / "agent")  # ends the agent first, as for Harbor's copy
        check_cap(trial)
    except Exception:
        check("no-unexpected-error", False, traceback.format_exc().strip().splitlines()[-1])
        traceback.print_exc()
    finally:
        await env.stop(delete=True)
    check_nothing_left_in(ram)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], Path(sys.argv[3])))
    finish()
