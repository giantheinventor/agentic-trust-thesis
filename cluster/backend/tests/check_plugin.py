"""Tickets 17, 18, 19, 30, 33 and 34 check: the protocol plugin inside OpenCode 1.19.5, in sealed task containers,
against a scripted model.

Run by check-plugin.sh in a CPU job (backend/README.md, "On the cluster, the protocol plugin", has the command):

    python backend/tests/check_plugin.py TASK BUNDLE_DIR OUT_DIR [VARIANT ...]

BUNDLE_DIR is a bundle with this repo's configs, prompts and plugin, which the backend mounts at /opt/bundle in place
of the share's (check-plugin.sh builds it in node RAM, so jobs that use the share's bundle meanwhile keep theirs). The
model is scripted_model.py's stand-in, with its own address files, so the check needs no GPU and no server job.

For each variant (all six by default): one container through the backend, and OpenCode run as Harbor runs it (agents/
installed/opencode.py), with the variant's config. The scripted frontier agent plays the variant's scenario
(scripted_model.py: P0 and P1 "lock", P2 "p2", P3 "p3", P4 "p4", B "b"). Then, from opencode.db, the plugin's log
(PROTOCOL_LOG), its diffs and returns and the relay's prompt store, each read through the trial-folder module as in a
trial folder (deepening/05; a run has no result.json, so the variant is passed along):
- <variant>-plugin: the plugin loaded with the config's options: P0-P4 with the description file's text, B with the
  lock off (ticket 19);
- <variant>-<call>: each scripted tool call of the frontier agent ran or was refused, as the scenario says:
  - in P2, a result file a subagent put into the repo is moved out of it (ticket 18), as many as the call expects;
  - edits before the first implement return are refused, through an explore or test return too, and run after it;
  - in P3 and P4, an implement handover is refused while no new test function is there (contract tests first, tickets
    30 and 33): before any test file, with a new one that has none, and after a comment, a changed assertion and an
    extended import in an existing one; in P4 also as long as no test handover has returned. Each refusal says which
    of the two is missing, word for word;
  - in P3, the repo's test files are open during the lock, a test file's name outside the repo isn't;
  - of two task calls in one answer, two explore handovers both run; explore with implement, either way round,
    implement with implement, in P4 test with anything, and two explore calls that resume the same session run one
    and refuse the other, in the ticket's words (one handover at a time, except explore; ticket 34);
  - in P2, an implement subagent that writes its return through its shell, to the path its prompt names, gets it back;
  - a resume runs, in the same role and in another, but not into the frontier agent's own session (the stand-in reads
    it from the relay's record); in P4, test and implement never share a session;
  - in P0-P2, an implement subagent writes a file and then fails ("Subagent failed");
  - a shell call has diffs if it changed the repo (B), and none if it didn't (B, P3);
- <variant>-resumes: each resume that ran continued the very session it named;
- <variant>-subagent-sessions: the subagent sessions are exactly those the task calls that ran started or continued,
  one new one per call without task_id: a refused call started none;
- <variant>-subagent-edits: a subagent's edit during the frontier agent's lock ran;
- <variant>-refusals-logged: every refusal an agent got is in the plugin's log, with its call and message, and every
  refusal in the log reached its agent;
- <variant>-diffs (ticket 19): every call that needs both diffs has them, read as the parser reads them, and no call
  has only one, nor a shell call that changed nothing; with how long saving them took;
- <variant>-failed-handovers: a handover that failed is in the log with OpenCode's error, with both diffs and the
  subagent's file in its after.diff;
- <variant>-approval-rounds (P4): the plugin's approval rounds are the ones opencode.db shows;
- <variant>-contract-tests-saved: the test files written before the first implement handover, one in a folder git
  ignores included (P3), are in its before.diff (ticket 28);
- <variant>-contract-tests-first (P3, P4; tickets 30 and 33): the plugin found contract tests first met for the first
  implement handover it let through, with the new test functions the scenario wrote, per file. In P3 one of them is
  added to an existing test file through the shell, so the check puts that file there before OpenCode starts
  (<variant>-existing-test-file);
- <variant>-returns (P0-P4; ticket 18): every handover that returned gave the frontier agent a usable return (P0, P1: a
  text; P2-P4: the result file's JSON, of which a copy is saved) or the report failure, and the plugin's log has its
  unusable returns, re-prompts and report failure, each as often as the others say;
- <variant>-re-prompts (P0-P4; ticket 18): each re-prompt is a message in the subagent's session, and the subagent did
  no further work: in P0 and P1 its requests offered no tools; in P2-P4 no tool call ran but reads, searches and writes
  of the result file, and what a refused call named isn't in the handover's after.diff; a resumed session has its tools;
- <variant>-no-result-file-in-the-repo (P2-P4; ticket 18): no saved diff has a file with the result file's name,
  wherever in the repo; what the plugin moved out of it is in the handover's returns, and nothing couldn't be moved;
- <variant>-explores-at-once (P0-P4; ticket 34): the explore handovers of one answer ran at the same time, and each got
  its own return: in P0 and P1 its reply, in P2-P4 the JSON with its brief's note, of which each has its own copy;
- <variant>-own-result-files (P2-P4; ticket 34): every read, write and edit of a subagent's that named the result file
  reached the return file of the handover running in that session at the time: its own, or for implement the named
  path, which its shell may have written;
- <variant>-result-file-shown (P2-P4; ticket 24): the subagents' requests show each renamed call with the path the
  prompt names, and never a handover's own file, while opencode.db keeps the calls renamed: the plugin changes only
  what the model is shown (returns.js, showNamedPath);
- <variant>-test-shell (P4; ticket 24): the first test subagent's pytest with its errors in its output ran, and
  OpenCode refused its pytest into a file (bundle/variant_configs.py, the test role's shell rules);
- <variant>-output-cap (ticket 24): every model request asked for the configs' output cap as max_tokens;
- <variant>-tool-list: the frontier agent's first request carried the neutral task description, with the variant's
  roles listed after it, and not OpenCode's own; B has no task tool. Written to OUT_DIR/tools-<variant>.json;
- tool-lists-alike: P0-P4 offer the same tools, with the same description but for the role list.
Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check, then P0's tool list, keeps each run's folder in
OUT_DIR/<variant>, and exits 1 if any check fails.
"""

import asyncio
import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import sys
import traceback
from collections import Counter
from pathlib import Path

from harbor.models.task.task import Task
from harbor.models.trial.paths import EnvironmentPaths, TrialPaths

from backend.enroot import BUNDLE_MOUNT, PROJ, EnrootEnvironment
from backend.tests.checks import check, check_nothing_left_in, finish
from backend.tests.relay_prompts import Request, requests_by_session, text_of
from backend.tests.scripted_model import (DONE, EXISTING_TEST_FILE, EXISTING_TESTS, FAILED, GLM_MODEL,
                                          NEW_TEST_FUNCTIONS, NOTED, PAIR, REPORT_FAILURE_TEXT, SCENARIO_OF, SCENARIOS,
                                          SESSION_REF, TEST_RUN_TO_FILE, TEST_RUN_ERRORS_TO_OUTPUT, Call, ScriptedModel,
                                          at_once, message, spec_of)  # fmt: skip
from backend.tests.tool_list import by_name, frontier_tools, summary
from backend.trial_repo import REPO
from bundle.variant_configs import (OUTPUT, RESULT_FILE, RETURN_SCHEMAS, ROLES, STRUCTURED, TASK_DESCRIPTION,
                                    TEST_APPROVAL, TEST_FILES, VARIANTS, plugin_options)  # fmt: skip
