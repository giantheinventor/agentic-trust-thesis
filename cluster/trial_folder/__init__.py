"""A trial folder (GLOSSARY.md, "Trial folder"): everything one attempt at a trial leaves behind, as Harbor, the
backend, the protocol plugin and the study lay it out, read by one set of rules (ticket deepening/01; README.md has the
layout).

A TrialFolder opens nothing when made: it reads each file the first time it's asked for, and keeps it, so a caller that
only wants the reward never copies opencode.db. It gives the files as they lie and the facts of result.json, each by its
own rule; the tables built from them stay with the parser, the measures with measures/.

One rule for missing and broken files, every file (ticket 25: what a log doesn't say stays empty and is flagged):
- a missing file reads as None; an empty JSON-lines file, diff, saved return or trial.log as empty;
- a line of a JSON-lines file that isn't a JSON object (one cut off when its writer was killed) is skipped, and its
  number kept (JsonLines.unreadable); a row of opencode.db whose data isn't one, likewise by its id;
- a JSON file that isn't one whole object (cut off, empty), and an opencode.db that SQLite can't read (one without
  OpenCode's tables, a file of 0 bytes included), read as None, and broken() says why.
No missing or broken file raises: each caller decides what "not there" means for it.
"""

import json
import os
import re
import shutil
import sqlite3
import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Literal, NamedTuple, cast

RESULT = Path("result.json")  # Harbor's: the trial's outcome
# Harbor's too: its log of the trial, with the backend's lines in it (the container up, the agent ended), and what
# grading left in /logs/verifier (reward.txt, test.sh's output test-stdout.txt)
TRIAL_LOG, VERIFIER = Path("trial.log"), Path("verifier")
REWARD_FILE, TEST_OUTPUT = "reward.txt", "test-stdout.txt"  # in verifier/

# OpenCode's data folder (Harbor's XDG_DATA_HOME): its database, where SQLite keeps the latest writes in the -wal file
# until it folds them in, with their index in -shm
DATA = Path("agent/opencode/xdg-data/opencode")
DATABASE = DATA / "opencode.db"
DATABASE_FILES = (DATABASE, DATA / "opencode.db-wal", DATA / "opencode.db-shm")

# The backend's records (backend/grading.py, watchdogs.py, bundle_copy.py, self_check.py)
GRADING = Path("grading")
GRADING_START, REVERTED, HIDDEN_TESTS = GRADING / "start.json", GRADING / "reverted.json", GRADING / "hidden-tests.json"
LIMITS, BUNDLE, SELF_CHECK = Path("limits.json"), Path("bundle.json"), Path("self-check.json")
# The AI-agent files the backend moved out of the trial repo while the agent runs (backend/trial_repo.py); not read here
AGENT_FILES = Path("agent-files")
# In the pilot, the stopped container, saved before it is deleted (backend/archive.py), and the file it is written to
# until it is whole; not read here
CONTAINER_ARCHIVE, CONTAINER_ARCHIVE_PART = Path("container.tar.gz"), Path("container.tar.gz.part")
# The study's (run/ledger.py): when the attempt started, and its row of attempts.tsv once it ended
STARTED, STOP = Path("started.json"), Path("stop.json")
# The study's folder: trials/<task>__<variant>/ has the attempt that counts, or the one running, and
# interrupted/<task>__<variant>__<n>/ each infrastructure failure, attempt n of the trial
TRIALS, INTERRUPTED = "trials", "interrupted"
# The trial folder's folders that Harbor mounts into the container (/logs/agent, …): the agents can write anything there
CONTAINER_LOGS = frozenset({"agent", "user-agent", "verifier", "artifacts"})
JSON_FILES = (RESULT, GRADING_START, REVERTED, HIDDEN_TESTS, LIMITS, BUNDLE, SELF_CHECK, STARTED, STOP)

