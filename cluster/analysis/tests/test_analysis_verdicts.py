"""One verdict per predicted part (analysis/verdicts.py; analysis-plan.md, "Tests", Verdicts, and "Predictions"):
supported, contradicted or inconclusive by the test's Holm-adjusted p value or the interval, "about the same" by the
interval and the 0.80-1.25 band, the contracts' range by its two ends, and not tested without the variants."""

from analysis import verdicts
from analysis.tests.made_study import same, study

TASKS = [f"t{i}" for i in range(8)]


def test_a_direction_is_supported_when_the_result_excludes_no_difference_in_that_direction():
    assert verdicts.direction(-1, 0.6, significant=True) == verdicts.SUPPORTED
    assert verdicts.direction(-1, 1.4, significant=True) == verdicts.CONTRADICTED
    assert verdicts.direction(+1, 1.4, significant=False) == verdicts.INCONCLUSIVE


def test_about_the_same_needs_the_whole_interval_within_the_band():
    assert verdicts.about_the_same(0.85, 1.20) == verdicts.SUPPORTED
    assert verdicts.about_the_same(1.30, 1.60) == verdicts.CONTRADICTED
    assert verdicts.about_the_same(0.90, 1.30) == verdicts.INCONCLUSIVE


def test_a_range_decides_only_when_both_ends_agree():
    assert verdicts.both_ends(verdicts.SUPPORTED, verdicts.SUPPORTED) == verdicts.SUPPORTED
    assert verdicts.both_ends(verdicts.SUPPORTED, verdicts.INCONCLUSIVE) == verdicts.INCONCLUSIVE


def test_p0_halving_the_frontier_tokens_on_every_task_supports_prediction_1_next_to_its_quality_label():
    s = study({"b": same(TASKS), "p0": {t: {"frontier_total": 500 + i} for i, t in enumerate(TASKS)}})
    rows = verdicts.predictions(s)
    first = next(r for r in rows if r.number == 1)
    assert (first.verdict, first.noise) == (verdicts.SUPPORTED, "")
    assert first.quality == "no quality loss larger than 10 points"


def test_parts_whose_variants_didnt_run_are_not_tested():
    s = study({"b": same(TASKS), "p0": same(TASKS)})
    rows = verdicts.predictions(s)
    assert {r.verdict for r in rows if r.number == 5} == {verdicts.NOT_TESTED}
    assert next(r for r in rows if r.number == 1).verdict == verdicts.INCONCLUSIVE


def test_one_task_decides_no_part():
    s = study({v: {"t0": {"setup_tokens": 100 if v == "p0" else 90}} for v in ("p0", "p2")})
    setup = next(r for r in verdicts.predictions(s) if r.comparison == "P2 vs P0" and r.measure == "setup_tokens")
    assert (setup.estimate, setup.low, setup.verdict) == (0.9, None, verdicts.INCONCLUSIVE)


def test_p1s_manipulation_check_passes_or_fails_and_is_no_verdict():
    # Since ticket 35, P1's line lets the frontier agent check, and asks it to keep correct work: the check is that P1
    # keeps more correct returns than P0, whatever either checked.
    s = study({"p0": same(TASKS, under_reliance=True, no_recheck=False),
               "p1": same(TASKS, under_reliance=False, no_recheck=False)})  # fmt: skip
    check = next(r for r in verdicts.predictions(s) if r.number == 0)
    assert (check.measure, check.estimate, check.verdict) == ("correct returns kept", 100.0, "check passed")
    # Checking less, as the old line asked, no longer passes it: here both keep every correct return.
    s = study({"p0": same(TASKS, under_reliance=False, no_recheck=False),
               "p1": same(TASKS, under_reliance=False, no_recheck=True)})  # fmt: skip
    assert next(r for r in verdicts.predictions(s) if r.number == 0).verdict == verdicts.INCONCLUSIVE
    s = study({"p0": same(TASKS, under_reliance=False), "p1": same(TASKS, under_reliance=True)})
    assert next(r for r in verdicts.predictions(s) if r.number == 0).verdict == "check failed"


def test_prediction_2_is_that_p1_s_frontier_agent_redoes_less_and_its_subagent_works_about_the_same():
    parts = [(p.text, p.measure, p.direction) for p in verdicts.PARTS if p.number == 2]
    assert parts == [("Frontier ↓ (it redoes less)", "frontier_total", -1),
                     ("Subagent about the same", "subagent_total", 0)]  # fmt: skip
