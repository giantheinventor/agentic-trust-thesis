"""The analysis' command end to end (ticket 27, box 1) on made-up measures tables with effects built in
(analysis/made.py): every output is written, listed and explained, and the analysis finds the effects, and no effect
where none was built in."""

from pathlib import Path

import pytest

from analysis.__main__ import main
from analysis.load import Study
from analysis.made import make
from parser.__main__ import read_table


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> Path:
    made = tmp_path_factory.mktemp("made")
    make(made, 91, "1")
    result = made / "analysis"
    main([made / "main"], result, [made / "attempts.tsv"], [made / "calibration-1", made / "calibration-2"], 1000)
    return result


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


def test_trials_the_relay_disagrees_with_after_a_time_out_count_as_they_are(out):
    # the ticket's comments of 2026-12-02: a time-out's two flags don't drop a trial
    counts = rows(out, "counts.tsv")
    assert sum(int(r["relay_disagrees"]) for r in counts) > 0
    first = next(r for r in rows(out, "tests.tsv") if r["check"] == "main")
    unrunnable = sum(int(r["unrunnable"]) for r in counts if r["variant"] in ("b", "p0"))
    assert int(first["tasks"]) + int(first["left_out"]) == 91 and int(first["left_out"]) <= unrunnable


def test_two_trials_of_one_task_in_one_variant_stop_the_analysis():
    twice = [{"trial": f"x{i}", "task": "t", "variant": "b", "stop_reason": "finished"} for i in range(2)]
    with pytest.raises(ValueError, match="more than one trial"):
        Study(twice)
