"""The cost–quality plot (analysis-plan.md, "Other measures", Secondary): one point per variant, its compute cost per
task against its share of solved tasks, each from its tasks' averages over the repetitions and with its 95 % interval
from resampling tasks.

- cost-quality.tsv holds the points (the plot's table view); cost-quality.svg draws them.
- x is the geometric mean of compute cost per task (PFLOP: 2 × active parameters × computed tokens, both agents) on a
  log scale, since tasks differ by orders of magnitude; y the mean over tasks of the share of trials that solved it.
- Six variants are too many to tell apart by colour, so every point has the same colour and its variant's name beside
  it; each point's <title> is its tooltip in a browser.
"""

import math
from dataclasses import dataclass
from html import escape
from typing import Annotated

from analysis import stats
from analysis.compare import column, task_values
from analysis.load import Study, solved

SURFACE, TEXT, TEXT_2, GRID, SERIES = "#ffffff", "#191919", "#666666", "#e5e5e5", "#257de0"
WIDTH, HEIGHT = 640, 420
LEFT, RIGHT, TOP, BOTTOM = 64, 24, 48, 56


@dataclass
class PointRow:
    """cost-quality.tsv: one variant's point."""

    variant: Annotated[str, "the variant"]
    compute_trials: Annotated[int, "its trials that count (not unrunnable) with a known compute cost, of all "
                                   "repetitions"]  # fmt: skip
    compute_pflop: Annotated[float | None, "geometric mean over tasks of compute cost, PFLOP, each task's the "
                                           "geometric mean of its trials"]  # fmt: skip
    compute_low: Annotated[float | None, "its 95 % interval, tasks resampled"]
    compute_high: Annotated[float | None, "the interval's upper end"]
    graded_trials: Annotated[int, "its trials that count with an outcome, of all repetitions (an ungraded time-out or "
                                  "cap hit: not solved)"]  # fmt: skip
    solved: Annotated[float | None, "the mean over tasks of the share of its trials that solved it"]
    solved_low: Annotated[float | None, "its 95 % interval"]
    solved_high: Annotated[float | None, "the interval's upper end"]


def point_rows(study: Study) -> list[PointRow]:
    rows = []
    for v in study.variants:
        trials = study.trials_of(v)
        logs = [math.log(x) for x in task_values(study, v, column("compute_pflop"), positive=True).values()]
        shares = list(task_values(study, v, solved, positive=False).values())
        row = PointRow(variant=v, compute_trials=sum((r.get("compute_pflop") or 0) > 0 for r in trials),
                       compute_pflop=None, compute_low=None, compute_high=None,
                       graded_trials=sum(solved(r) is not None for r in trials), solved=None, solved_low=None,
                       solved_high=None)  # fmt: skip
        if logs:
            b = stats.ratio_interval(logs, f"plot|{v}|compute")
            row.compute_pflop, row.compute_low, row.compute_high = stats.geometric_mean_ratio(logs), b.low, b.high
        if shares:
            b = stats.mean_interval(shares, f"plot|{v}|solved")
            row.solved, row.solved_low, row.solved_high = sum(shares) / len(shares), b.low, b.high
        rows.append(row)
    return rows


STEPS = ((1, 2, 5), (1, 1.5, 2, 3, 5, 7), (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9))


def ticks(low: float, high: float) -> list[float]:
    """Round values on a log axis between low and high: 1-2-5 steps, finer ones if that gives fewer than 4."""
    found: list[float] = []
    for steps in STEPS:
        found = [step * 10.0**power for power in range(math.floor(math.log10(low)) - 1, math.ceil(math.log10(high)) + 1)
                 for step in steps if low <= step * 10.0**power <= high]  # fmt: skip
        if len(found) >= 4:
            break
    return found


LABEL_SPOTS = ((9, -7, "start"), (9, 16, "start"), (-9, -7, "end"), (-9, 16, "end"))  # dx, dy of the baseline


def label_spots(points: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    """Where each point's name goes: the first spot beside it that overlaps no name placed so far and no point."""
    boxes: list[tuple[float, float, float, float]] = [(x - 7, y - 7, x + 7, y + 7) for x, y, _ in points]
    placed = []
    for x, y, text in points:
        width = 8 * len(text) + 2
        chosen = None
        for dx, dy, anchor in LABEL_SPOTS:
            left = x + dx if anchor == "start" else x + dx - width
            box = (left, y + dy - 11, left + width, y + dy + 2)
            others = [b for b in boxes if not (b[0] == x - 7 and b[1] == y - 7)]
            if not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in others):
                chosen = (x + dx, y + dy, anchor, box)
                break
        if chosen is None:
            dx, dy, anchor = LABEL_SPOTS[0]
            chosen = (x + dx, y + dy, anchor, (x + dx, y + dy - 11, x + dx + width, y + dy + 2))
        boxes.append(chosen[3])
        placed.append(chosen[:3])
    return placed