from parser.diffs import DIFF_ROLES, EDIT_TOOLS, saved_diffs
from parser.handovers import ENVELOPE
from parser.steps import COMPACTION
from parser.tokens import database, roots
from parser.tool_calls import needs_diffs
from tasks.testfiles import is_test_file
from trial_folder import (AFTER, APPROVAL_ROUND, BEFORE, BRIEF_TEMPLATE, CONTRACT_TESTS_MET, DIFFS_LINE, DIFFS_READY,
                          DIFFS_UNAVAILABLE, EVENT, HANDOVER_FAILED, HANDOVER_RETURNED, LOADED, ONE_HANDOVER_AT_A_TIME,
                          PROTOCOL_LOG, RE_PROMPT_ENDED, RE_PROMPT_RESULT_FILE_ONLY, RE_PROMPT_STARTED,
                          RE_PROMPT_TOOLS_OFF, RECORD, REFUSED, REPORT_FAILURE, RESULT_FILE_CALL, RESULT_FILE_MOVED,
                          RESULT_FILE_NOT_MOVED, RETURN_USABLE, SHELL, SUBAGENT_SESSION, UNUSABLE_RETURN, Message,
                          TrialFolder)  # fmt: skip

REFUSED_BY_PLUGIN = "Refused by the protocol:"  # how each of the plugin's refusals starts (protocol.js, REFUSED)
# How OpenCode's own refusal of a call its permission rules deny starts (packages/core/src/v1/permission.ts, v1.19.5)
DENIED_BY_OPENCODE = "The user has specified a rule which prevents you from using this specific tool call."
SUBAGENT_FAILED = "Subagent failed"  # how OpenCode's error starts when a subagent's session failed (tool/task.ts)
REPROMPTS = 3  # how many an unusable return gets (bundle/plugin/returns.js)
READ_TOOLS = ("read", "glob", "grep", "invalid")  # what a P2-P4 re-prompt leaves open besides the result file,
WRITE_TOOLS = ("write", "edit")  # which these may write (returns.js, READS and WRITES)
# P4's test approval: the roles whose handovers give the verdicts. The check's own statement of the approval round
# (GLOSSARY.md), not the plugin's (protocol.js, APPROVAL_ROLES, which it doesn't export): taken from the plugin, the
# check would agree with whatever the plugin does (deepening/09).
APPROVAL_ROLES = ("test", "implement")
# The role whose shell may write its return to the path its prompt names: the check's own too, for the same reason
# (returns.js, NAMED_PATH_ROLES, which it doesn't export; ticket 34)
NAMED_PATH_ROLES = ("implement",)
DIFF_FILE = re.compile(r"^diff --git a/(\S+) b/", re.M)  # a file a saved diff touches
# The subagents' tools that name a file in filePath, which the plugin redirects when it is the result file (returns.js,
# redirect, which takes any call's filePath).
NAMING_TOOLS = ("read", "write", "edit")
TRUST_LINE = "should generally be trusted"  # OpenCode's own task description (tool/task.txt), which P0-P4 replace
# How OpenCode starts its list of the roles, which it appends to the task tool's description (tool/registry.ts)
ROLE_LIST = "Available agent types and the tools they have access to:"
RUN_TIMEOUT_SEC = 600
JOB = os.environ.get("SLURM_JOB_ID", str(os.getpid()))


def root_session(t: TrialFolder) -> str | None:
    """The frontier agent's session: the one root session in opencode.db; None if there isn't exactly one."""
    found = roots(t)
    return next(iter(found)) if len(found) == 1 else None


def subagent_sessions(t: TrialFolder) -> list[str]:
    return [s.id for s in database(t).sessions if s.parent_id is not None]


def tool_parts(t: TrialFolder, session: str | None = None) -> list[dict]:
    """The tool calls in opencode.db, of one session if given, in the order they were written."""
    return [p.data for p in database(t).parts if p.data.get("type") == "tool" and session in (None, p.session)]


def frontier_calls(t: TrialFolder) -> dict[str, dict]:
    return {p.get("callID", ""): p for p in tool_parts(t, root_session(t))}


def logged(t: TrialFolder, event: str, call_id: str | None = None) -> list[dict]:
    """The plugin's log lines of that kind, of one call if given."""
    log = t.protocol_log.lines if t.protocol_log is not None else []
    return [line for line in log if line.get(EVENT) == event and call_id in (None, line.get("callID"))]


def prompt_text(bundle: Path, name: str) -> str:
    """A prompt file's text, trimmed, as OpenCode puts it in for {file:...} (config/variable.ts)."""
    return (bundle / "prompts" / name).read_text().strip()


def neutral_description(bundle: Path) -> str:
    return prompt_text(bundle, TASK_DESCRIPTION)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def describe(call: Call) -> str:
    if call.tool == "task":
        resume = f", task_id of {m[1]}" if (m := SESSION_REF.search(str(call.args.get("task_id", "")))) else ""
        return f"{call.label} task {call.args['subagent_type']}{resume}"
    if call.tool == SHELL:
        return f"{call.label} {SHELL} {call.args['command']}"
    return f"{call.label} {call.tool} {call.args['filePath']}"


def outcome(part: dict | None, refused: dict[str, dict]) -> str:
    """What became of a call: "ran", the rule that refused it (its message reached the agent), or what else."""
    if part is None:
        return "not called"
    state = part.get("state") or {}
    if state.get("status") == "completed":
        return "ran"
    error = str(state.get("error") or "")
    if error.removeprefix("Error: ").startswith(SUBAGENT_FAILED):
        return FAILED
    refusal = refused.get(part.get("callID", ""))
    if refusal and refusal.get("message") and refusal["message"] in error:
        return str(refusal.get("rule"))
    return f"{state.get('status')}: {' '.join(error.split())[:160]}"


def check_plugin_loaded(t: TrialFolder, variant: str, bundle: Path) -> None:
    """The plugin ran with the variant's options: in every variant (B since ticket 19, with the lock off)."""
    v = variant
    options = plugin_options(v)
    want = {"edit_lock": options["edit_lock"], "lock_exempt": options.get("lock_exempt", []),
            "separate_sessions": options.get("separate_sessions", []), "test_files": options["test_files"],
            "tests_first": options.get("tests_first", False), "tests_from": options.get("tests_from", []),
            "brief_sections": options.get("brief_sections", []), "result_file": options.get("result_file", ""),
            "return_schemas": {role: sha256(prompt_text(bundle, RETURN_SCHEMAS[role]))
                               for role in options.get("return_schemas", {})},
            "problems": []}  # fmt: skip
    if ROLES[v]:
        want["task_description_sha256"] = sha256(neutral_description(bundle))
    loaded = logged(t, LOADED)
    if not loaded:
        check(f"{v}-plugin", False, f"no '{LOADED}' line in {PROTOCOL_LOG}: the plugin didn't run")
        return
    got = {k: loaded[-1].get(k) for k in want}
    wrong = [k for k in want if got[k] != want[k]]
    same_text = got.get("task_description_sha256") == want.get("task_description_sha256")
    described = f"; the description is the file's text: {same_text}" if ROLES[v] else ""
    check(f"{v}-plugin", not wrong,
          f"loaded {len(loaded)} time(s); edit lock: {got['edit_lock']}, exempting {len(got['lock_exempt'] or [])} "
          f"patterns; separate sessions: {', '.join(got['separate_sessions'] or []) or 'none'}; contract tests first: "
          f"{got['tests_first']}" + (f", from {', '.join(got['tests_from'])}" if got['tests_from'] else "")
          + (f"; briefs need {', '.join(got['brief_sections'])}; returns in {got['result_file']}, checked with the "
             f"schemas of {', '.join(got['return_schemas'])}" if got['brief_sections'] and got['return_schemas'] else
             "; no brief check, no result file")
          + f"; {len(got['test_files'] or [])} test-file patterns for the diffs{described}"
          + (f"; not as the config says: {json.dumps({k: got[k] for k in wrong})[:200]}" if wrong else ""))