# The relay's (backend/model_link.py, relay.py): its record of every request, and the prompt store, each chat request's
# messages and answer as hashes of the pieces kept once each
MODEL_LINK = Path("model-link")
RECORD, PROMPTS, PIECES = MODEL_LINK / "requests.jsonl", MODEL_LINK / "prompts.jsonl", MODEL_LINK / "pieces.jsonl"
# The relay's and the forwarder's own output (backend/model_link.py); not read here
RELAY_LOG, FORWARDER_LOG = MODEL_LINK / "relay.log", MODEL_LINK / "forwarder.log"
# The protocol plugin's log, /logs/agent/protocol.jsonl in the container (bundle/README.md, "The protocol plugin")
PROTOCOL_LOG = Path("agent/protocol.jsonl")
LINE_FILES = (RECORD, PROMPTS, PIECES, PROTOCOL_LOG)
# The plugin's saved diffs, the repo's change so far before and after a call: agent/diffs/<call id>/before.diff and
# after.diff (parser/README.md, "Saved diffs")
DIFFS = PROTOCOL_LOG.parent / "diffs"
type When = Literal["before", "after"]
BEFORE: When = "before"
AFTER: When = "after"
# The plugin's copies of a handover's result files, as it read them: agent/returns/<call id>/result.json if it was
# usable, unusable-<n>.json after the nth re-prompt, misplaced-*.json moved out of the repo (bundle/README.md, "The
# returns")
RETURNS = PROTOCOL_LOG.parent / "returns"
# A call id that can name a folder: the plugin saves nothing for another. A copy of the plugin's rule (protocol.js and
# returns.js, CALL_ID), which it doesn't export: exporting it would change the plugin (deepening/09).
CALL_ID = re.compile(r"[\w-]+", re.ASCII)
CHAT = "chat/completions"  # the relay's endpoint of a chat request

# The plugin log's names, for the Python readers (deepening/09): the field every line names its kind in, and the kinds
# they read, all of them in KINDS_READ, which a laptop test holds to the plugin log's list, plugin-log.json
# (deepening/08; tests/test_plugin_log.py). The lines stay plain dictionaries.
EVENT = "event"
LOADED = "loaded"
DIFFS_READY, DIFFS_UNAVAILABLE = "diffs-ready", "diffs-unavailable"
REFUSED = "refused"
HANDOVER_STARTED, HANDOVER_RETURNED = "handover-started", "handover-returned"
SUBAGENT_SESSION = "subagent-session"
RESULT_FILE_CALL = "result-file-call"
UNUSABLE_RETURN = "unusable-return"
RE_PROMPT_STARTED, RE_PROMPT_ENDED = "re-prompt-started", "re-prompt-ended"
RETURN_USABLE, REPORT_FAILURE = "return-usable", "report-failure"
HANDOVER_FAILED, HANDOVER_ENDED_WITHOUT_RETURN = "handover-failed", "handover-ended-without-return"
CONTRACT_TESTS_MET = "contract-tests-met"
RESULT_FILE_MOVED, RESULT_FILE_NOT_MOVED = "result-file-moved", "result-file-not-moved"
APPROVAL_ROUND = "approval-round"
DIFFS_LINE = "diffs"  # one per call with diffs around it; DIFFS is their folder
KINDS_READ = (LOADED, DIFFS_READY, DIFFS_UNAVAILABLE, REFUSED, HANDOVER_STARTED, HANDOVER_RETURNED, SUBAGENT_SESSION,
              RESULT_FILE_CALL, UNUSABLE_RETURN, RE_PROMPT_STARTED, RE_PROMPT_ENDED, RETURN_USABLE, REPORT_FAILURE,
              HANDOVER_FAILED, HANDOVER_ENDED_WITHOUT_RETURN, CONTRACT_TESTS_MET, RESULT_FILE_MOVED,
              RESULT_FILE_NOT_MOVED, APPROVAL_ROUND, DIFFS_LINE)  # fmt: skip
