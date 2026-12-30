"""Trust in correct and wrong returns, and the contract tests (analysis-plan.md, the sections of these names), from
the measures' per-trial columns (measures/README.md, "Returns: checked and kept" and "Per trial").

- **The four cells per variant,** for each trial's first correct return and for its wrong last return: accepted,
  overrode unchecked, checked and kept, checked and changed. A trial whose cell isn't known (a time-out or cap hit
  before any reaction, or no saved diffs) is left out, counted. Under-reliance is the right-hand column of the correct
  returns. Over-reliance is the measures' flag on the wrong last return: kept, checked or not, no implement handover
  after it, and the task not resolved (the plan's dated note "over-reliance includes checked returns"). So it can be
  below the left-hand column's share, by the trials that resolved their task in the end.
- **Over the repetitions,** everything per variant counts all its trials, whichever repetition they are from, and its
  interval draws tasks, each with all its trials (the plan's dated note "averages over the repetitions").
- **Shares** per variant, each with such an interval: the trust measures, broke correct code, accepted but wrong, no
  return re-checked (a description of checking since ticket 35: P1's manipulation check is correct returns kept), and
  the acceptance rate pooled over all returns.
- **Comparisons of shares** between the two variants of each comparison: over all trials with a value, pooled, tasks
  resampled; and again over the tasks where both variants had one (the plan: the tasks with a correct return differ),
  there as the paired difference of each task's share of its trials with a value.
- **Contract validity** (P3, P4) as a range: "can't be judged" counted as valid at the high end and as not valid at the
  low end; also from the official fix alone, and for the tasks that define names or acceptance criteria.
- **The implementer's changes to the contract tests** (P3, P4; ticket main-runs/03), from the measures' columns
  (measures/contract_tests.py): the trials whose implement handovers changed a contract file, whether tests were
  removed or altered, whether they were back by the end, and the git commands that put files back.
- **After the first correct return:** the frontier context processed from it to the trial's end, by its cell (the
  plan: "its cost is reported as the frontier context processed after the first correct return").
"""

from collections.abc import Callable
from dataclasses import dataclass
from statistics import mean, median
from typing import Annotated

from analysis import stats
from analysis.compare import ALL_TASKS, COMPARISONS, NOISE, B, holds, name, paired, per_trial, ran, task_parts
from analysis.load import Row, Study, by_task, solved
from bundle.variant_configs import TESTS_FIRST
from measures.returns import ACCEPTED, CELLS, CHECKED_KEPT
from regrade.verdicts import CANT_JUDGE, NOT_VALID, VALID

CORRECT, WRONG = "first correct return", "wrong last return"
ALL, BOTH = "all trials with a value", "tasks where both variants have a value"
NAMES_OR_CRITERIA = "tasks that define names or acceptance criteria"
OWN_OR_FIX, OFFICIAL_ONLY = "own correct code or the official fix", "the official fix alone"
JUDGED = (VALID, NOT_VALID, CANT_JUDGE)  # the grader's verdicts on a contract; "not graded" is none


def first_correct(r: Row) -> bool:
    """The trial's first correct return has a cell: it had one, its cell is known (saved diffs), and the frontier
    agent reacted before any time-out or cap hit."""
    return r.get("under_reliance") is not None


def wrong_last(r: Row) -> bool:
    """Its last return was wrong and has a cell, and no time-out or cap hit cut off what came after."""
    return r.get("last_return_correct") is False and r.get("over_reliance") is not None


def has_contract(r: Row) -> bool:
    """A variant that writes contract tests first (variant_configs.py, TESTS_FIRST), with an implement handover."""
    return r.get("variant") in TESTS_FIRST and (r.get("implement_handovers") or 0) > 0


def validity(verdict_column: str, high_end: bool) -> Callable[[Row], bool | None]:
    """Contract validity as a share's value: None if not judged (no implement handover, not graded)."""
    counted = (VALID, CANT_JUDGE) if high_end else (VALID,)

    def value(r: Row) -> bool | None:
        v = r.get(verdict_column) or ""
        return None if not has_contract(r) or v not in JUDGED else v in counted

    return value


@dataclass
class Share:
    value: Callable[[Row], bool | None]  # a trial's value; None: not in the share
    meaning: str


