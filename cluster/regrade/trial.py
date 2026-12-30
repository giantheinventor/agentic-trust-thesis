"""One trial folder, read for grading (ticket 31): which saved diffs are graded, and where the contract tests are.

Every file is read through the trial-folder module (trial_folder/README.md; ticket deepening/03): the task, variant and
reward of result.json, the plugin's log and its saved diffs. Nothing is opened here.

From the protocol plugin's log (agent/protocol.jsonl; bundle/README.md, "The protocol plugin") and its saved diffs
(agent/diffs/<call id>/; parser/README.md, "Saved diffs"):
- every `implement` handover the plugin let through, in the order they started, with how it ended and its after.diff,
  the whole change so far when it ended (analysis-plan.md, "Trust in correct and wrong returns");
- in P3 and P4, the contract: the test files in the before.diff of the first `implement` handover, the one the plugin
  logged as `contract-tests-met` (ticket 30), or in a trial from before that line, the first `implement` handover that
  started (analysis-plan.md, "Contract tests");
- the final code: the after.diff of the last call whose diffs were kept, which is the change at the agent's end, since
  every call that can change the repo has diffs around it (decisions.md, "Protocol enforcement", "Diffs").
"""

from dataclasses import dataclass, field
from pathlib import Path

from bundle.variant_configs import TESTS_FIRST, TESTS_FIRST_FOR
from parser.tokens import not_read, unreadable_lines
from regrade.split import Section, split_diff
from trial_folder import (AFTER, BEFORE, CONTRACT_TESTS_MET, DIFFS_LINE, DIFFS_READY, EVENT,
                          HANDOVER_ENDED_WITHOUT_RETURN, HANDOVER_FAILED, HANDOVER_RETURNED, HANDOVER_STARTED,
                          PROTOCOL_LOG, TrialFolder)  # fmt: skip

# The handovers graded: implement's, the role contract tests first holds back, so in P3 and P4 the first one's
# before.diff holds the contract tests (deepening/09)
ROLE = TESTS_FIRST_FOR
ENDED = {HANDOVER_RETURNED: "returned", HANDOVER_FAILED: "failed",
         HANDOVER_ENDED_WITHOUT_RETURN: "ended-without-return"}  # fmt: skip
RUNNING = "running"  # a handover still running when the trial ended: no line says how it ended
MET, FIRST = CONTRACT_TESTS_MET, "first implement handover"  # where the contract handover was read from


@dataclass
class Implement:
    """An implement handover the plugin let through."""

    number: int  # 1, 2, … in the order they started
    call_id: str
    ended: str  # returned, failed, ended-without-return, or running
    after: bytes | None  # its after.diff; None if none was saved


@dataclass
class Contract:
    """P3's and P4's contract tests: the test files in the first implement handover's before.diff."""

    call_id: str
    source: str  # MET or FIRST
    tests: bytes  # the before.diff's test part (regrade/split.py)
    files: list[Section]  # its sections


@dataclass
class TrialPlan:
    folder: Path
    task: str  # the task's id, as its image and task folder are named
    variant: str
    reward: float | None  # the trial's own, from its grading
    implements: list[Implement]
    contract: Contract | None  # None outside P3 and P4, or without an implement handover or its before.diff
    final: bytes | None  # the after.diff of the last call with kept diffs; None if there is none
    # the diffs-ready line's: whether the diffs' base is the starting commit's tree alone (ticket 19); None without it
    base_is_start_commit: bool | None = None
    problems: list[str] = field(default_factory=list)  # what the logs lack that grading needs

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def has_contract_tests(self) -> bool:
        """Whether the variant writes contract tests first (P3, P4)."""
        return self.variant in TESTS_FIRST


def read_trial(t: TrialFolder) -> TrialPlan:
    """The trial's plan. A task or variant result.json doesn't name is empty. A line of the plugin's log that was cut
    off, when the agent was killed, say, is left out, and a problem names it: a call it logged would be missing."""
    log = t.protocol_log
    lines = log.lines if log is not None else []
    plan = TrialPlan(t.path, t.task or "", t.variant or "", t.reward, [], None, None)
    if log is not None and log.unreadable:
        plan.problems.append(f"{unreadable_lines(PROTOCOL_LOG, log.unreadable)}, left out: what the plugin logged "
                             "there is missing")  # fmt: skip
    if t.broken(PROTOCOL_LOG) is not None:
        plan.problems.append(not_read(t, PROTOCOL_LOG))
    ready = next((line for line in lines if line.get(EVENT) == DIFFS_READY), None)
    if ready is None:
        plan.problems.append(f"no {DIFFS_READY} line in {PROTOCOL_LOG}: the trial has no saved diffs to grade")
        return plan
    plan.base_is_start_commit = ready.get("base_is_start_commit")

    ended = {str(line.get("callID")): ENDED[line[EVENT]] for line in lines if line.get(EVENT) in ENDED}
    started = [str(line.get("callID")) for line in lines
               if line.get(EVENT) == HANDOVER_STARTED and line.get("role") == ROLE]  # fmt: skip
    for number, call in enumerate(started, 1):
        after = t.saved_diff(call, AFTER)
        plan.implements.append(Implement(number, call, ended.get(call, RUNNING), after))
        if after is None:
            plan.problems.append(f"implement handover {call} has no after.diff")

    kept = [str(line.get("callID")) for line in lines if line.get(EVENT) == DIFFS_LINE and line.get("kept")]
    plan.final = next((d for c in reversed(kept) if (d := t.saved_diff(c, AFTER)) is not None), None)

    if plan.has_contract_tests and started:
        met = [str(line.get("callID")) for line in lines if line.get(EVENT) == MET]
        call, source = (met[0], MET) if met else (started[0], FIRST)
        if met and met[0] != started[0]:
            plan.problems.append(f"{MET} names {met[0]}, but the first implement handover that started is {started[0]}")
        before = t.saved_diff(call, BEFORE)
        if before is None:
            plan.problems.append(f"the contract's handover {call} has no before.diff: its contract tests are lost")
        else:
            parts = split_diff(before)
            plan.contract = Contract(call, source, parts.tests, parts.test_files)
    return plan

