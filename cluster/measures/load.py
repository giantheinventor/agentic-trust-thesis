"""A trial folder read for the measures (ticket 26): TrialLogs from the parser's rows (parser/tables.py), the plugin's
log and saved diffs (regrade/trial.py reads them for the grader too), grading/hidden-tests.json, the stop reason
(run/stop_reason.py), the relay's prompt store, and the grader's tables if given (regrade/README.md, "The tables").

Every file of the trial folder is read through the trial-folder module (trial_folder/README.md; ticket deepening/03):
one TrialFolder per trial, which each reader takes, so that each file is read once."""

from pathlib import Path

from measures.trial import Prompt, TrialLogs
from parser.__main__ import read_table
from parser.handovers import read_delegation
from parser.prompts import objects_in, requests_by_session, text_of
from parser.tokens import database, not_read, trial_of, unreadable_lines
from parser.work import read_work
from regrade.trial import read_trial
from run.stop_reason import stop_of
from trial_folder import HIDDEN_TESTS, PROTOCOL_LOG, TrialFolder


CONTRACT_COLUMNS = ("validity", "validity_official_only", "weak", "strict")  # of the grader's trials.tsv


def graded(gradings: list[Path], name: str) -> tuple[dict[str, str], str, dict[str, str]] | None:
    """The grader's hidden tests per implement handover (by call id) and on the final code, and its verdicts on the
    contract tests, from the first of its output folders that has a table for the trial; None if none has."""
    regrade = next((g for g in gradings if (g / "trials" / name / "versions.tsv").is_file()), None)
    if regrade is None:
        return None
    path = regrade / "trials" / name / "versions.tsv"
    rows = read_table(path)
    by_call = {r["call_id"]: r["hidden"] for r in rows if r["version"].startswith("implement-") and r["call_id"]}
    final = next((r["hidden"] for r in rows if r["version"] == "final"), "")
    trials = regrade / "trials.tsv"
    row = next((r for r in read_table(trials) if r.get("trial") == name), {}) if trials.is_file() else {}
    return by_call, final, {k: row[k] for k in CONTRACT_COLUMNS if k in row}


def load_trial(folder: Path, gradings: list[Path]) -> TrialLogs:
    """gradings: the grader's output folders, each of some trials."""
    files = TrialFolder(folder)
    trial, work = trial_of(files), read_work(files)
    delegation, handovers = read_delegation(files, trial, work)
    log = files.protocol_log
    t = TrialLogs(
        name=folder.name, task=trial.row.task, variant=delegation.variant, reward=trial.row.reward,
        relay_agrees=trial.row.relay_agrees, manipulation_check=delegation.manipulation_check,
        has_database=files.database is not None, steps=work.steps, calls=work.tool_calls, handovers=handovers,
        protocol=None if log is None else log.lines,
    )  # fmt: skip
    if log is None:
        t.flags.append(f"{not_read(files, PROTOCOL_LOG)}: what the plugin logs is unknown")
    elif log.unreadable:  # a line cut off when the agent was killed, say
        t.flags.append(unreadable_lines(PROTOCOL_LOG, log.unreadable))
    try:
        t.stop = stop_of(files).reason
    except (OSError, ValueError, KeyError) as e:
        t.flags.append(f"no stop reason: {e}")
    t.hidden_tests = files.hidden_tests
    if files.broken(HIDDEN_TESTS) is not None:
        t.flags.append(not_read(files, HIDDEN_TESTS))
    plan = read_trial(files)
    if plan.contract is not None:
        t.contract_files = frozenset(s.path for s in plan.contract.files)
        t.contract_tests = plan.contract.tests.decode("utf-8", "backslashreplace")
    if plan.final is not None:
        t.final_diff = plan.final.decode("utf-8", "backslashreplace")
    elif any(h.diffs_saved for h in handovers) or any(c.diffs_saved for c in work.tool_calls):
        t.flags.append("no final change: the plugin's log names no call with kept diffs")
    if (found := graded(gradings, folder.name)) is not None:
        t.graded, t.final_graded, t.contract = found
    elif any(h.role == "implement" and h.started for h in handovers):
        t.flags.append("implement returns not graded: no grader's table for the trial")
    for p in objects_in(files.prompts):
        if isinstance(p.get("n"), int):
            t.prompts[p["n"]] = Prompt(tuple(p.get("messages") or []), p.get("tools"))
    if not t.prompts and files.chat_requests:
        t.flags.append("no prompt store: the offline cache split is unknown")
    t.parents = {m.id: str(m.data["parentID"]) for m in database(files).messages if m.data.get("parentID")}
    for session, requests in requests_by_session(files).items():
        if requests:
            t.first_user_text[session] = "\n".join(text_of(m) for m in requests[0].messages if m.get("role") == "user")
    return t
