"""Ticket 11 check, part 2: one finished trial of any variant, read through the parser.

Run by check-trial.sh in a CPU job, after `harbor run` (backend/README.md has the command):

    python backend/tests/check_trial.py JOB_DIR RAM_DIR TASK FRONTIER_MODEL SERVER_JOB WAIT_LOG SERVER [SERVER]

- the trial ran to its end and was graded, with OpenCode 1.19.5 from the bundle and the model given, the bundle first
  on PATH and the offline flags set, and the agent's end before the copy (check_b_trial.py's checks, ticket 09);
- the trial folder holds OpenCode's data folder, with a database that passes SQLite's integrity check, and the relay's
  record;
- the parser (parser/tokens.py, parser/handovers.py): the database agrees with the relay call by call, every request
  was answered by its session's model, the root session runs on the frontier model, and the manipulation check
  passes: the root session is the frontier agent's, B has no child session, every P-variant child runs on Qwen in one
  of the variant's roles;
- reasoning hand-back (ticket 16; decisions.md, "Constants", a TEST): in the relay's prompt store, whenever an answer
  had reasoning, the session's next request carries it in that answer's assistant message;
- the protocol plugin in every variant, B included (ticket 19): it ran with the variant's options (check_plugin.py,
  check_plugin_loaded); its diffs are there wherever they should be, and only there (check_diffs), with how long saving
  them took; a handover that failed is logged with its error and has both diffs (check_failed_handovers); P4's
  approval rounds are logged as opencode.db shows them (check_approval_rounds); the test files written before the
  first implement handover are in its before.diff (check_contract_tests_saved); in P3 and P4 the plugin found
  contract tests first met for the first implement handover it let through, with the new test functions it found
  (tickets 30 and 33, check_contract_tests_first); and the parser flags no saved diff as missing;
- in a P variant: at least one handover with its child session, role, model, tokens, brief and return. Each handover
  is printed. Then the protocol plugin's rules (ticket 17):
  - every refusal it logged is one an agent got, and the other way round (check_refusals_logged);
  - every handover that returned gave it a usable return (P2-P4: the result file's JSON, with a saved copy) or the
    report failure, and a re-prompted subagent did no further work (ticket 18, check_returns, check_reprompts);
  - no saved diff has a result file in it, wherever in the repo (ticket 18, check_no_result_file_in_the_repo);
  - every call of a subagent's that named the result file reached its handover's own (ticket 34,
    check_own_result_files);
  - the frontier agent's first request carried the neutral task description, with the variant's roles after it, and
    not OpenCode's own (check_tool_list); the tool list is written to tools-<variant>.json in the trial folder;
  - no edit of the frontier agent's own edit tools ran before its first implement handover returned, but on a path the
    lock exempts (P3: the repo's test files); for information, how many its lock refused, and how many failed
    otherwise;
  - for information, the files it changed before that return by any tool, the shell included, and the files each
    implement handover changed, from OpenCode's record of the files each step changed (check_edit_lock has its
    limits);
- the job waited for each SERVER, from the Slurm job SERVER_JOB, to answer before the trial started (WAIT_LOG);
- nothing is left in RAM_DIR or running in the job.
The trial folder is found, and read, through the trial-folder module, one TrialFolder for every check (deepening/05).
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check and exits 1 if any check fails.
"""

import sys
from pathlib import Path

from backend.tests.check_b_trial import check_grading, check_log, check_one_trial, check_wait
from backend.tests.check_oracle_job import leftover_processes
from backend.tests.check_plugin import (REFUSED_BY_PLUGIN, check_approval_rounds, check_contract_tests_first,
                                        check_contract_tests_saved, check_diffs, check_failed_handovers,
                                        check_no_result_file_in_the_repo, check_own_result_files,
                                        check_plugin_loaded, check_refusals_logged, check_reprompts, check_returns,
                                        check_tool_list, repo_path)  # fmt: skip
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.tests.opencode_rules import EDIT_TOOLS
from backend.tests.relay_prompts import answers_in, reasoning_of, requests_by_session
from backend.trial_repo import REPO
from bundle.variant_configs import VARIANTS, plugin_options
from parser import handovers, tokens
from parser.activity import changed_by_shell
from parser.tables import tables_of
from parser.work import Work
from tasks.testfiles import is_test_file
from trial_folder import DATA, DATABASE, RECORD, TrialFolder, database_copy

IMPLEMENT = "implement"
REFUSAL = "The user has specified a rule which prevents you"  # how OpenCode's refusal starts (PermissionV1.DeniedError)
BUNDLE = Path(__file__).resolve().parents[2] / "bundle"  # the repo's, which the check scripts hold the share's to


