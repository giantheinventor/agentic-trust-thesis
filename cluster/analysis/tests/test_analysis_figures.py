"""The thesis's five figures (analysis/figures.py; tickets main-runs/03 and 05), each with its table view: the
comparisons as dots with their intervals, each variant's mean tokens per trial by kind, the main agent's tokens by type
of work, the reliance errors, and what changing a return costs; and the look they share (analysis/style.py)."""

import re

import pytest

from analysis import figures
from analysis.compare import ALL_TASKS, FRONTIER, NOISE, SUBAGENT, QualityRow, RatioRow
from analysis.describe import DescribeRow
from analysis.reactions import AT_LEAST_HALF, FEWER, NEVER, CostRow, OverRelianceRow
from analysis.trust import CORRECT, WRONG, CellRow
from analysis.tests.made_study import study


def a_test(comparison: str, measure: str, estimate: float, p_holm: float) -> RatioRow:
    return RatioRow(check="main", comparison=comparison, measure=measure, tasks=10, left_out=0, left_out_why="",
                    estimate=estimate, low=estimate * 0.9, high=estimate * 1.1, p_holm=p_holm,
                    noise=NOISE if p_holm >= 0.05 else "")  # fmt: skip


def quality(comparison: str, points: float, frontier: float, subset: str = ALL_TASKS) -> QualityRow:
    return QualityRow(subset=subset, comparison=comparison, tasks=10, left_out=0, left_out_why="",
                      difference_points=points, low=points - 3, high=points + 3, frontier_estimate=frontier,
                      frontier_low=frontier * 0.9, frontier_high=frontier * 1.1)  # fmt: skip


def test_each_comparison_has_a_point_per_panel_and_only_the_nine_tests_say_clear_or_no_clear():
    tests = [a_test("P0 vs B", FRONTIER, 0.77, 0.001), a_test("P1 vs P0", FRONTIER, 1.0, 0.9),
             a_test("P1 vs P0", SUBAGENT, 1.07, 0.3)]
    qualities = [quality("P0 vs B", 1.4, 0.77), quality("P1 vs P0", -1.2, 1.0), quality("P1 vs B", 0.1, 0.77),
                 quality("P1 vs B", 9.0, 0.5, subset="interface: spec")]
    rows = [(r.panel, r.comparison, r.estimate, r.test) for r in figures.comparison_rows(tests, qualities)]
    assert rows == [
        (figures.MAIN_AGENT, "P0 vs B", 0.77, "clear"), (figures.POINTS, "P0 vs B", 1.4, ""),
        (figures.MAIN_AGENT, "P1 vs P0", 1.0, "no clear"), (figures.SUBAGENTS, "P1 vs P0", 1.07, "no clear"),
        (figures.POINTS, "P1 vs P0", -1.2, ""),
        (figures.MAIN_AGENT, "P1 vs B", 0.77, ""), (figures.POINTS, "P1 vs B", 0.1, ""),
    ]


def test_the_comparisons_figure_draws_a_dot_per_point_and_names_the_variants_as_the_thesis_does():
    rows = figures.comparison_rows([a_test("P0 vs B", FRONTIER, 0.77, 0.001)], [quality("P0 vs B", 1.4, 0.77)])
    svg = figures.comparisons_svg(rows)
    assert svg.count("<circle") == 2
    assert "V0 vs B" in svg and "P0" not in svg
    assert "main agent" in svg.lower() and ">clear<" in svg


def kinds(agent: str, cached, uncached, output, reasoning) -> dict:
    return {f"{agent}_cached_offline": cached, f"{agent}_uncached_offline": uncached, f"{agent}_output": output,
            f"{agent}_reasoning": reasoning}  # fmt: skip


def token_study():
    return study({"b": {"t1": kinds("frontier", 100, 10, 5, 5)},
                  "p0": {"t1": kinds("frontier", 100, 10, 5, 5) | kinds("subagent", 50, 4, 2, 0),
                         "t2": kinds("frontier", 300, 30, 15, 5) | kinds("subagent", 0, 0, 0, 0),
                         "t3": kinds("frontier", None, 30, 15, 5) | kinds("subagent", 10, 2, 2, 2)}})


def test_each_agent_s_mean_tokens_per_trial_by_kind_are_over_its_trials_with_every_kind_known():
    rows = {(r.variant, r.agent): r for r in figures.token_mean_rows(token_study())}
    assert set(rows) == {("b", figures.MAIN), ("p0", figures.MAIN), ("p0", figures.SUBS)}  # B has no subagent
    m, s = rows[("p0", figures.MAIN)], rows[("p0", figures.SUBS)]
    assert (m.trials, m.cached_input, m.uncached_input, m.output, m.reasoning, m.new) == (2, 200, 20, 10, 5, 35)
    assert (s.trials, s.cached_input, s.new) == (3, 20, pytest.approx(4))  # a trial without a handover counts as 0


