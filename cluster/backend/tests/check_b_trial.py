"""Ticket 09 check, part 2: the finished B trial's folder.

Run by check-b-trial.sh in a CPU job, after `harbor run` (backend/README.md has the command):

    python backend/tests/check_b_trial.py JOB_DIR RAM_DIR TASK FRONTIER_MODEL SERVER_JOB WAIT_LOG

- the trial ran to its end and was graded: its reward is recorded, whatever it is;
- Harbor ran OpenCode 1.19.5 from the bundle with the model given, in a container with the bundle first on PATH and
  the offline flags set;
- the backend ended everything left in the container before the agent's logs were copied out, and the copy holds
  OpenCode's whole data folder, with a database that opens and holds the frontier agent's session;
- the relay's record has the trial's chat requests, answered by the frontier model's server (qwen for
  qwen/Qwen/..., the first part of FRONTIER_MODEL);
- the job waited for that server, from the Slurm job SERVER_JOB, to answer before the trial started (WAIT_LOG is the
  wait's output, from backend/servers.py);
- nothing is left in RAM_DIR or running in the job.
The trial folder is found, and read, through the trial-folder module (deepening/05).
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails.
"""

import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from backend.enroot import BUNDLE_MOUNT
from backend.servers import ANSWERING
from backend.tests.check_b_config import OPENCODE_VERSION
from backend.tests.check_oracle_job import leftover_processes
from backend.tests.checks import check, check_nothing_left_in, finish
from parser.tokens import not_read, unreadable_lines, unreadable_rows
from trial_folder import (CHAT, DATA, DATABASE, DATABASE_FILES, RECORD, REWARD_FILE, TEST_OUTPUT, TrialFolder,
                          database_copy, find_trial_folders)  # fmt: skip

# A line of backend/servers.py's output: its time, then what it found.
WAIT_LINE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (.*)")
TIME_LIMIT = "AgentTimeoutError"  # Harbor's error when the agent reaches the task's time limit


def check_one_trial(job_dir: Path, task: str) -> TrialFolder | None:
    """The one trial of the task in Harbor's job folder, found by the trial-folder module's rule, and checked to be
    the only one; None if there isn't one, or more."""
    found = find_trial_folders(job_dir)
    mine = [t for t in found.folders if t.task == task]
    check("one-trial", len(mine) == 1, f"{len(mine)} trial(s) of {task} in {job_dir}" + (
        f"; result.json that can't be read: {', '.join(map(str, found.unreadable))}" if found.unreadable
        else ""))  # fmt: skip
    if len(mine) != 1:
        return None
    check("trial-folder", None, str(mine[0].path))
    return mine[0]


def check_grading(t: TrialFolder, model: str) -> None:
    check("graded", t.reward in (0, 1), f"reward {t.reward}")
    copied = t.verifier_files or {}
    check("verifier-output-copied-out", {REWARD_FILE, TEST_OUTPUT} <= set(copied), ", ".join(copied))
    lines = copied.get(TEST_OUTPUT, b"").decode(errors="replace").splitlines()
    summary = [line for line in lines if re.search(r"\d+ (passed|failed)", line)]
    check("tests", None, summary[-1].strip("= ") if summary else "no pytest summary line")
    error = t.error
    if error is not None and error.type == TIME_LIMIT:  # stop reason "time-out": it ran to its end too
        check("agent-ran-to-its-end", None, f"stopped at the task's time limit: {error.message[:200]}")
    else:
        check("agent-ran-to-its-end", error is None,
              f"{error.type}: {error.message[:300]}" if error else "no error")  # fmt: skip
    info = (t.result or {}).get("agent_info") or {}  # what Harbor ran, not what the job asked for (t.agent_name)
    used = (info.get("model_info") or {}).get("name")
    check("opencode-from-bundle-with-the-model", info.get("name") == "opencode"
          and info.get("version") == OPENCODE_VERSION and used == model,
          f"{info.get('name')} {info.get('version')}, model {used}")  # fmt: skip
    if t.agent_started and t.agent_ended:
        check("agent-time", None, f"{(t.agent_ended - t.agent_started).total_seconds() / 60:.1f} min")


def check_log(log: str) -> None:
    up = next((line for line in log.splitlines() if "Enroot container" in line and " up: " in line), "")
    flags = re.search(r"offline flags (.*)$", up)
    check("bundle-first-on-path-and-offline-flags", f"{BUNDLE_MOUNT}/bin first on PATH" in up and bool(flags)
          and "npm_config_offline" in flags[1] and "OPENCODE_DISABLE_MODELS_FETCH" in flags[1],
          flags[1] if flags else "no 'Enroot container … up' line with the bundle")  # fmt: skip
    ended = next((line for line in log.splitlines() if "Agent ended:" in line), "")
    said = ended.partition("Agent ended: ")[2][:300]
    check("agent-ended-before-the-copy", bool(ended), said or "no 'Agent ended' line")
    left = [line for line in log.splitlines() if "processes of container" in line and "still running" in line]
    check("nothing-left-running-at-the-copy", not left, "; ".join(left)[:300] or "none")


