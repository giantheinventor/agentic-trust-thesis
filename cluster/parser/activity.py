"""What else a trial's row says, over all its tables, and what is missing from its logs (ticket 25)."""

from collections import Counter
from dataclasses import dataclass
from typing import Annotated, Any

from parser.diffs import EDIT_TOOLS
from parser.handovers import HandoverRow, known_queue, net, queue_times_missing
from parser.steps import StepRow, ms, queue_ms
from parser.tokens import FRONTIER, SUBAGENT, database, first_few, plural, roots
from parser.tool_calls import FILE_TOOLS, ToolCallRow
from parser.work import Work
from trial_folder import SHELL, TrialFolder

ROLE_COLUMNS = ("explore", "implement", "test")  # the roles whose handovers have a column of their own


@dataclass
class Activity:
    """The columns trials.tsv adds after Delegation's. Every count is empty if the trial has no opencode.db."""

    agent_start_ms: Annotated[int | None, "when the agent started, ms since 1970 (Harbor's result.json)"]
    agent_end_ms: Annotated[int | None, "when it stopped"]
    agent_ms: Annotated[int | None, "how long it worked: agent_end_ms - agent_start_ms"]
    explore_handovers: Annotated[int | None, "handovers to `explore` whose subagent started"]
    implement_handovers: Annotated[int | None, "handovers to `implement` whose subagent started"]
    test_handovers: Annotated[int | None, "handovers to `test` whose subagent started"]
    other_handovers: Annotated[int | None, "handovers to any other role whose subagent started"]
    unstarted_handovers: Annotated[
        int | None,
        "`task` calls that started no subagent: rejected by the plugin, refused by a rule, an unknown role, or broken "
        "off before",
    ]
    failed_handovers: Annotated[int | None, "handovers whose subagent started and whose call failed (status error)"]
    unfinished_handovers: Annotated[
        int | None, "handovers whose subagent started and was still at work when the trial ended"
    ]
    wait_ms: Annotated[
        int | None,
        "how long the frontier agent waited for at least one subagent; empty if a handover's wait is missing",
    ]
    wait_queue_ms: Annotated[
        float | None, "the handovers' queue_ms together; empty, like every queue time, without a relay record"
    ]
    wait_net_ms: Annotated[
        float | None,
        "the wait net of server queueing: wait_ms - wait_queue_ms; empty if a handover's is, or if handovers ran at "
        "the same time",
    ]
    frontier_queue_ms: Annotated[
        float | None, "how long the frontier agent's requests waited in the model server's queue, as far as reported"
    ]
    subagent_queue_ms: Annotated[float | None, "the same for the subagents' requests"]
    queue_times_missing: Annotated[
        int | None,
        "model calls whose time in the queue isn't known: requests without vLLM's (cut off, refused, or the server "
        "down), and steps that aren't in the relay's record",
    ]
    frontier_steps: Annotated[int | None, "the frontier agent's finished model calls, compactions included"]
    subagent_steps: Annotated[int | None, "the subagents'"]
    frontier_tool_calls: Annotated[int | None, "the frontier agent's tool calls, its handovers included"]
    subagent_tool_calls: Annotated[int | None, "the subagents'"]
    frontier_compactions: Annotated[int | None, "compactions of the frontier agent's session"]
    subagent_compactions: Annotated[int | None, "compactions of the subagents' sessions"]
    log_flags: Annotated[str, 'what is missing from the logs or doesn\'t fit, "; " between items; empty if nothing']


def waited(handovers: list[HandoverRow]) -> int | None:
    """How long at least one of these handovers ran; None if one has no start or no end."""
    total, until = 0, 0
    for h in sorted(handovers, key=lambda h: h.start_ms or 0):
        if h.start_ms is None or h.end_ms is None:
            return None
        total += max(0, h.end_ms - max(h.start_ms, until))
        until = max(until, h.end_ms)
    return total


def at_once(handovers: list[HandoverRow]) -> list[HandoverRow]:
    """The handovers whose subagent started while an earlier one's still ran."""
    began = [h for h in handovers if h.started and h.start_ms is not None]
    return [h for i, h in enumerate(began)
            if any(e.end_ms is None or (h.start_ms or 0) < e.end_ms for e in began[:i])]  # fmt: skip