def test_the_token_figure_stacks_each_agent_s_kinds_in_its_own_bar_in_both_panels():
    svg = figures.token_means_svg(figures.token_mean_rows(token_study()))
    assert svg.count("<g><title>") == 3 * (4 + 3)  # three bars, four kinds and then the three new ones
    assert "V0" in svg and "P0" not in svg and "main agent" in svg


def test_the_token_figure_s_second_panel_excludes_cached_input_and_leaves_m_and_s_to_the_caption():
    svg = figures.token_means_svg(figures.token_mean_rows(token_study()))
    assert ">All tokens<" in svg and ">Excluding cached input<" in svg
    assert "New tokens only" not in svg and "Each pair of bars" not in svg  # the thesis's caption explains M and S


def work(variant: str, total: float, **kinds: float) -> list[DescribeRow]:
    """describe.tsv's rows of the main agent's total and its tokens by type of work; a type not given has 0."""
    types = ("exploring", "checking", "fixed_overhead", "editing", "redo", "briefing", "reading_returns",
             "contract_tests", "other")  # fmt: skip
    means = {"frontier_total": total} | {f"frontier_{t}_tokens": kinds.get(t, 0.0) for t in types}
    return [DescribeRow(variant=variant, column=c, trials=4, known=4, mean=m, low=None, high=None, median=None)
            for c, m in means.items()]  # fmt: skip


def test_each_type_of_work_s_share_is_its_mean_tokens_over_the_main_agent_s_mean_total():
    described = work("b", 200, exploring=150, fixed_overhead=30, editing=20) + work(
        "p3", 400, exploring=100, checking=100, fixed_overhead=40, editing=20, redo=20, briefing=20,
        reading_returns=20, contract_tests=60, other=20)  # fmt: skip
    rows = figures.work_share_rows(described)
    assert [r.work for r in rows if r.variant == "b"] == ["exploring", "checking subagent work", "fixed prompt",
        "editing", "redoing subagent work", "writing briefs", "reading returns", "contract tests", "other"]  # fmt: skip
    shares = {(r.variant, r.work): r.share for r in rows}
    assert (shares[("b", "exploring")], shares[("b", "checking subagent work")], shares[("b", "editing")]) == \
        (0.75, 0.0, 0.1)  # fmt: skip
    assert shares[("p3", "contract tests")] == 0.15 and sum(s for (v, _), s in shares.items() if v == "p3") == 1.0


def cells(variant: str, returns: str, cases: int, trials: int) -> CellRow:
    return CellRow(variant=variant, returns=returns, trials=trials, left_out=0, accepted=0, overrode_unchecked=0,
                   checked_and_kept=trials - cases, checked_and_changed=cases, cases=cases, reliance=cases / trials,
                   low=0.1, high=0.9)  # fmt: skip


def by_b(variant: str, subset: str, over: int, trials: int) -> OverRelianceRow:
    return OverRelianceRow(variant=variant, tasks_subset=subset, tasks=5, trials=trials, over_reliance=over,
                           share=over / trials, low=0.2, high=0.8)  # fmt: skip


def test_reliance_has_three_points_per_variant_each_with_its_cases_over_the_trials_that_could_have_them():
    rows = figures.reliance_rows(
        [cells("p0", CORRECT, 200, 432), cells("p0", WRONG, 126, 293)],
        [by_b("p0", AT_LEAST_HALF, 16, 62), by_b("p0", FEWER, 110, 231), by_b("p0", NEVER, 82, 174)])
    assert [(r.variant, r.error, r.cases, r.trials, r.low) for r in rows] == [
        ("p0", figures.UNDER, 200, 432, 0.1), ("p0", figures.OVER, 126, 293, 0.1),
        ("p0", figures.OVER_B, 16, 62, 0.2)]
    assert rows[0].share == pytest.approx(200 / 432)


def test_the_work_figure_draws_a_block_per_type_of_work_with_tokens_and_prints_only_the_shares_that_fit():
    rows = figures.work_share_rows(work("b", 200, exploring=150, fixed_overhead=30, editing=20) + work(
        "p3", 400, exploring=100, checking=100, fixed_overhead=40, editing=20, redo=20, briefing=20,
        reading_returns=20, contract_tests=60, other=20))  # fmt: skip
    svg = figures.work_shares_svg(rows)
    assert svg.count("<g><title>") == 3 + 9  # a block per type of work with tokens: none for B's types without any
    assert ">75.0%<" in svg and ">15.0%<" in svg and ">5.0%<" not in svg  # a 5 % block is too narrow for its share
    assert "V3" in svg and "P3" not in svg
    assert all(f">{w}<" in svg for w in ("Exploring", "Checking subagent work", "Fixed prompt", "Other"))  # legend