def check_database(t: TrialFolder, model: str) -> list[dict]:
    """OpenCode's data folder and database, read through the module; returns the parts of the frontier agent's
    session. database-intact also fails on a database the module can't read, or a row whose data isn't JSON."""
    data = t.path / DATA
    entries = sorted(p.name for p in data.iterdir()) if data.is_dir() else []
    check("opencode-data-folder", DATABASE.name in entries, f"{DATA}: {', '.join(entries) or 'missing'}")
    check("database-files", None, ", ".join(f"{f.name} {(t.path / f).stat().st_size} bytes" for f in DATABASE_FILES
                                             if (t.path / f).is_file()))  # fmt: skip
    if DATABASE.name not in entries:
        return []
    with database_copy(t.path) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    database = t.database
    unreadable = database.unreadable if database is not None else []
    check("database-intact", integrity == "ok" and database is not None and not unreadable,
          f"integrity_check: {integrity}" + (f"; {not_read(t, DATABASE)}" if database is None else "")
          + (f"; {unreadable_rows(unreadable)}" if unreadable else ""))  # fmt: skip
    if database is None:
        return []
    provider, _, model_id = model.partition("/")
    root = [s for s in database.sessions if s.parent_id is None]
    used = json.loads(root[0].model or "{}") if root else {}
    check("one-frontier-session", len(database.sessions) == 1 and len(root) == 1 and root[0].agent == "frontier"
          and used.get("providerID") == provider and used.get("id") == model_id,
          f"{len(database.sessions)} session(s); root: agent {root[0].agent if root else None}, model {used}; "
          f"{len(database.messages)} messages, {len(database.parts)} parts")  # fmt: skip
    return [p.data for p in database.parts]


def check_steps(parts: list[dict], records: list[dict]) -> None:
    steps = [p for p in parts if p.get("type") == "step-finish"]
    tools = Counter(p.get("tool") for p in parts if p.get("type") == "tool")
    tokens: Counter[str] = Counter()
    for p in steps:
        t = p.get("tokens") or {}
        tokens.update({k: t.get(k) or 0 for k in ("input", "output", "reasoning")})
        tokens.update({f"cache_{k}": (t.get("cache") or {}).get(k) or 0 for k in ("read", "write")})
    check("agent-steps", None, f"{len(steps)} steps; tool calls: {dict(tools.most_common()) or 'none'}")
    check("tokens-in-the-database", None, json.dumps(dict(tokens)))
    chats = [r for r in records if r.get("endpoint") == CHAT]
    check("relay-requests-vs-steps", None, f"{len(chats)} chat requests in the relay's record, {len(steps)} steps in "
                                           "the database (ticket 10 matches them)")  # fmt: skip
    texts = [p.get("text", "") for p in parts if p.get("type") == "text" and p.get("text")]
    check("last-text", None, repr(texts[-1][-300:]) if texts else "none")


def check_relay(t: TrialFolder, model: str) -> list[dict]:
    """The relay's record, read through the module; a line it can't read (cut off when the relay was killed) fails."""
    records, unreadable = (t.record.lines, t.record.unreadable) if t.record is not None else ([], [])
    chats = [r for r in records if r.get("endpoint") == CHAT]
    server, _, model_id = model.partition("/")
    mine = [r for r in chats if r.get("server") == server and r.get("model") == model_id]
    answered = [r for r in mine if r.get("status") == 200 and r.get("stream_ended")]
    others = [r for r in records if r not in answered]
    check("relay-record", bool(answered) and len(mine) == len(chats) and not unreadable,
          f"{len(records)} requests: {len(answered)} chat requests answered by {server} with {model_id}; chat requests "
          f"to another server or model: {len(chats) - len(mine)}; other or unfinished: {len(others)}"
          + (f"; {unreadable_lines(RECORD, unreadable)}" if unreadable else ""))  # fmt: skip
    for r in others[:5]:
        check("relay-other-request", None, json.dumps(r)[:300])
    usage: Counter[str] = Counter()
    for r in answered:
        u = r.get("usage") or {}
        usage.update({k: u.get(k) or 0 for k in ("prompt_tokens", "completion_tokens")})
        usage["cached_tokens"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    check("tokens-in-the-relay-record", None, json.dumps(dict(usage)))
    return records


def check_wait(wait_log: Path, server: str, server_job: str, t: TrialFolder) -> None:
    text = wait_log.read_text().splitlines() if wait_log.is_file() else []
    lines = [m.groups() for m in map(WAIT_LINE.fullmatch, text) if m]
    ready = next((when for when, what in lines if what.startswith(ANSWERING)), None)
    waited = [i for i, (_, what) in enumerate(lines) if what.startswith(f"{server} waiting ")]
    answered = next((i for i, (_, what) in enumerate(lines) if what.startswith(f"{server} answers ")), None)
    said = lines[answered][1] if answered is not None else ""
    if not waited:
        check("waited-for-the-server", None, "the server answered at the first ask, so this job didn't have to wait "
                                             "(the waiting itself: backend/tests/test_servers.py)")  # fmt: skip
    else:
        check("waited-for-the-server", ready is not None and answered is not None and waited[0] < answered,
              f"{len(waited)} waiting line(s), first: {lines[waited[0]][1][:180]}")  # fmt: skip
    check("answered-by-the-server-job", ready is not None and f"(job {server_job} on " in said,
          said[:220] or f"no '{server} answers' line")  # fmt: skip
    if ready is not None and t.trial_started:
        answered_at = datetime.strptime(ready, "%Y-%m-%d %H:%M:%S").astimezone()
        check("trial-started-after-the-answer", t.trial_started >= answered_at,
              f"server answered {answered_at:%H:%M:%S}, "
              f"trial started {t.trial_started.astimezone():%H:%M:%S}")  # fmt: skip


def main(job_dir: Path, ram: Path, task: str, model: str, server_job: str, wait_log: Path) -> None:
    t = check_one_trial(job_dir, task)
    if t is not None:
        check_grading(t, model)
        check_log(t.trial_log or "")
        parts = check_database(t, model)
        records = check_relay(t, model)
        check_steps(parts, records)
        check_wait(wait_log, model.partition("/")[0], server_job, t)
    check_nothing_left_in(ram)
    left = leftover_processes()
    check("no-process-left-in-job", not left, "; ".join(left[:10]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5], Path(sys.argv[6]))
    finish()