def flag(flags: list[str], noun: str, what: str, which: list[str]) -> None:
    """Add a flag about some items, if there are any: how many, what is wrong with them, and the first few by name."""
    if which:
        flags.append(f"{plural(len(which), noun)} {what}: {first_few(which)}")


def noted(name: str, note: str) -> str:
    return f"{name} ({note})" if note else name


def changed_by_shell(work: Work) -> list[StepRow]:
    """The frontier agent's steps that changed files and made neither a handover nor an edit that went through: a
    shell call changed them. Those without a shell call that has saved diffs."""
    calls: dict[int | None, list[ToolCallRow]] = {}
    for c in work.tool_calls:
        calls.setdefault(c.step, []).append(c)
    found = []
    for s in work.steps:
        made = calls.get(s.step, [])
        other = any(c.tool == "task" or c.tool in EDIT_TOOLS and c.status == "completed" for c in made)
        if s.agent == FRONTIER and s.changed_files and not other:
            found.append((s, any(c.diffs_saved for c in made)))
    return [s for s, saved in found if not saved]


def missing(t: TrialFolder, work: Work, handovers: list[HandoverRow]) -> list[str]:
    """What the tables couldn't fill in."""
    flags: list[str] = []
    if t.agent_started is None or t.agent_ended is None:
        flags.append("no start or end of the agent in result.json")
    if t.reward is None:
        flags.append(f"no reward in result.json ({(t.error.type if t.error else '') or 'no error given'})")
    steps, calls = work.steps, work.tool_calls
    flag(flags, "model call", "that didn't end", [noted(f"step {s.step}", s.error) for s in steps if not s.finish])
    flag(flags, "model call", "without token counts",
         [f"step {s.step}" for s in steps if s.finish and s.total is None])  # fmt: skip
    flag(flags, "model call", "without a snapshot, so without its changed files",
         [f"step {s.step}" for s in steps if s.finish and s.changed_files is None])  # fmt: skip
    flag(flags, "subagent step", "outside every handover",
         [f"step {s.step} ({s.session})" for s in steps if s.agent == SUBAGENT and s.handover is None])  # fmt: skip
    flag(flags, "tool call", "that didn't end",
         [f"call {c.call} ({c.tool}, {c.status})" for c in calls
          if c.start_ms is None or c.end_ms is None])  # fmt: skip
    flag(flags, "read, edit, write or apply_patch call", "without a file path",
         [f"call {c.call} ({c.tool})" for c in calls if c.tool in FILE_TOOLS and not c.path])  # fmt: skip
    flag(flags, "completed shell call", "without an exit code",
         [f"call {c.call}" for c in calls
          if c.tool == SHELL and c.status == "completed" and c.exit_code is None])  # fmt: skip
    flag(flags, "`task` call", "by a subagent",
         [f"call {c.call}" for c in calls if c.tool == "task" and c.agent == SUBAGENT])  # fmt: skip
    flag(flags, "handover", "without a start or an end, so without its wait",
         [f"handover {h.handover} ({h.status})" for h in handovers if h.wait_ms is None])  # fmt: skip
    flag(flags, "handover", "without a finished model call",
         [f"handover {h.handover}" for h in handovers if h.started and h.steps == 0])  # fmt: skip
    flag(flags, "handover", "that began while another ran",
         [f"handover {h.handover}" for h in at_once(handovers)])  # fmt: skip
    flag(flags, "implement or test handover", "without both saved diffs",
         [f"handover {h.handover}" for h in handovers if h.diffs_saved is False])  # fmt: skip
    flag(flags, "edit, write or apply_patch call", "of the frontier agent's without both saved diffs",
         [f"call {c.call} ({c.tool})" for c in calls if c.diffs_saved is False and c.tool in EDIT_TOOLS])  # fmt: skip
    flag(flags, "shell call", "with only one of its saved diffs",
         [f"call {c.call}" for c in calls if c.diffs_saved is False and c.tool == SHELL])  # fmt: skip
    flag(flags, "step", "of the frontier agent's that changed files by the shell alone without saved diffs",
         [f"step {s.step}" for s in changed_by_shell(work)])  # fmt: skip
    flag(flags, "compaction", "without a summary",
         [noted(f"compaction {c.compaction}", c.error) for c in work.compactions if c.total is None])  # fmt: skip
    if t.chat_requests is not None:
        flag(flags, "model call", "missing from the relay's record",
             [f"step {s.step} ({s.session})" for s in steps
              if s.total is not None and s.request is None])  # fmt: skip
    flag(flags, "relay request", "without vLLM's queue time",
         [f"n {r.get('n')} ({r.get('session')})" for r in t.chat_requests or [] if queue_ms(r) is None])  # fmt: skip
    return flags