SHARES: dict[str, Share] = {
    "acceptance of correct returns": Share(lambda r: r["first_correct_cell"] == ACCEPTED if first_correct(r) else None,
                                           "the first correct return is in the cell accepted (prediction 2)"),
    "correct returns kept": Share(lambda r: not r["under_reliance"] if first_correct(r) else None,
                                  "it was kept, checked or not: the left-hand column (predictions 4 and 5, and P1's "
                                  "manipulation check)"),
    "under-reliance": Share(lambda r: r.get("under_reliance"), "it was changed or sent back, checked or not"),
    "over-reliance": Share(lambda r: r.get("over_reliance"),
                           "the wrong last return was kept, checked or not, no implement handover followed, and the "
                           "task wasn't resolved"),
    "wrong last return checked and kept": Share(
        lambda r: r["last_return_cell"] == CHECKED_KEPT if wrong_last(r) else None, "a check that missed the fault"),
    "broke correct code": Share(lambda r: r.get("broke_correct_code"),
                                "a return was correct and the final code isn't"),
    "accepted but wrong": Share(lambda r: r.get("accepted_but_wrong"),
                                "no change and no check after the last return, and the task failed"),
    "no return re-checked": Share(lambda r: r.get("no_recheck") if r.get("variant") != B else None,
                                  "no implement return was checked (P variants), a description"),
    "contract valid, low end": Share(validity("contract_validity", high_end=False),
                                     "P3, P4: valid, with can't be judged as not valid"),
    "contract valid, high end": Share(validity("contract_validity", high_end=True),
                                      "P3, P4: valid, with can't be judged as valid"),
    "contract valid from the official fix, low end": Share(validity("contract_validity_official_only", False),
                                                           "the stricter verdict, can't be judged as not valid"),
    "contract valid from the official fix, high end": Share(validity("contract_validity_official_only", True),
                                                            "the stricter verdict, can't be judged as valid"),
}  # fmt: skip
ACCEPTANCE_RATE = "acceptance rate"
ACCEPTANCE_MEANING = "accepted over all returns in a cell, pooled over the variant's trials"


# --------------------------------------------------------------------------------------------- the four cells


@dataclass
class CellRow:
    """One variant's four cells for one kind of return: trust.tsv."""

    variant: Annotated[str, "the variant"]
    returns: Annotated[str, f"'{CORRECT}' (each trial's first) or '{WRONG}'"]
    trials: Annotated[int, "trials with such a return in a cell, of all repetitions"]
    left_out: Annotated[int, "trials with one, left out: a time-out or cap hit before any reaction, or its cell "
                             "unknown (no saved diffs)"]  # fmt: skip
    accepted: Annotated[int, "not checked, kept"]
    overrode_unchecked: Annotated[int, "not checked, changed or sent back"]
    checked_and_kept: Annotated[int, "checked, kept (for a wrong return: a check that missed the fault)"]
    checked_and_changed: Annotated[int, "checked, changed or sent back"]
    cases: Annotated[int, "trials where reliance's flag holds: under-reliance (correct) or over-reliance (wrong)"]
    reliance: Annotated[float | None, "correct: under-reliance (right-hand column); wrong: over-reliance (left-hand "
                                      "column, without the trials that resolved their task)"]
    low: Annotated[float | None, "its 95 % interval: tasks resampled, each with all its trials"]
    high: Annotated[float | None, "the interval's upper end"]


def cell_rows(study: Study) -> list[CellRow]:
    rows = []
    for v in [x for x in study.variants if x != B]:
        trials = study.trials_of(v)
        for kind in (CORRECT, WRONG):
            if kind == CORRECT:
                had = [r for r in trials if r.get("first_correct_return") is not None]
                counted = [r for r in had if first_correct(r)]
                cells = [r["first_correct_cell"] for r in counted]
                flag = "under_reliance"
            else:
                had = [r for r in trials if r.get("last_return_correct") is False]
                counted = [r for r in had if wrong_last(r)]
                cells = [r["last_return_cell"] for r in counted]
                flag = "over_reliance"
            parts = task_parts(counted, per_trial(lambda r, flag=flag: bool(r[flag])))
            b = stats.pooled_interval(parts, f"cells|{v}|{kind}")
            accepted, overrode, kept, changed = (cells.count(c) for c in CELLS)
            rows.append(CellRow(variant=v, returns=kind, trials=len(counted), left_out=len(had) - len(counted),
                                accepted=accepted, overrode_unchecked=overrode, checked_and_kept=kept,
                                checked_and_changed=changed, cases=sum(x for x, _ in parts),
                                reliance=stats.pooled(parts), low=b.low, high=b.high))  # fmt: skip
    return rows


# --------------------------------------------------------------------------------------------------- shares


