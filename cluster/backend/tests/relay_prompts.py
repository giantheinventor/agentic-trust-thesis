"""The relay's prompt store read back, for the cluster checks (ticket 16): what OpenCode actually sent, the step-cap
message (check_step_caps.py) and the reasoning handed back (check_trial.py). parser/prompts.py does the reading; the names
it gives are passed on here. Also a JSON-lines file read by its path (lines), for the plugin check's stand-in model,
which reads the relay's record while the run goes on (scripted_model.py); a finished trial folder is read through the
trial-folder module (deepening/05).
"""

import json
from pathlib import Path

from parser.prompts import STEP_CAP_MESSAGE, Request, requests_by_session, text_of

__all__ = ["STEP_CAP_MESSAGE", "Request", "answers_in", "lines", "reasoning_of", "requests_by_session", "text_of"]


def lines(path: Path) -> list[dict]:
    """A JSON-lines file's objects; a line the relay was killed while writing is left out."""
    found = []
    for line in path.read_text(errors="replace").splitlines() if path.is_file() else []:
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            found.append(value)
    return found


def answers_in(request: Request) -> list[dict]:
    """The model's earlier answers a request carries: its assistant messages, without OpenCode's step-cap message."""
    return [m for m in request.messages
            if m.get("role") == "assistant" and not text_of(m).startswith(STEP_CAP_MESSAGE)]  # fmt: skip


def reasoning_of(message: dict) -> str:
    """A message's reasoning: as OpenCode sends it back (reasoning_content), or as vLLM answers (reasoning)."""
    return message.get("reasoning_content") or message.get("reasoning") or ""
