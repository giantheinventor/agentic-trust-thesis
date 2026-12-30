"""Token accounting (ticket 10): each trial's tokens from OpenCode's database, held against the relay's record.

opencode.db is the measures' source of truth (decisions.md, "Measures"); the relay's record is the cross-check. This
reads, for one trial folder:
- opencode.db: the session tree (parent_id), each session's agent and model, and the tokens of each model call, from
  its `step-finish` part. OpenCode keeps input without the cached part and output without reasoning
  (technical-notes.md, "Tokens and logs"), so a call's four counts add up to vLLM's prompt plus completion tokens;
- the relay's record (model-link/requests.jsonl): each chat request's session (OpenCode's session header), the model
  that answered it, and vLLM's token counts, split into OpenCode's four counts the way OpenCode splits them;
- result.json: the task and the reward.
It reads them through the trial-folder module (trial_folder/README.md), and gives one row per trial and one per
session (TrialRow, SessionRow), which the parser's command writes as tables (parser/__main__.py).
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, NamedTuple

from trial_folder import DATABASE, RECORD, Database, Part, Session, TrialFolder

FRONTIER, SUBAGENT = "frontier", "subagent"  # SessionRow.agent: the root session is the frontier agent's
NO_SESSION = "no session"  # a relay request without OpenCode's session header
SHOWN = 5  # calls named in a flag; the rest are counted


class Tokens(NamedTuple):
    """One model call's tokens, or a sum of them, as OpenCode counts them."""

    input: int = 0  # prompt tokens not found in vLLM's prompt cache
    cached_input: int = 0  # prompt tokens found there
    output: int = 0  # completion tokens other than reasoning
    reasoning: int = 0

    @property
    def total(self) -> int:
        """The context processed: prompt plus completion tokens."""
        return sum(self)

    def text(self) -> str:
        return (f"{self.input:,} input, {self.cached_input:,} cached, {self.output:,} output, "
                f"{self.reasoning:,} reasoning")  # fmt: skip


def summed(calls: Sequence[Tokens]) -> Tokens:
    """The calls' tokens added up count by count."""
    return Tokens(*(sum(count) for count in zip(*calls))) if calls else Tokens()


def columns(tokens: Tokens | None, prefix: str = "") -> dict[str, Any]:
    """The four counts and their total as a row's columns; None if they aren't known."""
    names = [f"{prefix}{name}" for name in (*Tokens._fields, "total")]
    return dict.fromkeys(names) if tokens is None else dict(zip(names, (*tokens, tokens.total), strict=True))


def from_step(part: dict) -> Tokens:
    """A step-finish part's tokens (OpenCode 1.19.5, session/session.ts, getUsage)."""
    t = part.get("tokens") or {}
    return Tokens(t.get("input") or 0, (t.get("cache") or {}).get("read") or 0, t.get("output") or 0,
                  t.get("reasoning") or 0)  # fmt: skip


def from_usage(usage: dict) -> Tokens:
    """vLLM's token counts for one request, split as OpenCode splits them: input = prompt - cached,
    output = completion - reasoning, neither below 0."""
    prompt, completion = usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
    return Tokens(max(0, prompt - cached), cached, max(0, completion - reasoning), reasoning)


@dataclass
class SessionRow:
    """One OpenCode session of a trial."""

    trial: Annotated[str, "the trial folder's name, as Harbor names it: <task>__<7 characters>"]
    session: Annotated[str, "OpenCode's session id"]
    parent: Annotated[str, "the id of the session that started it; empty for the root session"]
    agent: Annotated[str, "frontier for a root session, subagent for any other"]
    opencode_agent: Annotated[str, "the session's agent in OpenCode: \"frontier\", or a subagent's role"]
    model: Annotated[str, "provider/model, as the session's model in opencode.db"]
    start_ms: Annotated[int, "when the session was made, ms since 1970"]
    end_ms: Annotated[int | None, "when one of its messages was last made or completed; empty if it has none"]
    steps: Annotated[int, "finished model calls: step-finish parts, compactions included"]
    input: Annotated[int, "prompt tokens not found in vLLM's prompt cache, summed over the steps"]
    cached_input: Annotated[int, "prompt tokens found there, summed over the steps"]
    output: Annotated[int, "completion tokens other than reasoning, summed over the steps"]
    reasoning: Annotated[int, "reasoning tokens, summed over the steps"]
    total: Annotated[int, "input + cached_input + output + reasoning: the context processed"]
    relay_requests: Annotated[
        int | None,
        "chat requests with this session in the relay's record that carry token counts; empty, like the relay's "
        "counts, without a relay record",
    ]
    relay_input: Annotated[int | None, "input, summed over those requests"]
    relay_cached_input: Annotated[int | None, "cached_input, summed over those requests"]
    relay_output: Annotated[int | None, "output, summed over those requests"]
    relay_reasoning: Annotated[int | None, "reasoning, summed over those requests"]
    relay_agrees: Annotated[
        bool, "every step pairs with a relay request of the same counts, and every request with a step"
    ]

    def tokens(self) -> Tokens:
        return Tokens(self.input, self.cached_input, self.output, self.reasoning)

    def relay_tokens(self) -> Tokens:
        return Tokens(self.relay_input or 0, self.relay_cached_input or 0, self.relay_output or 0,
                      self.relay_reasoning or 0)  # fmt: skip