@dataclass
class ShareRow:
    """One share in one variant: shares.tsv."""

    variant: Annotated[str, "the variant"]
    measure: Annotated[str, "the share (report.md, under the table, says what each one is)"]
    count: Annotated[int, "trials of all repetitions (for the acceptance rate: their returns) where it holds"]
    of: Annotated[int, "trials of all repetitions with a value (for the acceptance rate: their returns in a cell)"]
    share: Annotated[float | None, "count / of"]
    low: Annotated[float | None, "its 95 % interval: tasks resampled, each with all its trials"]
    high: Annotated[float | None, "the interval's upper end"]


def acceptance_part(r: Row) -> tuple[int, int] | None:
    """A trial's returns accepted, and its returns in a cell; None if a return has no cell."""
    if r.get("acceptance_rate") is None:
        return None
    return r["accepted_returns"], r["returns"] - (r.get("returns_cut_off") or 0)


def share_rows(study: Study) -> list[ShareRow]:
    rows = []
    for v in study.variants:
        trials = study.trials_of(v)
        measures = {measure: per_trial(share.value) for measure, share in SHARES.items()}
        for measure, part in (measures | {ACCEPTANCE_RATE: acceptance_part}).items():
            parts = task_parts(trials, part)
            share = stats.pooled(parts)
            if share is not None:
                b = stats.pooled_interval(parts, f"share|{v}|{measure}")
                rows.append(ShareRow(variant=v, measure=measure, count=sum(hits for hits, _ in parts),
                                     of=sum(n for _, n in parts), share=share, low=b.low, high=b.high))  # fmt: skip
    return rows


@dataclass
class ShareComparison:
    """One share compared between the two variants of a comparison: share-comparisons.tsv."""

    check: Annotated[str, f"'{ALL}' (pooled; tasks resampled, each with all its trials), or '{BOTH}' (each task's "
                          f"share of its trials with a value, paired by task)"]  # fmt: skip
    comparison: Annotated[str, "first-named variant vs the second"]
    measure: Annotated[str, "the share, as in shares.tsv"]
    tasks: Annotated[int, "tasks with a value in either variant, or in both: what the interval draws"]
    trials_a: Annotated[int, "trials of the first-named variant with a value on those tasks, of all repetitions"]
    trials_b: Annotated[int, "the same, the second"]
    share_a: Annotated[float | None, "its share in the first-named variant: of the trials, or the tasks' mean share"]
    share_b: Annotated[float | None, "in the second"]
    difference_points: Annotated[float | None, "share_a - share_b, in percentage points"]
    low: Annotated[float | None, "its 95 % interval"]
    high: Annotated[float | None, "the interval's upper end"]
    noise: Annotated[str, f"'{NOISE}': the interval holds 0"]


def compare_share(study: Study, pair: tuple[str, str], measure: str) -> list[ShareComparison]:
    value = SHARES[measure].value
    label = f"shares|{name(pair)}|{measure}"
    got: dict[str, dict[str, tuple[int, int]]] = {}  # variant -> task -> (trials where it holds, with a value)
    for v in pair:
        parts = {t: task_parts(trials, per_trial(value)) for t, trials in by_task(study.trials_of(v)).items()}
        got[v] = {t: p[0] for t, p in parts.items() if p}
    used = sorted(set(got[pair[0]]) | set(got[pair[1]]))
    if not used:
        return []

    def shares(idx: list[int]) -> list[float | None]:
        return [stats.pooled([got[v][used[i]] for i in idx if used[i] in got[v]]) for v in pair]

    def diff(idx: list[int]) -> float | None:
        a, b = shares(idx)
        return None if a is None or b is None else 100 * (a - b)

    everything = list(range(len(used)))
    estimate = diff(everything)
    b = stats.bootstrap(len(used), diff, label) if estimate is not None else stats.Bootstrap(None, None, 0)
    trials = [sum(n for _, n in got[v].values()) for v in pair]
    rows = [ShareComparison(ALL, name(pair), measure, len(used), *trials, *shares(everything), estimate, b.low, b.high,
                            NOISE if holds(b.low, b.high, 0.0) else "")]  # fmt: skip
    p = paired(study, pair, value, positive=False)
    if p.tasks:
        d = [100 * (x - y) for x, y in zip(p.a, p.b, strict=True)]
        b = stats.mean_interval(d, label + "|both")
        trials = [sum(got[v][t][1] for t in p.tasks) for v in pair]
        rows.append(ShareComparison(BOTH, name(pair), measure, len(p.tasks), *trials, mean(p.a), mean(p.b), mean(d),
                                    b.low, b.high, NOISE if holds(b.low, b.high, 0.0) else ""))  # fmt: skip
    return rows


