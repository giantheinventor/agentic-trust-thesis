"""The thesis's figures, Figures 5.1, 5.2 and F.1 to F.3 (tickets main-runs/03 and 05), each as a standalone SVG with
its table view.
They name the variants as the thesis does, B and V0 to V4 (GLOSSARY.md); the tables keep the analysis' P0 to P4. They
share one look (style.py): one width, one type, one palette, the same dots, intervals, axes and legends, and no title
of their own, since the thesis's caption carries it.

- **The comparisons** (Figure 5.1; comparisons.svg, comparisons.tsv): every comparison as a dot with its 95 % interval,
  in three panels side by side: the main agent's token ratio, the subagents' token ratio (log scales), and the
  difference in resolved tasks in points. One row per comparison, the five and then each P variant against B (the
  subagent panel has none against B, which has no subagent); a line at no difference (1, and 0 points); the nine tests
  say "clear" or "no clear" (a difference, by the Holm-adjusted p; tests.tsv). The intervals are those of tests.tsv and
  quality.tsv: paired, task by task. Bars of each variant's mean would mislead here, since the tasks' sizes, which
  pairing cancels out, widen each variant's own interval.
- **Tokens by kind** (Figure 5.2; token-means.svg, token-means.tsv): each variant's mean tokens per trial, split into
  cached input, uncached input, output and reasoning; the main agent's and the subagents' bars side by side, never
  stacked on each other (ADR 0006: the two models' tokens are never summed), marked M and S below, which the thesis's
  caption explains (tickets main-runs/04 and 05). A second panel, "Excluding cached input", shows the new tokens alone
  (uncached input, output, reasoning), which the cached input would hide. These are means over trials; the
  comparisons are in the first figure.
- **Types of work** (Figure F.1; work-shares.svg, work-shares.tsv): one bar per variant, the main agent's tokens split
  by type of work, each type's mean tokens per trial over the mean of all its tokens (describe.tsv's means). The share
  is printed in a block wide enough for it; the table view has them all.
- **Reliance errors** (Figure F.2; reliance.svg, reliance.tsv): under-reliance and over-reliance (trust.tsv), and
  over-reliance on the tasks B resolved in at least half its trials (over-reliance-by-b.tsv, from the repetitions
  analysed), each per P variant as a dot with its 95 % interval; beside each, its share and its cases over the trials
  that could have it.
- **What changing a return costs** (Figure F.3; cost-of-changing.svg, cost-of-changing.tsv): within a task, the main
  agent's tokens after a return it changed over those after one it kept, for the first correct return and the wrong
  last return, as dots with their 95 % intervals on a log scale with a line at 1; beside each, the ratio and the tasks
  that had both.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from typing import Annotated

from analysis.compare import ALL_TASKS, FRONTIER, SUBAGENT, B, QualityRow, RatioRow
from analysis.describe import DescribeRow
from analysis.load import Study
from analysis.plot import GRID, TEXT, TEXT_2
from analysis.reactions import AT_LEAST_HALF, CostRow, OverRelianceRow
from analysis.style import (AXIS_BELOW, CIRCLE, DIAMOND, MARGIN, OTHER, SLOTS, SQUARE, WIDTH, Key, Scale, bracket,
                            end, hairline, interval, label_ink, legend, marker, number, reference, round_step, start,
                            text_width, variant_name, x_axis)  # fmt: skip
from analysis.trust import CORRECT, WRONG, CellRow

MAIN_AGENT, SUBAGENTS, POINTS = "main agent's tokens", "subagents' tokens", "resolved tasks, points"
PANELS = (MAIN_AGENT, SUBAGENTS, POINTS)
CLEAR, NOT_CLEAR = "clear", "no clear"


def thesis_name(text: str) -> str:
    """The thesis's names: P0 to P4 are V0 to V4 (GLOSSARY.md, "Variant")."""
    return text.replace("P", "V")


