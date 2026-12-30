"""Why an attempt at a trial ended (decisions.md, "Stop reasons and retries"; ticket 21).

Every attempt gets exactly one stop reason: finished, time-out, cap hit or infrastructure. It depends on the cause only,
never on the reward. An infrastructure failure is retried from scratch; any other attempt is the trial's result. The
detail says which limit, error or server it was.

The attempt's folder is read through the trial-folder module (trial_folder/README.md), once the attempt has ended: one
TrialFolder per attempt, which the ledger (ledger.py) reads on from, so that each file is read once.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from parser.prompts import STEP_CAP_MESSAGE, requests_by_session, text_of
from run.ending import CUT_OFF, EMPTY_END, frontier_parts, last_answer_end
from trial_folder import BUNDLE, CHAT, DATABASE, RESULT, Error, TrialFolder

CANCELLED = "CancelledError"  # a trial stopped from outside
# At the agent's time limit, a server that had sent no byte for this long had hung. The longest answer without a pause
# between tokens would be one long tool call, and 10 minutes at GLM's 39 tokens/s are 23,000 tokens of it.
SILENT_AT_LIMIT = timedelta(minutes=10)
OPEN_UNTIL = timedelta(minutes=1)  # a request the time limit cut off was open until then, give or take
CAP_HIT_ERROR = "CapHitError"  # backend/watchdogs.py
AGENT_TIME_LIMIT = "AgentTimeoutError"  # Harbor's name for the agent's time limit (harbor/trial/errors.py)

FINISHED, TIME_OUT, CAP_HIT, INFRASTRUCTURE = "finished", "time-out", "cap hit", "infrastructure"


@dataclass(frozen=True)
class Stop:
    reason: str
    detail: str


def stop_of(t: TrialFolder, stopped: Stop | None = None) -> Stop:
    """The attempt's stop reason, from its trial folder. stopped: what the study stopped it for, if it did; that counts
    only if the attempt hadn't ended for a reason of its own before."""
    error = t.error
    kind = error.type if error is not None else None
    # First what counts whatever the error is: Harbor keeps only a trial's first one, and a stop from outside has its own.
    if (failure := _bundle_failure(t) or _server_went_down(t)) is not None:
        return Stop(INFRASTRUCTURE, failure)
    if (cap := _limit_hit(t, error)) is not None:
        return Stop(CAP_HIT, cap)
    # A trial past its agent time limit keeps that error, also when it was stopped while being graded.
    if stopped is not None and (t.result is None or kind == CANCELLED or (kind == AGENT_TIME_LIMIT and not t.graded)):
        return stopped
    if t.result is None:
        return Stop(INFRASTRUCTURE, f"no {RESULT}: the CPU job ended or crashed")
    if (failure := _server_error_at_the_end(t)) is not None:
        return Stop(INFRASTRUCTURE, failure)
    if error is not None and kind != AGENT_TIME_LIMIT:
        return Stop(INFRASTRUCTURE, first_line(f"{kind}: {error.message}"))
    if not t.graded:
        return Stop(INFRASTRUCTURE, "not graded" + (", after the agent's time limit" if error is not None else ""))
    if _grading_killed(t):
        return Stop(INFRASTRUCTURE, "grading killed for memory before a test ran")
    # A trial of OpenCode's without its database can't be measured, and nothing says how its run ended. Harbor only logs
    # it when copying the agent's logs out fails. Whether it is there is all that's asked here: a time-out's isn't read.
    opencode = t.agent_name == "opencode"
    if opencode and not (t.path / DATABASE).is_file():
        return Stop(INFRASTRUCTURE, f"no {DATABASE.name}")
    if error is None:
        return _own_end(t) if opencode else Stop(FINISHED, "own end")
    silent = _server_silent(t)
    return Stop(INFRASTRUCTURE, silent) if silent is not None else Stop(TIME_OUT, "agent time limit")


def _bundle_failure(t: TrialFolder) -> str | None:
    """What was wrong with the trial's copy of the bundle (backend/bundle_copy.py, bundle.json); None if nothing. A list
    of changes counts however the trial ended. A graded trial always has its copy checked: null means the record is
    wrong."""
    record = t.bundle
    if record is None:
        return None
    if changed := record.get("changed"):
        return first_line(f"bundle changed: {'; '.join(changed)}")
    return f"{BUNDLE} doesn't say whether it changed its bundle" if t.graded and changed is None else None


def is_server_down(request: dict) -> bool:
    """Whether the relay's record of this request says that its model server was down (backend/relay.py)."""
    return request.get("endpoint") == CHAT and request.get("server_down") is True


def server_down(request: dict) -> str:
    """The detail of an attempt this request ended, as is_server_down sees it."""
    return first_line(f"server down: {request.get('server')}, {request.get('error')}")


