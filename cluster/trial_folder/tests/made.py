"""Hand-made trial folders for the tests, laid out as Harbor, the backend, the protocol plugin and the study leave them
(trial_folder/README.md): result.json, OpenCode's data folder with an opencode.db, the relay's record (backend/relay.py)
and prompt store; and if given, the plugin's log, saved diffs and returns, and any other file, such as the backend's
and the study's records.

The database has the columns the parser reads of OpenCode 1.19.5's session, message and part tables
(packages/core/src/session/sql.ts), with parts and messages shaped like packages/schema/src/v1/session.ts. OpenCode
keeps each model call in an assistant message of its own (begin()); a part added outside one gets its own message.
Times are in ms, as OpenCode stores them, and unless given count up from 0 in the order the parts are added. Token
counts are written the way each side stores them: OpenCode's input without the cached part and output without reasoning
(session/session.ts, getUsage), vLLM's prompt and completion tokens with them.
A handover is the frontier agent's `task` tool part, shaped as tool/task.ts leaves it: its input is the brief, its
metadata names the child session, and its output wraps the subagent's last text. A compaction is a user message with a
compaction part, answered by an assistant message of agent `compaction` (session/compaction.ts)."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trial_folder import CHAT, DATABASE, DIFFS, EVENT, PROMPTS, PROTOCOL_LOG, RECORD, RESULT, RETURNS

# The plugin log's list (deepening/08): every kind of line the protocol plugin writes to its log, what it means, and the
# fields it always and sometimes carries. The plugin's laptop tests hold every line the plugin writes to the list.
LOG_LIST_FILE = Path(__file__).parents[1] / "plugin-log.json"
LOG_LIST = json.loads(LOG_LIST_FILE.read_text())
GLM = ("glm", "nvidia/GLM-5.3-Flash-NVFP4")
QWEN = ("qwen", "Qwen/Qwen3.6-35B-A3B-FP8")
SERVED = dict([GLM, QWEN])  # the model each server answers with
AGENT_START = datetime(2026, 11, 24, 12, 27, tzinfo=UTC)  # when every trial's agent starts


def iso(ms: int) -> str:
    """A time in ms since 1970, as the relay writes it."""
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat(timespec="milliseconds")


def log_line(event: str, **fields) -> dict:
    """A line of the plugin's log, protocol.jsonl, as a test writes it: its kind (event) and the fields given, held to
    the plugin log's list. A kind the list doesn't have, or a field the kind doesn't carry, is refused. The fields the
    kind always carries aren't asked for: a test writes only what its reader needs."""
    kind = LOG_LIST["kinds"].get(event)
    if kind is None:
        raise ValueError(f"the plugin writes no {event} line ({LOG_LIST_FILE.name})")
    carried = [*LOG_LIST["every_line"], *kind["always"], *kind["sometimes"]]
    unknown = [field for field in fields if field not in carried]
    if unknown:
        raise ValueError(f"the plugin's {event} line carries no {', '.join(unknown)} ({LOG_LIST_FILE.name})")
    return {EVENT: event, **fields}


def task_output(child: str, text: str) -> str:
    """What the task tool gives the frontier agent back when the subagent is done (tool/task.ts, renderOutput)."""
    return f'<task id="{child}" state="completed">\n<task_result>\n{text}\n</task_result>\n</task>'