@dataclass
class TrialRow:
    """One trial."""

    trial: Annotated[str, "the trial folder's name"]
    task: Annotated[str, "the task's name"]
    reward: Annotated[float | None, "1 if the hidden tests pass, 0 if not; empty if the trial wasn't graded"]
    sessions: Annotated[
        int | None, "OpenCode sessions; empty, like every count from opencode.db, if the trial has no opencode.db"
    ]
    frontier_input: Annotated[
        int | None, "prompt tokens not found in vLLM's prompt cache, summed over the frontier agent's session"
    ]
    frontier_cached_input: Annotated[int | None, "prompt tokens found there"]
    frontier_output: Annotated[int | None, "completion tokens other than reasoning"]
    frontier_reasoning: Annotated[int | None, "reasoning tokens"]
    frontier_total: Annotated[int | None, "the four counts together: the frontier context processed"]
    subagent_input: Annotated[int | None, "the same counts, summed over every subagent session"]
    subagent_cached_input: Annotated[int | None, "cached input over every subagent session"]
    subagent_output: Annotated[int | None, "output over every subagent session"]
    subagent_reasoning: Annotated[int | None, "reasoning over every subagent session"]
    subagent_total: Annotated[int | None, "the four counts together: the subagent context processed"]
    relay_requests: Annotated[
        int | None, "chat requests in the relay's record that carry token counts; empty without a relay record"
    ]
    relay_unattributed: Annotated[int | None, "those of them whose session isn't in opencode.db, or that carry none"]
    relay_agrees: Annotated[
        bool,
        "opencode.db and the relay's record are there, opencode.db has a session, every session agrees with the "
        "relay, and no request is unattributed",
    ]
    flags: Annotated[str, 'what disagrees or is missing in the token accounting, "; " between items; empty if nothing']


@dataclass
class Trial:
    row: TrialRow
    sessions: list[SessionRow]

    def tokens(self, agent: str) -> Tokens:
        """What an agent's sessions add up to."""
        return summed([s.tokens() for s in by_agent(self.sessions, agent)])


def database(t: TrialFolder) -> Database:
    """opencode.db's sessions, messages and parts; none if the trial has no opencode.db, or it can't be read (trial_of
    flags both)."""
    return t.database or Database([], [], [], [])


def parts_of(t: TrialFolder, kind: str) -> list[Part]:
    """opencode.db's parts of one type, in the order they were written."""
    return [p for p in database(t).parts if p.data.get("type") == kind]


def roots(t: TrialFolder) -> set[str]:
    """The root sessions: the frontier agent's. Every other session is a subagent's."""
    return {s.id for s in database(t).sessions if s.parent_id is None}


def counted(request: dict) -> bool:
    """The request carries vLLM's token counts: its answer got as far as the stream's last chunk."""
    return isinstance(request.get("usage"), dict)


def model_name(model_json: str | None) -> str:
    model = json.loads(model_json) if model_json else {}
    return f"{model.get('providerID')}/{model.get('id')}" if model else ""


def answered_by(request: dict) -> str | None:
    """The model that answered the request, as provider/model (the relay's server is OpenCode's provider), or None if
    the record doesn't say."""
    server, model = request.get("server"), request.get("model")
    return f"{server}/{model}" if server and model else None


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def first_few(items: list[str]) -> str:
    """The first SHOWN items, and how many more there are."""
    return ", ".join(items[:SHOWN]) + (f", and {len(items) - SHOWN} more" if len(items) > SHOWN else "")


