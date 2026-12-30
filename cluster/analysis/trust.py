"""Trust in correct and wrong returns, and the contract tests (analysis-plan.md, the sections of these names), from
the measures' per-trial columns (measures/README.md, "Returns: checked and kept" and "Per trial").

- **The four cells per variant,** for each trial's first correct return and for its wrong last return: accepted,
  overrode unchecked, checked and kept, checked and changed. A trial whose cell isn't known (a time-out or cap hit
  before any reaction, or no saved diffs) is left out, counted. Under-reliance is the right-hand column of the correct
  returns, over-reliance the measures' flag on the wrong last return (the cell "accepted", with no implement handover
  after it).
- **Shares** per variant, each with a 95 % interval from resampling tasks: the trust measures, broke correct code,
  accepted but wrong, no return re-checked (a description of checking since ticket 35: P1's manipulation check is
  correct returns kept), and the acceptance rate pooled over all returns.
- **Comparisons of shares** between the two variants of each comparison: over all trials with a value, tasks
  resampled, and again over the tasks where both variants had one (the plan: the tasks with a correct return differ).
- **Contract validity** (P3, P4) as a range: "can't be judged" counted as valid at the high end and as not valid at the
  low end; also from the official fix alone, and for the tasks that define names or acceptance criteria.
- **After the first correct return:** the frontier context processed from it to the trial's end, by its cell (the
  plan: "its cost is reported as the frontier context processed after the first correct return").
"""

from collections.abc import Callable
from dataclasses import dataclass
from statistics import mean, median
from typing import Annotated

from analysis import stats
from analysis.compare import ALL_TASKS, COMPARISONS, NOISE, B, holds, name, paired, ran
from analysis.load import Row, Study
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
                           "the wrong last return was accepted and no implement handover followed"),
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
    trials: Annotated[int, "trials with such a return in a cell"]
    left_out: Annotated[int, "trials with one, left out: a time-out or cap hit before any reaction, or its cell "
                             "unknown (no saved diffs)"]  # fmt: skip
    accepted: Annotated[int, "not checked, kept"]
    overrode_unchecked: Annotated[int, "not checked, changed or sent back"]
    checked_and_kept: Annotated[int, "checked, kept (for a wrong return: a check that missed the fault)"]
    checked_and_changed: Annotated[int, "checked, changed or sent back"]
    reliance: Annotated[float | None, "correct: under-reliance (right-hand column); wrong: over-reliance"]
    low: Annotated[float | None, "its 95 % interval, trials resampled"]
    high: Annotated[float | None, "the interval's upper end"]


def share_interval(values: list[bool], label: str) -> stats.Bootstrap:
    return stats.mean_interval([float(x) for x in values], label) if values else stats.Bootstrap(None, None, 0)


def cell_rows(study: Study) -> list[CellRow]:
    rows = []
    for v in [x for x in study.variants if x != B]:
        trials = study.trials_of(v)
        for kind in (CORRECT, WRONG):
            if kind == CORRECT:
                had = [r for r in trials if r.get("first_correct_return") is not None]
                counted = [r for r in had if first_correct(r)]
                cells = [r["first_correct_cell"] for r in counted]
                flags = [bool(r["under_reliance"]) for r in counted]
            else:
                had = [r for r in trials if r.get("last_return_correct") is False]
                counted = [r for r in had if wrong_last(r)]
                cells = [r["last_return_cell"] for r in counted]
                flags = [bool(r["over_reliance"]) for r in counted]
            b = share_interval(flags, f"cells|{v}|{kind}")
            accepted, overrode, kept, changed = (cells.count(c) for c in CELLS)
            rows.append(CellRow(variant=v, returns=kind, trials=len(counted), left_out=len(had) - len(counted),
                                accepted=accepted, overrode_unchecked=overrode, checked_and_kept=kept,
                                checked_and_changed=changed, reliance=sum(flags) / len(flags) if flags else None,
                                low=b.low, high=b.high))  # fmt: skip
    return rows


# --------------------------------------------------------------------------------------------------- shares


@dataclass
class ShareRow:
    """One share in one variant: shares.tsv."""

    variant: Annotated[str, "the variant"]
    measure: Annotated[str, "the share (report.md, under the table, says what each one is)"]
    count: Annotated[int, "trials (for the acceptance rate: returns) where it holds"]
    of: Annotated[int, "trials with a value (returns in a cell, for the acceptance rate)"]
    share: Annotated[float | None, "count / of"]
    low: Annotated[float | None, "its 95 % interval, trials resampled"]
    high: Annotated[float | None, "the interval's upper end"]


def pooled_share(pairs: list[tuple[int, int]]) -> float | None:
    """(returns accepted, returns in a cell) per trial, pooled: Σ accepted / Σ in a cell."""
    whole = sum(n for _, n in pairs)
    return sum(a for a, _ in pairs) / whole if whole else None


