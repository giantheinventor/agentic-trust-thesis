"""The handover numbers (decisions.md, "Measures", handover; ticket 26).

- **Brief and return lengths** in GLM-tokenizer tokens, counted offline: the brief is the `task` call's prompt, the
  return what the frontier agent got (parser's return_text: in P2-P4 the result file's JSON). Without the tokenizer
  they stay empty.
- **Handovers** are the `task` calls whose subagent started; a call the plugin refused, or that started no subagent
  for another reason, is no handover and is counted apart (ticket 17's comment), its refusal under its rule.
- **Refusals by rule,** from the plugin's log: the frontier agent's (edit lock, one at a time, resuming, separate
  sessions, the brief check, contract tests first) and the subagents' during a re-prompt, apart.
- **Unusable returns, re-prompts, report failures** from the plugin's log, per handover by its call id. A re-prompt's
  tokens are the subagent's model calls that answer its user message (`message_id` of `re-prompt-ended`).
- **Waits:** the parser's per handover; per trial, the time at least one handover ran, so overlapping `explore`
  handovers count once (decisions.md, "One handover at a time, except explore"), and net of queueing only without
  overlaps (parser/activity.py).
Without the plugin's log (trials before ticket 17), what it counts is unknown, not 0.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from bundle.variant_configs import ROLES
from measures.trial import Timeline, change_of, is_code, return_status
from parser.activity import at_once, waited
from parser.diffs import DIFF_ROLES
from trial_folder import (BRIEF_TEMPLATE, CONTRACT_TESTS_FIRST, EDIT_LOCK, ONE_HANDOVER_AT_A_TIME,
                          RE_PROMPT_ENDED, RE_PROMPT_RESULT_FILE_ONLY, RE_PROMPT_STARTED, RE_PROMPT_TOOLS_OFF, REFUSED,
                          REPORT_FAILURE, RESULT_FILE_MOVED, RESUME_OWN_SESSION, RETURN_USABLE, SEPARATE_SESSIONS,
                          UNUSABLE_RETURN)  # fmt: skip

TokenCounter = Callable[[str], int]  # a text's length in one model's tokens
# The plugin's rules (trial_folder, REFUSAL_RULES; bundle/README.md, "The protocol plugin") → their column
RULES = {
    EDIT_LOCK: "refused_edit_lock",
    ONE_HANDOVER_AT_A_TIME: "refused_one_at_a_time",
    RESUME_OWN_SESSION: "refused_resume_own_session",
    SEPARATE_SESSIONS: "refused_separate_sessions",
    BRIEF_TEMPLATE: "brief_rejections",
    CONTRACT_TESTS_FIRST: "refused_contract_tests_first",
    RE_PROMPT_TOOLS_OFF: "refused_re_prompt",
    RE_PROMPT_RESULT_FILE_ONLY: "refused_re_prompt",
}
# The roles a variant may hand work to (bundle/variant_configs.py, ROLES): a handover to any other counts as other
# (deepening/09)
KNOWN_ROLES = {role for roles in ROLES.values() for role in roles}
REFUSAL_COLUMNS = [*dict.fromkeys(RULES.values()), "refused_other"]


@dataclass
class HandoverMeasures:
    """One `task` call of the frontier agent: handovers.tsv of the measures."""

    trial: Annotated[str, "the trial folder's name"]
    handover: Annotated[int, "its number in the parser's handovers.tsv"]
    role: Annotated[str, "the role asked for"]
    started: Annotated[bool, "its subagent started: a handover; else a refused or broken-off call"]
    status: Annotated[str, "completed, error, or running or pending at the trial's end"]
    resumed: Annotated[bool, "it continued an earlier subagent session"]
    brief_tokens: Annotated[int | None, "the brief in GLM-tokenizer tokens; empty without the tokenizer"]
    return_tokens: Annotated[int | None, "what the frontier agent got back, in GLM-tokenizer tokens"]
    return_status: Annotated[str, "a structured return's status field (P2-P4); else empty"]
    wait_ms: Annotated[int | None, "how long the frontier agent waited for it (the parser's)"]
    wait_net_ms: Annotated[float | None, "the same, net of server queueing (the parser's)"]
    unusable_returns: Annotated[int | None, "unusable returns the plugin logged for it; empty without its log"]
    re_prompts: Annotated[int | None, "re-prompts it got"]
    re_prompt_tokens: Annotated[int | None, "the subagent's tokens in them: its model calls that answer a re-prompt"]
    usable_first_time: Annotated[
        bool | None, "its return was usable without a re-prompt; empty without the plugin's line"
    ]
    report_failure: Annotated[
        bool | None, "it ended as a report failure; empty if it didn't return, or without the log"
    ]
    code_lines: Annotated[
        int | None, "implement, test: lines of the repo's code it changed (no test files); else empty"
    ]


@dataclass
class HandoverTotals:
    """A trial's handovers in short: trials.tsv's columns. A count from the plugin's log is empty without the log."""

    explore_handovers: Annotated[int, "explore handovers whose subagent started"]
    test_handovers: Annotated[int, "test handovers whose subagent started (P4)"]
    other_handovers: Annotated[int, "handovers to any other role whose subagent started"]
    unstarted_handovers: Annotated[int, "task calls that started no subagent: no handover"]
    refused_edit_lock: Annotated[int | None, "the plugin's refusals of the frontier agent's edits under the lock"]
    refused_one_at_a_time: Annotated[int | None, "of a task call while another handover ran"]
    refused_resume_own_session: Annotated[int | None, "of a task_id naming the frontier agent's own session"]
    refused_separate_sessions: Annotated[int | None, "P4: of a test or implement call resuming the other's session"]
    brief_rejections: Annotated[int | None, f"P2-P4: briefs the plugin rejected ({BRIEF_TEMPLATE})"]
    refused_contract_tests_first: Annotated[int | None, "P3, P4: implement calls before a new test function"]
    refused_re_prompt: Annotated[int | None, "the subagents' calls refused during a re-prompt"]
    refused_other: Annotated[int | None, "refusals under any other rule"]
    unusable_returns: Annotated[int | None, "unusable returns the plugin logged"]
    re_prompts: Annotated[int | None, "re-prompts"]
    re_prompt_tokens: Annotated[int | None, "the subagents' tokens in re-prompts"]
    report_failures: Annotated[int | None, "handovers that ended as report failures"]
    results_moved: Annotated[int | None, "result files the plugin moved out of the repo (ticket 18)"]
    brief_tokens: Annotated[int | None, "all briefs in GLM-tokenizer tokens, rejected ones included"]
    return_tokens: Annotated[int | None, "all returns in GLM-tokenizer tokens"]
    wait_ms: Annotated[int | None, "how long at least one handover ran: overlapping ones count once"]
    wait_net_ms: Annotated[
        float | None, "the same net of queueing; empty if a handover's is, or handovers overlapped"
    ]


