"""The steps: one row per model call of a trial (ticket 25).

OpenCode 1.19.5 makes an assistant message for each model call and ends the call with a step-finish part holding its
tokens (session/processor.ts). The relay's record has the same call with its own times and vLLM's, so each step is
paired with the relay request of its session that has the same four token counts (tokens.py)."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from parser.tokens import FRONTIER, SUBAGENT, Tokens, columns, database, from_step, paired, parts_of, roots
from parser.windows import Window, handover_at
from trial_folder import Message, Part, TrialFolder

COMPACTION = "compaction"  # the agent of a compaction's call in OpenCode


@dataclass
class StepRow:
    """One model call of a trial."""

    trial: Annotated[str, "the trial folder's name"]
    step: Annotated[int, "1, 2, … over the whole trial, in the order the calls began"]
    session: Annotated[str, "the session the call belongs to"]
    session_step: Annotated[int, "1, 2, … within the session"]
    agent: Annotated[str, "frontier or subagent"]
    opencode_agent: Annotated[str, "the call's agent in OpenCode: frontier, a subagent's role, or compaction"]
    handover: Annotated[int | None, "the handover it was part of, by time; empty for the frontier agent's calls"]
    message: Annotated[str, "the call's message id in opencode.db"]
    start_ms: Annotated[int, "when the call's message was made, ms since 1970"]
    end_ms: Annotated[int | None, "when it was completed, its tool calls included; empty if it never was"]
    finish: Annotated[str, "how the answer ended: tool-calls, stop, length; empty if the call never finished"]
    input: Annotated[int | None, "prompt tokens not found in vLLM's prompt cache; empty if OpenCode got no counts"]
    cached_input: Annotated[int | None, "prompt tokens found there"]
    output: Annotated[int | None, "completion tokens other than reasoning"]
    reasoning: Annotated[int | None, "reasoning tokens"]
    total: Annotated[int | None, "the four counts together: the context processed"]
    tool_calls: Annotated[int, "tool calls the answer made"]
    changed_files: Annotated[
        str | None,
        "the repo's files that changed during the step, by any tool, the shell included, one per line (OpenCode's "
        "own record, its patch part); without files git ignores, and empty if OpenCode took no snapshot to compare "
        "with (log_flags). A frontier step with a handover also holds the subagent's",
    ]
    request: Annotated[int | None, "the call's request in the relay's record, its n; empty if none has its counts"]
    request_start_ms: Annotated[int | None, "when that request reached the relay, ms since 1970"]
    request_ms: Annotated[int | None, "how long the relay took to answer it"]
    queue_ms: Annotated[float | None, "how long it waited in the model server's queue (vLLM's queue_time_ms)"]
    first_token_ms: Annotated[float | None, "from leaving the queue to the first token (vLLM)"]
    generation_ms: Annotated[float | None, "from the first token to the last (vLLM)"]
    error: Annotated[str, "the call's error in OpenCode, by name; empty if none"]

    def tokens(self) -> Tokens | None:
        """The call's tokens; None if OpenCode got no counts."""
        if self.input is None or self.cached_input is None or self.output is None or self.reasoning is None:
            return None
        return Tokens(self.input, self.cached_input, self.output, self.reasoning)


def ms(time: datetime | None) -> int | None:
    """A time in ms since 1970, as OpenCode keeps them; None if there is none."""
    return None if time is None else round(time.timestamp() * 1000)


def from_iso(text: object) -> int | None:
    """A time in ISO form, as the relay writes it, in ms since 1970; None if there is none."""
    return ms(datetime.fromisoformat(text)) if isinstance(text, str) else None


def queue_ms(request: dict) -> float | None:
    """How long a request waited in the model server's queue; None if vLLM's timings didn't come."""
    return (request.get("metrics") or {}).get("queue_time_ms")