def check_database(t: TrialFolder) -> None:
    data = t.path / DATA
    entries = sorted(p.name for p in data.iterdir()) if data.is_dir() else []
    check("opencode-data-folder", DATABASE.name in entries, f"{DATA}: {', '.join(entries) or 'missing'}")
    check("relay-record-there", t.record is not None, str(RECORD))
    if DATABASE.name in entries:
        with database_copy(t.path) as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        check("database-intact", integrity == "ok", f"integrity_check: {integrity}")


def frontier_edit_calls(t: TrialFolder, root: str) -> list[tuple[str, dict]]:
    """The frontier agent's own edit-tool calls: (tool, state)."""
    return [(p["tool"], p.get("state") or {}) for sid, _, p in handovers.tool_parts(t, EDIT_TOOLS) if sid == root]


def files_changed(changes: list[tuple[str, int, list[str]]], session: str, until: int | None = None) -> set[str]:
    """The files a session's steps changed (handovers.changed_files), only those recorded before `until` if given."""
    return {f for sid, t, files in changes if sid == session and (until is None or t < until) for f in files}


def file_list(files: set[str]) -> str:
    """The files, relative to the repo, after their number; "none" if there are none."""
    shown = ", ".join(sorted(f.removeprefix(f"{REPO}/") for f in files))
    return f"{tokens.plural(len(files), 'file')}: {shown}" if files else "none"


def lock_exempt(variant: str) -> list[str]:
    """The paths the variant's edit lock leaves open: the plugin's option (P3: the test-file patterns)."""
    return list(plugin_options(variant).get("lock_exempt") or [])


def check_edit_lock(t: TrialFolder, rows: list[handovers.HandoverRow], root: str, variant: str) -> None:
    """The plugin's edit lock (ticket 17): no edit of the frontier agent's own edit tools ran before its first
    implement handover returned, but on a path the lock exempts; for information, its edit-tool calls the lock refused
    and those that failed otherwise, the files it changed before that return by any tool, and the files each implement
    handover changed. The files miss what git ignores and what lies outside the repo, and a step that also ran the
    first implement handover counts after its return (handovers.changed_files)."""
    returned = [r.end_ms for r in rows if r.role == IMPLEMENT and r.status == "completed" and r.end_ms is not None]
    lock = min(returned) if returned else None
    no_return = "" if lock else "; no implement handover returned"
    exempt = lock_exempt(variant)
    calls = frontier_edit_calls(t, root)
    early = []
    for tool, state in calls:
        asked = (state.get("input") or {}).get("filePath")
        start, path = (state.get("time") or {}).get("start"), repo_path(asked)
        if state.get("status") != "completed" or start is None or (lock is not None and start >= lock):
            continue
        if tool != "apply_patch" and path is not None and is_test_file(path, exempt):
            continue  # open during the lock: P3's test files
        early.append(f"{tool} {path if path is not None else asked}")
    check("edits-before-the-first-implement-return", not early,
          f"{len(early)} ran ({', '.join(early) or 'none'})" + (f"; the lock leaves {len(exempt)} test-file patterns "
          "open" if exempt else "") + no_return)  # fmt: skip
    errors = [str(s.get("error")) for _, s in calls if s.get("status") == "error"]
    locked = [e for e in errors if REFUSED_BY_PLUGIN in e]
    by_rule = [e for e in errors if e.startswith(REFUSAL)]
    other = [e for e in errors if e not in locked and e not in by_rule]
    check("edit-calls-refused", None,
          f"of {len(calls)}: {len(locked)} refused by the plugin's lock, {len(by_rule)} by a permission rule, "
          f"{len(other)} with another error" + (f", the first: {handovers.preview(other[0])}" if other else ""))
    changes = handovers.changed_files(t)
    check("files-changed-before-the-first-implement-return", None,
          f"{file_list(files_changed(changes, root, lock))} (any tool of the frontier agent's, the shell "
          f"included){no_return}")  # fmt: skip
    check("files-changed-by-implement", None, "; ".join(
        f"handover {r.handover}: {file_list(files_changed(changes, r.child_session))}"
        for r in rows if r.role == IMPLEMENT) or "no implement handover")  # fmt: skip


def reasoning_back(t: TrialFolder, sessions: list[str]) -> tuple[int, int]:
    """Over each session's requests in pairs, one and the next: the answers with reasoning whose next request carries
    the history before plus that answer, and how many of those answers' messages carry the reasoning there. A
    compaction replaces the history with a summary, so a pair across one doesn't count."""
    stored = requests_by_session(t)
    counted = back = 0
    for sid in sessions:
        requests = stored.get(sid, [])
        for before, after in zip(requests, requests[1:]):
            earlier, later = answers_in(before), answers_in(after)
            if not reasoning_of(before.answer) or len(later) != len(earlier) + 1:
                continue
            counted += 1
            back += bool(reasoning_of(later[-1]))
    return counted, back