def _server_went_down(t: TrialFolder) -> str | None:
    """The first request that found its model server down, from the relay's record; None if there is none. It counts
    however the attempt went on."""
    return next((server_down(r) for r in t.chat_requests or [] if is_server_down(r)), None)


def _server_error_at_the_end(t: TrialFolder) -> str | None:
    """An error the server reported itself that ended a session, the frontier agent's or a subagent's; None if there is
    none. One that a retry got over changed nothing."""
    for request in {r.get("session"): r for r in t.chat_requests or []}.values():  # each session's last
        if _server_error(request):
            return first_line(f"server error: {request.get('server')}, {request.get('server_error')}")
    return None


def _server_silent(t: TrialFolder) -> str | None:
    """Whether a model server hung when the agent's time limit came: a request that was still open then, and had got no
    byte for SILENT_AT_LIMIT. The relay gives a server up only after 25 minutes (backend/relay.py, SILENT_SEC), and a
    trial that ends before that would be a time-out it hadn't caused."""
    limit = t.agent_ended
    for request in {r.get("session"): r for r in t.chat_requests or []}.values():  # each session's last
        began = _time(request.get("start"))
        if limit is None or began is None or request.get("usage") is not None or not request.get("error"):
            continue
        silent = limit - (_time(request.get("last_byte")) or began)
        ended = began + timedelta(seconds=request.get("seconds") or 0)
        if silent >= SILENT_AT_LIMIT and ended >= limit - OPEN_UNTIL:
            minutes = round(silent.total_seconds() / 60)
            return f"server silent: {request.get('server')}, {minutes} minutes when the time limit came"
    return None


def _grading_killed(t: TrialFolder) -> bool:
    """Whether the memory limit killed a process of grading's, and no hidden test ran (your choice, 2026-11-30: retried).
    From ticket 32 on, "no test ran" isn't an error any more, so such a trial has a reward: the cause is in
    hidden-tests.json, and the kill in limits.json. A kill before grading began was of the agent's own doing."""
    if (t.hidden_tests or {}).get("no_test_ran") is None:
        return False
    began = t.verifier_started
    kills = [e for e in (t.limits or {}).get("events", []) if e.get("limit") == "memory"]
    return began is not None and any(e["time"] >= began.timestamp() for e in kills)


def _time(text: str | None) -> datetime | None:
    """A time of the relay's record."""
    return datetime.fromisoformat(text) if text else None


def _server_error(request: dict) -> bool:
    """A 5xx answer, or an error event in a stream under status 200. A 4xx is about the request, not the server."""
    status = request.get("status") or 0
    return status >= 500 or (status == 200 and bool(request.get("server_error")))


def _limit_hit(t: TrialFolder, error: Error | None) -> str | None:
    """The limit of the container that ended the attempt, "disk" or "memory" (backend/watchdogs.py): whatever error it
    left in result.json. The error names it if limits.json couldn't be written."""
    hit = (t.limits or {}).get("cap_hit")
    if hit is None and error is not None and error.type == CAP_HIT_ERROR:
        hit = error.message.partition(":")[0]
    return hit


def _own_end(t: TrialFolder) -> Stop:
    """How an attempt ended that Harbor records as a normal end: its step cap or its output limit may have ended it. A
    row of opencode.db that can't be read counts like a database that can't: nothing says whose session it was, and the
    frontier agent's last answer may be in it."""
    db = t.database
    if db is None or db.unreadable:
        why = t.broken(DATABASE) if db is None else f"unreadable rows {', '.join(db.unreadable)}"
        return Stop(INFRASTRUCTURE, first_line(f"{DATABASE.name} can't be read: {why}"))
    parts, roots = frontier_parts(db)
    if _told_at_step_cap(t, roots):
        return Stop(CAP_HIT, "step cap")
    ends = [i for i, (_, p) in enumerate(parts) if p.get("type") == "step-finish"]
    how = last_answer_end(parts, ends)
    if how == CUT_OFF:
        return Stop(CAP_HIT, "output cap")
    return Stop(FINISHED, "empty answer" if how == EMPTY_END else "own end")


def _told_at_step_cap(t: TrialFolder, roots: set[str]) -> bool:
    """Whether the frontier agent's last request carried OpenCode's "maximum steps reached" message: from its step cap
    on, every request ends with it (technical-notes.md, "Step caps")."""
    asked = [r for session, requests in requests_by_session(t).items() if session in roots for r in requests]
    return bool(asked and asked[-1].messages and text_of(asked[-1].messages[-1]).startswith(STEP_CAP_MESSAGE))


def first_line(text: str) -> str:
    """A detail's text: one line, not too long for a table."""
    return (text.strip().splitlines() or [""])[0][:300]
