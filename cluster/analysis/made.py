"""Made-up measures tables, shaped like the real ones, with effects built in (ticket 27): the analysis has to find
them.

    python -m analysis.made OUT_DIR [--tasks N] [--seed TEXT] [--repetitions N]

writes, below OUT_DIR, what a study of N repetitions (one by default) and its calibration batch would give:
- main/trials.tsv, main/handovers.tsv and main/returns.tsv, every column of the measures' own tables
  (measures/tables.py), for the first N main tasks (all 91 by default) in all six variants; main/attempts.tsv, the
  repetition's attempts (run/ledger.py), some trials retried and a few unrunnable;
- main-2/, main-3/, …: the same for the other repetitions, the same tasks and effects with new run-to-run noise;
- calibration-1/ and calibration-2/: all six variants twice on the first 20 of those tasks, the same tasks and effects
  with new run-to-run noise;
- effects.tsv: the effects built in (EFFECTS below).

A trial's tokens are its task's own size × its variant's effect × the effect differing on that task (spread 0.2 on the
log scale) × its run's noise (spread 0.35), so a comparison's log ratios spread by about 0.57, near the plan's 0.6.
Its name is its task and variant, as in the real tables: the same in every repetition. Each implement return's row, the
tokens after the last one and what the implementer did to the contract tests (ticket main-runs/03) come from a random
generator of their own, so the numbers above are the same as before them. The main agent's tokens by type of work
(ticket main-runs/05) are fixed shares of its tokens, drawn from no generator, the rest of them other work.
"""

import argparse
import math
import random
from pathlib import Path

from analysis.compare import B
from analysis.load import TASKS, column_types
from bundle.variant_configs import ROLES, TESTS_FIRST, VARIANTS
from measures.handovers import HandoverMeasures
from measures.returns import ACCEPTED, CELLS, CHECKED_CHANGED, CHECKED_KEPT, OVERRODE, ReturnRow
from measures.tables import TRIAL_ROWS, columns_of
from measures.work import FRONTIER_TYPES
from parser.__main__ import read_table, write_table
from run.ledger import AttemptRow

FRONTIER = {"b": 1.0, "p0": 0.70, "p1": 0.70 * 0.90, "p2": 0.70, "p3": 0.70 * 0.85, "p4": 0.70 * 0.85}
SUBAGENT = {"p0": 1.0, "p1": 1.0, "p2": 1.30, "p3": 1.30 * 1.20, "p4": 1.30 * 1.20 * 1.30}
SETUP = {"p0": 0.30, "p1": 0.30, "p2": 0.36, "p3": 0.45, "p4": 0.38}  # setup's share of the frontier tokens
SOLVED = {"b": 0.62, "p0": 0.57, "p1": 0.55, "p2": 0.57, "p3": 0.60, "p4": 0.57}
CORRECT_CELLS = {"p0": (0.15, 0.10, 0.35, 0.40), "p1": (0.15, 0.05, 0.70, 0.10), "p2": (0.15, 0.10, 0.35, 0.40),
                 "p3": (0.20, 0.05, 0.55, 0.20), "p4": (0.20, 0.05, 0.50, 0.25)}  # fmt: skip
WRONG_CELLS = {"p0": (0.20, 0.10, 0.30, 0.40), "p1": (0.20, 0.10, 0.30, 0.40), "p2": (0.20, 0.10, 0.30, 0.40),
               "p3": (0.20, 0.10, 0.30, 0.40), "p4": (0.20, 0.10, 0.30, 0.40)}  # fmt: skip