# The rules a refused line names (rule), as the plugin lists them (protocol.js, RULES), which a laptop test holds
# REFUSAL_RULES to (backend/tests/test_protocol_plugin.py): the frontier agent's, then the two of a subagent's
# re-prompt. SEPARATE_SESSIONS here is the rule; bundle/variant_configs.py's is the option that turns it on.
EDIT_LOCK, ONE_HANDOVER_AT_A_TIME, RESUME_OWN_SESSION = "edit-lock", "one-handover-at-a-time", "resume-own-session"
SEPARATE_SESSIONS, BRIEF_TEMPLATE, CONTRACT_TESTS_FIRST = "separate-sessions", "brief-template", "contract-tests-first"
RE_PROMPT_TOOLS_OFF, RE_PROMPT_RESULT_FILE_ONLY = "re-prompt-tools-off", "re-prompt-result-file-only"
REFUSAL_RULES = (EDIT_LOCK, ONE_HANDOVER_AT_A_TIME, RESUME_OWN_SESSION, SEPARATE_SESSIONS, BRIEF_TEMPLATE,
                 CONTRACT_TESTS_FIRST, RE_PROMPT_TOOLS_OFF, RE_PROMPT_RESULT_FILE_ONLY)  # fmt: skip
# OpenCode's shell tool, whatever the shell, as opencode.db names its calls (protocol.js, SHELL, which a laptop test
# holds this to)
SHELL = "bash"


class JsonLines(NamedTuple):
    """A JSON-lines file as written."""

    lines: list[dict]  # the lines that are JSON objects, in order
    unreadable: list[int]  # the others, by number from 1: cut off when the writer was killed, say


class Session(NamedTuple):
    """A row of opencode.db's session table, as far as it is read."""

    id: str
    parent_id: str | None
    agent: str | None
    model: str | None  # JSON: {"id": …, "providerID": …, "variant": …}
    start_ms: int  # when it was made
    end_ms: int | None  # when one of its messages was last made or completed; None if it has no message


class Message(NamedTuple):
    """A row of opencode.db's message table. A model call is in an assistant message; a stream OpenCode started again
    after an error is a second call in the same one."""

    id: str
    session: str
    created_ms: int
    data: dict


class Part(NamedTuple):
    """A row of opencode.db's part table: a piece of a message, such as a tool call or a step's end."""

    id: str
    message: str
    session: str
    created_ms: int  # when it was written
    data: dict


class Database(NamedTuple):
    """opencode.db's sessions, messages and parts."""

    sessions: list[Session]  # by id
    messages: list[Message]  # in the order they were made
    parts: list[Part]  # in the order they were written
    unreadable: list[str]  # the messages and then the parts whose data isn't a JSON object, by id


class Error(NamedTuple):
    """The trial's error, as Harbor records it (exception_info): Harbor keeps only the first."""

    type: str
    message: str