def number(value: float) -> str:
    return f"{value:g}" if value >= 0.01 else f"{value:.0e}"


def svg(rows: list[PointRow]) -> str:
    """The plot as a standalone SVG file, light surface (it is printed with the thesis)."""
    drawn = [(r, r.compute_pflop, r.solved) for r in rows if r.compute_pflop is not None and r.solved is not None]
    lines = [(f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
              f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="Helvetica, Arial, sans-serif" font-size="12">'),
             f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{SURFACE}"/>',
             (f'<text x="{LEFT}" y="24" fill="{TEXT}" font-size="14" font-weight="600">Compute cost and tasks solved, '
              f'per variant</text>')]  # fmt: skip
    if not drawn:
        lines.append(f'<text x="{LEFT}" y="{HEIGHT / 2}" fill="{TEXT_2}">No variant has a known compute cost and '
                     f'a grade.</text></svg>')  # fmt: skip
        return "\n".join(lines) + "\n"
    xs = [x for r, cost, _ in drawn for x in (r.compute_low or cost, r.compute_high or cost, cost)]
    x0, x1 = math.log10(min(xs) / 1.25), math.log10(max(xs) * 1.25)
    if x1 - x0 < 0.3:
        x0, x1 = x0 - 0.15, x1 + 0.15
    plot_w, plot_h = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM

    def px(value: float) -> float:
        return LEFT + (math.log10(value) - x0) / (x1 - x0) * plot_w

    def py(share: float) -> float:
        return TOP + (1 - share) * plot_h

    for share in (0, 0.25, 0.5, 0.75, 1):
        y = py(share)
        lines.append(f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
        lines.append(f'<text x="{LEFT - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{TEXT_2}">{share:.0%}</text>')
    for value in ticks(10**x0, 10**x1):
        x = px(value)
        lines.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{TOP}" y2="{TOP + plot_h}" stroke="{GRID}"/>')
        lines.append(f'<text x="{x:.1f}" y="{TOP + plot_h + 18}" text-anchor="middle" fill="{TEXT_2}">'
                     f'{number(value)}</text>')  # fmt: skip
    lines.append(f'<text x="{LEFT + plot_w / 2}" y="{HEIGHT - 14}" text-anchor="middle" fill="{TEXT_2}">Compute cost '
                 f'per task, PFLOP (geometric mean, log scale)</text>')  # fmt: skip
    lines.append(f'<text transform="translate(16 {TOP + plot_h / 2}) rotate(-90)" text-anchor="middle" '
                 f'fill="{TEXT_2}">Tasks solved</text>')  # fmt: skip
    spots = label_spots([(px(cost), py(share), r.variant.upper()) for r, cost, share in drawn])
    for (r, cost, share), (lx, ly, anchor) in zip(drawn, spots, strict=True):
        x, y = px(cost), py(share)
        tip = (f"{r.variant.upper()}: {cost:.3g} PFLOP per task "
               f"({r.compute_low or cost:.3g}–{r.compute_high or cost:.3g}), {share:.0%} solved "
               f"({r.solved_low or share:.0%}–{r.solved_high or share:.0%}), {r.graded_trials} trials")
        lines.append(f'<g><title>{escape(tip)}</title>')
        if r.compute_low is not None and r.compute_high is not None:
            lines.append(f'<line x1="{px(r.compute_low):.1f}" x2="{px(r.compute_high):.1f}" y1="{y:.1f}" y2="{y:.1f}" '
                         f'stroke="{TEXT_2}" stroke-width="1.5"/>')  # fmt: skip
        if r.solved_low is not None and r.solved_high is not None:
            lines.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{py(r.solved_low):.1f}" y2="{py(r.solved_high):.1f}" '
                         f'stroke="{TEXT_2}" stroke-width="1.5"/>')  # fmt: skip
        lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{SERIES}" stroke="{SURFACE}" stroke-width="2"/>')
        lines.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" fill="{TEXT}" font-weight="600">'
                     f'{escape(r.variant.upper())}</text></g>')  # fmt: skip
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