def not_read(t: TrialFolder, file: Path) -> str:
    """How a flag names a file the trial folder doesn't give: not there, or there but broken (TrialFolder.broken)."""
    why = t.broken(file)
    return f"{file} can't be read ({why})" if why else f"no {file}"


def unreadable_lines(file: Path, numbers: list[int]) -> str:
    """How a flag names the lines of a JSON-lines file that were left out, by number (JsonLines.unreadable)."""
    return f"{plural(len(numbers), 'unreadable line')} in {file}: {first_few([f'line {i}' for i in numbers])}"


def unreadable_rows(ids: list[str]) -> str:
    """How a flag names the rows of opencode.db that were left out, by id (Database.unreadable)."""
    return f"{plural(len(ids), 'unreadable row')} in opencode.db: {first_few(ids)}"


def call_text(name: str, t: Tokens, note: str = "") -> str:
    """One call for a flag: its name, then its four counts, after a note if there is one."""
    return f"{name} ({note}; {t.text()})" if note else f"{name} ({t.text()})"


def without_counts(request: dict) -> str:
    """A request that ended without token counts, for a flag: its number and what the relay recorded about it."""
    why = request.get("error") or request.get("server_error") or f"status {request.get('status')}"
    return f"n {request.get('n')} ({str(why)[:120]})"


def paired(steps: list[tuple[str, Tokens]], requests: list[dict]) -> dict[str, dict]:
    """The steps' relay requests, by the step's part id: each step takes the first request, in order, that has its
    four counts and that no step before it took. A step without one is left out."""
    waiting: dict[Tokens, list[dict]] = {}
    for r in requests:
        if counted(r):
            waiting.setdefault(from_usage(r["usage"]), []).append(r)
    return {pid: waiting[t].pop(0) for pid, t in steps if waiting.get(t)}


def by_agent(sessions: list[SessionRow], agent: str) -> list[SessionRow]:
    return [s for s in sessions if s.agent == agent]


def session_row(t: TrialFolder, session: Session, steps: list[Part], flags: list[str]) -> SessionRow:
    """One session's row. Each of its steps (step-finish parts) is paired with one of its relay requests that has the
    same four counts; what stays unpaired on either side, and other surprises, go to flags."""
    sid, model = session.id, model_name(session.model)
    stored = [(p.id, from_step(p.data)) for p in steps if p.session == sid]
    mine = [r for r in t.chat_requests or [] if r.get("session") == sid]
    relayed = [r for r in mine if counted(r)]
    # A step OpenCode got no counts for is stored as zeros (processor.ts: `value.usage ?? new Usage({})`).
    empty = [pid for pid, counts in stored if counts == Tokens()]
    if empty:
        flags.append(f"{sid}: {plural(len(empty), 'step')} without token counts: {first_few(empty)}")
    pairs = paired(stored, mine)
    taken = {id(r) for r in pairs.values()}
    lone_requests = [(f"n {r.get('n')}", from_usage(r["usage"])) for r in relayed if id(r) not in taken]
    lone_steps = [(pid, counts) for pid, counts in stored if counts != Tokens() and pid not in pairs]
    if lone_requests:
        flags.append(f"{sid}: {plural(len(lone_requests), 'relay request')} without a step in opencode.db: "
                     f"{first_few([call_text(*c) for c in lone_requests])}")  # fmt: skip
    if lone_steps:
        flags.append(f"{sid}: {plural(len(lone_steps), 'step')} without a relay request: "
                     f"{first_few([call_text(*c) for c in lone_steps])}")  # fmt: skip
    elsewhere = [f"n {r.get('n')} ({answered_by(r)})" for r in mine if answered_by(r) not in (None, model)]
    if elsewhere:
        flags.append(f"{sid}: {plural(len(elsewhere), 'relay request')} to another model than the session's "
                     f"({model}): {first_few(elsewhere)}")  # fmt: skip
    relay = None if t.chat_requests is None else summed([from_usage(r["usage"]) for r in relayed])
    return SessionRow(
        trial=t.name, session=sid, parent=session.parent_id or "",
        agent=FRONTIER if session.parent_id is None else SUBAGENT, opencode_agent=session.agent or "", model=model,
        start_ms=session.start_ms, end_ms=session.end_ms, steps=len(stored),
        **columns(summed([counts for _, counts in stored])), relay_requests=len(relayed) if relay else None,
        relay_input=relay.input if relay else None, relay_cached_input=relay.cached_input if relay else None,
        relay_output=relay.output if relay else None, relay_reasoning=relay.reasoning if relay else None,
        relay_agrees=not lone_requests and not lone_steps,
    )  # fmt: skip