class MadeFolder:
    """A trial folder in the making: sessions, parts and relay requests, written out by write()."""

    def __init__(self, root: Path, name: str = "spack__spack-52244__sU9PqNG", variant: str | None = "b"):
        self.folder = root / name
        self.task = "spack__spack-52244"
        self.task_in_config = True  # result.json names the task's folder (config.task.path) too, as Harbor's does
        self.variant = variant  # the variant config's name, as the trial job passes it in OPENCODE_CONFIG
        self.reward: float | None = 1.0
        self.error: tuple[str, str] | None = None  # the trial's exception, as Harbor records it: type and message
        self.agent_minutes = 20.0  # how long the agent ran
        # The output cap every chat request carried (max_tokens), written to the relay's prompt store, prompts.jsonl;
        # None writes no prompt store
        self.max_tokens: int | None = None
        self.sessions: list[tuple] = []
        self.parts: list[tuple[str, str, dict]] = []  # (session, agent, part), in the order OpenCode wrote them
        self.in_message: list[int | None] = []  # each part's message, as its place in self.messages; None for its own
        self.messages: list[dict] = []  # the messages begun explicitly: session, agent, at, done, data
        self.open: dict[str, int] = {}  # each session's message that takes its next parts
        self.requests: list[dict] = []
        self.saved_diffs: list[tuple[str, str, str | bytes]] = []  # (call id, before or after, the diff)
        self.saved_returns: list[tuple[str, str, str | bytes]] = []  # (call id, file name, text)
        self.protocol_log: list[dict] | None = None  # the plugin's log, if it wrote one
        self.files: dict[Path, dict | str | bytes] = {}  # any other file of the folder's, or one write() would make
        self.agent_times = True  # result.json says when the agent ran
        self.database = self.record = True  # the trial has an opencode.db, a relay's record

    def session(self, sid: str, agent: str = "frontier", parent: str | None = None, model=GLM, at: int = 0) -> None:
        self.sessions.append((sid, parent, agent, json.dumps({"id": model[1], "providerID": model[0]}), at))

    def part(self, sid: str, agent: str, part: dict) -> None:
        """A part as OpenCode writes it: into the session's begun message if there is one."""
        self.parts.append((sid, agent, part))
        self.in_message.append(self.open.get(sid))

    def begin(self, sid: str, at: int, done: int | None, agent: str = "frontier", error: str | None = None,
              role: str = "assistant", parent: str | None = None) -> str:  # fmt: skip
        """Begin a message created at `at` and completed at `done` (None: never): the session's parts from here on
        belong to it, until the session's next message begins. Returns its id."""
        data: dict = {"role": role, "agent": agent, "mode": agent, "summary": agent == "compaction",
                      "time": {"created": at}, "path": {"cwd": "/testbed", "root": "/testbed"}}  # fmt: skip
        if done is not None:
            data["time"]["completed"] = done
        if error is not None:
            data["error"] = {"name": error, "data": {"message": error}}
        if parent is not None:
            data["parentID"] = parent
        self.open[sid] = len(self.messages)
        self.messages.append({"session": sid, "agent": agent, "at": at, "data": data})
        return f"msgb{self.open[sid]:04}"

    def step(self, sid: str, input: int, cached: int, output: int, reasoning: int, agent: str = "frontier",
             reason: str = "tool-calls", snapshot: str = "5e1f") -> None:  # fmt: skip
        """One model call as OpenCode stores it: a step-finish part, with OpenCode's snapshot of the repo."""
        counts = {"input": input, "output": output, "reasoning": reasoning, "cache": {"read": cached, "write": 0}}
        self.part(sid, agent, {"type": "step-finish", "reason": reason, "cost": 0, "tokens": counts,
                                  **({"snapshot": snapshot} if snapshot else {})})  # fmt: skip

    def compaction_asked(self, sid: str, at: int, auto: bool = True, overflow: bool = False,
                         agent: str = "frontier") -> str:  # fmt: skip
        """A compaction OpenCode queued: a user message with a compaction part. Returns the message's id, the parent
        of the compaction call's message."""
        marker = self.begin(sid, at, None, agent=agent, role="user")
        self.part(sid, agent, {"type": "compaction", "auto": auto, "overflow": overflow})
        return marker

    def task_call(self, sid: str, role: str, brief: str, child: str | None, returned: str | None = None,
                  error: str | None = None, start: int = 0, end: int | None = 61000, resumed: bool = False,
                  call_id: str | None = None) -> None:  # fmt: skip
        """A handover: the caller's task tool part. Completed with the subagent's last text (returned), failed with
        error, or still running if neither is given. child is the session the tool started, or continued if resumed;
        None if it started none."""
        asked = {"description": f"{role} work", "prompt": brief, "subagent_type": role}
        state: dict = {"input": asked | ({"task_id": child} if resumed else {}), "time": {"start": start}}
        if child is not None:
            model = {"providerID": QWEN[0], "modelID": QWEN[1]}
            state["metadata"] = {"sessionId": child, "parentSessionId": sid, "model": model}
        if returned is not None:
            state.update(status="completed", output=task_output(child or "", returned), title=f"{role} work")
        elif error is not None:
            state.update(status="error", error=error)
        else:
            state.update(status="running")
        if end is not None and state["status"] != "running":
            state["time"]["end"] = end
        self.part(sid, "frontier", {"type": "tool", "tool": "task", "callID": call_id or f"call{len(self.parts)}",
                                    "state": state})  # fmt: skip

    def patch(self, sid: str, files: list[str], agent: str = "frontier") -> None:
        """OpenCode's record of the files a step changed in the repo, by any tool: a patch part (session/processor.ts).
        Written, like every part here, at the time of its place in the order (time_created)."""
        self.part(sid, agent, {"type": "patch", "hash": f"snap{len(self.parts)}", "files": files})

    def tool(self, sid: str, name: str = "read", agent: str = "frontier", state: dict | None = None,
             call_id: str | None = None) -> None:  # fmt: skip
        """A tool call as OpenCode stores it: a tool part, completed unless state says otherwise. An `invalid` one is
        a call OpenCode couldn't match to a tool."""
        given = {"status": "completed", "input": {}, "output": "ok", "title": name, "metadata": {},
                 "time": {"start": 1, "end": 2}} | (state or {})  # fmt: skip
        self.part(sid, agent, {"type": "tool", "tool": name, "callID": call_id or f"call{len(self.parts)}",
                               "state": given})  # fmt: skip

    def saved_diff(self, call_id: str, when: str, diff: str | bytes) -> None:
        """A diff as the plugin saves it: the repo's change so far, before or after a call (parser/README.md)."""
        self.saved_diffs.append((call_id, when, diff))

    def saved_return(self, call_id: str, name: str, text: str | bytes) -> None:
        """A result file as the plugin copies it into the handover's returns (bundle/README.md, "The returns"):
        result.json, unusable-<n>.json or misplaced-*.json."""
        self.saved_returns.append((call_id, name, text))

    def log(self, event: str, **fields) -> None:
        """A line of the plugin's log, protocol.jsonl, made by log_line."""
        self.protocol_log = (self.protocol_log or []) + [log_line(event, **fields)]

    def logged(self, event: str, **fields) -> list[dict]:
        """The log's lines of that kind so far, and of those only the ones with the fields given, as they are in it: a
        test may read them, or change them before write()."""
        asked = log_line(event, **fields).items()
        return [line for line in self.protocol_log or [] if line.items() >= asked]

    def file(self, file: Path, content: dict | str | bytes) -> None:
        """A file of the folder's, by its path in it (trial_folder's names: LIMITS, HIDDEN_TESTS, …): a dictionary
        as JSON, a text or bytes as they are. Written last, so it can stand in for one that write() makes: a result.json
        cut off, say."""
        self.files[file] = content

    def text(self, sid: str, text: str, kind: str = "text", agent: str = "frontier") -> None:
        """The model's own writing: a text or reasoning part."""
        self.part(sid, agent, {"type": kind, "text": text})

    def request(self, sid: str | None, prompt: int, cached: int, completion: int, reasoning: int,
                parent: str | None = None, server: str = "glm", finish_reason: str = "tool_calls",
                stuck: dict | None = None, start: int | None = None, seconds: float = 1.0,
                queue_ms: float | None = 0.0) -> None:  # fmt: skip
        """One chat request as the relay records it, answered to the end with vLLM's token counts and timings (none
        if queue_ms is None) and the relay's stuck flag (None: not stuck)."""
        n = len(self.requests) + 1
        metrics = {"queue_time_ms": queue_ms, "time_to_first_token_ms": 250.0, "generation_time_ms": 500.0}
        usage = {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion,
                 "prompt_tokens_details": {"cached_tokens": cached, "created_cache_tokens": 0},
                 "completion_tokens_details": {"reasoning_tokens": reasoning}}  # fmt: skip
        self.requests.append({"n": n, "start": iso(n if start is None else start), "server": server,
                              "endpoint": CHAT, "model": SERVED[server],
                              "stream": True, "seconds": seconds,
                              "metrics": None if queue_ms is None else metrics,
                              "session": sid, "parent_session": parent, "status": 200, "stream_ended": True,
                              "finish_reason": finish_reason, "usage": usage, "stuck": stuck})  # fmt: skip

    def server_down(self, sid: str, server: str = "glm") -> None:
        """A chat request the relay couldn't pass on: the server's address file was gone (relay.py, Relay._handle).
        It has no answer, so no token counts and no stuck flag."""
        n = len(self.requests) + 1
        self.requests.append({"n": n, "start": iso(n), "server": server, "endpoint": CHAT,
                              "model": SERVED[server], "stream": True, "seconds": 0.0, "session": sid,
                              "parent_session": None, "server_down": True,
                              "error": "no address file", "status": 503})  # fmt: skip

    def write(self) -> Path:
        (self.folder / DATABASE).parent.mkdir(parents=True)
        graded = {"rewards": {"reward": self.reward}} if self.reward is not None else None
        env = {"OPENCODE_CONFIG": f"/opt/bundle/variants/{self.variant}.json"} if self.variant else {}
        error = {"exception_type": self.error[0], "exception_message": self.error[1]} if self.error else None
        ran = {"started_at": AGENT_START.isoformat(),
               "finished_at": (AGENT_START + timedelta(minutes=self.agent_minutes)).isoformat()}  # fmt: skip
        task = {"task": {"path": f"/share/tasks/swe-rebench-leaderboard/{self.task}"}} if self.task_in_config else {}
        result = {"task_name": f"swe-rebench/{self.task}", "trial_name": self.folder.name, "verifier_result": graded,
                  "config": {**task, "agent": {"name": "opencode", "env": env}}, "exception_info": error,
                  "agent_execution": ran if self.agent_times else None}  # fmt: skip
        (self.folder / RESULT).write_text(json.dumps(result))
        if self.database:
            self._write_database(self.folder / DATABASE)
        for call_id, when, diff in self.saved_diffs:
            _write(self.folder / DIFFS / call_id / f"{when}.diff", diff)
        for call_id, name, text in self.saved_returns:
            _write(self.folder / RETURNS / call_id / name, text)
        if self.protocol_log is not None:  # each line through log_line again: a test may have changed it since
            _write(self.folder / PROTOCOL_LOG, _lines(log_line(**line) for line in self.protocol_log))
        (self.folder / RECORD).parent.mkdir()
        if self.record:
            (self.folder / RECORD).write_text(_lines(self.requests))
        if self.max_tokens is not None:
            (self.folder / PROMPTS).write_text(_lines(
                {"n": r["n"], "messages": [], "tools": None, "params": {"max_tokens": self.max_tokens}}
                for r in self.requests))  # fmt: skip
        for file, content in self.files.items():
            _write(self.folder / file, json.dumps(content) if isinstance(content, dict) else content)
        return self.folder

    def _write_database(self, path: Path) -> None:
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, agent TEXT, model TEXT, "
                   "time_created INTEGER NOT NULL)")  # fmt: skip
        db.execute("CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT NOT NULL, time_created INTEGER, "
                   "data TEXT NOT NULL)")  # fmt: skip
        db.execute("CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT NOT NULL, session_id TEXT NOT NULL, "
                   "time_created INTEGER, data TEXT NOT NULL)")  # fmt: skip
        db.executemany("INSERT INTO session VALUES (?, ?, ?, ?, ?)", self.sessions)
        for i, m in enumerate(self.messages):
            db.execute("INSERT INTO message VALUES (?, ?, ?, ?)",
                       (f"msgb{i:04}", m["session"], m["at"], json.dumps(m["data"])))  # fmt: skip
        for i, ((sid, agent, part), begun) in enumerate(zip(self.parts, self.in_message, strict=True)):
            if begun is None:
                message = {"role": "assistant", "agent": agent, "mode": agent, "summary": agent == "compaction",
                           "time": {"created": i, "completed": i}}  # fmt: skip
                db.execute("INSERT INTO message VALUES (?, ?, ?, ?)", (f"msg{i:04}", sid, i, json.dumps(message)))
            db.execute("INSERT INTO part VALUES (?, ?, ?, ?, ?)",
                       (f"prt{i:04}", f"msg{i:04}" if begun is None else f"msgb{begun:04}", sid, i,
                        json.dumps(part)))  # fmt: skip
        db.commit()
        db.close()


def _lines(values) -> str:
    """JSON lines, as the relay and the plugin write them."""
    return "".join(json.dumps(v) + "\n" for v in values)


def _write(file: Path, content: str | bytes) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        file.write_bytes(content)
    else:
        file.write_text(content)
