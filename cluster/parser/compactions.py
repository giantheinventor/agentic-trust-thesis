"""The compactions: one row each time OpenCode shortened a session to a summary (ticket 25).

OpenCode asks for a compaction with a user message that holds a compaction part, and answers it with a model call of
agent `compaction` in the same session, an assistant message whose parent is that user message
(session/compaction.ts). The call is a step like any other, in steps.tsv too."""

from dataclasses import dataclass
from typing import Annotated

from parser.steps import COMPACTION, StepRow
from parser.tokens import FRONTIER, SUBAGENT, columns, database, parts_of, roots
from parser.windows import Window, handover_at
from trial_folder import Part, TrialFolder


@dataclass
class CompactionRow:
    """One compaction of a trial."""

    trial: Annotated[str, "the trial folder's name"]
    compaction: Annotated[int, "1, 2, … over the whole trial, in the order OpenCode asked for them"]
    session: Annotated[str, "the session that was compacted"]
    agent: Annotated[str, "frontier or subagent: whose session it is"]
    handover: Annotated[int | None, "the handover it happened in; empty for the frontier agent's session"]
    asked_ms: Annotated[int, "when OpenCode asked for it, ms since 1970"]
    auto: Annotated[bool, "OpenCode asked for it by itself"]
    overflow: Annotated[bool, "because the model refused a prompt as too long, not because it was nearly full"]
    step: Annotated[
        int | None, "the model call that wrote the summary, its number in steps.tsv; empty if none was made"
    ]
    start_ms: Annotated[int | None, "when that call began"]
    end_ms: Annotated[int | None, "when it ended"]
    input: Annotated[int | None, "that call's tokens, as in steps.tsv; empty if it didn't finish"]
    cached_input: Annotated[int | None, "that call's cached input"]
    output: Annotated[int | None, "that call's output"]
    reasoning: Annotated[int | None, "that call's reasoning"]
    total: Annotated[int | None, "that call's four counts together"]
    error: Annotated[str, "that call's error, by name; empty if none"]


def compaction_row(t: TrialFolder, n: int, part: Part, asked_ms: int, handover: int | None,
                   step: StepRow | None) -> CompactionRow:  # fmt: skip
    return CompactionRow(
        trial=t.name, compaction=n, session=part.session,
        agent=FRONTIER if part.session in roots(t) else SUBAGENT, handover=handover, asked_ms=asked_ms,
        auto=bool(part.data.get("auto")), overflow=bool(part.data.get("overflow")), step=step.step if step else None,
        start_ms=step.start_ms if step else None, end_ms=step.end_ms if step else None,
        **columns(step.tokens() if step else None), error=step.error if step else "",
    )  # fmt: skip


def compaction_rows(t: TrialFolder, handovers: list[Window], steps: list[StepRow]) -> list[CompactionRow]:
    messages = database(t).messages
    asked = {m.id: m.created_ms for m in messages}
    call_of = {m.data.get("parentID"): m.id for m in messages if m.data.get("agent") == COMPACTION
               and m.data.get("role") == "assistant"}  # fmt: skip
    step_of = {s.message: s for s in steps}  # a message's last call: the one that wrote the summary
    rows = []
    for part in parts_of(t, "compaction"):
        at = asked[part.message]
        step = step_of.get(call_of.get(part.message, ""))
        rows.append(compaction_row(t, len(rows) + 1, part, at, handover_at(handovers, part.session, at), step))
    return rows
