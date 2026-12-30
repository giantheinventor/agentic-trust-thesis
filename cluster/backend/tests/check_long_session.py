"""Ticket 14: the long-session check over full-length B trials on the 4-bit GLM (decisions.md, "Choosing the frontier
model", item 2, and "Constants": reasoning effort, step caps).

Run by check-long-session.sh at the end of each CPU job, and on the laptop over trials copied there:

    python -m backend.tests.check_long_session [--tsv FILE] EFFORT=FOLDER [EFFORT=FOLDER ...]

Each FOLDER holds Harbor trial folders, from a GLM server running at reasoning effort EFFORT: high, the study's, or
max, the model's own default; a folder may be named twice, and other labels (earlier trials) are reported only. It
prints one line per trial (TrialStats, also one row each in FILE), then the ticket's boxes as CHECK lines. Without
trials at the kept effort (a test of one setting, under a label of its own) nothing is decided, only reported:
4. effort, first: high against max on the tasks both ran, task by task, and which effort the study keeps. The checks
   below that decide something are made on the trials at the kept effort;
1. full-length-trials: at least 5 trials at the kept effort, every one graded and ended on its own: not at its time
   limit, and not by an answer cut off at the output limit or one with neither text nor a tool call, after which
   OpenCode ends the agent's run;
2. stuck-requests: GLM stays unless more than 2% of the relay's frontier requests at the kept effort were stuck (the
   relay's stuck flag, decisions.md); at the other effort, the same count for information;
3. frontier-steps and step-caps: the frontier agent's steps per trial, as OpenCode counts them, and the caps they give;
5. session-with-20-tool-calls: one session with at least 20 tool calls, none left as markup in the text; a tool call
   left in any trial's text fails (tool-calls-not-in-text), unclean writing is reported (clean-output).
It exits 1 if a check fails.
"""

import argparse
import json
import math
import statistics
import sys
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path

from backend.tests.check_b_trial import TIME_LIMIT
from backend.tests.check_frontier_output import MIN_TOOL_CALLS, problems_in
from backend.tests.checks import check, finish
from parser import tokens
from parser.__main__ import write_table
from run.ending import CUT_OFF, EMPTY_END, OWN_END, frontier_parts, last_answer_end
from trial_folder import DATABASE, TrialFolder, find_trial_folders

# The agent of the message a compaction call is stored in (technical-notes.md). A copy of parser/steps.py's, kept: this
# check won't run again (deepening/05), so it stays as it ran (deepening/09).
COMPACTION = "compaction"
STUDY_EFFORT = "high"  # the reasoning effort pinned on GLM's server (decisions.md, "Constants")
OTHER_EFFORT = "max"  # the model's own default, compared with high on the pilot tasks
# Max is kept only if high "clearly" solves fewer (decisions.md): max solves at least this many more of the tasks both
# efforts ran (your rule, 2026-11-30). One task flipping is within run-to-run noise; tokens don't decide.
MAX_KEPT_IF_MORE = 2
MIN_TRIALS = 5  # full-length B trials at the kept effort (ticket 14)
FINISHED, TIME_OUT = "finished", "time-out"  # how a trial's agent ended, in decisions.md's words for these two
STUCK_LIMIT = 0.02  # more than this share of frontier requests stuck: the next fallback model (decisions.md)
# The step caps (decisions.md, "Constants"; your rule, 2026-11-30): CAP_FACTOR times the most frontier steps of any
# trial, rounded up to a multiple of CAP_ROUND, for the frontier agent and, per handover, for each subagent role.
CAP_FACTOR, CAP_ROUND = 3, 50
MARKUP = "tool-call markup"  # how check_frontier_output.problems_in names a tool call left in the text
PROMPTS = Path("model-link/prompts.jsonl")  # the relay's prompt store: each chat request's messages and parameters


