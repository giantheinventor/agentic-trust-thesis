"""Context processed, compute cost and cache expiry (measures/cost.py; decisions.md, "Measures"): the tokens from
opencode.db, the offline split into cached and uncached input, compute cost, and the gaps between the frontier agent's
model calls."""

from measures.measure import measure
from measures.tests.made import SEC, Made, Sub, bash, task
from measures.trial import Prompt

GLM_ACTIVE, QWEN_ACTIVE = 18e9, 3e9


def test_context_processed_is_opencode_db_s_four_counts_per_agent():
    m = Made()
    m.frontier(bash("ls"), tokens=(100, 900, 10, 20))
    m.frontier(task("explore", subs=[Sub(tokens=(50, 0, 5, 5))]), tokens=(30, 1000, 10, 0))
    c = measure(m.t).context
    assert (c.frontier_input, c.frontier_cached_input, c.frontier_output, c.frontier_reasoning) == (130, 1900, 20, 20)
    assert (c.frontier_total, c.subagent_total, c.calls_without_counts) == (2070, 60, 0)


def growing(m: Made) -> None:
    """Three frontier calls whose requests each repeat the one before, then add to it."""
    m.frontier(bash("ls"), tokens=(1000, 0, 10, 40))
    m.frontier(bash("ls"), tokens=(200, 900, 10, 0))  # vLLM cached only whole blocks: 900 of the 1000 before
    m.frontier(bash("ls"), tokens=(1250, 0, 10, 0))  # vLLM's cache was gone
    m.t.prompts = {1: Prompt(("sys", "user"), "tools"), 2: Prompt(("sys", "user", "a1", "t1"), "tools"),
                   3: Prompt(("sys", "user", "a1", "t1", "a2", "t2"), "tools")}  # fmt: skip


def test_the_part_of_a_request_that_repeats_the_session_s_last_one_counts_as_cached():
    m = Made()
    growing(m)
    c = measure(m.t).context
    # prompts 1000, 1100, 1250: the first all new, then 1100 - 1000 and 1250 - 1100 new
    assert (c.frontier_uncached_offline, c.frontier_cached_offline) == (1000 + 100 + 150, 1000 + 1100)
    assert c.frontier_computed == 1250 + 10 + 40 + 10 + 10
    assert c.offline_unknown == 0


def test_a_request_that_doesn_t_repeat_the_last_one_counts_as_uncached():
    m = Made()
    growing(m)
    m.t.prompts[3] = Prompt(("sys", "summary of it all"), "tools")  # a compaction rewrote the history
    assert measure(m.t).context.frontier_uncached_offline == 1000 + 100 + 1250
    m.t.prompts[3] = Prompt(("sys", "user", "a1", "t1", "a2", "t2"), "no tools")  # the tools changed
    assert measure(m.t).context.frontier_uncached_offline == 1000 + 100 + 1250


def test_a_subagent_session_starts_uncached_and_compute_cost_weighs_each_model_s_active_parameters():
    m = Made()
    m.frontier(task("explore", subs=[Sub(tokens=(500, 0, 20, 30)), Sub(tokens=(100, 450, 10, 0))]),
               tokens=(800, 0, 5, 5))  # fmt: skip
    m.t.prompts = {1: Prompt(("a",), None), 2: Prompt(("b",), None), 3: Prompt(("b", "x", "y"), None)}
    c = measure(m.t).context
    assert (c.frontier_computed, c.subagent_computed) == (810, 500 + 20 + 30 + 50 + 10)
    assert c.compute_pflop == 2 * (GLM_ACTIVE * 810 + QWEN_ACTIVE * 610) / 1e15


def test_without_the_relay_s_prompt_store_the_split_is_unknown():
    m = Made()
    m.frontier(bash("ls"))
    m.frontier(bash("ls"))
    c = measure(m.t).context
    assert (c.frontier_computed, c.compute_pflop, c.offline_unknown) == (None, None, 1)


def test_gaps_between_the_frontier_agent_s_requests_are_counted_with_and_without_a_handover():
    m = Made()
    for _ in range(5):
        m.frontier(bash("ls"))
    m.frontier(task("implement"))
    m.frontier(bash("ls"))
    starts = [0, 60, 361, 3_700, 3_710, 3_720, 4_400]  # s: gaps 60, 301, 3339, 10, 10, then 680 with the handover
    for s, at in zip((s for s in m.t.steps if s.agent == "frontier"), starts, strict=True):
        s.request_start_ms = at * SEC
    c = measure(m.t).context
    assert (c.gaps, c.gaps_unknown) == (6, 0)
    assert (c.handover_gaps, c.handover_gaps_over_5min, c.handover_gaps_over_1h) == (1, 1, 0)
    assert (c.own_gaps, c.own_gaps_over_5min, c.own_gaps_over_1h) == (5, 2, 0)


def test_a_gap_whose_end_isn_t_known_is_left_out_and_counted():
    m = Made()
    for _ in range(3):
        m.frontier(bash("ls"))
    m.t.steps[1].request_start_ms = None
    c = measure(m.t).context
    assert (c.gaps, c.gaps_unknown) == (0, 2)


def test_without_opencode_db_the_token_counts_are_unknown_not_zero():
    m = Made()
    m.t.has_database = False
    c = measure(m.t).context
    assert (c.frontier_total, c.subagent_total, c.frontier_input) == (None, None, None)


def test_a_call_the_trial_s_end_cut_off_is_counted_without_counts():
    m = Made(stop="time-out")
    m.frontier(bash("ls"))
    m.frontier(bash("ls"))
    last = m.t.steps[-1]
    last.finish, last.total = "", None
    last.input = last.cached_input = last.output = last.reasoning = None
    c = measure(m.t).context
    assert (c.calls_without_counts, c.frontier_total) == (1, 1030)
