"""The relay's prompt store read back (backend/relay.py, PromptStore): each chat request's messages, by session.

The store keeps every request's messages and answer as hashes in model-link/prompts.jsonl, and each distinct piece once
in model-link/pieces.jsonl; the record, model-link/requests.jsonl, names each request's session. The trial-folder
module reads all three (trial_folder/README.md).
"""

from typing import NamedTuple

from trial_folder import JsonLines, TrialFolder

# How OpenCode's message at a step cap starts (session/runner/max-steps.ts): an assistant message at the end of the
# request, not an answer of the model's.
STEP_CAP_MESSAGE = "CRITICAL - MAXIMUM STEPS REACHED"


class Request(NamedTuple):
    messages: list[dict]  # as sent, in order
    answer: dict  # the answer as one message (StreamScanner.answer); empty if none came
    tools: list | None = None  # the tools offered, as sent; None if the request had none


def objects_in(file: JsonLines | None) -> list[dict]:
    """A JSON-lines file's objects, as the trial-folder module read it; none if it isn't there. A line the relay was
    killed while writing is left out."""
    return file.lines if file is not None else []


def requests_by_session(t: TrialFolder) -> dict[str, list[Request]]:
    """Each session's chat requests as the relay stored them, in the order they were sent."""
    pieces = {p["hash"]: p.get("piece") for p in objects_in(t.pieces) if "hash" in p}
    session = {r.get("n"): r.get("session") for r in objects_in(t.record)}
    found: dict[str, list[Request]] = {}
    for prompt in sorted(objects_in(t.prompts), key=lambda p: p.get("n") or 0):
        sid = session.get(prompt.get("n"))
        if not sid:
            continue
        messages = [m for m in (pieces.get(h) for h in prompt.get("messages") or []) if isinstance(m, dict)]
        answer = pieces.get(prompt.get("answer") or "")
        tools = pieces.get(prompt.get("tools") or "")
        found.setdefault(sid, []).append(Request(messages, answer if isinstance(answer, dict) else {},
                                                 tools if isinstance(tools, list) else None))  # fmt: skip
    return found


def text_of(message: dict) -> str:
    """A message's text: its content, or its text parts put together."""
    content = message.get("content")
    if isinstance(content, list):
        return "".join(p.get("text") or "" for p in content if isinstance(p, dict))
    return content if isinstance(content, str) else ""