def check_reasoning_hand_back(t: TrialFolder, trial: tokens.Trial) -> None:
    """The configs' reasoning hand-back (interleaved) as sent: OpenCode puts each earlier answer's reasoning back into
    its assistant message as reasoning_content (provider/transform.ts). Per agent kind, from the relay's prompt store;
    INFO where no pair counts."""
    for kind, name in ((tokens.FRONTIER, "frontier agent"), (tokens.SUBAGENT, "subagents")):
        sessions = [s.session for s in tokens.by_agent(trial.sessions, kind)]
        if not sessions:
            continue
        counted, back = reasoning_back(t, sessions)
        check(f"reasoning-handed-back-{kind}", (back == counted) if counted else None,
              f"{name}: {back} of {counted} answers with reasoning came back with it in the session's next request "
              f"({tokens.plural(len(sessions), 'session')}; pairs across a compaction left out)")  # fmt: skip


def check_parser(t: TrialFolder, model: str) -> None:
    tables = tables_of(t)
    trial, delegation, rows = tables.trial, tables.delegation, tables.handovers
    print("\n".join(tokens.summary(trial) + handovers.summary(delegation, rows)))
    row = trial.row
    check("relay-agrees", row.relay_agrees, f"{row.relay_requests} requests with tokens, {row.relay_unattributed} of "
          f"no session; flags: {row.flags or 'none'}")  # fmt: skip
    elsewhere = [f for f in row.flags.split("; ") if "to another model than the session's" in f]
    check("answered-by-the-session-s-model", not elsewhere, "; ".join(elsewhere) or "every request")
    roots = tokens.by_agent(trial.sessions, tokens.FRONTIER)
    check("root-on-the-frontier-model", [s.model for s in roots] == [model],
          f"root session(s): {', '.join(f'{s.session} on {s.model}' for s in roots) or 'none'}")  # fmt: skip
    check("manipulation-check", delegation.manipulation_check is True,
          f"variant {delegation.variant}, root agent {delegation.root_agent}, child sessions: "
          f"{delegation.child_sessions or 'none'}; flags: {delegation.delegation_flags or 'none'}")  # fmt: skip
    check_reasoning_hand_back(t, trial)
    variant = delegation.variant
    if variant in VARIANTS:
        check_plugin_loaded(t, variant, BUNDLE)
        check_diffs(t, variant)
        check_failed_handovers(t, variant)
        check_approval_rounds(t, variant)
        check_contract_tests_saved(t, variant)
        check_contract_tests_first(t, variant)
    # The parser's own reading of the saved diffs (parser/README.md, "Saved diffs"): calls without both that need them,
    # or with only one, and frontier steps that changed files by the shell alone without any.
    lacking = [f"call {c.call} ({c.tool})" for c in tables.tool_calls if c.diffs_saved is False]
    lacking += [f"step {s.step}" for s in changed_by_shell(Work([], tables.steps, tables.tool_calls, []))]
    check("diffs-read-by-the-parser", not lacking, f"lacking saved diffs: {', '.join(lacking)}" if lacking
          else "the parser finds every saved diff it needs")  # fmt: skip
    if variant not in VARIANTS or not handovers.delegating(variant):
        return
    complete = [r for r in rows if r.status == "completed" and r.child_session and r.role and r.model and r.total
                and r.brief and r.return_text]  # fmt: skip
    check("handover-listed", bool(complete), f"{len(rows)} handover(s), {len(complete)} with child session, role, "
          f"model, tokens, brief and return: {', '.join(f'{r.handover} {r.role}' for r in complete) or 'none'}")
    check_refusals_logged(t, variant)
    check_returns(t, variant, BUNDLE)
    check_reprompts(t, variant)
    check_no_result_file_in_the_repo(t, variant)
    check_own_result_files(t, variant)
    check_tool_list(t, variant, t.path, BUNDLE)
    check_edit_lock(t, rows, roots[0].session if roots else "", delegation.variant)


def main(job_dir: Path, ram: Path, task: str, model: str, server_job: str, wait_log: Path, servers: list[str]) -> None:
    t = check_one_trial(job_dir, task)
    if t is not None:
        check_grading(t, model)
        check_log(t.trial_log or "")
        check_database(t)
        check_parser(t, model)
        for server in servers:
            check_wait(wait_log, server, server_job, t)
    check_nothing_left_in(ram)
    left = leftover_processes()
    check("no-process-left-in-job", not left, "; ".join(left[:10]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5], Path(sys.argv[6]), sys.argv[7:])
    finish()