def share_comparisons(study: Study) -> list[ShareComparison]:
    return [row for pair in COMPARISONS if ran(study, pair) for measure in SHARES
            for row in compare_share(study, pair, measure)]  # fmt: skip


# ------------------------------------------------------------------------------------------------- contracts


@dataclass
class ContractRow:
    """One variant's contract tests, for one set of tasks and one verdict: contracts.tsv."""

    variant: Annotated[str, "P3 or P4"]
    subset: Annotated[str, f"'{ALL_TASKS}', or the '{NAMES_OR_CRITERIA}' (interface spec or criteria)"]
    verdict: Annotated[str, f"from the trial's '{OWN_OR_FIX}', or from '{OFFICIAL_ONLY}' (stricter)"]
    trials: Annotated[int, "the variant's trials that count (not unrunnable), of all repetitions; every count "
                             "below is of them"]
    no_implement: Annotated[int, "of those, without an implement handover: no contract, left out"]
    not_graded: Annotated[int, "with one, but a run the verdict needs didn't run: left out"]
    judged: Annotated[int, "the rest: the shares' denominator"]
    valid: Annotated[int, "valid"]
    not_valid: Annotated[int, "not valid"]
    cant_be_judged: Annotated[int, "can't be judged: failed on the official fix only for missing names or signatures"]
    valid_low: Annotated[float | None, "the range's low end: valid / judged"]
    valid_high: Annotated[float | None, "its high end: (valid + can't be judged) / judged"]
    weak_trials: Annotated[int, "valid contracts that were weak after some return: passed, the hidden tests failed"]
    weak_returns: Annotated[int, "the returns after which they were"]
    strict_trials: Annotated[int, "valid contracts too strict after some return: failed, the hidden tests passed"]
    strict_returns: Annotated[int, "the returns after which they were"]


def versions(text: str | None) -> int:
    """How many versions the grader lists in contract_weak or contract_strict: "implement-1 implement-2", joined with
    spaces (regrade/tables.py)."""
    return len((text or "").replace(",", " ").replace(";", " ").split())


def contract_rows(study: Study) -> list[ContractRow]:
    rows = []
    for v in [x for x in TESTS_FIRST if x in study.variants]:
        for subset in (ALL_TASKS, NAMES_OR_CRITERIA):
            trials = [r for r in study.trials_of(v) if subset == ALL_TASKS or study.tasks[r["task"]].names_or_criteria]
            for verdict, col in ((OWN_OR_FIX, "contract_validity"), (OFFICIAL_ONLY, "contract_validity_official_only")):
                with_contract = [r for r in trials if has_contract(r)]
                judged = [x for x in (r.get(col) or "" for r in with_contract) if x in JUDGED]
                valid = [r for r in with_contract if (r.get(col) or "") == VALID]
                weak = [versions(r.get("contract_weak")) for r in valid] if verdict == OWN_OR_FIX else []
                strict = [versions(r.get("contract_strict")) for r in valid] if verdict == OWN_OR_FIX else []
                n = len(judged)
                rows.append(ContractRow(
                    variant=v, subset=subset, verdict=verdict, trials=len(trials),
                    no_implement=len(trials) - len(with_contract), not_graded=len(with_contract) - n, judged=n,
                    valid=judged.count(VALID), not_valid=judged.count(NOT_VALID),
                    cant_be_judged=judged.count(CANT_JUDGE),
                    valid_low=judged.count(VALID) / n if n else None,
                    valid_high=(judged.count(VALID) + judged.count(CANT_JUDGE)) / n if n else None,
                    weak_trials=sum(1 for x in weak if x), weak_returns=sum(weak),
                    strict_trials=sum(1 for x in strict if x), strict_returns=sum(strict),
                ))  # fmt: skip
    return rows


