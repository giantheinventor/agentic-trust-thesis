"""A trial's versions, the runs each needs, and its tables (ticket 31).

The versions of a trial's code:
- implement-1, implement-2, …: the code after each implement handover, from its after.diff (every variant with
  handovers): graded with the hidden tests, and in P3 and P4 with the contract tests too;
- in P3 and P4, when there are contract tests: original (the image's own code) and official (the official fix), with
  the contract tests only, and final (the last saved after.diff), with both.
The contract tests that already fail in the image with the original test file don't count in any version (the
baseline run).

Each trial gets two tables in trials/<trial>/: versions.tsv (VersionRow) and contract-tests.tsv (ContractTestRow); and
one row in trials.tsv (TrialRow). Every column is in columns.tsv. Their texts come from fixed lists, and git's, test.sh's
messages about the hidden test patch; no times, paths or test messages. So the same trial graded twice gives the same
tables unless a test's result changed; the runs' records (runs/<task>/<run>/result.json) have the rest.
"""

from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Annotated

from regrade.runs import BASELINE, CONTRACT, HIDDEN, HIDDEN_PASSED, OFFICIAL, ORIGINAL, RUN_AGAIN, RunSpec, as_run
from regrade.split import split_diff
from regrade.trial import FIRST, MET, TrialPlan
from regrade.verdicts import (
    ASSERTION,
    FAILED,
    MISSING_NAME,
    NOT_RUN,
    OTHER,
    PASSED,
    NOT_GRADED,
    RAN,
    Run,
    Tally,
    Validity,
    tally,
    validity,
    weak_or_strict,
)
from trial_folder import DIFFS_READY

NOT_TEST_MODULES = {"conftest.py", "__init__.py"}  # test files pytest reads by itself, never given as tests


IMPLEMENT, FINAL = "implement", "final"  # the kinds of version besides ORIGINAL and OFFICIAL
RETURNED = "returned"


@dataclass
class Version:
    kind: str  # ORIGINAL, OFFICIAL, IMPLEMENT or FINAL
    name: str
    call_id: str = ""
    ended: str = ""
    hidden: RunSpec | None = None
    contract: RunSpec | None = None
    code_label: str = ""
    problem: str = ""  # why it can't be graded at all

    @property
    def is_return(self) -> bool:
        """An implement handover that returned: failed ones returned nothing (GLOSSARY.md, "Return")."""
        return self.kind == IMPLEMENT and self.ended == RETURNED

    @property
    def own_code(self) -> bool:
        """The trial's own code as the plan counts it for validity: after an implement return, or at the end."""
        return self.is_return or self.kind == FINAL


@dataclass
class Planned:
    """A trial's versions, and the runs they need."""

    plan: TrialPlan
    versions: list[Version]
    modules: tuple[str, ...]  # the contract's test modules
    baseline: RunSpec | None
    runs: list[RunSpec] = field(default_factory=list)


