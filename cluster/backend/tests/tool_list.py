"""The frontier agent's tool list as OpenCode sent it to the model, from a trial's relay prompt store (ticket 17).

decisions.md, "Agents and tools": the final tool list is dumped once per variant, the neutral task description with
it. The relay keeps every chat request's tool list (backend/relay.py, PromptStore), so this works on any trial folder
with the relay's record: the plugin check's runs (check_plugin.py) and real trials alike. The record and the prompt
store are read through the trial-folder module (deepening/05).

    python -m backend.tests.tool_list TRIAL_DIR [OUT_JSON]

prints each tool's name and the task tool's whole description, and writes the list as sent to OUT_JSON if given.
"""

import json
import sys
from pathlib import Path

from trial_folder import TrialFolder


def frontier_tools(t: TrialFolder) -> list[dict] | None:
    """The tools of the frontier agent's first request: the first chat request the relay passed on comes from the root
    session, before any subagent starts. None if the store has no such request."""
    record = [r for r in t.chat_requests or [] if r.get("session") and not r.get("parent_session")]
    if not record:
        return None
    root = min(record, key=lambda r: r.get("n") or 0)["session"]
    numbers = sorted(r.get("n") or 0 for r in record if r["session"] == root)
    prompts = {p.get("n"): p for p in (t.prompts.lines if t.prompts is not None else [])}
    pieces = {p["hash"]: p.get("piece") for p in (t.pieces.lines if t.pieces is not None else []) if "hash" in p}
    first = next((prompts[n] for n in numbers if n in prompts), None)
    tools = pieces.get(first.get("tools") or "") if first else None
    return tools if isinstance(tools, list) else None


def by_name(tools: list[dict]) -> dict[str, dict]:
    """Each tool's function (name, description, parameters), by name, in the order sent."""
    return {t["function"]["name"]: t["function"] for t in tools if isinstance(t.get("function"), dict)}


def summary(tools: list[dict] | None) -> list[str]:
    if tools is None:
        return ["no tool list: the relay's prompt store has no request of the frontier agent"]
    named = by_name(tools)
    out = [f"{len(named)} tools: {', '.join(named)}"]
    if "task" in named:
        out += ["the task tool's description, as sent:", *(f"    {line}" for line in named["task"]["description"]
                                                          .splitlines())]  # fmt: skip
        parameters = named["task"].get("parameters", {}).get("properties", {})
        out.append(f"the task tool's parameters: {', '.join(parameters)}")
    return out


def main(trial: Path, out: Path | None) -> None:
    tools = frontier_tools(TrialFolder(trial))
    print("\n".join(summary(tools)))
    if out is not None and tools is not None:
        out.write_text(json.dumps(tools, indent=2, ensure_ascii=False) + "\n")
        print(f"written to {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