class TrialFolder:
    """One trial folder. Each property reads its file the first time it's asked for."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._read: dict[Path, object] = {}  # each file read so far, as read
        self._broken: dict[Path, str] = {}

    @property
    def name(self) -> str:
        return self.path.name

    def broken(self, file: Path) -> str | None:
        """Why a file that is there can't be read: a JSON file cut off or empty, a database SQLite can't read, say;
        None if it was read, or isn't there. file: one of JSON_FILES, LINE_FILES, DATABASE or TRIAL_LOG."""
        if file in JSON_FILES:
            self._read_json(file)
        elif file in LINE_FILES:
            self._read_lines(file)
        elif file == DATABASE:
            _ = self.database
        elif file == TRIAL_LOG:
            _ = self.trial_log
        else:
            raise ValueError(f"{file} is no file of a trial folder's that broken() knows")
        return self._broken.get(file)

    # result.json: the whole dictionary for the checks, and each fact production code reads by its own rule

    @property
    def result(self) -> dict | None:
        return self._read_json(RESULT)

    @property
    def trial_name(self) -> str | None:
        """Harbor's name of the trial: its result has one, its job's doesn't."""
        return _text(self._at("trial_name"))

    @property
    def task(self) -> str | None:
        """The task's id, as its image and task folder are named: the name of its folder (config.task.path), else the
        last part of task_name (swe-rebench/<id>)."""
        if (path := _text(self._at("config", "task", "path"))) is not None:
            return PurePosixPath(path).name
        name = _text(self._at("task_name"))
        return name.rpartition("/")[2] if name is not None else None

    @property
    def variant(self) -> str | None:
        """The variant config's name, as the trial job passes it: OPENCODE_CONFIG's file name, without .json."""
        config = _text(self._at("config", "agent", "env", "OPENCODE_CONFIG"))
        return PurePosixPath(config).name.removesuffix(".json") if config is not None else None

    @property
    def reward(self) -> float | None:
        """1.0 if the hidden tests pass, 0.0 if not; None if Harbor wrote no reward."""
        reward = self._at("verifier_result", "rewards", "reward")
        return float(reward) if isinstance(reward, int | float) and not isinstance(reward, bool) else None

    @property
    def graded(self) -> bool:
        """Harbor wrote rewards (verifier_result.rewards), whatever they are."""
        return self._at("verifier_result", "rewards") is not None

    @property
    def error(self) -> Error | None:
        info = self._at("exception_info")
        if not isinstance(info, dict):
            return None
        return Error(_text(info.get("exception_type")) or "", _text(info.get("exception_message")) or "")

    @property
    def agent_name(self) -> str | None:
        """Harbor's name of the agent that ran (config.agent.name): opencode, or a check's own."""
        return _text(self._at("config", "agent", "name"))

    @property
    def trial_started(self) -> datetime | None:
        """When Harbor started the trial (started_at): before its container started."""
        return _time(self._at("started_at"))

    @property
    def agent_started(self) -> datetime | None:
        return _time(self._at("agent_execution", "started_at"))

    @property
    def agent_ended(self) -> datetime | None:
        return _time(self._at("agent_execution", "finished_at"))

    @property
    def verifier_started(self) -> datetime | None:
        """When grading began."""
        return _time(self._at("verifier", "started_at"))

    # Harbor's log and grading's output

    @property
    def trial_log(self) -> str | None:
        """trial.log: Harbor's lines and the backend's, as text."""
        return self._once(TRIAL_LOG, lambda: self._read_text(TRIAL_LOG))

    @property
    def verifier_files(self) -> dict[str, bytes] | None:
        """What grading left in verifier/, by name, as bytes: reward.txt, test.sh's output test-stdout.txt."""
        return self._once(VERIFIER, lambda: _files(self.path / VERIFIER))

    # The backend's and the study's records

    @property
    def grading_start(self) -> dict | None:
        """grading/start.json: the starting commit, and the test files already differing from it
        (backend/grading.py)."""
        return self._read_json(GRADING_START)

    @property
    def reverted(self) -> dict | None:
        """grading/reverted.json: the test files the agents changed, restored or deleted before the hidden tests."""
        return self._read_json(REVERTED)

    @property
    def hidden_tests(self) -> dict | None:
        """grading/hidden-tests.json: whether the hidden test patch applied and a test ran."""
        return self._read_json(HIDDEN_TESTS)

    @property
    def limits(self) -> dict | None:
        """limits.json: the container's limits, what it used, and a limit it hit (backend/watchdogs.py)."""
        return self._read_json(LIMITS)

    @property
    def bundle(self) -> dict | None:
        """bundle.json: what the trial changed in its copy of the bundle (backend/bundle_copy.py)."""
        return self._read_json(BUNDLE)

    @property
    def self_check(self) -> dict | None:
        """self-check.json: the backend's checks before the agent started (backend/self_check.py)."""
        return self._read_json(SELF_CHECK)

    @property
    def started(self) -> dict | None:
        """started.json: the study's attempt number and when it started (run/ledger.py)."""
        return self._read_json(STARTED)

    @property
    def stop(self) -> dict | None:
        """stop.json: the attempt's row of attempts.tsv, once it ended (run/ledger.py)."""
        return self._read_json(STOP)

    # opencode.db

    @property
    def database(self) -> Database | None:
        """opencode.db's sessions, messages and parts, read from a copy with its -wal and -shm files: opening the
        database itself may change them. None without opencode.db, or if SQLite can't read it."""
        return self._once(DATABASE, self._load_database)

    def _load_database(self) -> Database | None:
        if not (self.path / DATABASE).is_file():
            return None
        try:
            with database_copy(self.path) as db:
                return _rows(db)
        except (sqlite3.Error, OSError) as e:
            self._broken[DATABASE] = f"{type(e).__name__}: {e}"
            return None

    # The relay's files in model-link/, and the plugin's log

    @property
    def record(self) -> JsonLines | None:
        """The relay's record, requests.jsonl: one line per request it got (backend/relay.py, Relay._handle)."""
        return self._read_lines(RECORD)

    @property
    def chat_requests(self) -> list[dict] | None:
        """The record's chat requests that the relay didn't refuse, in its order; None without a record."""
        record = self.record
        return None if record is None else [r for r in record.lines if r.get("endpoint") == CHAT and "refused" not in r]

    @property
    def prompts(self) -> JsonLines | None:
        """The prompt store's prompts.jsonl: per chat request passed on, its number n (as in the record), its messages
        and tools, and later its answer, as hashes (backend/relay.py, PromptStore)."""
        return self._read_lines(PROMPTS)

    @property
    def pieces(self) -> JsonLines | None:
        """The prompt store's pieces.jsonl: each distinct message, tool list and answer once, as {"hash": …,
        "piece": …}."""
        return self._read_lines(PIECES)

    @property
    def protocol_log(self) -> JsonLines | None:
        """The protocol plugin's log, protocol.jsonl: one line per event (bundle/README.md, "Its log")."""
        return self._read_lines(PROTOCOL_LOG)

    # The plugin's saved diffs and returns

    def saved_diff(self, call_id: str, when: When) -> bytes | None:
        """A call's diff, `when` BEFORE or AFTER it, as saved: bytes, empty if nothing had changed yet; None if none
        was saved, or the call id can't name a folder."""
        if not CALL_ID.fullmatch(call_id):
            return None
        file = DIFFS / call_id / f"{when}.diff"
        return self._once(file, lambda: _bytes(self.path / file))

    @property
    def diff_calls(self) -> list[str]:
        """The calls the plugin saved diffs for, by id: its folders in agent/diffs/."""
        folder = self.path / DIFFS
        return sorted(f.name for f in folder.iterdir() if f.is_dir()) if folder.is_dir() else []

    def saved_returns(self, call_id: str) -> dict[str, bytes] | None:
        """A handover's saved result files by name, as bytes; None if none were saved, or the call id can't name a
        folder."""
        if not CALL_ID.fullmatch(call_id):
            return None
        return self._once(RETURNS / call_id, lambda: _files(self.path / RETURNS / call_id))

    def _at(self, *keys: str) -> object:
        value: object = self.result
        for key in keys:
            value = value.get(key) if isinstance(value, dict) else None
        return value

    def _once[T](self, file: Path, read: Callable[[], T]) -> T:
        """The file as read the first time it was asked for."""
        if file not in self._read:
            self._read[file] = read()
        return cast(T, self._read[file])

    def _read_json(self, file: Path) -> dict | None:
        return self._once(file, lambda: self._load_json(file))

    def _read_lines(self, file: Path) -> JsonLines | None:
        return self._once(file, lambda: self._load_lines(file))

    def _read_text(self, file: Path) -> str | None:
        """The file's text; None if it isn't there or can't be read, which broken() then says. A byte that isn't
        UTF-8 becomes U+FFFD."""
        try:
            return (self.path / file).read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return None
        except OSError as e:
            self._broken[file] = f"can't be read: {e}"
            return None

    def _load_lines(self, file: Path) -> JsonLines | None:
        if (text := self._read_text(file)) is None:
            return None
        lines, unreadable = [], []
        # A line ends at "\n" alone: the plugin's JSON keeps U+2028 and the like as they are, which splitlines() ends
        # lines at too
        for number, line in enumerate(text.removesuffix("\n").split("\n") if text else [], 1):
            try:
                value = json.loads(line)
            except ValueError:
                value = None
            if isinstance(value, dict):
                lines.append(value)
            else:
                unreadable.append(number)
        return JsonLines(lines, unreadable)

    def _load_json(self, file: Path) -> dict | None:
        if (text := self._read_text(file)) is None:
            return None
        if not text.strip():
            self._broken[file] = "empty"
            return None
        try:
            value = json.loads(text)
        except ValueError:
            self._broken[file] = "cut off, or not JSON"
            return None
        if not isinstance(value, dict):
            self._broken[file] = "not a JSON object"
            return None
        return value