# P1 checks as P0 does, and keeps more correct returns (its line since ticket 35)
NO_RECHECK = {"p0": 0.15, "p1": 0.15, "p2": 0.15, "p3": 0.10, "p4": 0.10}
VALIDITY = {"p3": (0.65, 0.25, 0.10), "p4": (0.35, 0.50, 0.15)}  # valid, not valid, can't be judged
BRIEF = {"p0": 300, "p1": 300, "p2": 700, "p3": 800, "p4": 750}
WORK_SHARES = {  # the main agent's tokens by type of work (measures/work.py), as shares; other work has the rest
    "b": {"exploring": 0.76, "fixed_overhead": 0.085, "editing": 0.135},
    "p": {"exploring": 0.40, "checking": 0.30, "fixed_overhead": 0.10, "editing": 0.06, "redo": 0.04,
          "briefing": 0.02, "reading_returns": 0.02},
    "contract": {"contract_tests": 0.05},  # P3 and P4, out of exploring
}  # fmt: skip
INTERACTION, RUN_NOISE = 0.20, 0.35
CALIBRATION_TASKS = 20

EFFECTS = [
    ("frontier_total ratio", "P0 vs B", 0.70), ("frontier_total ratio", "P1 vs P0", 0.90),
    ("frontier_total ratio", "P2 vs P0", 1.0), ("frontier_total ratio", "P3 vs P2", 0.85),
    ("frontier_total ratio", "P4 vs P3", 1.0), ("subagent_total ratio", "P1 vs P0", 1.0),
    ("subagent_total ratio", "P2 vs P0", 1.30), ("subagent_total ratio", "P3 vs P2", 1.20),
    ("subagent_total ratio", "P4 vs P3", 1.30), ("setup_tokens ratio", "P2 vs P0", 1.20),
    ("setup_tokens ratio", "P3 vs P2", 0.85 * 0.45 / 0.36), ("setup_tokens ratio", "P4 vs P3", 0.38 / 0.45),
    ("correct returns kept, share", "P1", 0.85), ("correct returns kept, share", "P0", 0.50),
    ("contract valid (low end), share", "P3", 0.65), ("contract valid (low end), share", "P4", 0.35),
    ("run noise, SD of one run's log tokens", "every variant", RUN_NOISE),
    ("the effect differing between tasks, SD per variant", "every variant", INTERACTION),
]  # fmt: skip


def work_tokens(frontier: int, variant: str) -> dict[str, int]:
    """The main agent's tokens by type of work: WORK_SHARES of its tokens, other work the rest."""
    shares = dict(WORK_SHARES["b" if variant == B else "p"])
    if variant in TESTS_FIRST:
        shares |= WORK_SHARES["contract"]
        shares["exploring"] -= WORK_SHARES["contract"]["contract_tests"]
    found = {f"frontier_{t}_tokens": round(frontier * share) for t, share in shares.items()}
    return {f"frontier_{t}_tokens": 0 for t in FRONTIER_TYPES} | found | {
        "frontier_other_tokens": frontier - sum(found.values())}  # fmt: skip


def pick(rng: random.Random, options: tuple[str, ...], weights: tuple[float, ...]) -> str:
    return rng.choices(options, weights)[0]


def blank(kinds: dict[str, type]) -> dict:
    return {c: "" if k is str else None for c, k in kinds.items()}