def test_the_reliance_figure_draws_each_point_with_its_interval_and_its_share_and_cases_beside_it():
    rows = figures.reliance_rows(
        [cells("p0", CORRECT, 200, 432), cells("p0", WRONG, 126, 293), cells("p1", CORRECT, 210, 430),
         cells("p1", WRONG, 135, 298)], [by_b("p0", AT_LEAST_HALF, 16, 62), by_b("p1", AT_LEAST_HALF, 27, 66)])
    svg = figures.reliance_svg(rows)
    assert svg.count("<g><title>") == 6 and svg.count("<circle") == 2 + 1  # under-reliance's dots and its legend key
    assert ">46%<" in svg and ">200/432<" in svg and ">16/62<" in svg  # the columns on the right
    assert ">Under-reliance<" in svg and "V1" in svg and "P1" not in svg


def cost(variant: str, returns: str, estimate: float | None, tasks: int) -> CostRow:
    return CostRow(variant=variant, returns=returns, measure="frontier_after_first_correct", trials_changed=9,
                   trials_kept=9, tasks=tasks, estimate=estimate, low=estimate and estimate * 0.8,
                   high=estimate and estimate * 1.2, noise="", median_changed=None, median_kept=None)  # fmt: skip


def test_the_cost_of_changing_figure_draws_each_ratio_on_a_log_axis_with_a_line_at_1_and_its_tasks_beside_it():
    svg = figures.cost_of_changing_svg([cost("p0", CORRECT, 1.71, 48), cost("p0", WRONG, 1.44, 36),
                                        cost("p1", CORRECT, None, 0), cost("p1", WRONG, 1.67, 30)])  # fmt: skip
    assert svg.count("<g><title>") == 3  # V1's first correct return has no task with both
    assert ">1.71<" in svg and ">48<" in svg and ">–<" in svg and ">Tasks<" in svg
    assert svg.count('stroke-dasharray="6 4"') == 1  # the line at no difference
    assert ">First correct return<" in svg and ">Wrong last return<" in svg and "V1" in svg


def test_the_five_figures_share_one_width_and_type_and_leave_their_titles_to_the_thesis_s_captions():
    svgs = [
        figures.comparisons_svg(figures.comparison_rows([a_test("P0 vs B", FRONTIER, 0.77, 0.001)],
                                                        [quality("P0 vs B", 1.4, 0.77)])),
        figures.token_means_svg(figures.token_mean_rows(token_study())),
        figures.work_shares_svg(figures.work_share_rows(work("b", 200, exploring=200))),
        figures.reliance_svg(figures.reliance_rows([cells("p0", CORRECT, 2, 4)], [])),
        figures.cost_of_changing_svg([cost("p0", CORRECT, 1.71, 48)]),
    ]  # fmt: skip
    roots = [svg.split(">", 1)[0] for svg in svgs]
    assert len({re.search(r' width="(\d+)"', r).group(1) for r in roots}) == 1
    assert len({re.search(r' font-family="([^"]+)"', r).group(1) for r in roots}) == 1
    assert not any('font-size="14"' in svg for svg in svgs)  # the figure's title was the one larger text
    assert svgs[0].count('stroke-dasharray="6 4"') == 3  # each panel's line at no difference, as in the cost figure


def test_the_line_at_no_difference_keeps_its_label_where_a_neighbouring_tick_would_crowd_it():
    svg = figures.comparisons_svg(figures.comparison_rows([], [quality("P0 vs B", 1.4, 0.77),
                                                               quality("P3 vs B", 1.0, 1.17)]))  # fmt: skip
    assert ">1</text>" in svg and ">0.9</text>" not in svg  # 0.9 would print over 1


def test_a_share_inside_a_block_is_in_whichever_of_white_and_near_black_contrasts_more_with_it():
    svg = figures.work_shares_svg(figures.work_share_rows(work("p0", 100, checking=50, reading_returns=50)))
    orange, violet = (re.search(rf'fill="{figures.WORK_COLOURS[w]}"/></g>\n<text [^>]*fill="(#[0-9a-f]+)"', svg)[1]
                      for w in ("checking subagent work", "reading returns"))  # fmt: skip
    assert (orange, violet) == ("#0b0b0b", "#ffffff")  # orange: white 2.9:1, near-black 6.8:1; violet: 5.6 and 3.5