@dataclass
class TrialStats:
    """One trial: the frontier agent's session as OpenCode stored it, and its requests as the relay recorded them."""

    effort: str  # the GLM server's reasoning effort
    trial: str  # the trial folder's name
    task: str
    reward: float | None  # None if the trial wasn't graded
    ended: str  # how the agent's work ended: FINISHED on its own, CUT_OFF or EMPTY_END by its last answer, TIME_OUT
    #             at the time limit, or Harbor's error type
    agent_minutes: float | None  # how long the agent ran
    steps: int  # the frontier agent's steps as OpenCode counts them toward its cap: its model calls (step-finish parts
    #             of the root session), the compaction calls included (OpenCode 1.19.5, session/prompt.ts)
    compactions: int  # the model calls that compacted the session
    tool_calls: int  # the root session's tool parts
    unmatched_tool_calls: int  # those OpenCode couldn't match to a tool (`invalid`)
    markup_parts: int  # the root session's text and reasoning parts holding tool-call markup: a call that didn't
    #                    arrive as a tool call (check_frontier_output.py)
    unclean_parts: int  # those holding garbled characters or a long run of one character or phrase
    first_problem: str  # the first of either, shortened
    requests: int  # the relay's chat requests of the root session that it checked for being stuck: every one that got
    #                an answer, or part of one before the server broke it off
    stuck: int  # those the relay flagged stuck
    stuck_repeat: int  # stuck because a short phrase repeats 8 times or more in the reasoning
    stuck_cut_off: int  # stuck because the answer was cut off at the output limit without a tool call
    cut_off: int  # requests that ended at the output limit (finish reason "length"), with or without a tool call
    server_down: int  # the root session's requests that found the server down before any answer (relay.py): not
    #                   counted in requests; an infrastructure failure
    unchecked: int  # its requests with neither a stuck check nor a server found down (a record from before ticket 12)
    input: int  # the frontier agent's tokens from opencode.db (parser/tokens.py, Tokens)
    cached_input: int
    output: int
    reasoning: int
    total: int  # the frontier context processed
    most_reasoning: int  # the most reasoning tokens in one of the root session's requests
    output_cap: int | None  # the most output tokens its requests allowed (max_tokens, from the prompt store); None
    #                         without a prompt store. OpenCode 1.19.5 sends limit.output, capped at
    #                         OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX, 32,000 unless set (provider/transform.ts)
    relay_agrees: bool  # opencode.db agrees with the relay call by call (parser/tokens.py)


