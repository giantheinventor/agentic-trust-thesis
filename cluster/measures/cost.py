"""Context processed, compute cost and cache expiry (decisions.md, "Measures"; ticket 26).

- **Context processed** per agent: opencode.db's four counts, summed over the agent's model calls (your choice,
  2026-12-02: opencode.db is the source, the relay's record the cross-check). A call without counts, such as the answer
  a time-out cut off, is in no sum and is counted (calls_without_counts); the parser's relay_agrees flags the trial.
  Without opencode.db the counts are unknown, not 0.
- **The offline split** of each call's input into cached and uncached: the part that repeats the session's previous
  request counts as cached. The relay's prompt store has every request's messages and tools as hashes; a request whose
  tools are the previous one's and whose messages start with all of the previous one's repeats that request's whole
  prompt, as every request in the 24 trials so far did (3,375 pairs; vLLM never cached more than that prompt). Its
  cached part is then the previous call's prompt tokens (input + cached input); any other request, a session's first
  among them, is all uncached. Where the prompt store or a call's request is missing, the split is unknown, and so is
  the agent's computed total.
- **Compute cost:** 2 × active parameters × computed tokens (uncached input, output, reasoning), GLM's 18B and Qwen's
  3B, summed over both agents, in PFLOP (10^15).
- **Cache expiry:** each gap between the starts of two consecutive requests of the frontier agent (steps.tsv's
  request_start_ms) over 5 minutes and over 1 hour, the two cache lifetimes of a hosted API (decisions.md). A gap has a
  handover if its first call made one that started; a gap whose start or end isn't known is left out and counted.
"""

from dataclasses import dataclass
from typing import Annotated

from measures.trial import Timeline, TrialLogs
from parser.steps import StepRow
from parser.tokens import FRONTIER, SUBAGENT

ACTIVE = {FRONTIER: 18e9, SUBAGENT: 3e9}  # active parameters: GLM-5.3-Flash, Qwen3.6-35B-A3B (decisions.md)
FIVE_MINUTES, ONE_HOUR = 300_000, 3_600_000  # ms


@dataclass
class Context:
    """A trial's tokens, compute cost and cache expiry: trials.tsv's columns."""

    frontier_input: Annotated[
        int | None,
        "prompt tokens not in vLLM's cache, over the frontier agent's model calls; empty without opencode.db",
    ]
    frontier_cached_input: Annotated[int | None, "prompt tokens in vLLM's cache"]
    frontier_output: Annotated[int | None, "completion tokens other than reasoning"]
    frontier_reasoning: Annotated[int | None, "reasoning tokens"]
    frontier_total: Annotated[int | None, "the four together: frontier context processed"]
    subagent_input: Annotated[int | None, "the same over every subagent's model calls"]
    subagent_cached_input: Annotated[int | None, "cached input over the subagents' calls"]
    subagent_output: Annotated[int | None, "output over the subagents' calls"]
    subagent_reasoning: Annotated[int | None, "reasoning over the subagents' calls"]
    subagent_total: Annotated[int | None, "the four together: subagent context processed"]
    calls_without_counts: Annotated[
        int, "model calls opencode.db has no counts for, such as one a time-out cut off: in no sum"
    ]
    frontier_cached_offline: Annotated[
        int | None, "frontier prompt tokens that repeat the session's previous request: cached, computed offline"
    ]
    frontier_uncached_offline: Annotated[int | None, "the rest of its prompt tokens: uncached"]
    subagent_cached_offline: Annotated[int | None, "the same for the subagents"]
    subagent_uncached_offline: Annotated[int | None, "the same for the subagents"]
    frontier_computed: Annotated[int | None, "uncached input (offline) + output + reasoning, frontier agent"]
    subagent_computed: Annotated[int | None, "the same, subagents"]
    compute_pflop: Annotated[
        float | None, "2 × active parameters × computed tokens, GLM 18B and Qwen 3B, summed, in 10^15 operations"
    ]
    offline_unknown: Annotated[int, "calls whose offline split isn't known: no prompt store, or no relay request"]
    gaps: Annotated[int, "gaps between two consecutive frontier requests, start to start, whose times are known"]
    gaps_unknown: Annotated[int, "gaps left out: a start isn't known"]
    handover_gaps: Annotated[int, "of the known gaps, those whose first call made a handover"]
    handover_gaps_over_5min: Annotated[int, "of those, longer than 5 minutes: a hosted API's default cache lifetime"]
    handover_gaps_over_1h: Annotated[int, "of those, longer than 1 hour: its longer one"]
    own_gaps: Annotated[int, "the other known gaps: only the agent's own work in between"]
    own_gaps_over_5min: Annotated[int, "of those, longer than 5 minutes"]
    own_gaps_over_1h: Annotated[int, "of those, longer than 1 hour"]


