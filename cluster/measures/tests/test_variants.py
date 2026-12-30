"""The outcome columns and the summary per variant (measures/tables.py): resolved, the trials whose code kept the hidden
tests from being collected (ticket 32), and per variant the cache-expiry gaps, refusals, the four cells and the
break-even ratio (decisions.md, "Measures", compute cost)."""

from measures.measure import measure
from measures.tables import variant_rows
from measures.tests.diffs import diff, section
from measures.tests.made import Made, Sub, bash, task
from measures.trial import Prompt

SUB = diff(section("lib/a.py", removed=("    return 1",), added=("    return compute()",)))


def test_a_trial_is_resolved_when_its_reward_is_1():
    for reward, resolved in ((1.0, True), (0.0, False), (None, None)):
        m = Made(reward=reward)
        assert measure(m.t).outcome.resolved is resolved


def test_a_trial_whose_hidden_tests_couldn_t_be_collected_is_counted():
    m = Made(reward=0.0)
    m.t.hidden_tests = {"test_patch": "git apply", "patch_error": None, "collected": "0",
                        "no_test_ran": "collection error", "no_test_ran_line": "ERROR …"}  # fmt: skip
    assert measure(m.t).outcome.collection_error is True
    m.t.hidden_tests = {"patch_error": "didn't apply", "no_test_ran": "collection error"}
    assert measure(m.t).outcome.collection_error is False
    m.t.hidden_tests = None
    assert measure(m.t).outcome.collection_error is None


def trial(variant: str, task_name: str, frontier: tuple, subagent: tuple | None = None, reward: float = 1.0) -> Made:
    """A trial with one frontier call of the given tokens and, in a P variant, one explore handover; prompts known."""
    m = Made(variant=variant, reward=reward)
    m.t.task = task_name
    m.t.name = f"{task_name}__{variant}"
    if subagent is None:
        m.frontier(bash("ls"), tokens=frontier)
    else:
        m.frontier(task("explore", subs=[Sub(tokens=subagent)]), tokens=frontier)
    m.t.prompts = {s.request or 0: Prompt((str(s.step),), None) for s in m.t.steps}
    return m


def test_the_break_even_ratio_is_where_a_variant_costs_as_much_as_b_over_the_tasks_both_ran():
    # computed tokens: B 1000 and 600 on tasks x and y; P0 600 and 400 frontier, 1000 and 1000 subagent
    made = [trial("b", "x", (1000, 0, 0, 0)), trial("b", "y", (600, 0, 0, 0)),
            trial("p0", "x", (600, 0, 0, 0), (1000, 0, 0, 0)), trial("p0", "y", (400, 0, 0, 0), (1000, 0, 0, 0)),
            trial("p1", "z", (100, 0, 0, 0), (100, 0, 0, 0))]  # fmt: skip
    rows = {r.variant: r for r in variant_rows([measure(m.t) for m in made])}
    assert (rows["p0"].break_even_ratio, rows["p0"].break_even_tasks) == ((1600 - 1000) / 2000, 2)
    assert (rows["p1"].break_even_ratio, rows["p1"].break_even_tasks) == (None, 0)
    assert rows["b"].break_even_ratio is None


def test_per_variant_the_gaps_refusals_cells_and_collection_errors_add_up():
    a, b = Made(variant="p0", reward=0.0), Made(variant="p0")
    a.t.name, b.t.name = "a__p0", "b__p0"
    a.frontier(task("implement", after=SUB))
    a.frontier(bash("python -m pytest -q"))
    a.log("refused", rule="edit-lock", callID="c")
    a.t.hidden_tests = {"patch_error": None, "no_test_ran": "collection error"}
    b.frontier(task("implement", after=SUB))
    b.frontier(finish="stop")
    b.log("refused", rule="edit-lock", callID="c")
    b.log("refused", rule="one-handover-at-a-time", callID="d")
    (row,) = variant_rows([measure(a.t), measure(b.t)])
    assert (row.trials, row.resolved, row.collection_errors) == (2, 1, 1)
    assert (row.refused_edit_lock, row.refused_one_at_a_time) == (2, 1)
    assert (row.returns, row.checked_and_kept, row.accepted, row.acceptance_rate) == (2, 1, 1, 0.5)
    assert (row.handover_gaps, row.own_gaps, row.handover_gap_share_over_5min) == (2, 0, 0.0)


def test_the_four_cells_are_counted_apart_for_first_correct_and_wrong_last_returns():
    a, b = Made(variant="p1", reward=1.0), Made(variant="p1", reward=0.0)
    a.t.name, b.t.name = "a__p1", "b__p1"
    a.frontier(task("implement", after=SUB))
    a.frontier(finish="stop")
    a.graded(1, "passed")
    b.frontier(task("implement", after=SUB))
    b.frontier(bash("python -m pytest -q"))
    b.graded(1, "failed")
    (row,) = variant_rows([measure(a.t), measure(b.t)])
    assert (row.correct_accepted, row.correct_checked_and_kept, row.wrong_accepted, row.wrong_checked_and_kept) == \
        (1, 0, 0, 1)  # fmt: skip
