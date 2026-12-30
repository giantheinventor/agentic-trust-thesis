"""How the frontier agent's run ended, read from its session's last answer (tickets 14 and 21): what Harbor records as a
normal end either way. The stop reason (stop_reason.py) asks it, and so does the long-session check."""

from trial_folder import Database

OWN_END = "ended on its own"
# OpenCode 1.19.5 ends the agent's run after an answer that stopped at the output limit without a tool call: the loop
# goes on only after "tool-calls" (session/prompt.ts). Such a trial didn't end on its own.
CUT_OFF = "cut off at the output limit"
# The same goes for any answer without a tool call: OpenCode takes it as the end, as a closing summary would be. One
# with no text either isn't one (job 3486251's rapid-mlx trial: reasoning only, where GLM was to write "<think>").
EMPTY_END = "ended on an answer with neither text nor a tool call"


def frontier_parts(db: Database) -> tuple[list[tuple[str, dict]], set[str]]:
    """The root session's parts in order, each with the agent of the message it belongs to, and the root session's
    id (two if OpenCode made two, which the parser flags). check_frontier_output.root_parts reads the same parts,
    without their message's agent, which tells a compaction call from the others."""
    roots = {s.id for s in db.sessions if s.parent_id is None}
    agents = {m.id: m.data.get("agent") for m in db.messages}
    return [(agents.get(p.message) or "", p.data) for p in db.parts if p.session in roots], roots


def last_answer_end(parts: list[tuple[str, dict]], ends: list[int]) -> str:
    """How the agent's run ended when Harbor recorded no error, from the session's last answer: the parts after the
    step before it, up to its end (OpenCode stores a step's reasoning, text and tool parts before its step-finish)."""
    if not ends:
        return OWN_END
    last = [p for _, p in parts[ends[-2] + 1 if len(ends) > 1 else 0 : ends[-1]]]
    if parts[ends[-1]][1].get("reason") == "length":
        return CUT_OFF
    if not any(p.get("type") == "tool" or (p.get("type") == "text" and p.get("text", "").strip()) for p in last):
        return EMPTY_END
    return OWN_END
