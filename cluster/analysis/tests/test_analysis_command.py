"""The analysis' command end to end (ticket 27, box 1; main-runs/02) on made-up measures tables with effects built in
(analysis/made.py), with one repetition and with several: every output is written, listed and explained, and the
analysis finds the effects, and no effect where none was built in."""

from pathlib import Path

import pytest

from analysis.__main__ import main
from analysis.load import read_study, repetition_name
from analysis.made import make
from parser.__main__ import read_table

REPETITIONS = ["main", "main-2", "main-3", "main-4"]


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("made")
    make(folder, 91, "1", len(REPETITIONS))
    return folder


def analysed(made: Path, repetitions: list[str]) -> Path:
    result = made / f"analysis-{len(repetitions)}"
    main([made / r for r in repetitions], result, [made / r / "attempts.tsv" for r in repetitions],
         [made / "calibration-1", made / "calibration-2"], 1000)  # fmt: skip
    return result


@pytest.fixture(scope="module")
def out(made) -> Path:
    """One repetition's analysis."""
    return analysed(made, REPETITIONS[:1])


@pytest.fixture(scope="module")
def averaged(made) -> Path:
    """The analysis of all repetitions."""
    return analysed(made, REPETITIONS)


def rows(out: Path, name: str) -> list[dict[str, str]]:
    return read_table(out / name)


def test_every_output_is_written_listed_and_every_column_explained(out):
    listed = {r["file"] for r in rows(out, "outputs.tsv")}
    assert listed == {p.name for p in out.iterdir()}
    explained = {(r["file"], r["column"]) for r in rows(out, "columns.tsv")}
    for name in (n for n in listed if n.endswith(".tsv") and n not in ("outputs.tsv", "columns.tsv")):
        assert rows(out, name), f"{name} is empty"
        assert {(name, c) for c in rows(out, name)[0]} <= explained
    report = (out / "report.md").read_text()
    assert all(f"`{r['file']}`" in report for r in rows(out, "outputs.tsv"))
    assert (out / "cost-quality.svg").read_text().count("<circle") == 6


def test_the_built_in_effects_are_found(out):
    found = {(r["comparison"], r["part"]): r for r in rows(out, "predictions.tsv")}
    first = found[("P0 vs B", "Frontier context processed ↓")]  # built in: 0.70
    assert first["verdict"] == "supported" and float(first["low"]) < 0.70 < float(first["high"])
    assert first["quality"]  # its quality label beside it
    p3 = found[("P3 vs P2", "Frontier total ↓")]  # built in: 0.85
    assert p3["verdict"] == "supported" and float(p3["low"]) < 0.85 < float(p3["high"])
    assert found[("P2 vs P0", "Subagent ↑")]["verdict"] == "supported"  # built in: 1.30
    check = found[("P1 vs P0", "Manipulation check: P1 keeps more correct returns (correct returns kept ↑)")]
    assert check["verdict"] == "check passed"  # built in: 85 % vs 50 % kept
    assert found[("P4 vs P3", "Contract validity ↓")]["verdict"] == "supported"  # built in: 35 % vs 65 % valid


def test_no_effect_is_found_where_none_was_built_in(out):
    tests = {(r["comparison"], r["measure"]): r for r in rows(out, "tests.tsv") if r["check"] == "main"}
    for none in (("P2 vs P0", "frontier_total"), ("P4 vs P3", "frontier_total"), ("P1 vs P0", "subagent_total")):
        assert tests[none]["noise"] == "indistinguishable from run-to-run noise"
        assert float(tests[none]["low"]) < 1.0 < float(tests[none]["high"])


def test_every_check_and_table_has_its_rows(out):
    checks = {r["check"] for r in rows(out, "tests.tsv")}
    assert checks == {"main", "without tasks with a time-out or cap hit", "without retried tasks",
                      "side analysis: subagent wrote at least half, no shell-write violation",
                      "repository bootstrap"}  # fmt: skip
    assert {r["variant"] for r in rows(out, "noise.tsv")} == {"b", "p0", "p1", "p2", "p3", "p4"}
    assert {r["source"] for r in rows(out, "detectable.tsv")} == {"planning value (analysis-plan.md)",
                                                                    "calibration batch"}