class Maker:
    def __init__(self, tasks: list[str], seed: str):
        self.tasks = tasks
        self.rng = random.Random(f"made:{seed}")
        r = self.rng
        self.size = {t: (math.exp(r.gauss(math.log(3e6), 1.0)), math.exp(r.gauss(math.log(4e6), 1.0))) for t in tasks}
        self.ease = {t: r.random() for t in tasks}
        self.differs = {(t, v): (r.gauss(0, INTERACTION), r.gauss(0, INTERACTION)) for t in tasks for v in VARIANTS}
        self.kinds = column_types(*TRIAL_ROWS)

    def trial(self, task: str, variant: str, rng: random.Random, name: str) -> tuple[dict, list[dict]]:
        row = blank(self.kinds) | {"trial": name, "task": task, "variant": variant, "flags": ""}
        p = variant != B
        stop = pick(rng, ("finished", "time-out", "cap hit", "infrastructure"), (0.91, 0.04, 0.035, 0.015))
        row["stop_reason"] = stop
        if stop == "infrastructure":
            return row, []
        f_size, s_size = self.size[task]
        f_diff, s_diff = self.differs[(task, variant)]
        frontier = round(f_size * FRONTIER[variant] * math.exp(f_diff + rng.gauss(0, RUN_NOISE)))
        handover = p and rng.random() > 0.03
        sub = round(s_size * SUBAGENT[variant] * math.exp(s_diff + rng.gauss(0, RUN_NOISE))) if handover else 0
        solved = self.ease[task] + rng.gauss(0, 0.12) < SOLVED[variant] + 0.0
        f_comp, s_comp = round(frontier * 0.03), round(sub * 0.05)
        row |= {"reward": 1.0 if solved else 0.0, "resolved": solved,
                "collection_error": (not solved) and rng.random() < 0.03, "manipulation_check": True,
                "relay_agrees": stop != "time-out", "frontier_total": frontier, "subagent_total": sub,
                "frontier_input": round(frontier * 0.03), "frontier_cached_input": round(frontier * 0.96),
                "frontier_output": round(frontier * 0.004), "frontier_reasoning": round(frontier * 0.006),
                "subagent_output": round(sub * 0.004), "subagent_reasoning": round(sub * 0.002),
                "frontier_cached_offline": frontier - f_comp, "subagent_cached_offline": sub - s_comp,
                "frontier_uncached_offline": f_comp - round(frontier * 0.004) - round(frontier * 0.006),
                "subagent_uncached_offline": s_comp - round(sub * 0.004) - round(sub * 0.002),
                "frontier_computed": f_comp, "subagent_computed": s_comp,
                "compute_pflop": 2 * (18e9 * f_comp + 3e9 * s_comp) / 1e15, "calls_without_counts": 0}  # fmt: skip
        row |= work_tokens(frontier, variant)
        if not p:
            row |= {"offloadable_share": rng.uniform(0.5, 0.95)}
            return row, []
        k = rng.choice((1, 1, 2, 3)) if handover else 0
        row |= {"implement_handovers": k, "explore_handovers": rng.choice((0, 1, 2)) if handover else 0,
                "test_handovers": 1 if "test" in ROLES[variant] and handover else 0, "returns": k,
                "returns_cut_off": 1 if stop == "time-out" and k else 0, "setup_tokens": round(
                    frontier * SETUP[variant] * math.exp(rng.gauss(0, 0.2))) if k else None,
                "subagent_share": rng.uniform(0.3, 1.0) if k else None,
                "shell_write_violations": 0 if rng.random() < 0.9 else 1,
                "no_recheck": rng.random() < NO_RECHECK[variant] if k else None}  # fmt: skip
        if k:
            self.reliance(row, variant, k, solved, frontier, stop, rng)
        handovers = self.handovers(row, variant, rng)
        return row, handovers

    def reliance(self, row: dict, v: str, k: int, solved: bool, frontier: int, stop: str, rng: random.Random) -> None:
        accepted = sum(rng.random() < CORRECT_CELLS[v][0] for _ in range(k - row["returns_cut_off"]))
        counted = k - row["returns_cut_off"]
        row |= {"accepted_returns": accepted, "acceptance_rate": accepted / counted if counted else None,
                "checked_returns": k - accepted}  # fmt: skip
        if solved and rng.random() < 0.85:
            cell = pick(rng, CELLS, CORRECT_CELLS[v])
            cut = stop in ("time-out", "cap hit") and rng.random() < 0.5
            row |= {"first_correct_return": rng.randint(1, k), "first_correct_cell": cell,
                    "under_reliance": None if cut else cell in ("overrode unchecked", "checked and changed"),
                    "frontier_after_first_correct": round(frontier * rng.uniform(0.05, 0.5)),
                    "last_return_correct": True, "broke_correct_code": False, "accepted_but_wrong": False}
        elif not solved:
            cell = pick(rng, CELLS, WRONG_CELLS[v])
            cut = stop in ("time-out", "cap hit")
            row |= {"last_return_correct": False, "last_return_cell": cell,
                    "over_reliance": None if cut else cell in (ACCEPTED, CHECKED_KEPT),
                    "accepted_but_wrong": cell == "accepted", "broke_correct_code": None}  # fmt: skip
            if rng.random() < 0.1:
                row |= {"first_correct_return": 1, "first_correct_cell": "checked and changed",
                        "under_reliance": True, "broke_correct_code": True,
                        "frontier_after_first_correct": round(frontier * 0.3)}  # fmt: skip
        if v in VALIDITY:
            verdict = pick(rng, ("valid", "not valid", "can't be judged"), VALIDITY[v])
            strict = verdict if verdict != "valid" or rng.random() < 0.5 else "not valid"
            row |= {"contract_validity": verdict, "contract_validity_official_only": strict,
                    "contract_weak": "implement-1" if verdict == "valid" and rng.random() < 0.2 else "",
                    "contract_strict": "implement-1" if verdict == "valid" and rng.random() < 0.1 else ""}

    def handovers(self, row: dict, v: str, rng: random.Random) -> list[dict]:
        kinds = column_types(HandoverMeasures)
        roles = ["explore"] * (row["explore_handovers"] or 0) + ["test"] * (row["test_handovers"] or 0) + [
            "implement"] * (row["implement_handovers"] or 0)
        rows = []
        for n, role in enumerate(roles, start=1):
            rows.append(blank(kinds) | {"trial": row["trial"], "handover": n, "role": role, "started": True,
                                        "status": "completed", "resumed": False,
                                        "brief_tokens": round(BRIEF[v] * math.exp(rng.gauss(0, 0.3))),
                                        "return_tokens": round(400 * math.exp(rng.gauss(0, 0.4))),
                                        "wait_ms": round(240_000 * math.exp(rng.gauss(0, 0.5))),
                                        "re_prompts": 1 if rng.random() < 0.05 else 0})  # fmt: skip
        if rng.random() < 0.05:
            rows.append(blank(kinds) | {"trial": row["trial"], "handover": len(rows) + 1, "role": "implement",
                                        "started": False, "status": "error", "resumed": False})  # fmt: skip
        return rows


