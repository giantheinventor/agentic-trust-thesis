"""How the main agent reacted to returns (ticket main-runs/03), over the trials of all repetitions, from the measures'
returns.tsv and trials.tsv. Counts that describe trials, per P variant and for all of them together.

- **The first brief only unlocked the editing tools:** the first implement return changed no code (lines 0), and the
  subagent wrote none of the final code (subagent_share 0). The edit lock lifts with the first return (decisions.md,
  "Edit lock"), so such a brief got the main agent its editing tools, and it wrote the code itself.
- **Kept without a check:** implement returns in the cell accepted, over all in a cell that no time-out or cap hit cut
  off (shares.tsv's acceptance rate, per variant).
- **The changes behind under-reliance:** each trial whose first correct return wasn't kept (under_reliance), by that
  return's row of returns.tsv: edited if the main agent changed its lines (redid), else sent back (only the next
  implement handover changed them); for the edited ones, how many of the return's lines it changed (redid_lines of
  lines), and whether the task was resolved at the end.
- **What came of the wrong last return:** changed or sent back, against kept (checked or not), and whether the task was
  resolved at the end. The trials are trust.tsv's: its cell known and no time-out or cap hit cutting it off (your
  choice, 2026-12-16), since a return a time-out cut off was kept only because the trial stopped.
- **Over-reliance by how often B resolved the task:** a task's share of B's trials that resolved it, over all
  repetitions; over-reliance (trust.tsv's) on the tasks B resolved in at least half its trials, on the others, and on
  those B never resolved (a part of the others). On a task B never resolves, a kept wrong return may be all the
  subagent could do; on one B usually resolves, the main agent could have done better.
- **What changing a return costs, within a task:** the main agent's tokens after the return, to the trial's end, in the
  trials that changed it over those that kept it, on the same task, for the first correct return
  (frontier_after_first_correct) and the wrong last return (frontier_after_last_return). A task's value per side is the
  geometric mean of its trials; the estimate is the geometric mean of the tasks' ratios, over the tasks with both, with
  an interval that redraws those tasks. Comparing within a task keeps hard tasks, which are changed more and cost more
  anyway, from making changing look dear. A trial with no tokens after the return leaves (a ratio needs more than 0).
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from statistics import median
from typing import Annotated

from analysis import stats
from analysis.compare import NOISE, B, holds, per_trial, task_parts
from analysis.load import Row, Study, by_task, solved
from analysis.trust import CORRECT, WRONG, first_correct, wrong_last
from measures.returns import ACCEPTED, CHECKED_KEPT

ALL_VARIANTS = "all"  # the P variants together
AT_LEAST_HALF, FEWER, NEVER = ("B resolved it in at least half its trials", "B resolved it in fewer than half",
                               "B never resolved it")  # fmt: skip
B_SUBSETS = (AT_LEAST_HALF, FEWER, NEVER)


@dataclass
class ReactionRow:
    """reactions.tsv: one P variant, or all of them."""

    variant: Annotated[str, f"the P variant, or '{ALL_VARIANTS}' (every P variant that ran, together)"]
    trials: Annotated[int, "its trials that count (not unrunnable), of all repetitions: every count is of them"]
    unlock_only: Annotated[int, "trials whose first implement return changed no code and whose subagent wrote none "
                                "of the final code: the first brief only unlocked the main agent's editing "
                                "tools"]  # fmt: skip
    returns: Annotated[int, "their implement returns in a cell, not cut off by a time-out or cap hit"]
    kept_unchecked: Annotated[int, "of those, accepted: kept without a check"]
    correct_changed: Annotated[int, "trials whose first correct return wasn't kept: under-reliance"]
    edited: Annotated[int, "of those, the main agent changed lines of it (its row's redid in returns.tsv)"]
    sent_back: Annotated[int, "the others: only the next implement handover changed them"]
    median_lines_changed: Annotated[float | None, "the edited returns' median lines the main agent changed "
                                                  "(redid_lines)"]  # fmt: skip
    median_lines: Annotated[float | None, "their median lines of code (lines)"]
    at_least_half: Annotated[int, "edited returns with at least half their lines changed"]
    correct_changed_resolved: Annotated[int, "of correct_changed, trials that resolved the task at the end"]
    wrong_changed: Annotated[int, "trials whose wrong last return was changed or sent back, as in trust.tsv: its cell "
                                  "known, and not cut off by a time-out or cap hit"]  # fmt: skip
    wrong_changed_resolved: Annotated[int, "of those, trials that resolved the task at the end"]
    wrong_kept: Annotated[int, "trials whose wrong last return was kept, checked or not (the same trials)"]
    wrong_kept_resolved: Annotated[int, "of those, trials that resolved the task at the end: it was repaired elsewhere"]


def kept(cell: str) -> bool:
    """The return was kept, checked or not: its lines were neither changed nor sent back."""
    return cell in (ACCEPTED, CHECKED_KEPT)


def first_correct_row(study: Study, trial: Row) -> Row | None:
    """The trial's first correct return, its row of returns.tsv."""
    return next((x for x in study.returns_of(trial) if x["number"] == trial.get("first_correct_return")), None)