def test_every_token_type_is_compared_for_both_agents(out):
    found = {(r["comparison"], r["agent"], r["type"]): r for r in rows(out, "token-types.tsv")}
    types = {"all types", "cached input", "uncached input", "output", "reasoning", "newly computed"}
    assert {t for c, a, t in found if (c, a) == ("P0 vs B", "frontier")} == types
    assert {t for c, a, t in found if (c, a) == ("P1 vs P0", "subagent")} == types
    tests = {(r["comparison"], r["measure"]): r for r in rows(out, "tests.tsv") if r["check"] == "main"}
    for agent, measure in (("frontier", "frontier_total"), ("subagent", "subagent_total")):
        every, test = found[("P1 vs P0", agent, "all types")], tests[("P1 vs P0", measure)]
        assert [every[c] for c in ("estimate", "low", "high")] == [test[c] for c in ("estimate", "low", "high")]


def test_tokens_per_solved_task_beside_a_verdict_are_those_of_the_secondary_measures(out):
    beside = next(r for r in rows(out, "predictions.tsv") if r["comparison"] == "P0 vs B")
    (measure,) = [r for r in rows(out, "ratios.tsv")
                  if r["comparison"] == "P0 vs B" and r["measure"] == "frontier_total per resolved task"]  # fmt: skip
    assert [beside[c] for c in ("per_solved", "per_solved_low", "per_solved_high")] == [
        measure[c] for c in ("estimate", "low", "high")]  # fmt: skip


def test_trials_the_relay_disagrees_with_after_a_time_out_count_as_they_are(out):
    # the ticket's comments of 2026-12-02: a time-out's two flags don't drop a trial
    counts = rows(out, "counts.tsv")
    assert sum(int(r["relay_disagrees"]) for r in counts) > 0
    first = next(r for r in rows(out, "tests.tsv") if r["check"] == "main")
    unrunnable = sum(int(r["unrunnable"]) for r in counts if r["variant"] in ("b", "p0"))
    assert int(first["tasks"]) + int(first["left_out"]) == 91 and int(first["left_out"]) <= unrunnable


def test_the_changed_returns_by_correctness_are_those_of_the_cells_and_reactions(out):
    changed = {r["variant"]: r for r in rows(out, "changed-by-correctness.tsv")}
    assert list(changed) == ["p0", "p1", "p2", "p3", "p4", "all"]
    for r in rows(out, "trust.tsv"):
        kind = {"first correct return": "correct", "wrong last return": "wrong"}[r["returns"]]
        row = changed[r["variant"]]
        assert (row[kind], int(row[f"{kind}_changed"])) == (
            r["trials"], int(r["overrode_unchecked"]) + int(r["checked_and_changed"]))  # fmt: skip
    for r in rows(out, "reactions.tsv"):
        assert changed[r["variant"]]["correct_large"] == r["at_least_half"]
    for column in ("correct", "correct_changed", "correct_large", "wrong", "wrong_changed", "wrong_large"):
        assert int(changed["all"][column]) == sum(int(r[column]) for v, r in changed.items() if v != "all")
    assert [r["change"] for r in rows(out, "changed-within-task.tsv")] == ["any", "large"]


# ------------------------------------------------------------------------------------------ several repetitions


def test_several_repetitions_find_the_built_in_effects_with_narrower_intervals_than_one(out, averaged):
    built_in = {("P0 vs B", "frontier_total"): 0.70, ("P1 vs P0", "frontier_total"): 0.90,
                ("P2 vs P0", "frontier_total"): 1.0, ("P3 vs P2", "frontier_total"): 0.85,
                ("P4 vs P3", "frontier_total"): 1.0, ("P1 vs P0", "subagent_total"): 1.0,
                ("P2 vs P0", "subagent_total"): 1.30, ("P3 vs P2", "subagent_total"): 1.20,
                ("P4 vs P3", "subagent_total"): 1.30}  # fmt: skip
    one, several = ({(r["comparison"], r["measure"]): r for r in rows(folder, "tests.tsv") if r["check"] == "main"}
                    for folder in (out, averaged))  # fmt: skip
    assert set(several) == set(built_in)
    for test, effect in built_in.items():
        low, high = float(several[test]["low"]), float(several[test]["high"])
        assert low < effect < high, test
        assert high / low < float(one[test]["high"]) / float(one[test]["low"]), test
        if effect != 0.90:  # too small for a test to find reliably: four repetitions find about 13 % with Holm
            assert (several[test]["noise"] == "") == (effect != 1.0), test