def percent(value: float) -> str:
    return f"{value * 100:.0f}%"


def tokens(value: float) -> str:
    """A token count as an axis or tooltip shows it: 2.5 M, 40 k."""
    if value >= 1e6:
        return f"{value / 1e6:.3g} M"
    return f"{value / 1e3:.3g} k" if value >= 1e3 else f"{value:.3g}"


# ------------------------------------------------------------------------------------- Figure 5.1: the comparisons


@dataclass
class ComparisonPoint:
    """comparisons.tsv: one comparison in one panel of comparisons.svg."""

    panel: Annotated[str, f"'{MAIN_AGENT}' and '{SUBAGENTS}' (ratios, first-named variant over the second), or "
                          f"'{POINTS}' (the difference in resolved tasks)"]  # fmt: skip
    comparison: Annotated[str, "first-named variant vs the second: the five comparisons, then each P variant vs B"]
    estimate: Annotated[float | None, "the geometric-mean ratio, or the difference in points (tests.tsv, quality.tsv)"]
    low: Annotated[float | None, "its 95 % interval, paired bootstrap"]
    high: Annotated[float | None, "the interval's upper end"]
    test: Annotated[str, f"the nine tests: '{CLEAR}' (Holm-adjusted p below 0.05) or '{NOT_CLEAR}'; else empty"]


def comparison_rows(tests: list[RatioRow], quality: list[QualityRow]) -> list[ComparisonPoint]:
    """From the nine tests' main results and the quality rule over all tasks, in the order of the latter."""
    verdict = {(t.comparison, t.measure): NOT_CLEAR if t.noise else CLEAR for t in tests if t.check == "main"}
    subagent = {t.comparison: t for t in tests if t.check == "main" and t.measure == SUBAGENT}
    rows = []
    for q in [x for x in quality if x.subset == ALL_TASKS]:
        rows.append(ComparisonPoint(MAIN_AGENT, q.comparison, q.frontier_estimate, q.frontier_low, q.frontier_high,
                                    verdict.get((q.comparison, FRONTIER), "")))  # fmt: skip
        if (s := subagent.get(q.comparison)) is not None:
            rows.append(ComparisonPoint(SUBAGENTS, q.comparison, s.estimate, s.low, s.high,
                                        verdict[(q.comparison, SUBAGENT)]))  # fmt: skip
        rows.append(ComparisonPoint(POINTS, q.comparison, q.difference_points, q.low, q.high, ""))
    return rows


ROW_H, LABELS_W, VERDICT_W, GAP = 26, 76, 52, 20
PLOT_W = (WIDTH - 2 * MARGIN - LABELS_W - 2 * VERDICT_W - 2 * GAP) / 3  # the three panels fill the width
TOP = MARGIN + 26  # below the panels' titles
PANEL_TITLES = {MAIN_AGENT: "Main agent's tokens (ratio)", SUBAGENTS: "Subagents' tokens (ratio)",
                POINTS: "Resolved tasks (points)"}  # fmt: skip


def comparisons_svg(rows: list[ComparisonPoint]) -> str:
    comparisons = list(dict.fromkeys(r.comparison for r in rows))
    group_break = next((i for i, c in enumerate(comparisons) if c.endswith("vs B") and i > 0), None)

    def y_of(i: int) -> float:
        return TOP + (i + 0.5) * ROW_H + (10 if group_break is not None and i >= group_break else 0)

    plot_h = len(comparisons) * ROW_H + (10 if group_break is not None else 0)
    lines, x = [], MARGIN + LABELS_W
    for i, c in enumerate(comparisons):
        lines.append(f'<text x="{MARGIN + LABELS_W - 10}" y="{y_of(i) + 4:.1f}" text-anchor="end" fill="{TEXT}">'
                     f'{escape(thesis_name(c))}</text>')  # fmt: skip
    for panel in PANELS:
        lines += panel_svg(panel, [r for r in rows if r.panel == panel], comparisons, x, plot_h, y_of)
        x += PLOT_W + (VERDICT_W if panel != POINTS else 0) + GAP
    return end(start(TOP + plot_h + AXIS_BELOW) + lines)