def model_calls(parts: list[Part]) -> list[list[Part]]:
    """A message's parts, one list per model call: OpenCode begins each stream with a step-start part, so a stream it
    started again after an error is a second call in the same message. A message without parts is one call that never
    got an answer."""
    calls: list[list[Part]] = [[]]
    for p in parts:
        if p.data.get("type") == "step-start" and any(q.data.get("type") == "step-start" for q in calls[-1]):
            calls.append([])
        calls[-1].append(p)
    return calls


def changed_files(parts: list[Part]) -> list[str] | None:
    """The files a call's patch parts name; None if OpenCode had no snapshot of the repo to compare with: the call
    never finished, or its start or end names none (session/processor.ts writes a patch only then)."""
    patches = [p for p in parts if p.data.get("type") == "patch"]
    ends = [p for p in parts if p.data.get("type") in ("step-start", "step-finish")]
    finished = any(p.data.get("type") == "step-finish" for p in ends)
    if not patches and not (finished and all(p.data.get("snapshot") for p in ends)):
        return None
    return list(dict.fromkeys(f for p in patches for f in p.data.get("files") or []))


def step_row(t: TrialFolder, message: Message, parts: list[Part], request_of: dict[str, dict], n: int,
             session_step: int, handover: int | None) -> StepRow:  # fmt: skip
    finish = next((p for p in parts if p.data.get("type") == "step-finish"), None)
    request = request_of.get(finish.id, {}) if finish is not None else {}
    tokens = from_step(finish.data) if finish is not None else Tokens()
    metrics, seconds = request.get("metrics") or {}, request.get("seconds")
    changed = changed_files(parts)
    return StepRow(
        trial=t.name, step=n, session=message.session, session_step=session_step,
        agent=FRONTIER if message.session in roots(t) else SUBAGENT,
        opencode_agent=message.data.get("agent") or "", handover=handover, message=message.id,
        start_ms=message.created_ms, end_ms=(message.data.get("time") or {}).get("completed"),
        finish=(finish.data.get("reason") or "unknown") if finish is not None else "",
        **columns(tokens if tokens != Tokens() else None),
        tool_calls=sum(p.data.get("type") == "tool" for p in parts),
        changed_files=None if changed is None else "\n".join(changed),
        request=request.get("n"), request_start_ms=from_iso(request.get("start")),
        request_ms=round(seconds * 1000) if seconds is not None else None, queue_ms=queue_ms(request),
        first_token_ms=metrics.get("time_to_first_token_ms"), generation_ms=metrics.get("generation_time_ms"),
        error=(message.data.get("error") or {}).get("name") or "",
    )  # fmt: skip


def requests_of_steps(t: TrialFolder) -> dict[str, dict]:
    """Each step-finish part's relay request, by the part's id."""
    stored: dict[str, list[tuple[str, Tokens]]] = {}  # session → its step-finish parts
    for p in parts_of(t, "step-finish"):
        stored.setdefault(p.session, []).append((p.id, from_step(p.data)))
    found: dict[str, dict] = {}
    for session, steps in stored.items():
        found |= paired(steps, [r for r in t.chat_requests or [] if r.get("session") == session])
    return found


def step_rows(t: TrialFolder, handovers: list[Window]) -> tuple[list[StepRow], dict[str, int]]:
    """The trial's steps, and each part's step, by the part's id."""
    parts: dict[str, list[Part]] = {}
    for p in database(t).parts:
        parts.setdefault(p.message, []).append(p)
    request_of = requests_of_steps(t)
    rows: list[StepRow] = []
    step_of: dict[str, int] = {}
    in_session: Counter[str] = Counter()
    for m in database(t).messages:
        for call in model_calls(parts.get(m.id, [])) if m.data.get("role") == "assistant" else []:
            in_session[m.session] += 1
            handover = handover_at(handovers, m.session, m.created_ms)
            rows.append(step_row(t, m, call, request_of, len(rows) + 1, in_session[m.session], handover))
            step_of |= {p.id: len(rows) for p in call}
    return rows, step_of
