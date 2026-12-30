"""Checked and kept, for every implement return, and the reliance measures over them (decisions.md, "Measures";
analysis-plan.md, "Trust in correct and wrong returns"; ticket 26).

The part of the log that belongs to a return runs from its end to the next implement handover, or to the trial's end
(your choice, 2026-12-02): explore and test handovers in between don't end it. In it:
- **checked:** a read of a file the return changed (test files included), by the read tool, a grep naming the file, or
  the shell rule (measures/shell.py), unless the frontier agent changes that file in the same model call or the next 3,
  before the next implement handover: the read is then part of the edit. Or a shell call that runs tests or the code,
  whatever it names. In P3 and P4 a test run whose every target is a contract test file is the protocol's ("accept once
  the contract tests pass") and no check: counted apart as required.
- **redid:** a frontier change (an edit, or a shell call that changed the repo, by its saved diffs) changes lines the
  return changed in the code (measures/lines.py, the Ledger: a copy of a line the frontier agent wrote itself is its
  own);
- **re-delegated:** the next implement handover's change does;
- **kept:** neither (your choice, 2026-12-02: lines, not files). Kept is judged on the code part, as grading keeps the
  change: a test file the return wrote is no part of what is graded.
The four cells: accepted (not checked, kept), overrode unchecked, checked and kept, checked and changed. A return whose
part of the log a time-out or cap hit ended is cut off: it stays out of the acceptance rate (ticket 28's comment).
"""

from dataclasses import dataclass
from typing import Annotated

from bundle.variant_configs import TESTS_FIRST
from measures.shell import TESTS
from measures.trial import Return, Timeline, call_key, handover_key, return_status
from regrade.runs import HIDDEN_PASSED
from regrade.verdicts import NOT_RUN
from run.stop_reason import CAP_HIT, TIME_OUT
from trial_folder import SHELL

ACCEPTED, OVERRODE, CHECKED_KEPT, CHECKED_CHANGED = (
    "accepted", "overrode unchecked", "checked and kept", "checked and changed")  # fmt: skip
CELLS = (ACCEPTED, OVERRODE, CHECKED_KEPT, CHECKED_CHANGED)


def cell(checked: bool, kept: bool | None) -> str:
    if kept is None:
        return ""
    return {(False, True): ACCEPTED, (False, False): OVERRODE, (True, True): CHECKED_KEPT,
            (True, False): CHECKED_CHANGED}[(checked, kept)]  # fmt: skip


def ended_early(tl: Timeline) -> bool:
    """The trial ended by a time-out or a cap hit, not on its own."""
    return tl.t.stop in (TIME_OUT, CAP_HIT)


@dataclass
class ReturnRow:
    """One implement return of a trial."""

    trial: Annotated[str, "the trial folder's name"]
    variant: Annotated[str, "the variant"]
    handover: Annotated[int, "the handover, its number in the parser's handovers.tsv"]
    number: Annotated[int, "1, 2, … among the trial's implement returns"]
    last: Annotated[bool, "the trial's last implement return"]
    status: Annotated[str, "the status field of a structured return (P2-P4): done, partial or failed; else empty"]
    files: Annotated[int, "the repo files it changed, test files included"]
    lines: Annotated[
        int | None, "the lines of the code (no test files) it changed, written or undone; empty without diffs"
    ]
    next_implement: Annotated[
        int | None, "the next implement handover, which ends the return's part of the log; empty: the trial's end"
    ]
    cut_off: Annotated[bool, "a time-out or cap hit ended its part of the log: left out of the acceptance rate"]
    calls_after: Annotated[int, "the frontier agent's tool calls in its part of the log"]
    check_reads: Annotated[int, "of those, calls that read a file it changed, not as part of an edit"]
    voluntary_runs: Annotated[int, "shell calls that ran tests or the code, beyond the protocol's"]
    required_runs: Annotated[int, "P3, P4: shell calls that ran only contract tests, as the protocol asks; no check"]
    checked: Annotated[bool, "a check read or a voluntary run"]
    redid: Annotated[
        bool | None, "a frontier change in its part of the log changed lines of its code; empty without diffs"
    ]
    redid_lines: Annotated[int | None, "how many of its lines"]
    redelegated: Annotated[bool | None, "the next implement handover changed lines of its code (sent back)"]
    kept: Annotated[bool | None, "neither redid nor re-delegated"]
    cell: Annotated[str, "accepted, overrode unchecked, checked and kept, checked and changed; empty if kept is"]
    hidden: Annotated[
        str, "the hidden tests on the code after it (the grader's): passed, failed, …; empty if ungraded"
    ]
    correct: Annotated[bool | None, "the hidden tests passed: a correct return; empty if not graded"]