def panel_svg(panel: str, rows: list[ComparisonPoint], comparisons: list[str], left: float, plot_h: float,
              y_of: Callable[[int], float]) -> list[str]:  # fmt: skip
    log = panel != POINTS
    null = 1.0 if log else 0.0
    ends = [x for r in rows for x in (r.low, r.high, r.estimate) if x is not None] + [null]
    if log:
        scale = Scale(min(ends) / 1.08, max(ends) * 1.08, left, PLOT_W, log=True)
    else:
        span = max(ends) - min(ends) or 1.0
        scale = Scale(min(ends) - span * 0.08, max(ends) + span * 0.08, left, PLOT_W)
    title = PANEL_TITLES[panel]
    bottom = TOP + plot_h
    out = [f'<text x="{left}" y="{TOP - 14}" fill="{TEXT}" font-weight="600">{title}</text>']
    out += x_axis(scale, TOP, bottom, "log scale; 1 is no difference" if log else "0 is no difference", keep=null)
    out.append(reference(scale.x(null), TOP, bottom))
    for r in rows:
        if r.estimate is None:
            continue
        y = y_of(comparisons.index(r.comparison))
        unit = "" if log else " points"
        tip = (f"{thesis_name(r.comparison)}, {title.split(' (')[0].lower()}: {r.estimate:.3g}{unit}"
               + bracket(r.low, r.high, lambda x: f"{x:.3g}")
               + (f", {r.test} difference" if r.test else ""))  # fmt: skip
        out.append(f"<g><title>{escape(tip)}</title>")
        if r.low is not None and r.high is not None:
            out.append(interval(scale.x(r.low), scale.x(r.high), y))
        out.append(marker(CIRCLE, scale.x(r.estimate), y, SLOTS[0]) + "</g>")
        if r.test:
            out.append(f'<text x="{left + PLOT_W + VERDICT_W - 4:.1f}" y="{y + 4:.1f}" text-anchor="end" '
                       f'fill="{TEXT_2}">{r.test}</text>')  # fmt: skip
    return out


# ------------------------------------------------------------------------------------ Figure 5.2: tokens by kind

MAIN, SUBS = "main agent", "subagents"
AGENTS = {MAIN: "frontier", SUBS: "subagent"}  # the agent -> its columns' prefix in the measures
KINDS = {"cached input": "cached_offline", "uncached input": "uncached_offline", "output": "output",
         "reasoning": "reasoning"}  # fmt: skip
NEW = ("uncached input", "output", "reasoning")
KIND_COLOURS = dict(zip(KINDS, SLOTS, strict=False))  # the first four slots, the same kind the same in both panels


@dataclass
class TokenMeanRow:
    """token-means.tsv: one agent's mean tokens per trial in one variant, by kind (token-means.svg)."""

    variant: Annotated[str, "the variant"]
    agent: Annotated[str, f"'{MAIN}' or '{SUBS}' (B has none); never summed (ADR 0006)"]
    trials: Annotated[int, "its trials that count with every kind known, of all repetitions; a trial without a "
                           "handover has 0 subagent tokens"]  # fmt: skip
    cached_input: Annotated[float, "mean tokens per trial: input that repeats the session's previous request "
                                   "(computed offline, as in token-types.tsv)"]  # fmt: skip
    uncached_input: Annotated[float, "the rest of the input"]
    output: Annotated[float, "output, without reasoning"]
    reasoning: Annotated[float, "reasoning"]
    new: Annotated[float, "uncached input, output and reasoning together: the new tokens"]
    total: Annotated[float, "all four: the agent's context processed"]