def test_the_report_names_the_repetitions_and_how_many_each_task_has(averaged):
    report = (averaged / "report.md").read_text()
    assert "Repetitions: 4 (main, main-2, main-3, main-4)" in report
    main_rows = [r for r in rows(averaged, "repetitions.tsv") if r["check"] == "main"]
    assert {r["variant"] for r in main_rows} == {"b", "p0", "p1", "p2", "p3", "p4"}
    assert all(r["tasks"] == "91" and r["per_task"].startswith("4 on ") for r in main_rows)


def test_the_detectable_effects_shrink_with_the_repetitions(averaged):
    found = {r["repetitions"]: float(r["decrease"]) for r in rows(averaged, "detectable.tsv")
             if r["comparison"] == "P0 vs B" and r["measure"] == "frontier_total" and r["tasks"] == "91"
             and r["alpha_name"] == "uncorrected"}  # fmt: skip
    assert set(found) == {"1", "4"} and found["4"] < found["1"]


LEVEL = {"frontier_total": "frontier_level", "subagent_total": "subagent_level"}  # a measure's level in overview.tsv


def compared(folder: Path) -> list[tuple[str, str, float]]:
    """The comparisons read beside overview.tsv's levels, each as (comparison, the agent's measure, estimate): the nine
    tests, and the main agent's tokens of the other four P variants against B."""
    tests = [(r["comparison"], r["measure"], float(r["estimate"])) for r in rows(folder, "tests.tsv")
             if r["check"] == "main"]  # fmt: skip
    against_b = [(r["comparison"], "frontier_total", float(r["frontier_estimate"]))
                 for r in rows(folder, "quality.tsv")
                 if r["subset"] == "all tasks" and r["comparison"].endswith("vs B") and r["comparison"] != "P0 vs B"]
    assert (len(tests), len(against_b)) == (9, 4)
    return tests + against_b


def levels_ratio(folder: Path, comparison: str, measure: str) -> float:
    """The first-named variant's level in overview.tsv over the second's."""
    level = {r["variant"].upper(): float(r[LEVEL[measure]]) for r in rows(folder, "overview.tsv") if r[LEVEL[measure]]}
    first, second = comparison.split(" vs ")
    return level[first] / level[second]


def test_two_variants_levels_divide_to_their_comparisons_estimate(averaged):
    # ticket main-runs/06: with four repetitions every task has a value in every variant
    assert "every comparison is over the tasks of both its levels" in (averaged / "report.md").read_text()
    for comparison, measure, estimate in compared(averaged):
        assert levels_ratio(averaged, comparison, measure) == pytest.approx(estimate, rel=1e-9), comparison
    for r in rows(averaged, "overview.tsv"):
        assert (r["frontier_tasks"], r["subagent_tasks"]) == ("91", "" if r["variant"] == "b" else "91")


def test_the_report_names_the_comparisons_whose_levels_dont_divide_to_the_estimate(out):
    # one repetition: an unrunnable trial, or one without a handover, leaves its task without a value in its variant
    report = (out / "report.md").read_text()
    named = [f"- {comparison}, {measure}: only " in report for comparison, measure, _ in compared(out)]
    assert any(named)
    for (comparison, measure, estimate), is_named in zip(compared(out), named, strict=True):
        divides = levels_ratio(out, comparison, measure) == pytest.approx(estimate, rel=1e-9)
        assert divides != is_named, comparison
    # a test the report names left out a task, as tests.tsv counts
    left_out = {(r["comparison"], r["measure"]): r["left_out"] for r in rows(out, "tests.tsv") if r["check"] == "main"}
    assert all(left_out[c, m] != "0" for (c, m, _), is_named in zip(compared(out), named, strict=True)
               if is_named and (c, m) in left_out)  # fmt: skip