def return_rows(trials: list[dict], rng: random.Random) -> list[dict]:
    """Each trial's implement returns, as returns.tsv has them: the accepted ones first, the first correct and the last
    return in their cells. Also fills in the trials' tokens after the last return and, in P3 and P4, what the
    implementer did to the contract tests."""
    kinds = column_types(ReturnRow)
    rows = []
    for t in trials:
        k = t.get("returns") or 0
        if not k:
            continue
        cut = t.get("returns_cut_off") or 0
        cells = [ACCEPTED] * (t.get("accepted_returns") or 0)
        cells += [pick(rng, CELLS[1:], (0.15, 0.40, 0.45)) for _ in range(k - len(cells))]
        if t.get("first_correct_return"):
            cells[t["first_correct_return"] - 1] = t["first_correct_cell"]
        if t.get("last_return_cell"):
            cells[-1] = t["last_return_cell"]
        for number, cell in enumerate(cells, start=1):
            lines = 0 if rng.random() < 0.03 else rng.randint(1, 150)
            changed = cell in (OVERRODE, CHECKED_CHANGED)
            redid = changed and rng.random() < 0.95
            rows.append(blank(kinds) | {
                "trial": t["trial"], "variant": t["variant"], "handover": number, "number": number, "last": number == k,
                "files": 1, "lines": lines, "cut_off": number == k and cut > 0, "checked": cell not in (ACCEPTED,
                OVERRODE), "redid": redid, "redid_lines": rng.randint(1, lines) if redid and lines else 0,
                "redelegated": changed and not redid, "kept": not changed, "cell": cell, "status": "", "hidden": ""})
        t["frontier_after_last_return"] = round(t["frontier_total"] * rng.uniform(0.02, 0.5))
        if t["variant"] in TESTS_FIRST:
            n = rng.randint(1, 8)
            touched = rng.random() < 0.15
            removed = rng.choice((0, 1, n)) if touched else 0
            altered = rng.randint(0, n - removed) if touched else 0
            back = rng.randint(0, removed + altered)
            t |= {"implementer_contract_lines": rng.randint(1, 30) if touched else 0, "contract_tests": n,
                  "contract_tests_removed": removed, "contract_tests_altered": altered, "contract_tests_back": back,
                  "contract_tests_back_identical": rng.randint(0, back), "implementer_git_stash": rng.random() < 0.3,
                  "implementer_git_checkout": rng.random() < 0.3}  # fmt: skip
    return rows