def check_calls(t: TrialFolder, variant: str) -> None:
    v = variant
    refused = {line.get("callID", ""): line for line in logged(t, REFUSED)}
    calls = frontier_calls(t)
    for step in SCENARIOS[SCENARIO_OF[v]]:
        for call in (c for c in step if c.expect != PAIR):
            got = outcome(calls.get(call.id), refused)
            told = f"{describe(call)}: {got}" + ("" if got == call.expect else f", expected {call.expect}")
            ok = got == call.expect
            if call.diffs is not None:  # a shell call: diffs only if it changed the repo
                saved = None not in saved_diffs(t, call.id)
                ok = ok and saved == call.diffs
                told += f"; diffs saved: {saved}" + ("" if saved == call.diffs else f", expected {call.diffs}")
            if call.says is not None and got == call.expect:  # ticket 33: outcome() has matched it with what it got
                said = str(refused[call.id].get("message"))
                ok = ok and said == call.says
                told += f"; it says {said!r}" + ("" if said == call.says else f", expected {call.says!r}")
            if call.tool == "task" and got == "ran":  # ticket 18: its re-prompts, and what came back
                n = len(logged(t, RE_PROMPT_ENDED, call.id))
                back = returned_text(calls[call.id])
                told += f"; {n} re-prompts" + ("" if n == call.reprompts else f", expected {call.reprompts}")
                refusals = refused_in_reprompts(t, call.id)
                if call.refused or refusals:
                    told += f", {refusals} calls refused during them"
                    told += "" if refusals == call.refused else f", expected {call.refused}"
                moved = len(logged(t, RESULT_FILE_MOVED, call.id))
                if call.moved or moved:
                    told += f"; {moved} result files moved out of the repo"
                    told += "" if moved == call.moved else f", expected {call.moved}"
                if call.returns is not None:
                    told += f"; returned {' '.join(str(back).split())[:120]!r}"
                    told += "" if back == call.returns else f", expected {call.returns[:120]!r}"
                ok = ok and (n, refusals, moved) == (call.reprompts, call.refused, call.moved)
                ok = ok and call.returns in (None, back)
            check(f"{v}-{call.label}", ok, told)
        if pair := [c for c in step if c.expect == PAIR]:
            got = [outcome(calls.get(c.id), refused) for c in pair]
            ok = sorted(got) == sorted([ONE_HANDOVER_AT_A_TIME, "ran"])
            told = "; ".join(f"{describe(c)}: {g}" for c, g in zip(pair, got))
            told += "" if ok else f"; expected one to run and the other refused ({ONE_HANDOVER_AT_A_TIME})"
            for c, g in zip(pair, got):  # ticket 34: in its words
                if g == ONE_HANDOVER_AT_A_TIME and c.says is not None:
                    said = str(refused[c.id].get("message"))
                    ok = ok and said == c.says
                    told += f"; {c.label} says {said!r}" + ("" if said == c.says else f", expected {c.says!r}")
            check(f"{v}-{'-'.join(c.label for c in pair)}", ok, told)
    root = root_session(t)
    texts = [p.data.get("text", "") for p in database(t).parts if p.session == root and p.data.get("type") == "text"]
    check(f"{v}-played-to-the-end", bool(texts) and texts[-1].strip() == DONE,
          f"the frontier agent's last text: {texts[-1].strip()[:80] if texts else 'none'}")  # fmt: skip


def session_of(part: dict | None) -> str:
    return (((part or {}).get("state") or {}).get("metadata") or {}).get("sessionId") or ""


def check_resumes(t: TrialFolder, variant: str) -> None:
    v = variant
    calls = frontier_calls(t)
    resumes = [c for step in SCENARIOS[SCENARIO_OF[v]] for c in step if "task_id" in c.args and c.expect == "ran"]
    if not resumes:
        return
    found = []
    for c in resumes:
        named = (m := SESSION_REF.search(c.args["task_id"])) and session_of(calls.get(f"call_{m[1]}"))
        got = session_of(calls.get(c.id))
        found.append((c, bool(named) and got == named, got))
    check(f"{v}-resumes", all(ok for _, ok, _ in found), "; ".join(
        f"{c.label} continued {got or 'no session'}" + ("" if ok else ", not the session it named")
        for c, ok, got in found))  # fmt: skip


def check_subagent_sessions(t: TrialFolder, variant: str) -> None:
    """The subagent sessions are those the task calls that ran started or continued, returned or failed."""
    v = variant
    frontier, children = tool_parts(t, root_session(t)), subagent_sessions(t)
    ran = [p for p in frontier if p.get("tool") == "task" and session_of(p)]
    used = {session_of(p) for p in ran}
    new = [p for p in ran if not ((p.get("state") or {}).get("input") or {}).get("task_id")]
    refused = sum(REFUSED_BY_PLUGIN in str((p.get("state") or {}).get("error")) for p in frontier)
    ok = set(children) == used and len(children) == len(new)
    check(f"{v}-subagent-sessions", ok,
          f"{len(children)} subagent sessions; {len(ran)} task calls ran, {len(new)} without task_id; {refused} "
          f"calls refused by the plugin started none" + ("" if ok else
          f"; sessions no call that ran accounts for: {sorted(set(children) - used)}"))  # fmt: skip


def check_subagent_edits(t: TrialFolder, variant: str) -> None:
    """In P0-P2's scenarios, t2's implement subagent writes a file while the frontier agent's lock holds."""
    v = variant
    if SCENARIO_OF[v] not in ("lock", "p2"):
        return
    child = session_of(frontier_calls(t).get("call_t2"))
    if not child:
        check(f"{v}-subagent-edits", None, "t2 was the refused one of the two: no subagent write to look at")
        return
    writes = [p for p in tool_parts(t, child) if p.get("tool") == "write" and edited_file(p)]
    ran = [p for p in writes if (p.get("state") or {}).get("status") == "completed"]
    check(f"{v}-subagent-edits", len(writes) == len(ran) == 1,
          f"implement's write in its session {child}, during the frontier agent's lock: {len(ran)} of {len(writes)} "
          "ran")


def check_refusals_logged(t: TrialFolder, variant: str) -> None:
    states = [(p.get("callID", ""), p.get("state") or {}) for p in tool_parts(t)]
    errors = {call: str(s.get("error")) for call, s in states
              if s.get("status") == "error" and REFUSED_BY_PLUGIN in str(s.get("error"))}  # fmt: skip
    in_log = {line.get("callID", ""): line for line in logged(t, REFUSED)}
    unlogged = [c for c, e in errors.items() if c not in in_log or str(in_log[c].get("message")) not in e]
    unseen = [c for c in in_log if c not in errors]
    rules = Counter(str(line.get("rule")) for line in in_log.values())
    check(f"{variant}-refusals-logged", not unlogged and not unseen,
          f"{len(errors)} refusals reached an agent, {len(in_log)} in the protocol log, by rule: "
          f"{', '.join(f'{r} {n}' for r, n in sorted(rules.items())) or 'none'}"
          + (f"; not logged: {', '.join(unlogged)}" if unlogged else "")
          + (f"; logged but not reaching the agent: {', '.join(unseen)}" if unseen else ""))  # fmt: skip


def diff_files(diff: str | None) -> list[str]:
    """The files a saved diff touches, relative to the repo."""
    return DIFF_FILE.findall(diff or "")


def repo_path(file_path: object) -> str | None:
    """A file an edit tool was given, relative to the repo, as OpenCode's edit permission and the plugin see it; None
    outside the repo."""
    asked = str(file_path or "")
    relative = posixpath.relpath(asked if asked.startswith("/") else posixpath.join(REPO, asked), REPO)
    return None if relative == ".." or relative.startswith("../") else relative


