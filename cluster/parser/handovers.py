"""Handovers (ticket 11): each trial's handovers from opencode.db, and the manipulation check.

A handover is one `task` tool call of the frontier agent (GLOSSARY.md). The call's prompt is the brief, and the session
the tool starts is the subagent's, its child session. What the tool gives back, the subagent's last text, is the
return (decisions.md, "Returns": in P0 and P1 the return is the subagent's last message). The task tool part keeps all
three (OpenCode 1.19.5, tool/task.ts): its input, its metadata naming the child session, and its output. A handover's
tokens are those of the model calls its child session made between the call's start and its end (windows.py).

The manipulation check (decisions.md, "Measures"): the root session's agent and the child sessions by agent and model.
B has no child sessions; every child session of a P variant runs on Qwen, in a role that variant has.
"""

import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated

from bundle.variant_configs import ROLES, SUBAGENT_MODEL
from parser.steps import StepRow, from_iso, queue_ms
from parser.tokens import FRONTIER, SUBAGENT, SessionRow, Trial, by_agent, columns, parts_of, plural, summed
from parser.windows import Window, handover_at
from parser.work import Work
from trial_folder import TrialFolder

ROOT_AGENT = "frontier"  # the root session's agent name in OpenCode, in every variant (the configs' default_agent)

# OpenCode's task tool output for a finished handover (tool/task.ts, renderOutput), the subagent's last text inside.
ENVELOPE = re.compile(r'<task id="[^"]*" state="completed">\n(?:<summary>.*?</summary>\n)?<task_result>\n(.*)\n'
                      r"</task_result>\n</task>", re.DOTALL)  # fmt: skip


@dataclass
class HandoverRow:
    """One handover of a trial: a `task` tool call and the subagent's work in it."""

    trial: Annotated[str, "the trial folder's name"]
    handover: Annotated[int, "1, 2, … in the order the calls were made"]
    caller: Annotated[str, "the session that made the call: the frontier agent's"]
    caller_step: Annotated[int | None, "the frontier agent's step that made the call, its number in steps.tsv"]
    tool_call: Annotated[int, "the call's number in tool_calls.tsv"]
    call: Annotated[str, "the task tool part's id in opencode.db"]
    call_id: Annotated[str, "the call's id in OpenCode, which names its saved diffs"]
    status: Annotated[str, "the call's state: completed, error, or running or pending if the trial ended during it"]
    role: Annotated[str, "the subagent the call asked for (subagent_type)"]
    child_session: Annotated[str, "the session the call started or resumed; empty if it did neither"]
    child_session_agent: Annotated[str, "that session's agent in opencode.db: the subagent's role"]
    model: Annotated[str, "that session's model, provider/model"]
    started: Annotated[bool, "a subagent started; False if the call was refused, rejected or failed before that"]
    resumed: Annotated[bool, "the call asked to continue an earlier session (task_id)"]
    steps: Annotated[
        int | None,
        "finished model calls of that session between the call's start and end; empty, like every count of what the "
        "subagent did, if the session isn't in opencode.db",
    ]
    input: Annotated[
        int | None,
        "prompt tokens not found in vLLM's prompt cache, summed over those calls; empty, like the other counts, if a "
        "subagent started but none of its calls has counts",
    ]
    cached_input: Annotated[int | None, "prompt tokens found there, summed over those calls"]
    output: Annotated[int | None, "completion tokens other than reasoning, summed over those calls"]
    reasoning: Annotated[int | None, "reasoning tokens, summed over those calls"]
    total: Annotated[int | None, "the four counts together: the subagent context processed for this handover"]
    start_ms: Annotated[int | None, "when the call started, ms since 1970"]
    end_ms: Annotated[int | None, "when it ended; empty if it was still running when the trial ended"]
    wait_ms: Annotated[int | None, "how long the frontier agent waited: end_ms - start_ms"]
    relay_requests: Annotated[
        int | None,
        "chat requests of the child session that reached the relay during the call; empty, like queue_ms, without a "
        "relay record",
    ]
    queue_ms: Annotated[
        float | None, "how long those requests waited in the model server's queue, as far as vLLM reported it"
    ]
    queue_times_missing: Annotated[
        int | None,
        "model calls whose time in the queue isn't known: those requests without vLLM's (cut off, refused, or the "
        "server down), and the handover's steps that aren't in the relay's record",
    ]
    wait_net_ms: Annotated[
        float | None,
        "the wait net of server queueing: wait_ms - queue_ms; empty if a queue time is missing, or if neither log has "
        "a model call of a subagent that started",
    ]
    tool_calls: Annotated[int | None, "the subagent's tool calls in it"]
    compactions: Annotated[int | None, "the compactions of the child session in it"]
    brief: Annotated[str, "the call's prompt: what the frontier agent sent"]
    brief_chars: Annotated[int, "its length in characters"]
    return_text: Annotated[
        str, "what the frontier agent got back: the subagent's last text, out of OpenCode's <task> envelope"
    ]
    return_chars: Annotated[int, "its length in characters"]
    changed_files: Annotated[
        str,
        "the repo's files that changed during the subagent's steps, one per line (OpenCode's own record); without "
        "files git ignores",
    ]
    diff_before: Annotated[
        str | None,
        "the repo's change so far when the handover began, as the plugin saved it; empty if it had none or saved "
        "none (diffs_saved)",
    ]
    diff_after: Annotated[str | None, "the same when it ended"]
    diffs_saved: Annotated[
        bool | None, "both were saved; empty for a handover that needs none: an `explore` one, or one that never ran"
    ]
    error: Annotated[str, "the call's error, if it failed"]