def read_trial(folder: Path) -> Trial:
    """The trial row and the session rows of a trial folder."""
    return trial_of(TrialFolder(folder))


def trial_of(t: TrialFolder) -> Trial:
    """The trial's row and its session rows (session_row); what disagrees or is missing goes to the row's flags."""
    flags = []
    if t.database is None:
        flags.append(not_read(t, DATABASE))
    elif not t.database.sessions:
        flags.append("no session in opencode.db")
    if t.database is not None and t.database.unreadable:
        flags.append(unreadable_rows(t.database.unreadable))
    if t.chat_requests is None:
        flags.append(f"no {RECORD}")
    sessions, requests = database(t).sessions, t.chat_requests or []
    unreadable = t.record.unreadable if t.record is not None else []
    if unreadable:
        flags.append(unreadable_lines(RECORD, unreadable))
    root_sessions = [s.id for s in sessions if s.parent_id is None]
    if len(root_sessions) > 1:
        flags.append(f"{len(root_sessions)} root sessions, {'both' if len(root_sessions) == 2 else 'all'} counted for "
                     f"the frontier agent: {first_few(root_sessions)}")  # fmt: skip
    steps = parts_of(t, "step-finish")
    rows = [session_row(t, s, steps, flags) for s in sessions]

    failed: dict[str, list[str]] = {}  # the requests without token counts, by session
    for r in requests:
        if not counted(r):
            failed.setdefault(r.get("session") or NO_SESSION, []).append(without_counts(r))
    for sid, calls in failed.items():
        flags.append(f"{sid}: {plural(len(calls), 'relay request')} without token counts: {first_few(calls)}")
    known = {s.id for s in sessions}
    answered = [r for r in requests if counted(r)]
    elsewhere = [call_text(f"n {r.get('n')}", from_usage(r["usage"]), r.get("session") or NO_SESSION)
                 for r in answered if r.get("session") not in known]  # fmt: skip
    if elsewhere:
        flags.append(f"{plural(len(elsewhere), 'relay request')} of no session in opencode.db: {first_few(elsewhere)}")

    frontier, subagent = ([s.tokens() for s in by_agent(rows, agent)] for agent in (FRONTIER, SUBAGENT))
    complete = bool(sessions) and t.chat_requests is not None
    no_database = t.database is None
    row = TrialRow(
        trial=t.name, task=t.task or "", reward=t.reward, sessions=None if no_database else len(rows),
        **columns(None if no_database else summed(frontier), "frontier_"),
        **columns(None if no_database else summed(subagent), "subagent_"),
        relay_requests=None if t.chat_requests is None else len(answered),
        relay_unattributed=None if t.chat_requests is None else len(elsewhere),
        relay_agrees=complete and all(s.relay_agrees for s in rows) and not elsewhere, flags="; ".join(flags),
    )  # fmt: skip
    return Trial(row, rows)


def summary(trial: Trial) -> list[str]:
    """What the command prints for a trial: whether it agrees, its flags, and per agent the tokens from both sides."""
    row = trial.row
    lines = [f"{row.trial} " + ("agrees with the relay" if row.relay_agrees else f"DISAGREES: {row.flags}")]
    if row.relay_agrees and row.flags:
        lines.append(f"    flags: {row.flags}")
    for agent in (FRONTIER, SUBAGENT):
        sessions = by_agent(trial.sessions, agent)
        db, relay = trial.tokens(agent), summed([s.relay_tokens() for s in sessions])
        stored = (f"opencode.db {sum(s.steps for s in sessions)} steps: {db.text()} = {db.total:,}"
                  if row.sessions is not None else "no opencode.db")  # fmt: skip
        relayed = (f"relay {sum(s.relay_requests or 0 for s in sessions)} requests: {relay.text()} = {relay.total:,}"
                   if row.relay_requests is not None else "no relay record")  # fmt: skip
        lines.append(f"    {agent:<8} {len(sessions)} session(s); {stored}; {relayed}")
    return lines