def half_changed(x: Row) -> bool:
    """The main agent itself changed at least half of the return's lines (a row of returns.tsv). A return without a
    line of code has none to change."""
    return x["lines"] > 0 and x["redid_lines"] >= x["lines"] / 2


def reaction_row(study: Study, variant: str, trials: list[Row]) -> ReactionRow:
    returns = [x for r in trials for x in study.returns_of(r) if x.get("cell") and not x.get("cut_off")]
    unlock = [r for r in trials if r.get("subagent_share") == 0 and any(
        x["number"] == 1 and x.get("lines") == 0 for x in study.returns_of(r))]  # fmt: skip
    changed = [r for r in trials if r.get("under_reliance")]
    first = [x for r in changed if (x := first_correct_row(study, r)) is not None]
    edited = [x for x in first if x.get("redid")]
    wrong = [r for r in trials if wrong_last(r)]
    wrong_kept = [r for r in wrong if kept(r["last_return_cell"])]
    wrong_changed = [r for r in wrong if not kept(r["last_return_cell"])]
    return ReactionRow(
        variant=variant, trials=len(trials), unlock_only=len(unlock), returns=len(returns),
        kept_unchecked=sum(x["cell"] == ACCEPTED for x in returns), correct_changed=len(changed), edited=len(edited),
        sent_back=len(first) - len(edited),
        median_lines_changed=median(x["redid_lines"] for x in edited) if edited else None,
        median_lines=median(x["lines"] for x in edited) if edited else None,
        at_least_half=sum(map(half_changed, edited)),
        correct_changed_resolved=sum(bool(solved(r)) for r in changed), wrong_changed=len(wrong_changed),
        wrong_changed_resolved=sum(bool(solved(r)) for r in wrong_changed), wrong_kept=len(wrong_kept),
        wrong_kept_resolved=sum(bool(solved(r)) for r in wrong_kept),
    )  # fmt: skip


def reaction_rows(study: Study) -> list[ReactionRow]:
    variants = [v for v in study.variants if v != B]
    rows = [reaction_row(study, v, study.trials_of(v)) for v in variants]
    if not variants:
        return rows
    return rows + [reaction_row(study, ALL_VARIANTS, [r for v in variants for r in study.trials_of(v)])]


# ----------------------------------------------------------------------------- over-reliance by how often B resolved


@dataclass
class OverRelianceRow:
    """over-reliance-by-b.tsv: one P variant's over-reliance on one set of tasks."""

    variant: Annotated[str, "the P variant"]
    tasks_subset: Annotated[str, f"'{AT_LEAST_HALF}', '{FEWER}', or '{NEVER}' (a part of the second): B's trials of "
                                 f"the task over all repetitions"]  # fmt: skip
    tasks: Annotated[int, "tasks in the set, of those B ran"]
    trials: Annotated[int, "the variant's trials on them with a value for over-reliance (trust.tsv's wrong last "
                           "returns), of all repetitions"]  # fmt: skip
    over_reliance: Annotated[int, "of those, over-reliance: the wrong last return kept, and the task not resolved"]
    share: Annotated[float | None, "over_reliance / trials"]
    low: Annotated[float | None, "its 95 % interval: tasks resampled, each with all its trials"]
    high: Annotated[float | None, "the interval's upper end"]


def b_shares(study: Study) -> dict[str, float]:
    """Each task's share of B's trials that resolved it (an ungraded time-out or cap hit: not resolved)."""
    shares = {}
    for task, trials in by_task(study.trials_of(B)).items():
        known = [x for x in map(solved, trials) if x is not None]
        if known:
            shares[task] = sum(known) / len(known)
    return shares