@dataclass
class Delegation:
    """A trial's handovers in short, and the manipulation check: the columns trials.tsv adds to TrialRow's."""

    variant: Annotated[str, "the variant config the trial ran with (OPENCODE_CONFIG in result.json), e.g. b or p0"]
    root_agent: Annotated[str, 'the root session\'s agent in opencode.db; "; " between several']
    child_sessions: Annotated[str, "the subagent sessions by agent and model, <agent> on <provider/model>: <count>; …"]
    handovers: Annotated[
        int | None,
        "the frontier agent's `task` tool calls, those that started no subagent included (unstarted_handovers); "
        "empty, like every count, if the trial has no opencode.db",
    ]
    manipulation_check: Annotated[
        bool | None,
        "the root session is the frontier agent's, B has no child session, and every child session of a P variant "
        "runs on Qwen in one of that variant's roles; empty if it can't be decided: an unknown variant, or no "
        "session in opencode.db",
    ]
    delegation_flags: Annotated[str, 'what fails the check or looks wrong, "; " between items; empty if nothing']


def delegating(variant: str) -> bool:
    """Whether the variant's frontier agent hands work to subagents (P0-P4, not B)."""
    return bool(ROLES.get(variant))


def tool_parts(t: TrialFolder, tools: Iterable[str]) -> list[tuple[str, str, dict]]:
    """The parts in opencode.db that call one of the tools, in the order they were written: (session, part id,
    part)."""
    wanted = tuple(tools)
    return [(p.session, p.id, p.data) for p in parts_of(t, "tool") if p.data.get("tool") in wanted]


def changed_files(t: TrialFolder) -> list[tuple[str, int, list[str]]]:
    """OpenCode's record of the files each step changed, in the order written: (session, time written in ms, absolute
    paths). After each step that changed files, by any tool, the shell included, OpenCode writes a patch part from
    its snapshot, its own git copy of the repo (session/processor.ts). It covers the repo's files that git doesn't
    ignore, and a step's patch part comes after all of the step's tool calls, a handover's included."""
    return [(p.session, p.created_ms, p.data.get("files") or []) for p in parts_of(t, "patch")]


def known_queue(requests: list[dict] | None) -> float | None:
    """The requests' time in the model server's queue, as far as vLLM reported it; None without a relay record."""
    return None if requests is None else sum((queue_ms(r) or 0.0 for r in requests), 0.0)


def queue_times_missing(requests: list[dict], steps: list[StepRow]) -> int:
    """How many of these model calls' times in the queue aren't known: requests without vLLM's, and steps that no
    request stands for. A step pairs with a request by its counts (steps.py); one without counts, such as a call that
    was cut off, is taken to be one of the requests that no step paired with."""
    unpaired = sum(s.request is None for s in steps)
    spare = len(requests) - (len(steps) - unpaired)
    return sum(queue_ms(r) is None for r in requests) + max(0, unpaired - max(0, spare))