def token_mean_rows(study: Study) -> list[TokenMeanRow]:
    rows = []
    for v in study.variants:
        for agent, prefix in AGENTS.items():
            if agent == SUBS and v == B:
                continue
            known = [[r[f"{prefix}_{c}"] for c in KINDS.values()] for r in study.trials_of(v)
                     if all(r.get(f"{prefix}_{c}") is not None for c in KINDS.values())]  # fmt: skip
            if not known:
                continue
            cached, uncached, output, reasoning = (sum(place) / len(known) for place in zip(*known, strict=True))
            new = uncached + output + reasoning
            rows.append(TokenMeanRow(v, agent, len(known), cached, uncached, output, reasoning, new, cached + new))
    return rows


BAR, PAIR_GAP, AXIS_W, PANEL_GAP, BAR_PLOT_H = 14, 3, 56, 40, 240
BARS_W = (WIDTH - 2 * MARGIN - 2 * AXIS_W - PANEL_GAP) / 2  # each panel's bars


def token_means_svg(rows: list[TokenMeanRow]) -> str:
    variants = list(dict.fromkeys(r.variant for r in rows))
    lines, top = legend([Key(k.capitalize(), c) for k, c in KIND_COLOURS.items()])
    bar_top = top + 32  # below the panels' titles
    for i, (title, shown) in enumerate((("All tokens", tuple(KINDS)), ("Excluding cached input", NEW))):
        left = MARGIN + AXIS_W + i * (AXIS_W + BARS_W + PANEL_GAP)
        lines += bars_svg(rows, variants, shown, title, left, bar_top)
    return end(start(bar_top + BAR_PLOT_H + 48) + lines)  # below the bars: the M and S under each, then the variant