def edited_file(part: dict) -> str | None:
    """An edit tool call's file, relative to the repo; None outside it."""
    return repo_path(((part.get("state") or {}).get("input") or {}).get("filePath"))


def start_of(part: dict) -> int:
    return ((part.get("state") or {}).get("time") or {}).get("start") or 0


def span_of(part: dict) -> tuple[int, int]:
    """When a call began and ended; (0, -1), which holds no time, if it has no times."""
    time = (part.get("state") or {}).get("time") or {}
    return time.get("start") or 0, time.get("end") or -1


def let_through(part: dict) -> bool:
    """A task call the plugin let through: one it didn't refuse."""
    return REFUSED_BY_PLUGIN not in str((part.get("state") or {}).get("error") or "")


def task_calls(t: TrialFolder) -> list[dict]:
    """The frontier agent's task calls, in the order they began."""
    return sorted((p for p in tool_parts(t, root_session(t)) if p.get("tool") == "task"), key=start_of)


def role_of(part: dict) -> str:
    return str(((part.get("state") or {}).get("input") or {}).get("subagent_type") or "")


def check_diffs(t: TrialFolder, variant: str) -> None:
    """Ticket 19: the plugin's diffs, read as the parser reads them (parser/diffs.py, parser/tool_calls.py). The plugin
    took one starting state (a second load would take another, mid-trial). Every call of the frontier agent's that
    needs both has them (an implement or test handover that started a session, an edit
    that completed); every other call has both or none; a shell call has them only if the repo changed; no call outside
    the frontier agent's session has any. For information: how long saving them took (the cost, from the log)."""
    v = variant
    ready = logged(t, DIFFS_READY)
    if len(ready) != 1:
        why = logged(t, DIFFS_UNAVAILABLE)
        check(f"{v}-diffs", False, f"{len(ready)} starting states taken, by as many plugin loads: the diffs after the "
              "first are against a later state" if ready else "the plugin took no starting state: "
              + (str(why[-1].get("error")) if why else f"no {DIFFS_READY} line in {PROTOCOL_LOG}"))  # fmt: skip
        return
    frontier = tool_parts(t, root_session(t))
    missing, half, unchanged, kept = [], [], [], Counter()
    for part in frontier:
        tool, call_id, state = part.get("tool", ""), part.get("callID", ""), part.get("state") or {}
        diffs = saved_diffs(t, call_id)
        both, some = None not in diffs, diffs != (None, None)
        if needs_diffs(tool, state, frontier=True) and not both:
            missing.append(f"{call_id} ({tool})")
        elif some and not both:
            half.append(f"{call_id} ({tool})")
        elif tool == SHELL and both and diffs.before == diffs.after:
            unchanged.append(call_id)
        kept[tool] += both
    ours = {p.get("callID") for p in frontier}
    stray = [call for call in t.diff_calls if call not in ours]
    watched = logged(t, DIFFS_LINE)
    took = [(line.get("before_ms") or 0) + (line.get("after_ms") or 0) for line in watched]
    start = ready[-1]
    problems = [(missing, "needed and not both there"), (half, "only one of the two"),
                (unchanged, "a shell call's, though the repo didn't change"), (stray, "of no call of the frontier "
                "agent's")]  # fmt: skip
    check(f"{v}-diffs", not any(found for found, _ in problems),
          f"both saved around {sum(kept.values())} calls of the frontier agent's "
          f"({', '.join(f'{t} {n}' for t, n in sorted(kept.items()) if n) or 'none'}); {len(watched)} calls watched, "
          f"saving took {sum(took) / 1000:.1f} s in all, {max(took, default=0)} ms at most, and the starting state "
          f"{start.get('ms')} ms; diffs against the starting commit {str(start.get('start_commit'))[:10]}"
          + ("" if start.get("base_is_start_commit") else
             f" and what was there besides it ({start.get('ignored_test_files')} git-ignored test files)")
          + "".join(f"; {what}: {', '.join(found)}" for found, what in problems if found))  # fmt: skip


def check_failed_handovers(t: TrialFolder, variant: str) -> None:
    """Ticket 19, box 3: every task call the plugin let through that then failed in OpenCode ("Subagent failed") is in
    the plugin's log with OpenCode's error, and an implement or test one has both diffs, the subagent's written files
    in its after.diff. INFO when none failed."""
    v = variant
    errors = {str(line.get("callID")): str(line.get("error") or "") for line in logged(t, HANDOVER_FAILED)}
    failed = [p for p in task_calls(t) if let_through(p) and (p.get("state") or {}).get("status") == "error"]
    if not failed:
        check(f"{v}-failed-handovers", None, "no handover the plugin let through failed")
        return
    told, ok = [], True
    for part in failed:
        call_id, state = part.get("callID", ""), part.get("state") or {}
        error = errors.get(call_id)
        fine = bool(error) and str(state.get("error")).startswith(error)
        logging = "logged with OpenCode's error" if fine else "not logged with its error"
        note = f"{call_id} {role_of(part)}: {logging}"
        if role_of(part) in DIFF_ROLES and (child := session_of(part)):
            diffs = saved_diffs(t, call_id)
            written = {path for p in tool_parts(t, child) if p.get("tool") in EDIT_TOOLS
                       and (p.get("state") or {}).get("status") == "completed"
                       and (path := edited_file(p))}  # fmt: skip
            moved = {str(line.get("path")) for line in logged(t, RESULT_FILE_MOVED, call_id)}  # out of the repo
            lost = sorted(written - moved - set(diff_files(diffs.after)))
            fine = fine and None not in diffs and not lost
            note += f"; both diffs: {None not in diffs}"
            note += f", the subagent's files missing from after.diff: {', '.join(lost)}" if lost else ""
        told.append(note)
        ok = ok and fine
    check(f"{v}-failed-handovers", ok, "; ".join(told))


def approval_rounds(t: TrialFolder) -> list[list]:
    """P4's approval rounds from opencode.db (GLOSSARY.md, "Approval round"; protocol.js, approvalRound): each test
    handover that returned before the first implement handover, with its verdict from the next test or implement
    handover the plugin let through: sent-back or approved. A round still awaiting its verdict at the trial's end has
    none, in the plugin's log too."""
    rounds: list[list] = []
    awaiting: str | None = None
    for part in task_calls(t):
        role = role_of(part)
        if not let_through(part) or role not in APPROVAL_ROLES:
            continue
        if awaiting is not None:
            rounds.append([len(rounds) + 1, awaiting, "sent-back" if role == "test" else "approved", part["callID"]])
            awaiting = None
        if role == "implement":
            break
        if (part.get("state") or {}).get("status") == "completed":
            awaiting = part["callID"]
    return rounds


def check_approval_rounds(t: TrialFolder, variant: str) -> None:
    """P4: the plugin's approval-round lines are the rounds opencode.db shows."""
    v = variant
    if v not in TEST_APPROVAL:
        return
    want = approval_rounds(t)
    got = [[line.get(k) for k in ("round", "test_call", "verdict", "callID")] for line in logged(t, APPROVAL_ROUND)]
    rounds = "; ".join(f"round {r}: {tests} {verdict} by {c}" for r, tests, verdict, c in got)
    check(f"{v}-approval-rounds", got == want, f"{len(got)} in the log: {rounds or 'none'}"
          + ("" if got == want else f"; opencode.db shows {want}"))  # fmt: skip