def read_activity(t: TrialFolder, work: Work, handovers: list[HandoverRow]) -> Activity:
    start, end = ms(t.agent_started), ms(t.agent_ended)
    began = [h for h in handovers if h.started]
    roles = Counter(h.role if h.role in ROLE_COLUMNS else "other" for h in began)
    statuses = Counter(h.status for h in began)
    steps, calls, compactions = (
        Counter(row.agent for row in rows)
        for rows in ([s for s in work.steps if s.finish], work.tool_calls, work.compactions)
    )
    frontier = roots(t)
    subagents = {s.id for s in database(t).sessions} - frontier
    frontier_asked, subagents_asked = (
        None if t.chat_requests is None else [r for r in t.chat_requests if r.get("session") in sessions]
        for sessions in (frontier, subagents)
    )
    nets = [h.wait_net_ms for h in began]
    counts = {
        **{f"{role}_handovers": roles[role] for role in (*ROLE_COLUMNS, "other")},
        "unstarted_handovers": len(handovers) - len(began),
        "failed_handovers": statuses["error"],
        "unfinished_handovers": statuses["running"] + statuses["pending"],
        "wait_ms": waited(began),
        "wait_queue_ms": None if t.chat_requests is None else sum((h.queue_ms or 0.0 for h in began), 0.0),
        "frontier_queue_ms": known_queue(frontier_asked),
        "subagent_queue_ms": known_queue(subagents_asked),
        "queue_times_missing": None if t.chat_requests is None else queue_times_missing(t.chat_requests, work.steps),
        "frontier_steps": steps[FRONTIER],
        "subagent_steps": steps[SUBAGENT],
        "frontier_tool_calls": calls[FRONTIER],
        "subagent_tool_calls": calls[SUBAGENT],
        "frontier_compactions": compactions[FRONTIER],
        "subagent_compactions": compactions[SUBAGENT],
    }
    counts["wait_net_ms"] = (None if None in nets or at_once(handovers)
                             else net(counts["wait_ms"], counts["wait_queue_ms"], 0))  # fmt: skip
    if t.database is None:  # without opencode.db, a count isn't 0 but unknown
        counts = dict.fromkeys(counts)
    values: dict[str, Any] = counts
    return Activity(
        agent_start_ms=start, agent_end_ms=end, agent_ms=None if start is None or end is None else end - start,
        log_flags="; ".join(missing(t, work, handovers)), **values,
    )  # fmt: skip


def seconds(ms: float | None) -> str:
    return "?" if ms is None else f"{ms / 1000:,.1f} s"


def summary(activity: Activity) -> list[str]:
    """What the command prints for a trial: the agent's time, its waits for handovers, and what its logs lack."""
    a = activity
    calls, compactions = (
        " and ".join("?" if n is None else str(n) for n in pair)
        for pair in ((a.frontier_tool_calls, a.subagent_tool_calls), (a.frontier_compactions, a.subagent_compactions))
    )
    lines = [f"    agent {seconds(a.agent_ms)}; waited for handovers {seconds(a.wait_ms)}, net of queueing "
             f"{seconds(a.wait_net_ms)}; queued: frontier {seconds(a.frontier_queue_ms)}, subagent "
             f"{seconds(a.subagent_queue_ms)}; tool calls {calls}; compactions {compactions}"]  # fmt: skip
    if a.log_flags:
        lines.append(f"    log flags: {a.log_flags}")
    return lines
