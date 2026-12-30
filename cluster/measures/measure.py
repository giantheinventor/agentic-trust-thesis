"""One trial's measures (ticket 26): its row of trials.tsv, its implement returns and its handovers.

measure() takes what the measures read of a trial (TrialLogs, measures/trial.py) and each model's tokenizer, and gives
every measure of decisions.md, "Measures": outcome, context processed and compute cost, the handover numbers,
delegation, the compliance flags, the reliance measures over the returns, and the types of work. The manipulation check
is the parser's (parser/handovers.py), and the contract tests' verdicts the grader's (regrade/README.md), passed on."""

from dataclasses import dataclass
from typing import Annotated

from measures.contract_tests import ContractTests, contract_tests
from measures.cost import Context, context
from measures.delegation import Compliance, Delegation, compliance, delegation
from measures.handovers import HandoverMeasures, HandoverTotals, TokenCounter, handover_measures, handover_totals
from measures.returns import Reliance, ReturnRow, judge_returns, reliance
from measures.trial import Timeline, TrialLogs
from measures.work import WorkTypes, work_types
from trial_folder import SHELL


@dataclass
class Outcome:
    """Which trial, how it ended, and whether it resolved its task: trials.tsv's first columns."""

    trial: Annotated[str, "the trial folder's name"]
    task: Annotated[str, "the task"]
    variant: Annotated[str, "the variant config it ran with"]
    stop_reason: Annotated[str, "finished, time-out, cap hit or infrastructure (run/stop_reason.py); empty if unknown"]
    reward: Annotated[float | None, "its reward from grading: 1 if the hidden tests passed"]
    resolved: Annotated[bool | None, "the outcome: reward 1; empty if it wasn't graded"]
    collection_error: Annotated[
        bool | None,
        "its code kept the hidden tests from being collected (hidden-tests.json: no test ran, the patch applied): "
        "unresolved, not retried (ticket 32); empty without the file",
    ]
    manipulation_check: Annotated[bool | None, "the parser's: the root agent, and child sessions by agent and model"]
    relay_agrees: Annotated[bool | None, "the parser's: opencode.db's tokens agree with the relay's record"]
    contract_validity: Annotated[
        str, "P3, P4: the grader's verdict on the contract tests: valid, not valid, can't be judged, not graded"
    ]
    contract_validity_official_only: Annotated[str, "the grader's stricter verdict, from the official fix alone"]
    contract_weak: Annotated[str, "the grader's: the implement returns after which the contract was weak"]
    contract_strict: Annotated[str, "the grader's: those after which it was too strict"]
    flags: Annotated[str, "what the measures couldn't read, '; ' between items"]


@dataclass
class Measured:
    outcome: Outcome
    context: Context
    handover_totals: HandoverTotals
    delegation: Delegation
    compliance: Compliance
    reliance: Reliance
    work: WorkTypes
    contract_tests: ContractTests
    returns: list[ReturnRow]
    handovers: list[HandoverMeasures]


def outcome(tl: Timeline) -> Outcome:
    t = tl.t
    hidden = t.hidden_tests
    flags = list(t.flags)
    unread = [c.call for c, line in ((c, tl.shell[c.call]) for c in tl.calls if c.tool == SHELL) if line.problem]
    if unread:
        flags.append(f"{len(unread)} shell command lines read as split at spaces, their quotes unclosed: calls "
                     f"{', '.join(map(str, unread[:5]))}{', …' if len(unread) > 5 else ''}")  # fmt: skip
    return Outcome(
        trial=t.name, task=t.task, variant=t.variant, stop_reason=t.stop or "", reward=t.reward,
        resolved=None if t.reward is None else t.reward == 1.0,
        collection_error=None if hidden is None else bool(hidden.get("no_test_ran"))
        and hidden.get("patch_error") is None,
        manipulation_check=t.manipulation_check, relay_agrees=t.relay_agrees,
        contract_validity=t.contract.get("validity", ""),
        contract_validity_official_only=t.contract.get("validity_official_only", ""),
        contract_weak=t.contract.get("weak", ""), contract_strict=t.contract.get("strict", ""), flags="; ".join(flags),
    )  # fmt: skip


def measure(t: TrialLogs, glm: TokenCounter | None = None, qwen: TokenCounter | None = None) -> Measured:
    """glm, qwen: each model's tokenizer, counting a text's tokens; without one, what needs it stays empty."""
    tl = Timeline(t)
    returns = judge_returns(tl)
    rel = reliance(tl, returns)
    handovers = handover_measures(tl, glm)
    return Measured(outcome(tl), context(tl), handover_totals(tl, handovers), delegation(tl), compliance(tl, rel),
                    rel, work_types(tl, glm, qwen), contract_tests(tl), returns, handovers)  # fmt: skip