def net(wait: int | None, queue: float | None, unknown: int | None) -> float | None:
    """A wait net of server queueing; None if either side, or the queue time of one model call, isn't known."""
    return None if wait is None or queue is None or unknown else wait - queue


def handover_row(
    t: TrialFolder, window: Window, work: Work, sessions: dict[str, SessionRow]
) -> tuple[HandoverRow, list[str]]:
    """One `task` tool call's row, and what doesn't fit about it alone: a child session missing from opencode.db or
    of another agent than the role asked for, a return outside OpenCode's envelope (kept whole)."""
    n, state, started = window.handover, window.state, bool(window.child_session)
    args = state.get("input") or {}
    call = next(c for c in work.tool_calls if c.part == window.call.id)
    session = sessions.get(window.child_session)
    missing = started and session is None
    during = work.during(n)
    finished = [s for s in during.steps if s.finish]
    counts = [c for s in finished if (c := s.tokens()) is not None]
    changed = [f for s in during.steps for f in (s.changed_files or "").splitlines()]
    brief, output = args.get("prompt") or "", state.get("output") or ""
    envelope = ENVELOPE.fullmatch(output)
    returned = envelope[1] if envelope else output
    wait = None if window.start_ms is None or window.end_ms is None else window.end_ms - window.start_ms
    requests = None if t.chat_requests is None else [
        r for r in t.chat_requests
        if handover_at(work.windows, r.get("session") or "", from_iso(r.get("start"))) == n]  # fmt: skip
    unknown = None if requests is None or missing else queue_times_missing(requests, during.steps)
    seen = not started or bool(requests and not missing)  # a subagent that started made at least one request
    row = HandoverRow(
        trial=t.name, handover=n, caller=window.call.session, caller_step=call.step, tool_call=call.call,
        call=window.call.id, call_id=call.call_id, status=state.get("status") or "",
        role=args.get("subagent_type") or "", child_session=window.child_session,
        child_session_agent=session.opencode_agent if session else "", model=session.model if session else "",
        started=started, resumed=bool(args.get("task_id")), steps=None if missing else len(finished),
        **columns(None if started and not counts else summed(counts)), start_ms=window.start_ms,
        end_ms=window.end_ms, wait_ms=wait, relay_requests=None if requests is None else len(requests),
        queue_ms=known_queue(requests), queue_times_missing=unknown,
        wait_net_ms=net(wait, known_queue(requests), unknown) if seen else None,
        tool_calls=None if missing else len(during.tool_calls),
        compactions=None if missing else len(during.compactions), brief=brief, brief_chars=len(brief),
        return_text=returned, return_chars=len(returned), changed_files="\n".join(dict.fromkeys(changed)),
        diff_before=call.diff_before, diff_after=call.diff_after, diffs_saved=call.diffs_saved,
        error=state.get("error") or "",
    )  # fmt: skip
    name, flags = f"handover {n} ({row.call})", []
    if missing:
        flags.append(f"{name}: its session {row.child_session} isn't in opencode.db")
    elif session is not None and session.opencode_agent != row.role:
        flags.append(f"{name}: role {row.role}, but its session {row.child_session} has agent "
                     f"{session.opencode_agent}")  # fmt: skip
    if row.status == "completed" and not envelope:
        flags.append(f"{name}: the return isn't in OpenCode's <task> envelope")
    return row, flags


def session_flags(rows: list[HandoverRow], trial: Trial) -> list[str]:
    """Calls and child sessions that don't pair up one to one: one session for several calls, a session no call
    started."""
    by_session: dict[str, list[int]] = {}  # child session → the handovers that ran in it
    for row in rows:
        if row.child_session:
            by_session.setdefault(row.child_session, []).append(row.handover)
    flags = [f"handovers {', '.join(map(str, ns))} share the child session {child} (resumed with task_id): each row "
             "has the tokens of its own time" for child, ns in by_session.items() if len(ns) > 1]  # fmt: skip
    flags += [f"child session {s.session} ({s.opencode_agent}) was started by no `task` tool call"
              for s in by_agent(trial.sessions, SUBAGENT) if s.session not in by_session]  # fmt: skip
    return flags