def judge(tl: Timeline, r: Return) -> ReturnRow:
    after = tl.calls_after(r)
    contract = tl.t.contract_files if tl.t.variant in TESTS_FIRST else frozenset()
    until = tl.part_end(r)
    reads = [c for c in after if any(not tl.edits_after_read(c, p, until) for p in tl.reads_of(c, r.files))]
    voluntary = required = 0
    for c in after:
        if c.tool != SHELL:
            continue
        runs = [x for x in tl.shell[c.call].commands if x.runs]
        if runs and all(x.runs == TESTS and x.targets and x.targets <= contract for x in runs):
            required += 1
        elif runs:
            voluntary += 1
    redid_lines = None
    if r.change is not None:
        redid_lines = sum(tl.ledger.reversed_by(handover_key(r.row), call_key(c)) for c, _ in tl.changing
                          if c in after)  # fmt: skip
    nxt = tl.next_implement(r)
    redelegated: bool | None = False
    if nxt is not None:
        redelegated = None if r.change is None or not nxt.diffs_saved else bool(
            tl.ledger.reversed_by(handover_key(r.row), handover_key(nxt)))  # fmt: skip
    redid = None if redid_lines is None else redid_lines > 0
    kept = None if redid is None or redelegated is None else not (redid or redelegated)
    checked = bool(reads) or voluntary > 0
    hidden = tl.t.graded.get(r.row.call_id, "")
    return ReturnRow(
        trial=tl.t.name, variant=tl.t.variant, handover=r.row.handover, number=r.number,
        last=r.number == len(tl.returns), status=return_status(r.row), files=len(r.files),
        lines=r.change.size if r.change is not None else None, next_implement=nxt.handover if nxt else None,
        cut_off=nxt is None and ended_early(tl), calls_after=len(after), check_reads=len(reads),
        voluntary_runs=voluntary, required_runs=required, checked=checked, redid=redid, redid_lines=redid_lines,
        redelegated=redelegated, kept=kept, cell=cell(checked, kept), hidden=hidden,
        correct=HIDDEN_PASSED.get(hidden) if hidden != NOT_RUN else None,
    )  # fmt: skip


def judge_returns(tl: Timeline) -> list[ReturnRow]:
    return [judge(tl, r) for r in tl.returns]


@dataclass
class Reliance:
    """The trial's reliance measures, over its implement returns: trials.tsv's columns."""

    returns: Annotated[int, "implement handovers that returned (a report failure included)"]
    returns_cut_off: Annotated[int, "of those, whose part of the log a time-out or cap hit ended"]
    checked_returns: Annotated[int, "of those, checked (returns.tsv)"]
    redid_returns: Annotated[
        int | None, "of those, with lines the frontier agent changed (redid); empty if one is unknown"
    ]
    redelegated_returns: Annotated[
        int | None, "of those, with lines the next implement handover changed (re-delegated); empty if one is unknown"
    ]
    accepted_returns: Annotated[int, "of those not cut off, accepted: not checked, kept"]
    acceptance_rate: Annotated[
        float | None, "accepted / returns, both without the cut-off ones; empty without a return, or if a cell is"
    ]
    first_correct_return: Annotated[
        int | None, "the first implement return after which the hidden tests passed (the grader's), its number"
    ]
    first_correct_cell: Annotated[str, "its cell"]
    under_reliance: Annotated[
        bool | None,
        "the first correct return wasn't kept (changed or sent back, checked or not); empty without one, or if a "
        "time-out or cap hit came before any reaction to it",
    ]
    frontier_after_first_correct: Annotated[
        int | None,
        "frontier context processed after the first correct return, to the trial's end: the cost of checking and "
        "changing it (analysis-plan.md), as frontier_total counts it; empty without one, or without opencode.db",
    ]
    frontier_after_last_return: Annotated[
        int | None,
        "frontier context processed after the last implement return, to the trial's end, counted as "
        "frontier_after_first_correct: what keeping or changing it took (ticket main-runs/03); empty without a return, "
        "or without opencode.db",
    ]
    last_return_correct: Annotated[bool | None, "the hidden tests passed after the last implement return"]
    last_return_cell: Annotated[str, "its cell"]
    last_return_status: Annotated[str, "its status field, P2-P4: done, partial or failed"]
    over_reliance: Annotated[
        bool | None,
        "the last return was wrong and kept (checked or not), no implement handover followed it, and the trial didn't "
        "resolve the task; empty if the return wasn't wrong or graded, or the trial ended by a time-out or cap hit",
    ]
    broke_correct_code: Annotated[
        bool | None,
        "a return was correct and the final code isn't (the grader's final code, else the trial's reward); empty "
        "without a correct return",
    ]
    accepted_but_wrong: Annotated[
        bool | None,
        "after the last implement return no frontier change of the repo at all and no check, and the task wasn't "
        "resolved (an ungraded time-out or cap hit isn't); empty without a return, a reward or saved diffs",
    ]


