"""When each handover ran. A handover is one `task` tool call of the frontier agent (GLOSSARY.md), and what its subagent
did is everything in the session it ran in between the call's start and its end. Counting by time keeps handovers apart
that share a session: before the plugin refuses it, the frontier agent can continue an earlier subagent's session
(`task_id`), and then the session's calls belong to several handovers (P4's trial of job 3486021).

The call's part names that session in its metadata as soon as the subagent starts, and has the call's start and end in
its state (OpenCode 1.19.5, tool/task.ts, session/processor.ts). A call that was refused or failed before that names
none: no subagent ran."""

from typing import NamedTuple

from parser.tokens import parts_of, roots
from trial_folder import Part, TrialFolder


class Window(NamedTuple):
    handover: int  # 1, 2, … in the order the calls were made
    call: Part  # the `task` tool part
    child_session: str  # the session it ran in; empty if it started none
    start_ms: int | None
    end_ms: int | None  # None if it was still running when the trial ended

    @property
    def state(self) -> dict:
        return self.call.data.get("state") or {}


def task_parts(t: TrialFolder) -> list[Part]:
    """Every `task` tool call, a subagent's included (OpenCode refuses those, as every role's rules do)."""
    return [p for p in parts_of(t, "tool") if p.data.get("tool") == "task"]


def windows(t: TrialFolder) -> list[Window]:
    frontier = roots(t)
    found = []
    for call in task_parts(t):
        if call.session not in frontier:
            continue
        state = call.data.get("state") or {}
        times = state.get("time") or {}
        child = (state.get("metadata") or {}).get("sessionId") or ""
        found.append(Window(len(found) + 1, call, child, times.get("start"), times.get("end")))
    return found


def handover_at(found: list[Window], session: str, ms: int | None) -> int | None:
    """The handover that ran in the session at that time; None if none did."""
    if ms is None:
        return None
    then = [w for w in found if w.child_session == session and w.start_ms is not None and w.start_ms <= ms
            and (w.end_ms is None or ms <= w.end_ms)]  # fmt: skip
    return max(then, key=lambda w: w.start_ms or 0).handover if then else None