def bars_svg(rows: list[TokenMeanRow], variants: list[str], shown: tuple[str, ...], title: str, left: float,
             bar_top: float) -> list[str]:  # fmt: skip
    def height_of(r: TokenMeanRow) -> float:
        return sum(getattr(r, k.replace(" ", "_")) for k in shown)

    step = round_step(max(map(height_of, rows)) or 1.0, 5)
    top_value = step * math.ceil(max(map(height_of, rows)) / step) or step
    bottom = bar_top + BAR_PLOT_H
    slot = BARS_W / len(variants)  # each variant's room, its pair of bars in the middle

    def py(value: float) -> float:
        return bottom - value / top_value * BAR_PLOT_H

    out = [f'<text x="{left - AXIS_W}" y="{bar_top - 18}" fill="{TEXT}" font-weight="600">{title}</text>']
    for k in range(round(top_value / step) + 1):
        y = py(k * step)
        out.append(f'<line x1="{left}" x2="{left + BARS_W}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
        out.append(f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{TEXT_2}">{tokens(k * step)}</text>')
    for g, v in enumerate(variants):
        x0 = left + g * slot + (slot - 2 * BAR - PAIR_GAP) / 2
        out.append(variant_name(x0 + BAR + PAIR_GAP / 2, bottom + 32, thesis_name(v.upper()), anchor="middle"))
        for place, agent in enumerate((MAIN, SUBS)):
            r = next((x for x in rows if x.variant == v and x.agent == agent), None)
            if r is None:
                continue
            x = x0 + place * (BAR + PAIR_GAP)
            out.append(f'<text x="{x + BAR / 2:.1f}" y="{bottom + 15}" text-anchor="middle" fill="{TEXT_2}">'
                       f'{agent[0].upper()}</text>')  # fmt: skip
            base = 0.0
            for kind in shown:
                value = getattr(r, kind.replace(" ", "_"))
                if value <= 0:
                    continue
                y_top, y_bottom = py(base + value), py(base)
                gap = 2 if y_bottom - y_top > 6 and base > 0 else 0  # the surface between two segments
                tip = f"{thesis_name(v.upper())}, {agent}: {kind} {tokens(value)} per trial ({r.trials} trials)"
                out.append(f'<g><title>{escape(tip)}</title><rect x="{x:.1f}" y="{y_top:.1f}" width="{BAR}" '
                           f'height="{y_bottom - y_top - gap:.1f}" fill="{KIND_COLOURS[kind]}"/></g>')  # fmt: skip
                base += value
    out.append(f'<line x1="{left}" x2="{left + BARS_W}" y1="{bottom}" y2="{bottom}" stroke="{TEXT_2}"/>')
    return out


# ------------------------------------------------------------------------------------ Figure F.1: types of work

# the type of work, in the bars' order -> its name in the measures' frontier_<name>_tokens (measures/work.py)
WORK = {"exploring": "exploring", "checking subagent work": "checking", "fixed prompt": "fixed_overhead",
        "editing": "editing", "redoing subagent work": "redo", "writing briefs": "briefing",
        "reading returns": "reading_returns", "contract tests": "contract_tests", "other": "other"}  # fmt: skip
WORK_COLOURS = dict(zip(WORK, (*SLOTS, OTHER), strict=True))
TOTAL = "frontier_total"


@dataclass
class WorkShareRow:
    """work-shares.tsv: one type of work's share of the main agent's tokens in one variant (work-shares.svg)."""

    variant: Annotated[str, "the variant"]
    work: Annotated[str, "the type of work (measures/work.py): contract tests are writing them in P3 and approving "
                         "them in P4; B's checks of its own work are exploring (checking needs an implement return)"]
    column: Annotated[str, "the measures' column of its tokens"]
    tokens: Annotated[float | None, "its mean tokens per trial (describe.tsv's mean)"]
    share: Annotated[float | None, f"tokens over the mean of {TOTAL} (describe.tsv's), the main agent's tokens"]


def work_share_rows(described: list[DescribeRow]) -> list[WorkShareRow]:
    means = {(r.variant, r.column): r.mean for r in described}
    rows = []
    for v in dict.fromkeys(r.variant for r in described):
        if not (total := means.get((v, TOTAL))):
            continue
        for work, name in WORK.items():
            mean = means.get((v, column := f"frontier_{name}_tokens"))
            rows.append(WorkShareRow(v, work, column, mean, None if mean is None else mean / total))
    return rows


BLOCK_H, ROW_GAP, NAMES_W = 28, 12, 40


def work_shares_svg(rows: list[WorkShareRow]) -> str:
    variants = list(dict.fromkeys(r.variant for r in rows))
    lines, top = legend([Key(w.capitalize(), WORK_COLOURS[w]) for w in WORK])
    scale = Scale(0.0, 1.0, MARGIN + NAMES_W, WIDTH - 2 * MARGIN - NAMES_W, most=5)
    bottom = top + len(variants) * (BLOCK_H + ROW_GAP)
    lines += x_axis(scale, top, bottom, "Share of the main agent's tokens", percent)
    for i, v in enumerate(variants):
        y = top + ROW_GAP / 2 + i * (BLOCK_H + ROW_GAP)
        lines.append(variant_name(scale.left - 10, y + BLOCK_H / 2 + 4, thesis_name(v.upper())))
        done = 0.0
        for r in [x for x in rows if x.variant == v and x.share and x.share > 0]:
            x0, done = scale.x(done), done + r.share
            width = scale.x(done) - x0 - (2 if done < 1 - 1e-9 else 0)  # the surface between two blocks
            tip = (f"{thesis_name(v.upper())}, {r.work}: {r.share:.1%} of the main agent's tokens, "
                   f"{tokens(r.tokens or 0)} per trial")  # fmt: skip
            lines.append(f'<g><title>{escape(tip)}</title><rect x="{x0:.1f}" y="{y:.1f}" width="{max(width, 0.5):.1f}" '
                         f'height="{BLOCK_H}" fill="{WORK_COLOURS[r.work]}"/></g>')  # fmt: skip
            share = f"{r.share * 100:.1f}%"
            if text_width(share) + 12 <= width:  # 6 px on either side
                lines.append(f'<text x="{x0 + 6:.1f}" y="{y + BLOCK_H / 2 + 4:.1f}" '
                             f'fill="{label_ink(WORK_COLOURS[r.work])}">{share}</text>')  # fmt: skip
    return end(start(bottom + AXIS_BELOW) + lines)


# --------------------------------------------------------------------------------- Figure F.2: reliance errors

UNDER, OVER, OVER_B = ("under-reliance", "over-reliance, all tasks",
                       "over-reliance, tasks B resolved in at least half its trials")  # fmt: skip
RELIANCE_KEYS = {UNDER: Key("Under-reliance", SLOTS[0], CIRCLE),
                 OVER: Key("Over-reliance, all tasks", SLOTS[1], SQUARE),
                 OVER_B: Key("Over-reliance, tasks B resolved in at least half its trials", SLOTS[2],
                             DIAMOND)}  # fmt: skip


@dataclass
class ReliancePoint:
    """reliance.tsv: one reliance error in one P variant (reliance.svg)."""

    variant: Annotated[str, "the P variant"]
    error: Annotated[str, f"'{UNDER}' (the first correct return changed or sent back, trust.tsv), '{OVER}' (the "
                             f"wrong last return kept and the task not resolved, trust.tsv), or '{OVER_B}' (the same "
                             f"on those tasks only, over-reliance-by-b.tsv)"]  # fmt: skip
    cases: Annotated[int, "trials where it holds, of all repetitions"]
    trials: Annotated[int, "trials that could have it: with such a return in a cell (for over-reliance, not cut off "
                           "by a time-out or cap hit)"]  # fmt: skip
    share: Annotated[float | None, "cases / trials"]
    low: Annotated[float | None, "its 95 % interval: tasks resampled, each with all its trials"]
    high: Annotated[float | None, "the interval's upper end"]


def reliance_rows(cells: list[CellRow], by_b: list[OverRelianceRow]) -> list[ReliancePoint]:
    found = {}
    for c in cells:
        error = UNDER if c.returns == CORRECT else OVER
        found[(c.variant, error)] = ReliancePoint(c.variant, error, c.cases, c.trials, c.reliance, c.low, c.high)
    for r in [x for x in by_b if x.tasks_subset == AT_LEAST_HALF]:
        found[(r.variant, OVER_B)] = ReliancePoint(r.variant, OVER_B, r.over_reliance, r.trials, r.share, r.low, r.high)
    variants = dict.fromkeys(v for v, _ in found)
    return [found[(v, e)] for v in variants for e in RELIANCE_KEYS if (v, e) in found]


def reliance_svg(rows: list[ReliancePoint]) -> str:
    def tip(r: ReliancePoint) -> str:
        share = "no value" if r.share is None else percent(r.share) + bracket(r.low, r.high, percent)
        return f"{thesis_name(r.variant.upper())}, {r.error}: {share}, {r.cases} of {r.trials} trials"

    dots = [Dot(r.variant, RELIANCE_KEYS[r.error], r.share, r.low, r.high,
                "–" if r.share is None else percent(r.share), f"{r.cases}/{r.trials}", tip(r))
            for r in rows]  # fmt: skip
    return dots_svg(dots, list(RELIANCE_KEYS.values()), ("Share", "Cases / trials"), "Share of eligible trials",
                    percent, log=False)  # fmt: skip


# ----------------------------------------------------------------------- Figure F.3: what changing a return costs

COST_KEYS = {CORRECT: Key("First correct return", SLOTS[0], CIRCLE), WRONG: Key("Wrong last return", SLOTS[1], SQUARE)}


def cost_of_changing_svg(rows: list[CostRow]) -> str:
    """cost-of-changing.tsv's ratios, its own table view."""

    def tip(r: CostRow) -> str:
        if r.estimate is None:
            return ""
        return (f"{thesis_name(r.variant.upper())}, {r.returns}: the main agent's tokens after it, changed over kept "
                f"{r.estimate:.2f}{bracket(r.low, r.high, lambda x: f'{x:.2f}')}, over {r.tasks} tasks with "
                f"both")  # fmt: skip

    dots = [Dot(r.variant, COST_KEYS[r.returns], r.estimate, r.low, r.high,
                "–" if r.estimate is None else f"{r.estimate:.2f}", f"{r.tasks}", tip(r)) for r in rows]  # fmt: skip
    return dots_svg(dots, list(COST_KEYS.values()), ("Ratio", "Tasks"),
                    "Changed over kept (log scale; 1 is no difference)", number, log=True)  # fmt: skip


# ------------------------------------------------------------- Figures F.2 and F.3: dots per variant, with columns


@dataclass
class Dot:
    """One estimate in a figure of dots per variant: its series' look, and its two columns on the right."""

    variant: str
    key: Key
    estimate: float | None
    low: float | None
    high: float | None
    value: str
    count: str
    tip: str


ROW, GROUP_PAD, VALUE_W, COUNT_W, COLUMN_GAP = 18, 8, 44, 96, 16


def dots_svg(dots: list[Dot], keys: list[Key], headers: tuple[str, str], caption: str,
             label: Callable[[float], str], log: bool) -> str:  # fmt: skip
    """Each variant's estimates as dots with their intervals, a row each in the order of the keys, and two columns of
    text on the right. A log axis is a ratio's, with the line at no difference; else a share's, from 0."""
    variants = list(dict.fromkeys(d.variant for d in dots))
    lines, top = legend(keys)
    rights = (WIDTH - MARGIN - COUNT_W - COLUMN_GAP, WIDTH - MARGIN)  # the two columns, aligned on the right
    left = MARGIN + NAMES_W
    for text, right in zip(headers, rights, strict=True):
        lines.append(f'<text x="{right}" y="{top + 12:.1f}" text-anchor="end" fill="{TEXT_2}">{escape(text)}</text>')
    top += 22
    width = rights[0] - VALUE_W - COLUMN_GAP - left
    ends = [x for d in dots for x in (d.estimate, d.low, d.high) if x is not None]
    if log:
        scale = Scale(min(ends + [1.0]) / 1.08, max(ends + [1.0]) * 1.08, left, width, log=True)
    else:
        step = round_step(max(ends + [0.01]), 7)
        scale = Scale(0.0, step * math.ceil(max(ends + [0.01]) / step - 1e-9), left, width, most=7)
    group_h = len(keys) * ROW + 2 * GROUP_PAD
    bottom = top + len(variants) * group_h
    lines += x_axis(scale, top, bottom, caption, label, keep=1.0 if log else None)
    if log:
        lines.append(reference(scale.x(1.0), top, bottom))
    for g, v in enumerate(variants):
        y0 = top + g * group_h
        if g:
            lines.append(hairline(y0))
        lines.append(variant_name(left - 10, y0 + group_h / 2 + 4, thesis_name(v.upper())))
        for i, key in enumerate(keys):
            d = next((x for x in dots if x.variant == v and x.key == key), None)
            if d is None:
                continue
            y = y0 + GROUP_PAD + (i + 0.5) * ROW
            for text, right in zip((d.value, d.count), rights, strict=True):
                lines.append(f'<text x="{right}" y="{y + 4:.1f}" text-anchor="end" fill="{TEXT}">{escape(text)}</text>')
            if d.estimate is None:
                continue
            lines.append(f"<g><title>{escape(d.tip)}</title>")
            if d.low is not None and d.high is not None:
                lines.append(interval(scale.x(d.low), scale.x(d.high), y))
            lines.append(marker(key.shape or CIRCLE, scale.x(d.estimate), y, key.colour) + "</g>")
    return end(start(bottom + AXIS_BELOW) + lines)