def test_the_overview_s_resolution_rate_is_over_the_trials_that_count(averaged):
    # made.py grades every trial that ran, so the trials with an outcome are counts.tsv's without the unrunnable ones
    counts = {r["variant"]: r for r in rows(averaged, "counts.tsv")}
    for r in rows(averaged, "overview.tsv"):
        resolved, trials = int(counts[r["variant"]]["resolved"]), int(counts[r["variant"]]["trials"])
        counted = trials - int(counts[r["variant"]]["unrunnable"])
        assert counted < trials  # the made-up study has unrunnable trials in every variant
        assert (int(r["resolved"]), int(r["trials"])) == (resolved, counted)
        assert float(r["resolution_rate"]) == pytest.approx(resolved / counted)


def test_a_repetition_that_stopped_partway_stops_the_command(made, tmp_path):
    make(tmp_path, 5, "1")
    (tmp_path / "main").rename(tmp_path / "main-9")  # a pass that reached 5 of the 91 tasks
    with pytest.raises(SystemExit, match="main-9 has 30 of 546 trials"):
        main([made / "main", tmp_path / "main-9"], tmp_path / "out", [], None, 10)


def test_every_repetition_needs_its_own_name_and_attempts_file(made, tmp_path):
    both = [made / "main", made / "main-2"]
    with pytest.raises(SystemExit, match="same name"):
        main([made / "main", made / "main"], tmp_path, [], None, 10)
    with pytest.raises(SystemExit, match="no attempts.tsv for main-2"):
        main(both, tmp_path, [made / "main" / "attempts.tsv"], None, 10)
    with pytest.raises(SystemExit, match="of no repetition given: main-3"):
        main(both, tmp_path, [made / r / "attempts.tsv" for r in ("main", "main-2", "main-3")], None, 10)


def test_an_attempts_file_belongs_to_the_repetition_whose_folder_it_is_in(made):
    both = [made / "main", made / "main-2"]
    files = [made / "main" / "attempts.tsv", made / "main-2" / "attempts.tsv"]
    in_order, swapped = read_study(both, files), read_study(both, files[::-1])
    retried = [[s.attempts_of(r) for r in s.rows] for s in (in_order, swapped)]
    assert retried[0] == retried[1] and max(n or 0 for n in retried[0]) > 1


def test_a_measures_folder_is_named_after_its_study(tmp_path):
    assert repetition_name(tmp_path / "main-2" / "measures") == "main-2"
    assert repetition_name(tmp_path / "main-2") == "main-2"


def test_the_thesis_s_figures_draw_their_tables_rows(out):
    points = rows(out, "comparisons.tsv")
    assert (out / "comparisons.svg").read_text().count("<circle") == sum(1 for p in points if p["estimate"])
    assert sum(1 for p in points if p["test"]) == 9  # the nine tests say clear or no clear, nothing else
    means = rows(out, "token-means.tsv")
    assert {(m["variant"], m["agent"]) for m in means} == {
        ("b", "main agent"), *((v, a) for v in ("p0", "p1", "p2", "p3", "p4") for a in ("main agent", "subagents"))}
    assert (out / "token-means.svg").read_text().count("<g><title>") == 11 * (4 + 3)
    shares = rows(out, "work-shares.tsv")  # a block per type of work with tokens, each variant's adding up to all
    assert (out / "work-shares.svg").read_text().count("<g><title>") == sum(1 for w in shares if float(w["share"]) > 0)
    for v in ("b", "p0", "p1", "p2", "p3", "p4"):
        assert sum(float(w["share"]) for w in shares if w["variant"] == v) == pytest.approx(1)
    reliance = rows(out, "reliance.tsv")
    assert [r["variant"] for r in reliance] == [v for v in ("p0", "p1", "p2", "p3", "p4") for _ in range(3)]
    assert (out / "reliance.svg").read_text().count("<g><title>") == sum(1 for r in reliance if r["share"])
    costs = rows(out, "cost-of-changing.tsv")  # its own table view
    assert (out / "cost-of-changing.svg").read_text().count("<g><title>") == sum(1 for c in costs if c["estimate"])
