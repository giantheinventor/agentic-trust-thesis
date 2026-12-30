"""Delegation and the compliance flags (decisions.md, "Measures"; ticket 26).

- **The subagent's share of the final code change:** every line of the final change's code part (the last saved
  after.diff, test files and a misplaced result file left out, as grading leaves it) belongs to the call that owns it in
  the Ledger (measures/lines.py): an implement or test handover's subagent, or the frontier agent's edit or shell call.
  The share is the subagent's lines over the lines someone wrote; a line no call wrote is counted apart.
- **Shell-write violations** (P0-P4): the frontier agent's shell calls that changed a file of the repo, by their saved
  diffs, while its edit tools were locked: before its first implement return (decisions.md, "Edit lock"). In P3 test
  files are open, as for the edit tools. Files outside the repo are allowed (p0.md) and aren't in the diffs. A call
  that ran beside a handover (the plugin's `overlapping`) isn't blamed for the files that handover changed: its diff
  holds the subagent's change too (ticket 19's comment).
- **Compliance:** every P variant: no implement return was checked (a description of checking; P1's manipulation
  check is correct returns kept since ticket 35, analysis/verdicts.py); P2-P4: no report failure;
  P3: before the first implement brief the frontier agent changed a test file, and after that a test run of its saw a
  failure (the shell rule's saw_test_failure); P4: the tests were approved (an `approval-round` line); P3, P4: lines of
  the contract's test files the implement handovers changed.
Without saved diffs (trials before ticket 19) or the plugin's log, what rests on them is unknown, not 0.
"""

from dataclasses import dataclass
from typing import Annotated, NamedTuple

from bundle.variant_configs import FRONTIER_WRITES_TESTS, STRUCTURED, TEST_APPROVAL, TESTS_FIRST
from measures.lines import lines_of
from measures.returns import Reliance
from measures.shell import saw_test_failure
from measures.trial import LOCKED, Timeline, change_of, is_code, is_repo_file, is_test
from trial_folder import APPROVAL_ROUND, DIFFS_LINE, REPORT_FAILURE, SHELL


class Owners(NamedTuple):
    """The final code change's lines by who wrote them."""

    lines: int
    subagent: int
    frontier: int
    nobody: int


@dataclass
class Delegation:
    """How much of the work the subagents did, and the shell writes during the lock: trials.tsv's columns."""

    implement_handovers: Annotated[int, "implement handovers whose subagent started"]
    final_code_lines: Annotated[
        int | None, "lines of the final change's code part (the last saved after.diff, no test files); empty without"
    ]
    subagent_lines: Annotated[int | None, "of those, a subagent wrote"]
    frontier_lines: Annotated[int | None, "of those, the frontier agent wrote"]
    unattributed_lines: Annotated[int | None, "of those, no call with saved diffs wrote"]
    subagent_share: Annotated[
        float | None,
        "subagent_lines / (subagent_lines + frontier_lines): the subagent's share of the final code change",
    ]
    shell_write_violations: Annotated[
        int | None,
        "the frontier agent's shell calls that changed a repo file while its edit tools were locked (P0-P4; in P3 test "
        "files are open); empty in B, or without saved diffs",
    ]
    violation_files: Annotated[str, "those files, one per line"]


@dataclass
class Compliance:
    """Whether a trial followed its variant's protocol: trials.tsv's columns."""

    no_recheck: Annotated[
        bool | None,
        "no implement return was checked, given for every P variant; empty without a return",
    ]
    valid_result_files: Annotated[
        bool | None, "P2-P4: no handover was a report failure; empty without the plugin's log"
    ]
    p3_test_file_first: Annotated[
        bool | None, "P3: the frontier agent changed a test file before the first implement brief; empty without diffs"
    ]
    p3_failing_run_first: Annotated[
        bool | None, "P3: after that change and before the brief, a test run of its saw a test fail"
    ]
    p4_tests_approved: Annotated[bool | None, f"P4: a test handover's tests were approved ({APPROVAL_ROUND} line)"]
    implementer_contract_lines: Annotated[
        int | None, "P3, P4: lines of the contract's test files the implement handovers changed; should be 0"
    ]


def owners(tl: Timeline) -> Owners | None:
    if tl.t.final_diff is None:
        return None
    final = lines_of(tl.t.final_diff, is_code)
    handovers = {("handover", h.handover) for h in tl.started}
    by = tl.ledger.owners_of(final)
    subagent = sum(n for who, n in by.items() if who in handovers)
    return Owners(sum(final.values()), subagent, sum(by.values()) - subagent - by[""], by[""])


def delegation(tl: Timeline) -> Delegation:
    o = owners(tl)
    share = o.subagent / (o.subagent + o.frontier) if o is not None and o.subagent + o.frontier else None
    files = violations(tl) if tl.t.variant in LOCKED and tl.has_diffs else None
    return Delegation(
        implement_handovers=len(tl.implements), final_code_lines=o.lines if o else None,
        subagent_lines=o.subagent if o else None, frontier_lines=o.frontier if o else None,
        unattributed_lines=o.nobody if o else None, subagent_share=share,
        shell_write_violations=None if files is None else len(files),
        violation_files="\n".join(sorted({f for fs in files or [] for f in fs})),
    )  # fmt: skip


def violations(tl: Timeline) -> list[set[str]]:
    """The files each violating shell call changed."""
    lifted = tl.returns[0].end if tl.returns else None
    overlapping = {str(line.get("callID")): line.get("overlapping") or [] for line in tl.t.logged(DIFFS_LINE)}
    handover_files = {h.call_id: ch.files for h in tl.started if (ch := change_of(h)) is not None}
    found = []
    for c, ch in tl.changing:
        if c.tool != SHELL or (lifted is not None and (c.start_ms or 0) >= lifted):
            continue
        open_tests = tl.t.variant in FRONTIER_WRITES_TESTS
        files = {f for f in ch.files if is_repo_file(f) and not (open_tests and is_test(f))}
        for other in overlapping.get(c.call_id, []):
            files -= handover_files.get(other, set())
        if files:
            found.append(files)
    return found


def compliance(tl: Timeline, rel: Reliance) -> Compliance:
    t = tl.t
    first = tl.first_implement_call
    before = [c for c in tl.calls if first is None or first.start_ms is None or (c.start_ms or 0) < first.start_ms]
    written = next((c.start_ms or 0 for c, ch in tl.changing if c in before and any(is_test(f) for f in ch.files)),
                   None)  # fmt: skip
    failing = written is not None and any(
        c.tool == SHELL and (c.start_ms or 0) > written and saw_test_failure(tl.shell[c.call], c.output, c.exit_code)
        for c in before)  # fmt: skip
    frontier_writes_tests = t.variant in FRONTIER_WRITES_TESTS
    contract = None
    if t.variant in TESTS_FIRST:
        changes = [change_of(h, lambda p: p in t.contract_files) for h in tl.implements]
        contract = None if None in changes else sum(ch.size for ch in changes if ch is not None)
    return Compliance(
        no_recheck=rel.checked_returns == 0 if t.variant in LOCKED and rel.returns else None,
        valid_result_files=None if t.variant not in STRUCTURED or t.protocol is None else not t.logged(
            REPORT_FAILURE),
        p3_test_file_first=(written is not None) if frontier_writes_tests and tl.has_diffs else None,
        p3_failing_run_first=failing if frontier_writes_tests and tl.has_diffs else None,
        p4_tests_approved=None if t.variant not in TEST_APPROVAL or t.protocol is None else any(
            line.get("verdict") == "approved" for line in t.logged(APPROVAL_ROUND)),
        implementer_contract_lines=contract,
    )  # fmt: skip