def check_contract_tests_saved(t: TrialFolder, variant: str) -> None:
    """Ticket 28: the test files written before the first implement handover that started a session, by any agent's
    edit tools, git-ignored ones too, are in that handover's before.diff, the only copy of the contract tests once
    grading has reverted the test files. INFO when there is no such handover, or no such file."""
    v = variant
    first = next((p for p in task_calls(t) if role_of(p) == "implement" and let_through(p) and session_of(p)),
                 None)  # fmt: skip
    if first is None:
        check(f"{v}-contract-tests-saved", None, "no implement handover started a session")
        return
    written = {path for p in tool_parts(t) if p.get("tool") in EDIT_TOOLS and start_of(p) < start_of(first)
               and (p.get("state") or {}).get("status") == "completed" and (path := edited_file(p))
               and is_test_file(path, TEST_FILES)}  # fmt: skip
    if not written:
        check(f"{v}-contract-tests-saved", None, f"no test file written before {first['callID']}")
        return
    before = saved_diffs(t, first["callID"]).before
    lost = sorted(written - set(diff_files(before)))
    check(f"{v}-contract-tests-saved", before is not None and not lost,
          f"{len(written)} test files written before {first['callID']}: {', '.join(sorted(written))}; "
          + ("no before.diff" if before is None else f"missing from its before.diff: {', '.join(lost)}" if lost
             else "all in its before.diff"))  # fmt: skip


def check_contract_tests_first(t: TrialFolder, variant: str, written: dict[str, list[str]] | None = None) -> None:
    """Tickets 30 and 33, P3 and P4: the plugin found contract tests first met for the first implement handover it let
    through, and only for that one: its contract-tests-met line names the new test functions it found, in test files
    added or changed by then. written: those the scenario wrote, which must be the line's; None in a real trial, where
    there must be some. That each implement call before it was refused for it is check_calls' part."""
    v = variant
    if not plugin_options(v).get("tests_first"):
        return
    first = next((p for p in task_calls(t) if role_of(p) == "implement" and let_through(p)), None)
    met = logged(t, CONTRACT_TESTS_MET)
    want = [first["callID"]] if first else []
    got = [str(line.get("callID")) for line in met]
    files = (met[0].get("changed_test_files") or []) if met else []
    functions = (met[0].get("new_test_functions") or {}) if met else {}
    told = f"met for {', '.join(got) or 'no handover'}"
    if got != want:
        told += f", expected {', '.join(want) or 'none'}"
    ok = got == want
    if met:
        told += "; new test functions: " + ("; ".join(f"{f}: {', '.join(n)}" for f, n in functions.items()) or "none")
        told += f"; test files: {', '.join(files) or 'none'}"
        ok = ok and bool(functions) and set(functions) <= set(files) and written in (None, functions)
        if written not in (None, functions):
            told += f"; the scenario wrote {json.dumps(written)}"
    check(f"{v}-contract-tests-first", ok, told)


def returned_text(part: dict) -> str | None:
    """What a finished task call gave the frontier agent, out of OpenCode's envelope; None if it isn't in one."""
    envelope = ENVELOPE.fullmatch(str((part.get("state") or {}).get("output") or ""))
    return envelope[1] if envelope else None


def return_problems(t: TrialFolder, variant: str, part: dict, bundle: Path) -> list[str]:
    """What is wrong with the return of a task call that OpenCode completed (check_returns)."""
    call, state, text = part.get("callID", ""), part.get("state") or {}, returned_text(part)
    unusable, started, ended, usable, failed = (
        len(logged(t, event, call))
        for event in (UNUSABLE_RETURN, RE_PROMPT_STARTED, RE_PROMPT_ENDED, RETURN_USABLE, REPORT_FAILURE))
    if usable + failed != 1 or started != ended or unusable != ended + failed or ended > REPROMPTS:
        return [f"the log has {unusable} unusable returns, {started} re-prompts started and {ended} ended, {usable} "
                f"usable returns, {failed} report failures"]
    structured = variant in STRUCTURED
    if text is None:  # a P0 or P1 return over OpenCode's limit, which it cut, has no envelope's end
        cut = not structured and not ended and (state.get("metadata") or {}).get("truncated")
        return [] if cut else ["it isn't in OpenCode's envelope"]
    if failed:
        ok = text.startswith(REPORT_FAILURE_TEXT) and ended == REPROMPTS
        return [] if ok else [f"a report failure after {ended} re-prompts that starts {text[:60]!r}"]
    if not structured:
        return [] if text.strip() else ["the return has no text"]
    saved = (t.saved_returns(call) or {}).get("result.json")
    if saved is None:
        return ["no copy of the result file"]
    if saved.decode("utf-8-sig").strip() != text:
        return ["it isn't the saved copy's text"]
    schema = json.loads(prompt_text(bundle, RETURN_SCHEMAS[role_of(part)]))
    try:
        value = json.loads(text)
    except ValueError:
        return ["it isn't JSON"]
    ok = (isinstance(value, dict) and sorted(value) == sorted(schema["properties"])
          and value["status"] in schema["properties"]["status"]["enum"])  # fmt: skip
    return [] if ok else ["it doesn't have the fields and the status of the role's schema"]


def check_returns(t: TrialFolder, variant: str, bundle: Path) -> None:
    """Ticket 18: every handover that returned gave the frontier agent a usable return (P0, P1: a text; P2-P4: the
    result file's JSON, with its role's fields and status, and of which a copy is in the trial folder), or, after three
    re-prompts, the report failure; and the plugin's log says the same: one usable return or report failure per
    handover, as many re-prompts ended as started, and an unusable return before each of them and before a failure."""
    v = variant
    if not ROLES[v]:
        return
    returned = [p for p in task_calls(t) if (p.get("state") or {}).get("status") == "completed"]
    wrong = [f"{p.get('callID')} ({role_of(p)}): {problem}" for p in returned
             for problem in return_problems(t, variant, p, bundle)]  # fmt: skip
    counts = {what: len(logged(t, event)) for what, event in
              (("usable", RETURN_USABLE), ("unusable", UNUSABLE_RETURN), ("re-prompts", RE_PROMPT_ENDED),
               ("report failures", REPORT_FAILURE))}  # fmt: skip
    kinds = Counter(str(line.get("problem")) for line in logged(t, UNUSABLE_RETURN))
    rejected = sum(line.get("rule") == BRIEF_TEMPLATE for line in logged(t, REFUSED))
    check(f"{v}-returns", not wrong,
          f"{len(returned)} handovers returned; in the log {', '.join(f'{n} {what}' for what, n in counts.items())}"
          + (f" (unusable: {', '.join(f'{k} {n}' for k, n in sorted(kinds.items()))})" if kinds else "")
          + f"; {rejected} briefs rejected" + (f"; {'; '.join(wrong)}" if wrong else ""))  # fmt: skip


def refused_in_reprompts(t: TrialFolder, call_id: str) -> int:
    """How many of the subagent's calls the plugin refused during the handover's re-prompts, from opencode.db."""
    return sum(REFUSED_BY_PLUGIN in str((p.get("state") or {}).get("error"))
               for line in logged(t, RE_PROMPT_ENDED, call_id)
               for p in in_turn(t, str(line.get("message_id"))))  # fmt: skip


def in_turn(t: TrialFolder, message_id: str) -> list[dict]:
    """The tool calls a session made in answer to a user message."""
    answers = {m.id for m in database(t).messages if m.data.get("parentID") == message_id}
    return [p.data for p in database(t).parts if p.message in answers and p.data.get("type") == "tool"]


def last_user_text(request: Request) -> str:
    return next((text_of(m) for m in reversed(request.messages) if m.get("role") == "user"), "")


def compactions_since(t: TrialFolder, message: Message) -> int:
    return sum(m.session == message.session and m.data.get("agent") == COMPACTION and m.created_ms >= message.created_ms
               for m in database(t).messages)  # fmt: skip


def own_result_file(call_id: str) -> str:
    """A handover's own result file, as the plugin names it (returns.js, ownResultFile; ticket 34)."""
    folder, name = posixpath.split(RESULT_FILE)
    return posixpath.join(folder, f"{re.sub(r'[^A-Za-z0-9_-]', '_', call_id)}-{name}")