def prompt(s: StepRow) -> int | None:
    return None if s.input is None or s.cached_input is None else s.input + s.cached_input


def repeats(t: TrialLogs, earlier: int | None, later: int | None) -> bool | None:
    """Whether a request repeats an earlier one whole: the same tools, and its messages start with all of the earlier
    one's; None if the prompt store doesn't have both."""
    a, b = t.prompts.get(earlier or -1), t.prompts.get(later or -1)
    if a is None or b is None:
        return None
    return a.tools == b.tools and b.messages[: len(a.messages)] == a.messages


def offline_cached(t: TrialLogs, steps: list[StepRow]) -> dict[int, int | None]:
    """Each call's cached prompt tokens, computed offline, by its step number; None if unknown."""
    found: dict[int, int | None] = {}
    by_session: dict[str, list[StepRow]] = {}
    for s in sorted(steps, key=lambda s: s.step):
        if s.total is not None:
            by_session.setdefault(s.session, []).append(s)
    for calls in by_session.values():
        for prev, s in zip([None, *calls], calls, strict=False):
            if prev is None:
                found[s.step] = 0
                continue
            same = repeats(t, prev.request, s.request)
            before, now = prompt(prev), prompt(s)
            found[s.step] = None if same is None or before is None or now is None else min(before, now) if same else 0
    return found


@dataclass
class _Agent:
    """One agent's sums: the four counts, the offline split and the computed tokens (None if a split is unknown)."""

    counts: dict[str, int | None]
    cached: int | None
    uncached: int | None
    computed: int | None
    unknown: int


def _agent(steps: list[StepRow], cached: dict[int, int | None], known: bool) -> _Agent:
    names = ("input", "cached_input", "output", "reasoning", "total")
    counts: dict[str, int | None] = {n: sum(getattr(s, n) or 0 for s in steps) if known else None for n in names}
    splits = [(s, cached[s.step]) for s in steps]
    unknown = sum(c is None for _, c in splits)
    if unknown:
        return _Agent(counts, None, None, None, unknown)
    hit = sum(c or 0 for _, c in splits)
    new = sum((prompt(s) or 0) - (c or 0) for s, c in splits)
    return _Agent(counts, hit, new, new + sum((s.output or 0) + (s.reasoning or 0) for s in steps), 0)


def context(tl: Timeline) -> Context:
    t = tl.t
    counted = [s for s in t.steps if s.total is not None]
    cached = offline_cached(t, t.steps)
    f, s = (_agent([x for x in counted if x.agent == agent], cached, t.has_database) for agent in (FRONTIER, SUBAGENT))
    cost = None
    if f.computed is not None and s.computed is not None:
        cost = 2 * (ACTIVE[FRONTIER] * f.computed + ACTIVE[SUBAGENT] * s.computed) / 1e15
    return Context(
        frontier_input=f.counts["input"], frontier_cached_input=f.counts["cached_input"],
        frontier_output=f.counts["output"], frontier_reasoning=f.counts["reasoning"], frontier_total=f.counts["total"],
        subagent_input=s.counts["input"], subagent_cached_input=s.counts["cached_input"],
        subagent_output=s.counts["output"], subagent_reasoning=s.counts["reasoning"], subagent_total=s.counts["total"],
        calls_without_counts=sum(1 for x in t.steps if x.total is None),
        frontier_cached_offline=f.cached, frontier_uncached_offline=f.uncached, subagent_cached_offline=s.cached,
        subagent_uncached_offline=s.uncached, frontier_computed=f.computed, subagent_computed=s.computed,
        compute_pflop=cost, offline_unknown=f.unknown + s.unknown, **gaps(tl),
    )  # fmt: skip


def gaps(tl: Timeline) -> dict[str, int]:
    made = {h.caller_step for h in tl.started}
    known, unknown = [], 0
    for a, b in zip(tl.frontier_steps, tl.frontier_steps[1:], strict=False):
        if a.request_start_ms is None or b.request_start_ms is None:
            unknown += 1
            continue
        known.append((a.step in made, b.request_start_ms - a.request_start_ms))
    handover = [g for h, g in known if h]
    own = [g for h, g in known if not h]
    return {
        "gaps": len(known), "gaps_unknown": unknown, "handover_gaps": len(handover),
        "handover_gaps_over_5min": sum(g > FIVE_MINUTES for g in handover),
        "handover_gaps_over_1h": sum(g > ONE_HOUR for g in handover), "own_gaps": len(own),
        "own_gaps_over_5min": sum(g > FIVE_MINUTES for g in own), "own_gaps_over_1h": sum(g > ONE_HOUR for g in own),
    }  # fmt: skip