def share_rows(study: Study) -> list[ShareRow]:
    rows = []
    for v in study.variants:
        trials = study.trials_of(v)
        for measure, share in SHARES.items():
            values = [bool(x) for x in (share.value(r) for r in trials) if x is not None]
            if values:
                b = share_interval(values, f"share|{v}|{measure}")
                rows.append(ShareRow(variant=v, measure=measure, count=sum(values), of=len(values),
                                     share=sum(values) / len(values), low=b.low, high=b.high))  # fmt: skip
        pooled = [(r["accepted_returns"], r["returns"] - (r.get("returns_cut_off") or 0)) for r in trials
                  if r.get("acceptance_rate") is not None]  # fmt: skip
        if pooled and sum(n for _, n in pooled):
            b = stats.bootstrap(len(pooled), lambda idx, pooled=pooled: pooled_share([pooled[i] for i in idx]),
                                f"share|{v}|{ACCEPTANCE_RATE}")  # fmt: skip
            rows.append(ShareRow(variant=v, measure=ACCEPTANCE_RATE, count=sum(a for a, _ in pooled),
                                 of=sum(n for _, n in pooled), share=pooled_share(pooled), low=b.low,
                                 high=b.high))  # fmt: skip
    return rows


@dataclass
class ShareComparison:
    """One share compared between the two variants of a comparison: share-comparisons.tsv."""

    check: Annotated[str, f"'{ALL}' (tasks resampled), or '{BOTH}' (paired)"]
    comparison: Annotated[str, "first-named variant vs the second"]
    measure: Annotated[str, "the share, as in shares.tsv"]
    trials_a: Annotated[int, "trials of the first-named variant with a value"]
    trials_b: Annotated[int, "the same, the second"]
    share_a: Annotated[float | None, "its share in the first-named variant"]
    share_b: Annotated[float | None, "in the second"]
    difference_points: Annotated[float | None, "share_a - share_b, in percentage points"]
    low: Annotated[float | None, "its 95 % interval"]
    high: Annotated[float | None, "the interval's upper end"]
    noise: Annotated[str, f"'{NOISE}': the interval holds 0"]


def compare_share(study: Study, pair: tuple[str, str], measure: str) -> list[ShareComparison]:
    value = SHARES[measure].value
    label = f"shares|{name(pair)}|{measure}"
    got: dict[str, dict[str, bool]] = {}
    for v in pair:
        values = {t: value(study.trials[(t, v)]) for t in study.task_names(*pair) if study.counted(t, v)}
        got[v] = {t: bool(x) for t, x in values.items() if x is not None}
    if not got[pair[0]] and not got[pair[1]]:
        return []
    used = sorted(set(got[pair[0]]) | set(got[pair[1]]))

    def diff(idx: list[int]) -> float | None:
        a = [got[pair[0]][used[i]] for i in idx if used[i] in got[pair[0]]]
        b = [got[pair[1]][used[i]] for i in idx if used[i] in got[pair[1]]]
        return 100 * (sum(a) / len(a) - sum(b) / len(b)) if a and b else None

    shares = [sum(got[v].values()) / len(got[v]) if got[v] else None for v in pair]
    estimate = diff(list(range(len(used))))
    b = stats.bootstrap(len(used), diff, label) if estimate is not None else stats.Bootstrap(None, None, 0)
    rows = [ShareComparison(ALL, name(pair), measure, len(got[pair[0]]), len(got[pair[1]]), shares[0], shares[1],
                            estimate, b.low, b.high, NOISE if holds(b.low, b.high, 0.0) else "")]  # fmt: skip
    p = paired(study, pair, value, positive=False)
    if p.tasks:
        d = [100 * (float(x) - float(y)) for x, y in zip(p.a, p.b, strict=True)]
        b = stats.mean_interval(d, label + "|both")
        rows.append(ShareComparison(BOTH, name(pair), measure, len(p.tasks), len(p.tasks), mean(p.a), mean(p.b),
                                    mean(d), b.low, b.high, NOISE if holds(b.low, b.high, 0.0) else ""))  # fmt: skip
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
    trials: Annotated[int, "the variant's trials that count (not unrunnable)"]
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


# ------------------------------------------------------------------------- after the first correct return


@dataclass
class AfterCorrectRow:
    """after-correct-return.tsv: what the frontier agent processed after the first correct return, by its cell."""

    variant: Annotated[str, "the variant"]
    cell: Annotated[str, "the first correct return's cell"]
    trials: Annotated[int, "trials in it with a known value"]
    median_tokens: Annotated[float | None, "median frontier context processed after the first correct return"]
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