@contextmanager
def database_copy(folder: Path) -> Generator[sqlite3.Connection]:
    """A trial folder's opencode.db, opened from a copy with its -wal and -shm files, for a query of a check's own:
    opening the database itself may fold the WAL into it. Without opencode.db, the copy is an empty database."""
    with tempfile.TemporaryDirectory() as copy:
        for file in DATABASE_FILES:
            if (folder / file).is_file():
                shutil.copy2(folder / file, Path(copy) / file.name)
        db = sqlite3.connect(Path(copy) / DATABASE.name)
        try:
            yield db
        finally:
            db.close()


def _rows(db: sqlite3.Connection) -> Database:
    sessions = [Session(*row) for row in db.execute(
        "SELECT id, parent_id, agent, model, time_created, "
        "(SELECT MAX(COALESCE(CASE WHEN json_valid(m.data) THEN json_extract(m.data, '$.time.completed') END, "
        "m.time_created)) FROM message m "
        "WHERE m.session_id = session.id) FROM session ORDER BY id")]  # fmt: skip
    unreadable: list[str] = []
    messages = [Message(*row[:-1], data) for row in db.execute(
        "SELECT id, session_id, time_created, data FROM message ORDER BY time_created, id")
        if (data := _object(row, unreadable)) is not None]  # fmt: skip
    parts = [Part(*row[:-1], data) for row in db.execute(
        "SELECT id, message_id, session_id, time_created, data FROM part ORDER BY time_created, id")
        if (data := _object(row, unreadable)) is not None]  # fmt: skip
    return Database(sessions, messages, parts, unreadable)


