"""The tool calls: one row per call of a trial, with its files, its times, and what went in and came out (ticket 25).

Each is a tool part in opencode.db, with the call's input, output, error, start and end in its state. What its metadata
holds depends on the tool (OpenCode 1.19.5, packages/opencode/src/tool/): a shell call's exit code (shell.ts; none if it
timed out), an edit's diff (edit.ts, apply_patch.ts), the files of an apply_patch (apply_patch.ts), the session of a
handover (task.ts)."""

import json
import posixpath
from dataclasses import dataclass
from typing import Annotated

from parser.diffs import DIFF_ROLES, EDIT_TOOLS, saved_diffs
from parser.steps import StepRow
from parser.tokens import FRONTIER, database, parts_of
from trial_folder import SHELL, Part, TrialFolder

FILE_TOOLS = ("read", *EDIT_TOOLS)  # OpenCode's tools that name the file they work on


@dataclass
class ToolCallRow:
    """One tool call of a trial."""

    trial: Annotated[str, "the trial folder's name"]
    call: Annotated[int, "1, 2, … over the whole trial, in the order OpenCode wrote them"]
    step: Annotated[int | None, "the model call that made it, its number in steps.tsv"]
    session: Annotated[str, "the session that made it"]
    agent: Annotated[str, "frontier or subagent"]
    opencode_agent: Annotated[str, "that agent in OpenCode: frontier, or a subagent's role"]
    handover: Annotated[int | None, "the handover it was made in; empty for the frontier agent's calls"]
    part: Annotated[str, "the tool part's id in opencode.db"]
    call_id: Annotated[str, "the call's id in OpenCode, which names its saved diffs"]
    tool: Annotated[str, "the tool; `invalid` for a call OpenCode couldn't match to one"]
    status: Annotated[str, "completed, error, or running or pending if the trial ended during it"]
    start_ms: Annotated[int | None, "when the call started, ms since 1970; empty if it never did"]
    end_ms: Annotated[int | None, "when it ended; empty if it never did"]
    path: Annotated[
        str,
        "the path the call names, absolute: the file (read, edit, write; one per line for apply_patch) or the place "
        "searched (grep, glob; empty if it names none and searches the repo). Empty for other tools: a shell call's "
        "paths are in its command",
    ]
    command: Annotated[str, "a shell call's command"]
    exit_code: Annotated[
        int | None, "a shell call's exit code, of its last command only (`pytest | tail` gives tail's)"
    ]
    input: Annotated[str, "the call's whole input, as JSON"]
    output: Annotated[str, "what the agent got back"]
    output_chars: Annotated[int, "its length in characters"]
    diff: Annotated[str, "the change an edit made, as OpenCode's edit tool reports it; empty for other tools"]
    diff_before: Annotated[
        str | None,
        "the repo's change so far when the call began, as the plugin saved it; empty if it had none or saved none "
        "(diffs_saved)",
    ]
    diff_after: Annotated[str | None, "the same when it ended"]
    diffs_saved: Annotated[
        bool | None,
        "both were saved; empty if none was and the call needs none (only `implement` and `test` handovers that ran "
        "and the frontier agent's completed edits need them)",
    ]
    error: Annotated[str, "the call's error, if it failed"]


def paths_of(args: dict, metadata: dict, cwd: str) -> str:
    """The paths a call names, absolute: its input's, or those of the files an apply_patch changed, one per line."""
    changed = [f.get(key) for f in metadata.get("files") or [] for key in ("filePath", "movePath")]
    named = [p for p in (args.get("filePath"), args.get("path"), *changed) if isinstance(p, str)]
    return "\n".join(posixpath.normpath(posixpath.join(cwd, p)) for p in named)


def needs_diffs(tool: str, state: dict, frontier: bool) -> bool:
    """Whether the plugin saves diffs around a call in any case: around a handover in a role that can change the repo,
    once its subagent has started, and around an edit of the frontier agent's that goes through. Around a shell call
    it saves them only if the call changed something (Activity.log_flags has those that lack them)."""
    if tool == "task":
        role, session = (state.get("input") or {}).get("subagent_type"), (state.get("metadata") or {}).get("sessionId")
        return frontier and role in DIFF_ROLES and bool(session)
    return frontier and tool in EDIT_TOOLS and state.get("status") == "completed"


def tool_call_row(t: TrialFolder, n: int, part: Part, step: StepRow | None, cwd: str) -> ToolCallRow:
    state = part.data.get("state") or {}
    args, metadata, times = state.get("input") or {}, state.get("metadata") or {}, state.get("time") or {}
    output = state.get("output") or ""
    tool, call_id = part.data.get("tool") or "", part.data.get("callID") or ""
    diffs = saved_diffs(t, call_id)
    needed = needs_diffs(tool, state, step is not None and step.agent == FRONTIER)
    return ToolCallRow(
        trial=t.name, call=n, step=step.step if step else None, session=part.session,
        agent=step.agent if step else "", opencode_agent=step.opencode_agent if step else "",
        handover=step.handover if step else None, part=part.id, call_id=call_id, tool=tool,
        status=state.get("status") or "", start_ms=times.get("start"), end_ms=times.get("end"),
        path=paths_of(args, metadata if tool == "apply_patch" else {}, cwd),
        command=args.get("command") or "" if tool == SHELL else "",
        exit_code=metadata.get("exit") if tool == SHELL else None, input=json.dumps(args, ensure_ascii=False),
        output=output, output_chars=len(output), diff=metadata.get("diff") or "" if tool in EDIT_TOOLS else "",
        diff_before=diffs.before, diff_after=diffs.after, diffs_saved=diffs.saved(needed),
        error=state.get("error") or "",
    )  # fmt: skip


def tool_call_rows(t: TrialFolder, steps: list[StepRow], step_of: dict[str, int]) -> list[ToolCallRow]:
    """step_of: each part's step, by the part's id (steps.py)."""
    by_number = {s.step: s for s in steps}
    cwd = {m.id: (m.data.get("path") or {}).get("cwd") or "" for m in database(t).messages}
    return [tool_call_row(t, n, p, by_number.get(step_of.get(p.id, 0)), cwd.get(p.message, ""))
            for n, p in enumerate(parts_of(t, "tool"), 1)]  # fmt: skip