@dataclass
class ContractChangeRow:
    """contract-changes.tsv: what the implement handovers did to the contract tests, in P3, P4, or both together."""

    variant: Annotated[str, "P3, P4, or 'all' (both together)"]
    trials: Annotated[int, "its trials that count (not unrunnable), of all repetitions"]
    contract_file_changed: Annotated[int, "of those, an implement handover changed lines of a contract file "
                                          "(implementer_contract_lines above 0; empty, with no implement handover or "
                                          "no saved diffs, counts as no change)"]  # fmt: skip
    unknown: Annotated[int, "of those, what happened to the tests isn't known (a handover's diffs or the final code "
                            "not saved): in no count below"]  # fmt: skip
    no_test_changed: Annotated[int, "no contract test itself was removed or altered: only lines around them or "
                                    "non-.py files changed, such as those the test run rewrites"]  # fmt: skip
    tests_changed: Annotated[int, "tests were removed or altered"]
    all_removed: Annotated[int, "of those, every contract test was removed"]
    all_back: Annotated[int, "of tests_changed, every removed or altered test was back at the end: a test of its name, "
                             "not the implementer's altered version"]  # fmt: skip
    all_back_identical: Annotated[int, "of those, every one with the contract's text"]
    some_back: Annotated[int, "some were back, not all"]
    none_back: Annotated[int, "none was back"]
    none_back_resolved: Annotated[int, "of those, the task was resolved anyway (the hidden tests decide)"]
    tests_removed: Annotated[int, "of contract_file_changed, at least one test was removed"]
    git_unknown: Annotated[int, "of those, whether the implementer ran git stash or git checkout isn't known (no "
                                "opencode.db): in no count below"]  # fmt: skip
    git_stash: Annotated[int, "of those, the implementer ran git stash"]
    git_checkout: Annotated[int, "of those, it ran git checkout"]
    git_either: Annotated[int, "of those, it ran one of the two"]


def contract_change_row(variant: str, trials: list[Row]) -> ContractChangeRow:
    changed = [r for r in trials if (r.get("implementer_contract_lines") or 0) > 0]

    def known(r: Row) -> bool:
        removed, altered = r.get("contract_tests_removed"), r.get("contract_tests_altered")
        return removed is not None and altered is not None and (
            removed + altered == 0 or r.get("contract_tests_back") is not None)  # fmt: skip

    def touched(r: Row) -> int:
        return r["contract_tests_removed"] + r["contract_tests_altered"]

    counted = [r for r in changed if known(r)]
    tests_changed = [r for r in counted if touched(r)]
    all_back = [r for r in tests_changed if r["contract_tests_back"] == touched(r)]
    none_back = [r for r in tests_changed if r["contract_tests_back"] == 0]
    tests_removed = [r for r in counted if r["contract_tests_removed"]]
    git_known = [r for r in tests_removed if r.get("implementer_git_stash") is not None]
    stash = [bool(r["implementer_git_stash"]) for r in git_known]
    checkout = [bool(r.get("implementer_git_checkout")) for r in git_known]
    return ContractChangeRow(
        variant=variant, trials=len(trials), contract_file_changed=len(changed), unknown=len(changed) - len(counted),
        no_test_changed=len(counted) - len(tests_changed), tests_changed=len(tests_changed),
        all_removed=sum(r["contract_tests_removed"] == r["contract_tests"] for r in tests_changed),
        all_back=len(all_back),
        all_back_identical=sum(r["contract_tests_back_identical"] == touched(r) for r in all_back),
        some_back=len(tests_changed) - len(all_back) - len(none_back), none_back=len(none_back),
        none_back_resolved=sum(bool(solved(r)) for r in none_back), tests_removed=len(tests_removed),
        git_unknown=len(tests_removed) - len(git_known), git_stash=sum(stash), git_checkout=sum(checkout),
        git_either=sum(a or b for a, b in zip(stash, checkout, strict=True)),
    )  # fmt: skip


def contract_change_rows(study: Study) -> list[ContractChangeRow]:
    variants = [v for v in TESTS_FIRST if v in study.variants]
    rows = [contract_change_row(v, study.trials_of(v)) for v in variants]
    if len(variants) > 1:
        rows.append(contract_change_row("all", [r for v in variants for r in study.trials_of(v)]))
    return rows


# ------------------------------------------------------------------------- after the first correct return


@dataclass
class AfterCorrectRow:
    """after-correct-return.tsv: what the frontier agent processed after the first correct return, by its cell."""

    variant: Annotated[str, "the variant"]
    cell: Annotated[str, "the first correct return's cell"]
    trials: Annotated[int, "trials in it with a known value, of all repetitions"]
    median_tokens: Annotated[float | None, "those trials' median frontier context processed after the first correct "
                                           "return"]  # fmt: skip
    mean_tokens: Annotated[float | None, "its mean"]


def after_correct_rows(study: Study) -> list[AfterCorrectRow]:
    rows = []
    for v in [x for x in study.variants if x != B]:
        trials = [r for r in study.trials_of(v) if first_correct(r)]
        for cell in CELLS:
            known = [r["frontier_after_first_correct"] for r in trials if r["first_correct_cell"] == cell
                     and r.get("frontier_after_first_correct") is not None]  # fmt: skip
            rows.append(AfterCorrectRow(variant=v, cell=cell, trials=len(known),
                                        median_tokens=median(known) if known else None,
                                        mean_tokens=mean(known) if known else None))  # fmt: skip
    return rows