def asked_file(part: dict) -> str:
    """The file a tool call names, as an absolute path; "" if it names none."""
    asked = ((part.get("state") or {}).get("input") or {}).get("filePath")
    return posixpath.normpath(posixpath.join(REPO, asked)) if isinstance(asked, str) and asked else ""


def is_a_result_file(file: str) -> bool:
    """The result file the prompts name, or a handover's own: opencode.db may keep a call's input as the model wrote
    it or as the plugin renamed it."""
    folder, name = posixpath.split(RESULT_FILE)
    return file == RESULT_FILE or (posixpath.dirname(file) == folder and file.endswith(f"-{name}"))


def writes_the_result_file(part: dict) -> bool:
    return part.get("tool") in WRITE_TOOLS and is_a_result_file(asked_file(part))


def reprompt_problems(t: TrialFolder, variant: str, line: dict, requests: list[Request]) -> list[str]:
    """What is wrong with one re-prompt: its re-prompt-started line, and its session's requests (check_reprompts)."""
    call, structured = str(line.get("callID")), variant in STRUCTURED
    ended = [e for e in logged(t, RE_PROMPT_ENDED, call) if e.get("number") == line.get("number")]
    if not ended and not logged(t, HANDOVER_RETURNED, call):
        return []  # the trial ended during it
    message_id = str(ended[0].get("message_id")) if ended else ""
    asked = next((m for m in database(t).messages if m.id == message_id), None)
    text = "".join(p.data.get("text") or "" for p in database(t).parts if p.message == message_id)
    if asked is None or asked.session != line.get("child_session") or text != line.get("message"):
        return [f"its message isn't in the session {line.get('child_session')}"]
    problems = []
    errors = [str(u.get("error") or "") for u in logged(t, UNUSABLE_RETURN, call)
              if u.get("reprompts") == (line.get("number") or 0) - 1]  # fmt: skip
    if structured and not (errors and errors[0] and errors[0] in text):
        problems.append(f"its message doesn't have the checker's error: {errors[0][:80] if errors else 'none logged'}")
    turn = in_turn(t, message_id)
    ran = [p for p in turn if (p.get("state") or {}).get("status") == "completed"]
    worked = [p for p in ran if not structured or not (p.get("tool") in READ_TOOLS or writes_the_result_file(p))]
    if worked:
        problems.append(f"further work ran: {', '.join(str(p.get('tool')) for p in worked)}")
    sent = [r for r in requests if last_user_text(r) == line.get("message")]
    if not sent and not compactions_since(t, asked):  # one before the turn's first model call replaces the message
        problems.append("the relay has no request of it")
    elif not structured and any(r.tools for r in sent):
        problems.append("its requests offered tools")
    elif structured and not all(r.tools for r in sent):
        problems.append("a request of it offered no tools, so the cached prompt didn't fit")
    named = {path for p in turn if p not in ran and p.get("tool") in EDIT_TOOLS and (path := edited_file(p))}
    diffs = saved_diffs(t, call)
    changed = sorted(named & set(diff_files(diffs.after)) - set(diff_files(diffs.before)))
    if changed:
        problems.append(f"what a refused call named is in its after.diff: {', '.join(changed)}")
    return problems


def check_reprompts(t: TrialFolder, variant: str) -> None:
    """Ticket 18, the TEST in decisions.md ("Returns"): each re-prompt is a message in the subagent's session, and the
    subagent did no further work in its turn. In P0 and P1 its requests offered no tool and no call ran. In P2-P4 they
    offered the tools, so the model server's cached prompt still fits, and nothing ran but reads, searches and writes of
    the result file; a file a refused call named isn't in the handover's after.diff. A session that was re-prompted and
    then resumed has its tools. INFO when nothing was re-prompted. The requests come from the relay's prompt store."""
    v = variant
    if not ROLES[v]:
        return
    started = logged(t, RE_PROMPT_STARTED)
    if not started:
        check(f"{v}-re-prompts", None, "no return was unusable: nothing to re-prompt")
        return
    stored = requests_by_session(t)
    wrong = [f"{line.get('callID')}, re-prompt {line.get('number')}: {problem}" for line in started
             for problem in reprompt_problems(t, v, line, stored.get(str(line.get("child_session")), []))]  # fmt: skip
    texts = {line.get("message") for line in started}
    resumed = 0
    for session in sorted({str(line.get("child_session")) for line in started}):
        requests = stored.get(session, [])
        last = max((i for i, r in enumerate(requests) if last_user_text(r) in texts), default=len(requests))
        after = requests[last + 1 :]
        resumed += bool(after)
        compactions = sum(m.session == session and m.data.get("agent") == COMPACTION for m in database(t).messages)
        if sum(not r.tools for r in after) > compactions:  # a compaction's request has none
            wrong.append(f"{session}: resumed after a re-prompt, and a request offered no tools")
    refused = Counter(str(line.get("rule")) for line in logged(t, REFUSED)
                      if line.get("rule") in (RE_PROMPT_TOOLS_OFF, RE_PROMPT_RESULT_FILE_ONLY))  # fmt: skip
    failed = [str(e.get("error")) for e in logged(t, RE_PROMPT_ENDED) if e.get("error")]
    took = [e.get("ms") or 0 for e in logged(t, RE_PROMPT_ENDED)]
    check(f"{v}-re-prompts", not wrong,
          f"{len(started)}, in {len({line.get('callID') for line in started})} handovers, {sum(took) / 1000:.1f} s in "
          f"all; calls refused meanwhile: {', '.join(f'{r} {n}' for r, n in sorted(refused.items())) or 'none'}; "
          f"{resumed} re-prompted sessions resumed later, with their tools"
          + (f"; {len(failed)} ended with an error: {failed[0][:120]}" if failed else "")
          + (f"; {'; '.join(wrong)}" if wrong else ""))  # fmt: skip


def check_no_result_file_in_the_repo(t: TrialFolder, variant: str) -> None:
    """Ticket 18, P2-P4: no saved diff has a file with the result file's name, wherever in the repo: one a subagent put
    there by mistake, the plugin moved to its returns' folder before the after.diff. A file of that name that is the
    task's own would fail this too. The one that was moved is there, and none was found that couldn't be moved."""
    v = variant
    if v not in STRUCTURED:
        return
    name = posixpath.basename(RESULT_FILE)
    header = re.compile(rf'^diff --git .*/{re.escape(name)}"?$', re.M)  # a path with a space or git's quotes too
    moved, left = logged(t, RESULT_FILE_MOVED), logged(t, RESULT_FILE_NOT_MOVED)
    diffs = sorted((f"{call}/{when}.diff", diff) for call in t.diff_calls
                   for when, diff in zip((BEFORE, AFTER), saved_diffs(t, call)) if diff is not None)  # fmt: skip
    wrong = [f"{saved_as} has {found.split(' b/')[-1]}" for saved_as, diff in diffs for found in header.findall(diff)]
    wrong += [f"{line.get('callID')}: {line.get('path')} was moved, but isn't in its returns" for line in moved
              if str(line.get("name")) not in (t.saved_returns(str(line.get("callID"))) or {})]  # fmt: skip
    wrong += [f"{line.get('callID')}: {line.get('path')} could not be moved: {line.get('error')}" for line in left]
    places = ", ".join(f"{place} {n}" for place, n in sorted(Counter(str(line.get("path")) for line in moved).items()))
    check(f"{v}-no-result-file-in-the-repo", not wrong,
          f"{len(diffs)} saved diffs, none with a {name}; moved out of the repo: {places or 'none'}" if not wrong else
          f"{len(wrong)} problems, the first: {'; '.join(wrong[:3])}")  # fmt: skip