def _object(row: tuple, unreadable: list[str]) -> dict | None:
    """The row's data, its last column, as a JSON object; None if it isn't one, and the row's id (its first) noted."""
    try:
        data = json.loads(row[-1])
    except (TypeError, ValueError):
        data = None
    if not isinstance(data, dict):
        unreadable.append(row[0])
        return None
    return data


def _files(folder: Path) -> dict[str, bytes] | None:
    """The files in a folder by name, as bytes; None if there is no folder."""
    return {f.name: f.read_bytes() for f in sorted(folder.iterdir()) if f.is_file()} if folder.is_dir() else None


def _bytes(file: Path) -> bytes | None:
    try:
        return file.read_bytes()
    except FileNotFoundError:
        return None


def _text(value: object) -> str | None:
    """A field that is text; None if it isn't, or is empty."""
    return value if isinstance(value, str) and value else None


def _time(value: object) -> datetime | None:
    """A time in ISO form, as Harbor writes it; None if there is none."""
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


class Found(NamedTuple):
    folders: list[TrialFolder]  # by path
    unreadable: list[Path]  # the result.json files that can't be read: a trial's or a job's, nobody can tell


def find_trial_folders(below: Path, interrupted: bool = False) -> Found:
    """Every trial folder below a path, the path itself included: a folder whose result.json names its trial
    (trial_name), as Harbor's trial's does and its job's doesn't. A trial that ended before its agent started counts
    too. Nothing inside a trial folder is searched: no trial folder holds another, and a saved return's result.json is
    the agent's. Nor is, below a result.json that can't be read or is a job's, a folder where the agents could write.
    The study's interrupted attempts (interrupted/ next to trials/) are left out unless asked for, or searched."""
    found, unreadable = [], []
    for here, inside, _ in os.walk(below):
        folder = Path(here)
        inside.sort()
        studys_interrupted = folder.name == INTERRUPTED and (folder.parent / TRIALS).is_dir()
        if studys_interrupted and not interrupted and folder != Path(below):
            inside.clear()
            continue
        if not (folder / RESULT).is_file():
            continue
        trial_folder = TrialFolder(folder)
        if trial_folder.broken(RESULT) is None and trial_folder.trial_name is not None:
            found.append(trial_folder)
            inside.clear()
            continue
        if trial_folder.broken(RESULT) is not None:
            unreadable.append(folder / RESULT)
        inside[:] = [f for f in inside if f not in CONTAINER_LOGS]
    return Found(sorted(found, key=lambda t: t.path), sorted(unreadable))