def output_caps(folder: Path) -> dict[int, int]:
    """Each chat request's max_tokens, by its number in the relay's record, from the prompt store."""
    path = folder / PROMPTS
    lines = [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []
    return {p["n"]: p["params"]["max_tokens"] for p in lines if (p.get("params") or {}).get("max_tokens")}


def agent_minutes(result: dict) -> float | None:
    """How long the agent ran, from Harbor's result.json."""
    ran = result.get("agent_execution") or {}
    if not (ran.get("started_at") and ran.get("finished_at")):
        return None
    span = datetime.fromisoformat(ran["finished_at"]) - datetime.fromisoformat(ran["started_at"])
    return round(span.total_seconds() / 60, 1)


def _ended(parts: list[tuple[str, dict]], ends: list[int]) -> str:
    """How a run Harbor recorded no error for ended (run/ending.py), in this check's words."""
    end = last_answer_end(parts, ends)
    return FINISHED if end == OWN_END else end


def trial_stats(effort: str, folder: Path) -> TrialStats:
    """One trial's row, from its result.json, opencode.db and the relay's record."""
    files = TrialFolder(folder)
    if (db := files.database) is None or db.unreadable:  # as the database query here before raised
        why = files.broken(DATABASE) if db is None else f"unreadable rows {', '.join(db.unreadable)}"
        raise ValueError(f"{folder / DATABASE} can't be read: {why}")
    parts, roots = frontier_parts(db)
    ends = [i for i, (_, p) in enumerate(parts) if p.get("type") == "step-finish"]
    steps = [parts[i][0] for i in ends]
    tools = [p.get("tool") for _, p in parts if p.get("type") == "tool"]
    found = [problems_in(p["text"]) for _, p in parts if p.get("type") in ("text", "reasoning") and p.get("text")]
    markup = [f for f in found if any(x.startswith(MARKUP) for x in f)]
    unclean = [f for f in found if any(not x.startswith(MARKUP) for x in f)]
    frontier_requests = [r for r in files.chat_requests or [] if r.get("session") in roots]
    checked = [r for r in frontier_requests if "stuck" in r]
    stuck = [r["stuck"] for r in checked if r["stuck"]]
    usage = [tokens.from_usage(r["usage"]) for r in checked if tokens.counted(r)]
    caps = output_caps(folder)
    frontier_caps = [caps[r["n"]] for r in frontier_requests if r.get("n") in caps]
    result = json.loads((folder / "result.json").read_text())
    error = (result.get("exception_info") or {}).get("exception_type")
    trial = tokens.read_trial(folder)
    row = trial.row
    spent = trial.tokens(tokens.FRONTIER)
    return TrialStats(
        effort=effort, trial=folder.name, task=row.task, reward=row.reward,
        ended=_ended(parts, ends) if error is None else TIME_OUT if error == TIME_LIMIT else error,
        agent_minutes=agent_minutes(result), steps=len(steps), compactions=steps.count(COMPACTION),
        tool_calls=len(tools), unmatched_tool_calls=tools.count("invalid"), markup_parts=len(markup),
        unclean_parts=len(unclean), first_problem="; ".join(next((f for f in found if f), []))[:200],
        requests=len(checked), stuck=len(stuck), stuck_repeat=sum("repeat" in s for s in stuck),
        stuck_cut_off=sum("cut_off_without_tool_call" in s for s in stuck),
        cut_off=sum(r.get("finish_reason") == "length" for r in checked),
        server_down=sum(r.get("server_down") is True and "stuck" not in r for r in frontier_requests),
        unchecked=sum("stuck" not in r and r.get("server_down") is not True for r in frontier_requests),
        input=spent.input, cached_input=spent.cached_input, output=spent.output, reasoning=spent.reasoning,
        total=spent.total,
        most_reasoning=max((u.reasoning for u in usage), default=0), output_cap=max(frontier_caps, default=None),
        relay_agrees=row.relay_agrees,
    )  # fmt: skip


def full_length(row: TrialStats) -> bool:
    """The trial ran to its own end and was graded."""
    return row.ended == FINISHED and row.reward is not None


def check_full_length(effort: str, rows: list[TrialStats]) -> None:
    """Box 1: at least MIN_TRIALS trials at the kept effort, every one of them full-length. Without any, it can't be
    decided: the trials given are of other labels, such as a test of one setting."""
    short = [f"{r.trial} ({r.ended}, reward {r.reward})" for r in rows if not full_length(r)]
    check("full-length-trials", (len(rows) >= MIN_TRIALS and not short) if rows else None,
          f"{len(rows)} trials at effort {effort} (at least {MIN_TRIALS}), "
          f"{len(rows) - len(short)} graded and ended on their own"
          + (f"; not: {', '.join(short)}" if short else ""))  # fmt: skip


def check_stuck(name: str, rows: list[TrialStats], decides: bool) -> None:
    """Box 2: GLM stays unless more than STUCK_LIMIT of its frontier requests at the kept effort were stuck. At the
    other effort, the same count for information."""
    requests, stuck = sum(r.requests for r in rows), sum(r.stuck for r in rows)
    share = stuck / requests if requests else None
    detail = (f"{stuck} of {requests} frontier requests stuck"
              + (f" ({share:.2%}; the line is {STUCK_LIMIT:.0%})" if share is not None else "")
              + f": {sum(r.stuck_repeat for r in rows)} with a phrase repeated in the reasoning, "
              f"{sum(r.stuck_cut_off for r in rows)} cut off at the output limit without a tool call; not counted: "
              f"{sum(r.server_down for r in rows)} that found the server down, {sum(r.unchecked for r in rows)} "
              "without a stuck check")  # fmt: skip
    if not decides:
        check(name, None, detail)
        return
    ok = share is not None and share <= STUCK_LIMIT
    check(name, ok, f"{detail}: {'GLM stays' if ok else 'switch to the next fallback model'}")


def check_steps(name: str, rows: list[TrialStats]) -> None:
    """Box 3, the counts: the frontier agent's steps per trial."""
    steps = [r.steps for r in rows]
    listed = ", ".join(f"{r.task} {r.steps}" + (f" ({r.compactions} compactions)" if r.compactions else "")
                       for r in sorted(rows, key=lambda r: r.steps))  # fmt: skip
    check(name, None, f"{listed}; median {statistics.median(steps):g}, most {max(steps)}" if steps else "no trial")


def step_cap(most: int) -> int:
    """The cap for the most steps any trial took."""
    return math.ceil(CAP_FACTOR * most / CAP_ROUND) * CAP_ROUND


def check_caps(effort: str, rows: list[TrialStats]) -> None:
    """Box 3, the proposal: from the trials at the effort the study keeps (TrialStats.steps counts as OpenCode does). A
    subagent's count starts anew with each handover, its own session."""
    if not rows:
        check("step-caps", None, f"no trial at effort {effort}")
        return
    top = max(rows, key=lambda r: r.steps)
    cap = step_cap(top.steps)
    check("step-caps", None,
          f"{CAP_FACTOR} x the most steps at effort {effort} ({top.steps}, {top.task}) = {CAP_FACTOR * top.steps}, "
          f"rounded up to a multiple of {CAP_ROUND}: {cap} for the frontier agent and {cap} per handover for each "
          f"subagent role")  # fmt: skip


def solved(rows: list[TrialStats], tasks: list[str]) -> float:
    """The tasks solved: per task, the share of its trials with reward 1 (an ungraded trial solves nothing)."""
    return sum(statistics.mean(r.reward == 1 for r in rows if r.task == t) for t in tasks)


def outcome_and_cost(row: TrialStats) -> str:
    """A trial's outcome and what it cost, for the comparison of efforts."""
    return (f"reward {row.reward}, {row.ended}, {row.steps} steps, reasoning {row.reasoning:,} (most in one request "
            f"{row.most_reasoning:,}), {row.total:,} tokens, {row.agent_minutes} min")  # fmt: skip


def check_efforts(by_effort: dict[str, list[TrialStats]]) -> str:
    """Box 4: high against max on the tasks both ran, one line per task, then which effort the study keeps."""
    high, other = by_effort.get(STUDY_EFFORT, []), by_effort.get(OTHER_EFFORT, [])
    if not other:
        check("effort", None, f"no trial at effort {OTHER_EFFORT}: the comparison comes with its trials")
        return STUDY_EFFORT
    tasks = sorted({r.task for r in high} & {r.task for r in other})
    for task in tasks:
        check(f"effort-{task}", None, "; ".join(
            f"{effort}: " + " / ".join(outcome_and_cost(r) for r in rows if r.task == task)
            for effort, rows in ((STUDY_EFFORT, high), (OTHER_EFFORT, other))))  # fmt: skip
    solved_high, solved_other = solved(high, tasks), solved(other, tasks)
    kept = OTHER_EFFORT if solved_other - solved_high >= MAX_KEPT_IF_MORE else STUDY_EFFORT
    spent = "; ".join(f"{effort} {sum(r.total for r in rows if r.task in tasks):,} tokens, "
                      f"{sum(r.reasoning for r in rows if r.task in tasks):,} of them reasoning"
                      for effort, rows in ((STUDY_EFFORT, high), (OTHER_EFFORT, other)))  # fmt: skip
    check("effort", None,
          f"on the {len(tasks)} tasks both efforts ran, {STUDY_EFFORT} solves {solved_high:g}, {OTHER_EFFORT} "
          f"{solved_other:g}; {OTHER_EFFORT} is kept only if it solves at least {MAX_KEPT_IF_MORE} more: keep {kept} "
          f"({spent})")  # fmt: skip
    return kept


def check_tool_calls(rows: list[TrialStats], decides: bool) -> None:
    """Box 5, and the GLM test's last part: one session with at least MIN_TOOL_CALLS tool calls, all arriving as tool
    calls. A tool call left as markup in any trial's text fails: OpenCode never ran it. Unclean writing is reported
    only: a collapse into a repeated phrase is a stuck request, and box 2's rule decides on those."""
    long_sessions = [r for r in rows if r.tool_calls >= MIN_TOOL_CALLS and not r.markup_parts]
    top = max(long_sessions, key=lambda r: r.tool_calls, default=None)
    check("session-with-20-tool-calls", (top is not None) if decides else None,
          f"{len(long_sessions)} of {len(rows)} trials' sessions have at least {MIN_TOOL_CALLS} tool calls and none "
          f"left in the text" + (f"; the most: {top.tool_calls} ({top.effort}, {top.task})" if top else ""))  # fmt: skip
    markup = [r for r in rows if r.markup_parts]
    check("tool-calls-not-in-text", not markup,
          f"{sum(r.markup_parts for r in rows)} text and reasoning parts in {len(markup)} of {len(rows)} trials hold "
          f"a tool call" + (f"; first: {markup[0].trial}: {markup[0].first_problem}" if markup else ""))  # fmt: skip
    unclean = [r for r in rows if r.unclean_parts]
    check("clean-output", None,
          f"{sum(r.unclean_parts for r in rows)} text and reasoning parts in {len(unclean)} of {len(rows)} trials "
          f"unclean" + (f"; first: {unclean[0].trial}: {unclean[0].first_problem}" if unclean else ""))  # fmt: skip


def line(row: TrialStats) -> str:
    """One trial as the command prints it."""
    return (f"{row.effort:<5} {row.trial}: reward {row.reward}, {row.ended}, {row.agent_minutes} min; {row.steps} "
            f"steps ({row.compactions} compactions), {row.tool_calls} tool calls ({row.unmatched_tool_calls} "
            f"unmatched); {row.requests} requests, {row.stuck} stuck, {row.cut_off} at the output limit, "
            f"{row.server_down} server down; {row.total:,} tokens, reasoning {row.reasoning:,} (most in one request "
            f"{row.most_reasoning:,}, output cap {row.output_cap})"
            + ("" if row.relay_agrees else "; opencode.db DISAGREES with the relay"))  # fmt: skip


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tsv", type=Path, help="write one row per trial to this file")
    parser.add_argument("trials", nargs="+", metavar="EFFORT=FOLDER")
    args = parser.parse_args(argv)
    rows = []
    for given in args.trials:
        effort, _, folder = given.partition("=")
        # a trial without opencode.db (one that ended before its agent started) has nothing to look at here
        rows += [trial_stats(effort, f.path) for f in find_trial_folders(Path(folder)).folders
                 if (f.path / DATABASE).is_file()]  # fmt: skip
    by_effort: dict[str, list[TrialStats]] = {}
    for r in rows:
        by_effort.setdefault(r.effort, []).append(r)
    print("=== Trials")
    print("\n".join(line(r) for r in rows) or "none")
    print("\n=== Ticket 14's boxes")
    kept = check_efforts(by_effort)
    check_full_length(kept, by_effort.get(kept, []))
    suffix = {effort: "" if effort == kept else f"-{effort}" for effort in by_effort}
    for effort, trials in by_effort.items():
        check_stuck(f"stuck-requests{suffix[effort]}", trials, decides=effort == kept)
    for effort, trials in by_effort.items():
        check_steps(f"frontier-steps{suffix[effort]}", trials)
    check_caps(kept, by_effort.get(kept, []))
    check_tool_calls(rows, decides=kept in by_effort)
    if args.tsv:
        write_table(args.tsv, [f.name for f in fields(TrialStats)], [asdict(r) for r in rows])
    finish()


if __name__ == "__main__":
    main(sys.argv[1:])