def manipulation_problems(variant: str, sessions: list[SessionRow]) -> list[str]:
    """What fails the manipulation check (decisions.md, "Measures")."""
    problems = [f"root session {s.session} has agent {s.opencode_agent or 'none'}, not {ROOT_AGENT}"
                for s in by_agent(sessions, FRONTIER) if s.opencode_agent != ROOT_AGENT]  # fmt: skip
    for s in by_agent(sessions, SUBAGENT):
        if not delegating(variant):
            problems.append(f"{variant} has a child session: {s.session} ({s.opencode_agent} on {s.model})")
            continue
        if s.model != SUBAGENT_MODEL:
            problems.append(f"child session {s.session} ({s.opencode_agent}) runs on {s.model or 'no model'}, "
                            f"not {SUBAGENT_MODEL}")  # fmt: skip
        if s.opencode_agent not in ROLES[variant]:
            problems.append(f"child session {s.session} has agent {s.opencode_agent or 'none'}, not a role of "
                            f"{variant} ({', '.join(sorted(ROLES[variant]))})")  # fmt: skip
    return problems


def read_delegation(t: TrialFolder, trial: Trial, work: Work) -> tuple[Delegation, list[HandoverRow]]:
    """The trial's handovers, one row per `task` tool call, and its Delegation row; what fails the manipulation check
    or looks wrong goes to its flags."""
    variant, flags = t.variant or "", []
    passes: bool | None = None
    if variant not in ROLES:
        flags.append(f"no manipulation check: unknown variant {variant!r}" if variant
                     else "no manipulation check: no variant config in result.json")  # fmt: skip
    elif trial.sessions:
        problems = manipulation_problems(variant, trial.sessions)
        flags += [f"manipulation check: {p}" for p in problems]
        passes = not problems
    sessions = {s.session: s for s in trial.sessions}
    rows = []
    for window in work.windows:
        row, own = handover_row(t, window, work, sessions)
        rows.append(row)
        flags += own
    flags += session_flags(rows, trial)
    if delegating(variant) and not any(r.started for r in rows) and t.database is not None:
        flags.append(f"{variant} trial without a handover")
    children = Counter((s.opencode_agent, s.model) for s in by_agent(trial.sessions, SUBAGENT))
    delegation = Delegation(
        variant=variant, root_agent="; ".join(s.opencode_agent for s in by_agent(trial.sessions, FRONTIER)),
        child_sessions="; ".join(f"{a} on {m}: {n}" for (a, m), n in sorted(children.items())),
        handovers=len(rows) if t.database is not None else None, manipulation_check=passes,
        delegation_flags="; ".join(flags),
    )  # fmt: skip
    return delegation, rows


def preview(text: str, width: int = 160) -> str:
    """The start of a brief or a return on one line, its line breaks shown as \\n."""
    shown = json.dumps(text[:width], ensure_ascii=False)[1:-1]
    return shown + ("…" if len(text) > width else "")


def summary(delegation: Delegation, rows: list[HandoverRow]) -> list[str]:
    """What the command prints for a trial's delegation: the manipulation check, the flags, and each handover."""
    verdict = {True: "passes", False: "FAILS", None: "open"}[delegation.manipulation_check]
    lines = [f"    variant {delegation.variant or '?'}, root agent {delegation.root_agent or 'none'}, child sessions: "
             f"{delegation.child_sessions or 'none'}; manipulation check {verdict}"]  # fmt: skip
    if delegation.delegation_flags:
        lines.append(f"    delegation flags: {delegation.delegation_flags}")
    for r in rows:
        took = f", {r.wait_ms / 1000:,.0f} s" if r.wait_ms is not None else ""
        steps = "? steps" if r.steps is None else plural(r.steps, "step")
        total = "? tokens" if r.total is None else f"{r.total:,} tokens"
        lines.append(f"    handover {r.handover}: {r.role}, {r.child_session or 'no session'} on "
                     f"{r.model or 'no model'}, {r.status}, {steps}, {total}{took}")  # fmt: skip
        lines.append(f"      brief ({r.brief_chars:,} characters): {preview(r.brief)}")
        if r.error:
            lines.append(f"      error: {preview(r.error)}")
        else:
            lines.append(f"      return ({r.return_chars:,} characters): {preview(r.return_text)}")
    return lines