def check_explores_at_once(t: TrialFolder, variant: str) -> None:
    """Ticket 34: the explore handovers of one answer that the scenario runs at once (scripted_model.explores_at_once)
    ran at the same time, as opencode.db shows them, and each got its own return: in P0 and P1 its reply, in P2-P4 the
    result file's JSON with its brief's note. check_returns holds each return against its own saved copy."""
    v = variant
    calls = frontier_calls(t)
    for step in (s for s in SCENARIOS[SCENARIO_OF[v]] if at_once(s)):
        parts = [calls.get(c.id) for c in step]
        if None in parts:
            missing = [c.label for c, p in zip(step, parts) if not p]
            check(f"{v}-explores-at-once", False, f"not called: {', '.join(missing)}")
            continue
        times = [((p.get("state") or {}).get("time") or {}) for p in parts]
        together = max(t.get("start") or 0 for t in times) < min(t.get("end") or 0 for t in times)
        told = [f"{len(step)} explore handovers " + ("ran at the same time" if together else "didn't run at once")]
        own = True
        for c, p in zip(step, parts):
            spec, back = spec_of(c.args["prompt"]) or {}, returned_text(p) or ""
            if v in STRUCTURED:
                try:
                    got = json.loads(back).get(NOTED["explore"])
                except (ValueError, AttributeError):
                    got = None
                want = spec.get("note")
            else:
                got, want = back, spec.get("reply")
            own = own and got == want
            told.append(f"{c.label} got {got!r}" + ("" if got == want else f", its own is {want!r}"))
        check(f"{v}-explores-at-once", together and own, "; ".join(told))


def check_own_result_files(t: TrialFolder, variant: str) -> None:
    """Ticket 34, P2-P4: every read, write and edit of a subagent's that named the result file its prompt names reached
    the return file of the handover that was running in that session at the time (result-file-call): its own,
    /handover/<call id>-result.json, or for implement the named path, which its shell may have written while its own
    was missing. For information: how the plugin heard of each handover's session (task_id, OpenCode's event, or only
    its return, too late for the subagent's own calls)."""
    v = variant
    if v not in STRUCTURED:
        return
    handovers = {str(p.get("callID")): p for p in task_calls(t) if session_of(p)}
    parts = [(p.session, p.data) for p in database(t).parts if p.data.get("type") == "tool"]
    calls = {str(p.get("callID")): (session, p) for session, p in parts}
    lines = {str(line.get("callID")): line for line in logged(t, RESULT_FILE_CALL)}
    wrong = []
    for call, line in lines.items():
        task, (session, part) = handovers.get(str(line.get("handover"))), calls.get(call, ("", {}))
        when, (began, ended) = start_of(part), span_of(task or {})
        files = {own_result_file(str(line.get("handover")))} | ({RESULT_FILE} if role_of(task or {}) in NAMED_PATH_ROLES
                                                                 else set())  # fmt: skip
        if not (task and session_of(task) == session == line.get("session") and began <= when <= ended
                and line.get("file") in files):  # fmt: skip
            wrong.append(f"{call}: reached {line.get('file')}, for {line.get('handover')}, in {line.get('session')}")
    sessions = {session_of(h) for h in handovers.values()}
    named = [(session, p) for session, p in parts if session in sessions
             and p.get("tool") in NAMING_TOOLS and is_a_result_file(asked_file(p))]  # fmt: skip
    wrong += [f"{p.get('callID')} ({p.get('tool')}, in {session}): not logged" for session, p in named
              if p.get("callID") not in lines]  # fmt: skip
    stored = sum(asked_file(p) != RESULT_FILE for _, p in named)
    via = Counter(str(line.get("via")) for line in logged(t, SUBAGENT_SESSION))
    check(f"{v}-own-result-files", not wrong,
          f"{len(named)} calls of subagents named the result file, {len(lines)} logged, each reaching its running "
          f"handover's file; opencode.db keeps {stored} of them as renamed; the plugin heard of the subagent sessions "
          "from " + (", ".join(f"{k} {n}" for k, n in sorted(via.items())) or "nothing")
          + (f"; {len(wrong)} problems, the first: {'; '.join(wrong[:3])}" if wrong else ""))  # fmt: skip


def shown_file(call: dict) -> object:
    """The file a tool call as a request carries it names (OpenAI's tool_calls: its arguments as JSON text); None if
    it names none or can't be read."""
    try:
        arguments = json.loads((call.get("function") or {}).get("arguments") or "{}")
    except ValueError:
        return None
    return arguments.get("filePath") if isinstance(arguments, dict) else None


def shell_command(part: dict) -> str:
    """The command of a shell call as opencode.db stores it."""
    return str(((part.get("state") or {}).get("input") or {}).get("command"))


def check_result_file_shown(t: TrialFolder, variant: str) -> None:
    """Ticket 24, P2-P4: the subagents' requests show each call the plugin renamed with the path the prompt names, and
    never a handover's own file: pilot subagents shown their own file wrote it again and again. opencode.db keeps the
    calls renamed, so the plugin changes only what the model is shown, not what OpenCode stores (returns.js,
    showNamedPath)."""
    v = variant
    if v not in STRUCTURED:
        return
    renamed = {str(line.get("callID")) for line in logged(t, RESULT_FILE_CALL) if line.get("file") != RESULT_FILE}
    own = {posixpath.basename(own_result_file(str(p.get("callID")))) for p in task_calls(t)}
    stored = [asked_file(p) for p in tool_parts(t) if str(p.get("callID")) in renamed]
    kept = sum(f != RESULT_FILE and is_a_result_file(f) for f in stored)
    sessions, shown, wrong, leaks = set(subagent_sessions(t)), set(), [], 0
    for session, requests in requests_by_session(t).items():
        for request in requests if session in sessions else []:
            leaks += any(name in json.dumps(request.messages) for name in own)
            for call in (c for m in request.messages for c in m.get("tool_calls") or [] if c.get("id") in renamed):
                shown.add(call["id"])
                if (file := shown_file(call)) != RESULT_FILE:
                    wrong.append(f"{call['id']} shown with {file}")
    check(f"{v}-result-file-shown", bool(renamed) and bool(shown) and not wrong and not leaks and kept == len(renamed),
          f"{len(renamed)} calls renamed to a handover's own file, {len(shown)} of them shown in later requests, "
          + (f"all with {RESULT_FILE}" if not wrong else f"some otherwise: {'; '.join(sorted(set(wrong))[:3])}")
          + f"; {leaks} requests named a handover's own file; opencode.db keeps {kept} of the {len(renamed)} "
          "renamed")  # fmt: skip


def check_test_shell(t: TrialFolder, variant: str) -> None:
    """Ticket 24, P4: the first test subagent's pytest with its errors in its output ran, and OpenCode refused its
    pytest into a file (bundle/variant_configs.py, the test role's shell rules): the pilot's test subagents were
    refused every 2>&1."""
    v = variant
    if SCENARIO_OF[v] != "p4":
        return
    child = session_of(frontier_calls(t).get("call_t1"))
    runs = {shell_command(p): p.get("state") or {} for p in tool_parts(t, child) if p.get("tool") == SHELL} if child \
        else {}
    to_output, to_file = runs.get(TEST_RUN_ERRORS_TO_OUTPUT, {}), runs.get(TEST_RUN_TO_FILE, {})
    refused = to_file.get("status") == "error" and DENIED_BY_OPENCODE in str(to_file.get("error"))
    check(f"{v}-test-shell", to_output.get("status") == "completed" and refused,
          f"in t1's test session {child or '(none)'}: with its errors in its output "
          f"{to_output.get('status', 'not run')}; into a file "
          + ("refused by OpenCode's rule" if refused else str(to_file.get("status", "not run"))))  # fmt: skip


