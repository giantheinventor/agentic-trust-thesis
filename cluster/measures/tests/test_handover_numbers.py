"""The handover numbers (measures/handovers.py; decisions.md, "Measures", handover): brief and return lengths in GLM
tokens, handovers by role, refusals by rule, unusable returns, re-prompts and their tokens, report failures, waits."""

from measures.handovers import RULES
from measures.measure import measure
from measures.tests.made import Made, Sub, task
from trial_folder import REFUSAL_RULES


def words(text: str) -> int:
    """A stand-in tokenizer: one token per word."""
    return len(text.split())


def test_brief_and_return_lengths_are_counted_with_the_glm_tokenizer():
    m = Made(variant="p2")
    m.frontier(task("implement", brief="## Goal\nFix the bug in a.py", returned='{"status": "done"}'))
    (h,) = measure(m.t, glm=words).handovers
    assert (h.brief_tokens, h.return_tokens, h.return_status) == (7, 2, "done")
    assert measure(m.t, glm=words).handover_totals.brief_tokens == 7


def test_without_the_tokenizer_the_lengths_are_unknown():
    m = Made()
    m.frontier(task("implement"))
    (h,) = measure(m.t).handovers
    assert (h.brief_tokens, h.return_tokens) == (None, None)


def test_handovers_are_counted_by_role_and_unstarted_calls_apart():
    m = Made(variant="p4")
    m.frontier(task("explore"), task("explore"))
    m.frontier(task("test"))
    m.frontier(task("implement", started=False))
    m.frontier(task("implement"))
    h = measure(m.t).handover_totals
    assert (h.explore_handovers, h.test_handovers, h.unstarted_handovers) == (2, 1, 1)
    assert measure(m.t).delegation.implement_handovers == 1


def test_refusals_are_counted_by_rule_the_subagents_re_prompt_ones_apart():
    m = Made(variant="p3")
    for rule in ("edit-lock", "edit-lock", "brief-template", "contract-tests-first", "re-prompt-result-file-only",
                 "one-handover-at-a-time", "a-new-rule"):  # fmt: skip
        m.log("refused", rule=rule, callID="c")
    h = measure(m.t).handover_totals
    assert (h.refused_edit_lock, h.brief_rejections, h.refused_contract_tests_first) == (2, 1, 1)
    assert (h.refused_one_at_a_time, h.refused_re_prompt, h.refused_other) == (1, 1, 1)


def test_the_rules_with_a_column_are_the_plugin_s():
    # The rules are the trial-folder module's, which a laptop test holds to the plugin's (test_protocol_plugin.py;
    # deepening/09)
    assert set(RULES) == set(REFUSAL_RULES)


def test_unusable_returns_re_prompts_their_tokens_and_report_failures_per_handover():
    m = Made(variant="p3")
    m.frontier(task("implement", subs=[Sub(), Sub(parent="msg_re1", tokens=(10, 990, 30, 0)),
                                       Sub(parent="msg_re1", tokens=(5, 1030, 5, 0))]))  # fmt: skip
    call = m.t.handovers[0].call_id
    m.log("unusable-return", callID=call, reprompts=0, problem="no-file")
    m.log("re-prompt-started", callID=call, number=1)
    m.log("re-prompt-ended", callID=call, number=1, message_id="msg_re1")
    m.log("return-usable", callID=call, reprompts=1)
    m.frontier(task("implement"))
    m.log("unusable-return", callID=m.t.handovers[1].call_id, reprompts=3, problem="schema")
    m.log("report-failure", callID=m.t.handovers[1].call_id)
    first, second = measure(m.t).handovers
    assert (first.unusable_returns, first.re_prompts, first.re_prompt_tokens) == (1, 1, 2070)
    assert (first.usable_first_time, first.report_failure) == (False, False)
    assert (second.unusable_returns, second.report_failure) == (1, True)
    t = measure(m.t).handover_totals
    assert (t.unusable_returns, t.re_prompts, t.re_prompt_tokens, t.report_failures) == (2, 1, 2070, 1)


def test_a_return_usable_at_once_needed_no_re_prompt():
    m = Made(variant="p2")
    m.frontier(task("implement"))
    m.log("return-usable", callID=m.t.handovers[0].call_id, reprompts=0)
    (h,) = measure(m.t).handovers
    assert (h.usable_first_time, h.re_prompts, h.re_prompt_tokens) == (True, 0, 0)


def test_the_wait_counts_overlapping_explore_handovers_once():
    m = Made()
    m.frontier(task("explore", subs=[Sub(), Sub()]), task("explore", subs=[Sub(), Sub()]))
    first, second = measure(m.t).handovers
    assert (first.wait_ms, second.wait_ms) == (13_000, 13_000)
    assert measure(m.t).handover_totals.wait_ms == 13_000


def test_misplaced_result_files_the_plugin_moved_are_counted():
    m = Made(variant="p2")
    m.log("result-file-moved", callID="c", path="result.json")
    assert measure(m.t).handover_totals.results_moved == 1