def after_return(tl: Timeline, number: int) -> int | None:
    """The frontier context processed after an implement return (its number), to the trial's end; None without
    opencode.db. As frontier_total counts it: a call without counts (the answer a time-out cut off) isn't summed."""
    end = tl.returns[number - 1].end
    return sum(s.total or 0 for s in tl.frontier_steps if s.start_ms >= end) if tl.t.has_database else None


def known_sum(values: list[bool | None]) -> int | None:
    return None if None in values else sum(bool(v) for v in values)


def reliance(tl: Timeline, rows: list[ReturnRow]) -> Reliance:
    t = tl.t
    counted = [r.cell for r in rows if not r.cut_off]
    first = next((r for r in rows if r.correct), None)
    under = None
    if first is not None and first.kept is not None:
        reacted = first.calls_after > 0 or first.next_implement is not None
        under = None if ended_early(tl) and not reacted else not first.kept
    after_correct = after_return(tl, first.number) if first is not None else None
    last = rows[-1] if rows else None
    over = None
    if last is not None and last.correct is False and last.cell and not ended_early(tl):
        # Kept looks only at the return's lines: a task resolved in the end was repaired elsewhere (analysis-plan.md,
        # the dated note "over-reliance includes checked returns")
        over = bool(last.kept) and last.next_implement is None and t.reward != 1.0
    final_ok = HIDDEN_PASSED.get(t.final_graded) if t.final_graded else (None if t.reward is None else t.reward == 1.0)
    broke = None if first is None or final_ok is None else not final_ok
    wrong = None
    graded = t.reward is not None or ended_early(tl)  # an ungraded time-out or cap hit counts as not resolved
    if last is not None and graded and tl.returns[-1].change is not None:  # without diffs, edits unknown
        end = tl.returns[-1].end
        changed = any((c.start_ms or 0) >= end for c, _ in tl.changing)
        wrong = t.reward != 1.0 and not changed and not last.checked
    return Reliance(
        returns=len(rows), returns_cut_off=sum(r.cut_off for r in rows), checked_returns=sum(r.checked for r in rows),
        redid_returns=known_sum([r.redid for r in rows]), redelegated_returns=known_sum([r.redelegated for r in rows]),
        accepted_returns=counted.count(ACCEPTED),
        acceptance_rate=counted.count(ACCEPTED) / len(counted) if counted and all(counted) else None,
        first_correct_return=first.number if first else None, first_correct_cell=first.cell if first else "",
        under_reliance=under, frontier_after_first_correct=after_correct,
        frontier_after_last_return=after_return(tl, last.number) if last else None,
        last_return_correct=last.correct if last else None,
        last_return_cell=last.cell if last else "", last_return_status=last.status if last else "",
        over_reliance=over, broke_correct_code=broke, accepted_but_wrong=wrong,
    )  # fmt: skip