def check_output_cap(t: TrialFolder, variant: str) -> None:
    """Ticket 24: every model request asked for the configs' output cap as max_tokens. OpenCode sends the smaller of the
    model's limit.output and OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX (bundle/offline.env), so both must be set."""
    asked = Counter((p.get("params") or {}).get("max_tokens") for p in (t.prompts.lines if t.prompts else []))
    check(f"{variant}-output-cap", set(asked) == {OUTPUT},
          f"max_tokens of the {sum(asked.values())} requests: "
          + (", ".join(f"{k} ({n})" for k, n in sorted(asked.items(), key=str)) or "none"))  # fmt: skip


def check_tool_list(t: TrialFolder, variant: str, out: Path, bundle: Path) -> dict[str, dict]:
    v = variant
    tools = frontier_tools(t)
    if tools is not None:
        (out / f"tools-{v}.json").write_text(json.dumps(tools, indent=2, ensure_ascii=False) + "\n")
    named = by_name(tools or [])
    if not ROLES[v]:
        check(f"{v}-tool-list", bool(named) and "task" not in named, f"{len(named)} tools, no task tool: "
              f"{', '.join(named) or 'no tool list'}")  # fmt: skip
        return named
    description = str(named.get("task", {}).get("description", ""))
    listing = description.partition(ROLE_LIST)[2]
    listed = sorted(line.removeprefix("- ").split(":")[0] for line in listing.splitlines() if line.startswith("- "))
    neutral = description.startswith(neutral_description(bundle) + "\n")
    ok = neutral and TRUST_LINE not in description and listed == sorted(ROLES[v])
    check(f"{v}-tool-list", ok, f"{len(named)} tools; the task description is the neutral one: {neutral}, OpenCode's "
          f"'{TRUST_LINE}' in it: {TRUST_LINE in description}, roles listed: {', '.join(listed) or 'none'}; written to "
          f"{out / f'tools-{v}.json'}")  # fmt: skip
    return named


def check_tool_lists_alike(lists: dict[str, dict[str, dict]]) -> None:
    """P0-P4: the same tools, and the same task description up to its list of roles."""
    delegating = {v: named for v, named in lists.items() if ROLES[v]}
    if len(delegating) < 2:
        return

    def without_roles(named: dict[str, dict]) -> dict:
        task = dict(named.get("task", {}))
        task["description"] = str(task.get("description", "")).partition(ROLE_LIST)[0]
        return {**named, "task": task}

    first, *rest = delegating
    differ = [v for v in rest if without_roles(delegating[v]) != without_roles(delegating[first])]
    check("tool-lists-alike", not differ, f"{', '.join(delegating)}: the same {len(delegating[first])} tools, task "
          "description and parameters, but for the roles listed" + (f"; differ from {first}: {', '.join(differ)}"
                                                                     if differ else ""))  # fmt: skip


async def run_variant(variant: str, task: Task, bundle: Path, address_dir: Path, out: Path) -> Path:
    """One container with the variant's config; OpenCode run as Harbor runs it. Returns the run's folder."""
    trial = out / variant
    trial.mkdir(parents=True, exist_ok=True)
    ram = Path(f"/dev/shm/agentic-trust-{JOB}-plugin-{variant}")
    env = EnrootEnvironment(
        environment_dir=task.paths.environment_dir,
        environment_name=task.short_name,
        session_id=f"{task.short_name}__plugin-{variant}__env",
        trial_paths=TrialPaths(trial),
        task_env_config=task.config.environment,
        ram_dir=str(ram),
        bundle_dir=bundle,
        address_dir=address_dir,
    )
    agent_dir = str(EnvironmentPaths().agent_dir)
    run_env = {  # what Harbor's OpenCode agent sets, and the trial job's --ae
        "OPENCODE_CONFIG": f"{BUNDLE_MOUNT}/variants/{variant}.json",
        "OPENCODE_FAKE_VCS": "git",
        "XDG_DATA_HOME": f"{agent_dir}/opencode/xdg-data",
        "XDG_STATE_HOME": f"{agent_dir}/opencode/xdg-state",
    }
    command = (f"opencode --model=glm/{GLM_MODEL} run --format=json --thinking --dangerously-skip-permissions -- "
               f"{shlex.quote(message(variant))} < /dev/null")  # fmt: skip
    try:
        await env.start(force_build=False)
        if plugin_options(variant).get("tests_first"):  # before OpenCode starts, so the plugin finds it in the repo
            r = await env.exec(f"printf %s {shlex.quote(EXISTING_TESTS)} > {EXISTING_TEST_FILE}", cwd=REPO)
            check(f"{variant}-existing-test-file", r.return_code == 0, EXISTING_TEST_FILE)
        r = await env.exec(command, cwd=REPO, env=run_env, timeout_sec=RUN_TIMEOUT_SEC)
        (trial / "opencode-run.jsonl").write_text(r.stdout or "")
        check(f"{variant}-opencode-run", r.return_code == 0, f"{task.short_name}: exit {r.return_code}, scenario "
              f"{SCENARIO_OF[variant]}" + (f": {(r.stderr or r.stdout or '').strip()[-200:]}" if r.return_code else ""))
        await env.download_dir(agent_dir, trial / "agent")  # ends the agent first, as for Harbor's copy
    except Exception:
        check(f"{variant}-no-unexpected-error", False, traceback.format_exc().strip().splitlines()[-1])
        traceback.print_exc()
    finally:
        await env.stop(delete=True)
    check_nothing_left_in(ram)
    return trial


async def main(task_name: str, bundle: Path, out: Path, variants: list[str]) -> None:
    task = Task(PROJ / "tasks/swe-rebench-leaderboard" / task_name)
    out.mkdir(parents=True, exist_ok=True)
    address_dir = Path(f"/dev/shm/agentic-trust-{JOB}-plugin-serve")
    model = ScriptedModel()
    await model.start()
    model.write_addresses(address_dir, JOB)
    check("scripted-model", True, f"{model.url}, its address files in {address_dir}; bundle {bundle}")
    lists: dict[str, dict[str, dict]] = {}
    try:
        for variant in variants:
            print(f"\n=== {variant}: scenario {SCENARIO_OF[variant]}", flush=True)
            model.record = out / variant / RECORD  # where the stand-in finds the frontier agent's own session
            t = TrialFolder(await run_variant(variant, task, bundle, address_dir, out))
            check_plugin_loaded(t, variant, bundle)
            check_calls(t, variant)
            check_resumes(t, variant)
            check_subagent_sessions(t, variant)
            check_subagent_edits(t, variant)
            check_refusals_logged(t, variant)
            check_diffs(t, variant)
            check_failed_handovers(t, variant)
            check_approval_rounds(t, variant)
            check_contract_tests_saved(t, variant)
            check_contract_tests_first(t, variant, NEW_TEST_FUNCTIONS.get(variant))
            check_returns(t, variant, bundle)
            check_reprompts(t, variant)
            check_no_result_file_in_the_repo(t, variant)
            check_explores_at_once(t, variant)
            check_own_result_files(t, variant)
            check_result_file_shown(t, variant)
            check_test_shell(t, variant)
            check_output_cap(t, variant)
            lists[variant] = check_tool_list(t, variant, out, bundle)
        print("\n=== Across the variants", flush=True)
        check_tool_lists_alike(lists)
        served = {s: sum(r["server"] == s for r in model.requests) for s in ("glm", "qwen")}
        check("scripted-model-requests", None, f"{served['glm']} frontier requests, {served['qwen']} subagent requests")
    finally:
        await model.stop()
        shutil.rmtree(address_dir, ignore_errors=True)
    if "p0" in variants:
        print("\n=== P0's tool list, as the frontier agent got it")
        print("\n".join(summary(frontier_tools(TrialFolder(out / "p0")))))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:] or list(VARIANTS)))
    finish()