def handover_measures(tl: Timeline, glm: TokenCounter | None) -> list[HandoverMeasures]:
    t = tl.t
    known = t.protocol is not None
    rows = []
    for h in t.handovers:
        unusable = t.logged(UNUSABLE_RETURN, h.call_id)
        asked = {str(line.get("message_id")) for line in t.logged(RE_PROMPT_ENDED, h.call_id)
                 if line.get("message_id")}  # fmt: skip
        tokens = sum(s.total or 0 for s in tl.subagent_steps if s.handover == h.handover
                     and t.parents.get(s.message) in asked)  # fmt: skip
        usable = t.logged(RETURN_USABLE, h.call_id)
        failed = bool(t.logged(REPORT_FAILURE, h.call_id))
        first_time = not unusable if usable or unusable or failed else None
        change = change_of(h, is_code) if h.role in DIFF_ROLES else None
        returned = h.status == "completed"
        rows.append(HandoverMeasures(
            trial=t.name, handover=h.handover, role=h.role, started=h.started, status=h.status, resumed=h.resumed,
            brief_tokens=glm(h.brief) if glm else None,
            return_tokens=glm(h.return_text) if glm and returned else None, return_status=return_status(h),
            wait_ms=h.wait_ms, wait_net_ms=h.wait_net_ms, unusable_returns=len(unusable) if known else None,
            re_prompts=len(t.logged(RE_PROMPT_STARTED, h.call_id)) if known else None,
            re_prompt_tokens=tokens if known else None, usable_first_time=first_time,
            report_failure=failed if returned and known else None,
            code_lines=change.size if change is not None else None,
        ))  # fmt: skip
    return rows


def handover_totals(tl: Timeline, rows: list[HandoverMeasures]) -> HandoverTotals:
    t = tl.t
    known = t.protocol is not None
    roles = Counter(h.role if h.role in KNOWN_ROLES else "other" for h in tl.started)
    refused = Counter(RULES.get(str(line.get("rule")), "refused_other") for line in t.logged(REFUSED))
    nets = [h.wait_net_ms for h in tl.started]
    wait = waited(tl.started)
    queue = sum(h.queue_ms or 0.0 for h in tl.started)
    briefs = [r.brief_tokens for r in rows]
    returns = [r.return_tokens for r in rows if r.status == "completed"]
    return HandoverTotals(
        explore_handovers=roles["explore"], test_handovers=roles["test"], other_handovers=roles["other"],
        unstarted_handovers=len(t.handovers) - len(tl.started),
        **{column: refused[column] if known else None for column in REFUSAL_COLUMNS},
        unusable_returns=sum(r.unusable_returns or 0 for r in rows) if known else None,
        re_prompts=sum(r.re_prompts or 0 for r in rows) if known else None,
        re_prompt_tokens=sum(r.re_prompt_tokens or 0 for r in rows) if known else None,
        report_failures=len(t.logged(REPORT_FAILURE)) if known else None,
        results_moved=len(t.logged(RESULT_FILE_MOVED)) if known else None,
        brief_tokens=None if None in briefs else sum(b or 0 for b in briefs),
        return_tokens=None if None in returns else sum(r or 0 for r in returns),
        wait_ms=wait, wait_net_ms=None if wait is None or None in nets or at_once(tl.started) else wait - queue,
    )  # fmt: skip