def over_reliance_by_b(study: Study) -> list[OverRelianceRow]:
    shares = b_shares(study)
    subsets = {AT_LEAST_HALF: lambda s: s >= 0.5, FEWER: lambda s: s < 0.5, NEVER: lambda s: s == 0}
    rows = []
    for v in [x for x in study.variants if x != B] if shares else []:
        for subset, within in subsets.items():
            tasks = {t for t, s in shares.items() if within(s)}
            parts = task_parts([r for r in study.trials_of(v) if r["task"] in tasks],
                               per_trial(lambda r: r.get("over_reliance")))  # fmt: skip
            b = stats.pooled_interval(parts, f"over-reliance by B|{v}|{subset}")
            rows.append(OverRelianceRow(variant=v, tasks_subset=subset, tasks=len(tasks),
                                        trials=sum(n for _, n in parts), over_reliance=sum(x for x, _ in parts),
                                        share=stats.pooled(parts), low=b.low, high=b.high))  # fmt: skip
    return rows


# ------------------------------------------------------------------------------------ what changing a return costs


@dataclass
class CostRow:
    """cost-of-changing.tsv: one P variant, one kind of return."""

    variant: Annotated[str, "the P variant"]
    returns: Annotated[str, f"'{CORRECT}' (each trial's first, as in trust.tsv) or '{WRONG}' (trust.tsv's too)"]
    measure: Annotated[str, "the measures' column: the main agent's tokens after that return, to the trial's end"]
    trials_changed: Annotated[int, "trials that changed or sent back the return, with tokens after it, of all "
                                    "repetitions"]  # fmt: skip
    trials_kept: Annotated[int, "trials that kept it, checked or not, likewise"]
    tasks: Annotated[int, "tasks with trials of both: the ones compared"]
    estimate: Annotated[float | None, "the geometric mean over those tasks of each task's changed over kept, each side "
                                      "the geometric mean of its trials"]  # fmt: skip
    low: Annotated[float | None, "its 95 % interval: the tasks resampled 10,000 times"]
    high: Annotated[float | None, "the interval's upper end"]
    noise: Annotated[str, f"'{NOISE}': the interval holds 1"]
    median_changed: Annotated[float | None, "the median over all trials that changed it, with tokens after it above 0 "
                                            "(not only those of the tasks with both)"]  # fmt: skip
    median_kept: Annotated[float | None, "the median over all trials that kept it, with tokens after it above 0"]


KINDS: dict[str, tuple[str, Callable[[Row], bool], Callable[[Row], bool]]] = {
    # the kind of return -> the measure, which trials have one, and whether a trial kept it
    CORRECT: ("frontier_after_first_correct", first_correct, lambda r: not r["under_reliance"]),
    WRONG: ("frontier_after_last_return", wrong_last, lambda r: kept(r["last_return_cell"])),
}


def cost_row(study: Study, variant: str, kind: str) -> CostRow:
    measure, has, keeps = KINDS[kind]
    sides: dict[str, dict[bool, list[float]]] = {}  # task -> kept or not -> the trials' tokens
    for r in study.trials_of(variant):
        if has(r) and (r.get(measure) or 0) > 0:
            sides.setdefault(r["task"], {True: [], False: []})[keeps(r)].append(r[measure])
    logs = [math.log(stats.geometric_mean(s[False]) / stats.geometric_mean(s[True])) for s in sides.values()
            if s[True] and s[False]]  # fmt: skip
    after_changed, after_kept = ([x for s in sides.values() for x in s[k]] for k in (False, True))
    row = CostRow(variant=variant, returns=kind, measure=measure, trials_changed=len(after_changed),
                  trials_kept=len(after_kept), tasks=len(logs), estimate=None, low=None, high=None, noise="",
                  median_changed=median(after_changed) if after_changed else None,
                  median_kept=median(after_kept) if after_kept else None)  # fmt: skip
    if logs:
        b = stats.ratio_interval(logs, f"cost of changing|{variant}|{kind}")
        row.estimate, row.low, row.high = stats.geometric_mean_ratio(logs), b.low, b.high
    row.noise = NOISE if holds(row.low, row.high, 1.0) else ""
    return row


def cost_of_changing(study: Study) -> list[CostRow]:
    return [cost_row(study, v, kind) for v in study.variants if v != B for kind in KINDS]