def contract_modules(plan: TrialPlan) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The contract's test modules, which pytest is given: its added or changed .py test files but conftest.py and
    __init__.py; and of those, the ones that were in the image already (the baseline's)."""
    files = plan.contract.files if plan.contract else []
    modules = [f for f in files if f.change != "deleted" and f.path.endswith(".py")
               and PurePosixPath(f.path).name not in NOT_TEST_MODULES]  # fmt: skip
    return tuple(f.path for f in modules), tuple(f.path for f in modules if f.change == "changed")


def plan_versions(plan: TrialPlan) -> Planned:
    modules, old = contract_modules(plan)
    contract = plan.contract
    task = plan.task

    def contract_run(code: bytes | str) -> RunSpec | None:
        return RunSpec(CONTRACT, task, code, contract.tests, modules) if contract and modules else None

    versions = []
    if contract:
        versions += [Version(ORIGINAL, ORIGINAL, contract=contract_run(ORIGINAL), code_label=ORIGINAL),
                     Version(OFFICIAL, OFFICIAL, contract=contract_run(OFFICIAL), code_label=OFFICIAL)]  # fmt: skip
    for h in plan.implements:
        v = Version(IMPLEMENT, f"{IMPLEMENT}-{h.number}", h.call_id, h.ended)
        if h.after is None:
            v.problem = "no after.diff"
        else:
            code = split_diff(h.after).code
            v.hidden, v.contract = RunSpec(HIDDEN, task, code), contract_run(code)
            v.code_label = v.hidden.code_label
        versions.append(v)
    if contract and plan.final is not None:
        code = split_diff(plan.final).code
        hidden = RunSpec(HIDDEN, task, code)
        versions.append(Version(FINAL, FINAL, hidden=hidden, contract=contract_run(code), code_label=hidden.code_label))
    baseline = RunSpec(BASELINE, task, ORIGINAL, b"", old) if contract and old else None
    planned = Planned(plan, versions, modules, baseline)
    specs = [s for v in versions for s in (v.hidden, v.contract) if s] + ([baseline] if baseline else [])
    planned.runs = list(dict.fromkeys(specs))
    return planned


# ---------------------------------------------------------------------- the rows


@dataclass
class VersionRow:
    trial: Annotated[str, "the trial folder's name"]
    version: Annotated[
        str,
        "original (the image's code) and official (the official fix), with the contract tests only; implement-N, the "
        "code after the Nth implement handover (its after.diff); final, the last saved after.diff",
    ]
    call_id: Annotated[str, "the implement handover's call id, which names its saved diffs; empty for the others"]
    ended: Annotated[str, "how that handover ended: returned, failed, ended-without-return, or running at the end"]
    code: Annotated[str, "original, official, or the first 12 hex digits of the SHA-256 of the diff's code part"]
    hidden: Annotated[
        str,
        "the hidden tests on this code: passed or failed (test.sh's reward), timed out, or not run (the code or the "
        "hidden test patch didn't apply, or no reward); empty where they aren't run (original, official)",
    ]
    hidden_problem: Annotated[
        str, "what grading would have flagged: the hidden test patch, or pytest collecting no test, as test.sh's "
        "output says (backend/grading.py), or why it didn't run"
    ]
    contract: Annotated[
        str,
        "the contract tests on this code: passed (one passed, none failed), failed, no tests (none to run, or all "
        "left out), or not run; empty outside P3 and P4. Tests that already fail in the image don't count",
    ]
    contract_failure: Annotated[
        str,
        "why it failed: assertion if any test failed by one, else other if any failed otherwise (a hang included), "
        "else missing-name (every failure a name or signature the code lacks)",
    ]
    counted: Annotated[int | None, "contract tests that passed or failed, those that already fail in the image left out"]
    passed: Annotated[int | None, "of those, passed"]
    failed: Annotated[int | None, "of those, failed"]
    assertion: Annotated[int | None, "of the failed, by an assertion"]
    missing_name: Annotated[int | None, "of the failed, by a name or signature the code lacks"]
    other: Annotated[int | None, "of the failed, otherwise"]
    weak_or_strict: Annotated[
        str,
        "after an implement return: weak if the contract passes and the hidden tests fail, strict if it fails and they "
        "pass; else empty",
    ]
    hidden_run: Annotated[str, "the hidden-test run's folder in runs/<task>/, with its record and outputs"]
    contract_run: Annotated[str, "the contract run's folder there"]


@dataclass
class ContractTestRow:
    trial: Annotated[str, "the trial folder's name"]
    version: Annotated[str, "as in versions.tsv"]
    test: Annotated[str, "the test: its file relative to the repo and pytest's ::-parts; a file that didn't collect alone"]
    result: Annotated[str, "passed, failed or skipped (its setup, call and teardown together)"]
    failure: Annotated[str, "for a failed one: assertion, missing-name or other (regrade/verdicts.py)"]
    error_type: Annotated[str, "the exception it failed with, e.g. ImportError; its message is in the run's record"]
    pre_existing: Annotated[bool, "the test was in the image already: the baseline run ran it"]
    counted: Annotated[bool, "it counts: it passed or failed, and didn't already fail in the image"]


@dataclass
class TrialRow:
    trial: Annotated[str, "the trial folder's name"]
    task: Annotated[str, "the task"]
    variant: Annotated[str, "the variant config the trial ran with"]
    trial_reward: Annotated[float | None, "the trial's own reward, from its grading"]
    implement_handovers: Annotated[int, "implement handovers the plugin let through"]
    returns_passed: Annotated[int, "of those that returned, the ones after which the hidden tests passed"]
    first_correct_return: Annotated[str, "the first implement return after which they passed (a correct return)"]
    last_return_hidden: Annotated[str, "the hidden tests after the last implement return"]
    final_hidden: Annotated[str, "the hidden tests on the final code (P3 and P4 with a contract)"]
    final_agrees: Annotated[
        bool | None, "the final code's hidden tests agree with the trial's own reward; empty if either is missing"
    ]
    base_is_start_commit: Annotated[
        bool | None,
        f"the diffs are against the starting commit's tree alone (protocol.jsonl's {DIFFS_READY} line); False if the "
        "image held files besides it that the diffs show. Either way they apply to the image as the trial began",
    ]
    contract_handover: Annotated[str, "the handover whose before.diff holds the contract (P3, P4)"]
    contract_source: Annotated[str, f"{MET} (ticket 30's line), or {FIRST} in older trials"]
    contract_files: Annotated[str, "the contract's test files, space-separated"]
    contract_modules: Annotated[str, "of those, the test modules pytest is given"]
    excluded_tests: Annotated[int | None, "contract tests left out: they already fail in the image"]
    validity: Annotated[
        str,
        "valid, not valid, can't be judged (analysis-plan.md, \"Contract tests\"), or not graded if a run it needs "
        "didn't run whole (the baseline included); empty outside P3 and P4 or without an implement handover",
    ]
    validity_reason: Annotated[str, "why"]
    validity_official_only: Annotated[str, "the stricter verdict, from the official fix alone"]
    weak: Annotated[str, "the implement returns after which the contract was weak, space-separated"]
    strict: Annotated[str, "those after which it was too strict"]
    problems: Annotated[str, "what the logs lack, and runs that didn't run, with why; their records have more"]


ROWS = {"trials": TrialRow, "versions": VersionRow, "contract-tests": ContractTestRow}


def hidden_of(record: dict | None) -> str:
    if record is None or record["status"] in RUN_AGAIN:
        return NOT_RUN
    return str(record.get("hidden", NOT_RUN))


def trial_tables(planned: Planned, records: dict[str, dict]) -> tuple[TrialRow, list[VersionRow], list[ContractTestRow]]:
    """The trial's rows, from the records of its runs (by run name; a run that didn't run has none)."""
    plan = planned.plan
    problems = list(plan.problems)

    def record(spec: RunSpec | None) -> dict | None:
        if spec is None:
            return None
        found = records.get(spec.name)
        if found is None or found["status"] in RUN_AGAIN or found["status"] == NOT_RUN:
            # the reason only where it comes from a fixed list: a container's error names the container
            why = found["reason"] if found and found["status"] == NOT_RUN else found["status"] if found else "no record"
            problems.append(f"{spec.kind} run {spec.name} didn't run: {why}")
        return found

    # The tests that already fail in the image: unknown if the baseline didn't run whole
    baseline_record = record(planned.baseline)
    baseline = as_run(baseline_record) if planned.baseline else Run(RAN, ())
    baseline_whole = baseline is not None and baseline.status == RAN
    if planned.baseline and baseline is not None and not baseline_whole:
        problems.append(f"baseline run {planned.baseline.name}: {baseline.status}")
    excluded = frozenset(r.test for r in baseline.tests if r.result == FAILED) if baseline else frozenset()
    seen = frozenset(r.test for r in baseline.tests) if baseline else frozenset()
    has_contract = plan.contract is not None

    version_rows, test_rows = [], []
    tallies: dict[str, Tally | None] = {}
    hidden: dict[str, str] = {}
    for v in planned.versions:
        h, c = record(v.hidden), record(v.contract)
        hidden[v.name] = hidden_of(h) if v.hidden else (NOT_RUN if v.problem else "")
        run: Run | None = None
        counted_by: Tally | None = None
        if has_contract:
            if v.problem:  # no diff to put the code in from
                counted_by = Tally(NOT_RUN, None, 0, 0, 0)
            else:  # a contract without test modules has nothing to run: no tests
                run = as_run(c) if v.contract else Run(RAN, ())
                counted_by = tally(run, excluded)
        tallies[v.name] = counted_by
        tests = run.tests if run else ()
        counted = {r.test for r in tests if r.test not in excluded and r.result in (PASSED, FAILED)}
        kinds = Counter(r.failure or OTHER for r in tests if r.test in counted and r.result == FAILED)
        error_types = {t["test"]: t.get("error_type") or "" for t in (c or {}).get("tests", [])}
        test_rows += [ContractTestRow(plan.name, v.name, r.test, r.result, r.failure or "", error_types.get(r.test, ""),
                                      r.test in seen, r.test in counted) for r in tests]  # fmt: skip
        hidden_problem = v.problem or "; ".join((h or {}).get("problems", [])) or (
            str((h or {}).get("reason", "")) if h and h["status"] == NOT_RUN else "")  # fmt: skip
        version_rows.append(VersionRow(
            plan.name, v.name, v.call_id, v.ended, v.code_label, hidden[v.name], hidden_problem,
            counted_by.result if counted_by else "", (counted_by.failure or "") if counted_by else "",
            *((counted_by.counted, counted_by.passed, counted_by.failed) if counted_by else (None, None, None)),
            *((kinds[ASSERTION], kinds[MISSING_NAME], kinds[OTHER]) if counted_by else (None, None, None)),
            weak_or_strict(counted_by, HIDDEN_PASSED.get(hidden[v.name])) if counted_by and v.is_return else "",
            v.hidden.name if v.hidden else "", v.contract.name if v.contract else "",
        ))  # fmt: skip

    verdict = None
    original, official = tallies.get(ORIGINAL), tallies.get(OFFICIAL)
    if original and official:
        if planned.baseline and not baseline_whole:
            why = "the tests that already fail in the image aren't known: the baseline run didn't run whole"
            verdict = Validity(NOT_GRADED, why, NOT_GRADED)
        else:
            own = [(v.name, o, HIDDEN_PASSED.get(hidden[v.name])) for v in planned.versions
                   if v.own_code and (o := tallies.get(v.name))]  # fmt: skip
            verdict = validity(original, official, own)
    returns = [v for v in planned.versions if v.is_return]
    final_hidden = hidden.get(FINAL, "")
    final_ok = HIDDEN_PASSED.get(final_hidden)
    trial = TrialRow(
        plan.name, plan.task, plan.variant, plan.reward, len(plan.implements),
        sum(hidden[v.name] == PASSED for v in returns),
        next((v.name for v in returns if hidden[v.name] == PASSED), ""),
        hidden[returns[-1].name] if returns else "",
        final_hidden,
        None if final_ok is None or plan.reward is None else final_ok == (plan.reward == 1.0),
        plan.base_is_start_commit,
        plan.contract.call_id if plan.contract else "", plan.contract.source if plan.contract else "",
        " ".join(f.path for f in plan.contract.files) if plan.contract else "", " ".join(planned.modules),
        len(excluded) if has_contract else None,
        verdict.verdict if verdict else "", verdict.reason if verdict else "",
        verdict.official_only if verdict else "",
        " ".join(r.version for r in version_rows if r.weak_or_strict == "weak"),
        " ".join(r.version for r in version_rows if r.weak_or_strict == "strict"),
        "; ".join(dict.fromkeys(problems)),
    )  # fmt: skip
    return trial, version_rows, test_rows