def attempt_rows(trials: list[dict], rng: random.Random) -> list[dict]:
    kinds = column_types(AttemptRow)
    rows = []
    for t in trials:
        n = 3 if t["stop_reason"] == "infrastructure" else 2 if rng.random() < 0.04 else 1
        for attempt in range(1, n + 1):
            last = attempt == n
            stop = t["stop_reason"] if last else "infrastructure"
            rows.append(blank(kinds) | {
                "trial": f"{t['task']}__{t['variant']}", "task": t["task"], "variant": t["variant"], "attempt": attempt,
                "stop_reason": stop, "detail": "own end" if stop == "finished" else "server down: glm" if
                stop == "infrastructure" else stop, "seconds": rng.randint(60, 3000), "agent_ran": True,
                "frontier_total": (t["frontier_total"] or 0) if last else rng.randint(10_000, 2_000_000),
                "subagent_total": (t["subagent_total"] or 0) if last else rng.randint(0, 2_000_000),
                "started_at": "2026-12-06T10:00:00+00:00", "ended_at": "2026-12-06T10:30:00+00:00",
            })  # fmt: skip
    return rows


def write_study(folder: Path, trials: list[dict], handovers: list[dict], returns: list[dict]) -> None:
    write_table(folder / "trials.tsv", columns_of("trials"), trials)
    write_table(folder / "handovers.tsv", columns_of("handovers"), handovers)
    write_table(folder / "returns.tsv", columns_of("returns"), returns)


def make(out: Path, n: int = 91, seed: str = "1", repetitions: int = 1) -> None:
    tasks = [r["task"] for r in read_table(TASKS / "task-list.tsv") if r["role"] == "main"][:n]
    maker = Maker(tasks, seed)
    passes = ["main", *(f"main-{i}" for i in range(2, repetitions + 1))]
    for folder, chosen, noise in (*((name, tasks, name) for name in passes),
                                ("calibration-1", tasks[:CALIBRATION_TASKS], "round 1"),
                                ("calibration-2", tasks[:CALIBRATION_TASKS], "round 2")):  # fmt: skip
        rng = random.Random(f"made:{seed}:{noise}")
        trials, handovers = [], []
        for task in chosen:
            for v in VARIANTS:
                row, hs = maker.trial(task, v, rng, f"{task}__{v}")
                trials.append(row)
                handovers += hs
        returns = return_rows(trials, random.Random(f"made:{seed}:{noise}:returns"))
        write_study(out / folder, trials, handovers, returns)
        if folder in passes:
            write_table(out / folder / "attempts.tsv", list(column_types(AttemptRow)), attempt_rows(trials, rng))
    write_table(out / "effects.tsv", ["what", "where", "built in"],
                [{"what": w, "where": c, "built in": x} for w, c, x in EFFECTS])  # fmt: skip


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m analysis.made", description=__doc__.split("\n\n")[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--tasks", type=int, default=91)
    parser.add_argument("--seed", default="1")
    parser.add_argument("--repetitions", type=int, default=1)
    a = parser.parse_args()
    make(a.out, a.tasks, a.seed, a.repetitions)
    print(f"made-up tables in {a.out}")
