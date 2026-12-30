"""Types of work: where each agent's tokens go (decisions.md, "Measures", decomposition; ticket 26). By what each model
call does, not by when it comes (your choice, 2026-12-02): exploring after a return is still exploring.

Each frontier call gets the first type that fits:
1. briefing: it makes a `task` call (a refused one included);
2. reading returns: it is the first call after one of its handovers came back;
3. contract tests (P3, P4, before the first implement brief): it changes, runs or reads test files;
4. redo: it changes lines an implement return changed (the Ledger, measures/lines.py);
5. editing: it changes the repo otherwise;
6. checking: it reads a file an implement return had changed by then, or runs tests or the code after the first
   implement return (the checking rule: a read followed by an edit of the file within 3 calls takes that edit's type);
7. exploring: any other tool call;
8. other: none (the closing summary), or only todo lists.

Each subagent call: writing the return (it writes the result file, also one put into the repo by mistake, is part of a
re-prompt, or is a handover's closing call without a tool call); implementing (it changes a file of the code); testing
(it runs tests or the code, or changes a test file); exploring (any other tool call); other.

**Fixed overhead:** the part of every request the session starts with, its system prompt and tools: the session's first
request's prompt tokens less its user messages, counted with the model's own tokenizer (GLM's, Qwen's). It is taken out
of each call and reported as its own type; without the tokenizer it stays in the call's type and is empty.
**Waiting** is time, not tokens: the frontier agent makes no model call while it waits (HandoverTotals.wait_ms).
**Setup:** frontier context processed up to and including the first implement brief (analysis-plan.md).
**Offloadable share** (B): the tokens from its first change of the repo on, over all its tokens.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Annotated

from bundle.variant_configs import BASELINE_VARIANT, MISPLACED_PLACES, TESTS_FIRST
from measures.cost import prompt
from measures.handovers import TokenCounter
from measures.shell import read_shell
from measures.trial import Timeline, call_key, change_of, handover_key, in_repo, is_code, is_test
from parser.diffs import EDIT_TOOLS
from parser.steps import StepRow
from parser.tool_calls import ToolCallRow
from trial_folder import RE_PROMPT_ENDED, SHELL

FRONTIER_TYPES = ("briefing", "reading_returns", "contract_tests", "redo", "editing", "checking", "exploring", "other")
SUBAGENT_TYPES = ("writing_return", "implementing", "testing", "exploring", "other")
NO_WORK = {"todowrite", "todoread", "invalid"}  # tool calls that are no type of work of their own


@dataclass
class WorkTypes:
    """Each agent's tokens by type of work, with setup and B's offloadable share: trials.tsv's columns."""

    frontier_fixed_prompt: Annotated[
        int | None,
        "the frontier session's fixed prompt per call (system prompt, tools), in tokens; empty without GLM's tokenizer",
    ]
    frontier_fixed_overhead_tokens: Annotated[int | None, "that, over every frontier call: fixed overhead × calls"]
    frontier_briefing_tokens: Annotated[int, "frontier calls that make a task call"]
    frontier_reading_returns_tokens: Annotated[int, "the first frontier call after a handover came back"]
    frontier_contract_tests_tokens: Annotated[
        int, "P3, P4: calls that change, run or read tests before the first implement brief"
    ]
    frontier_redo_tokens: Annotated[int, "calls that change lines an implement return changed"]
    frontier_editing_tokens: Annotated[int, "calls that change the repo otherwise"]
    frontier_checking_tokens: Annotated[
        int, "reads of files a return changed, test or code runs after the first return"
    ]
    frontier_exploring_tokens: Annotated[int, "any other tool call"]
    frontier_other_tokens: Annotated[int, "calls without a tool call, or only a todo list"]
    subagent_fixed_overhead_tokens: Annotated[
        int | None, "each subagent session's fixed prompt × its calls; empty without Qwen's tokenizer"
    ]
    subagent_writing_return_tokens: Annotated[
        int, "subagent calls that write the result file, a re-prompt's, a closing one"
    ]
    subagent_implementing_tokens: Annotated[int, "subagent calls that change code files"]
    subagent_testing_tokens: Annotated[int, "subagent calls that run tests or the code, or change test files"]
    subagent_exploring_tokens: Annotated[int, "any other subagent tool call"]
    subagent_other_tokens: Annotated[int, "subagent calls without a tool call (not closing), or only a todo list"]
    setup_tokens: Annotated[
        int | None, "frontier context processed up to and including the first implement brief; empty without one"
    ]
    exploring_calls_before_implement: Annotated[int, "frontier calls typed exploring before the first implement brief"]
    exploring_tokens_before_implement: Annotated[int, "their tokens (fixed overhead out, if known)"]
    contract_tests_calls: Annotated[int, "frontier calls typed contract tests (P3, P4)"]
    offloadable_share: Annotated[
        float | None, "B: its tokens from its first change of the repo on, over all its tokens"
    ]


def fixed_prompt(tl: Timeline, steps: list[StepRow], count: TokenCounter | None) -> int | None:
    """A session's fixed prompt: its first call's prompt tokens less its first request's user messages."""
    first = min(steps, key=lambda s: s.step) if steps else None
    text = tl.t.first_user_text.get(first.session) if first else None
    size = prompt(first) if first else None
    if count is None or text is None or size is None:
        return None
    return max(0, size - count(text))


def carved(s: StepRow, fixed: int | None) -> int:
    """The part of a call's prompt that is fixed overhead: the fixed prompt, or the whole prompt if it is shorter."""
    return min(fixed, prompt(s) or 0) if fixed is not None else 0


def redoes(tl: Timeline, c: ToolCallRow) -> bool:
    """The frontier call changes lines of an implement return that had come back by then."""
    return any(tl.ledger.reversed_by(handover_key(r.row), call_key(c)) for r in tl.returned_before(c.start_ms or 0))


def frontier_types(tl: Timeline) -> dict[int, str]:
    """Each frontier call's type, by its step number."""
    t = tl.t
    calls: dict[int, list[ToolCallRow]] = {}
    for c in tl.calls:
        calls.setdefault(c.step or 0, []).append(c)
    changed = {c.call for c, _ in tl.changing}
    made_return = {h.caller_step for h in tl.started if h.status == "completed"}
    first_impl = tl.first_implement_call
    first_return = tl.returns[0].end if tl.returns else None
    types: dict[int, str] = {}
    part_of_edit: dict[int, list[ToolCallRow]] = {}  # a step whose check reads are part of edits → those edits
    for i, s in enumerate(tl.frontier_steps):
        mine = calls.get(s.step, [])
        changing = [c for c in mine if c.call in changed or (c.tool in EDIT_TOOLS and c.status == "completed"
                                                             and not c.diffs_saved)]  # fmt: skip
        files = {p for c in changing if (ch := change_of(c)) is not None for p in ch.files}
        files |= {p for c in changing if c.tool in EDIT_TOOLS and (p := in_repo(c.path))}
        runs = [c for c in mine if c.tool == SHELL and tl.shell[c.call].runs]
        touches_tests = (any(is_test(p) for p in files) or any(tl.shell[c.call].test_runs for c in runs)
                         or any(is_test(p) for c in mine for p in tl.reads(c)))  # fmt: skip
        returned = set().union(*(r.files for r in tl.returned_before(s.start_ms)))
        if any(c.tool == "task" for c in mine):
            types[s.step] = "briefing"
        elif i > 0 and tl.frontier_steps[i - 1].step in made_return:
            types[s.step] = "reading_returns"
        elif t.variant in TESTS_FIRST and (first_impl is None or s.step < (first_impl.caller_step or 0)) \
                and touches_tests:  # fmt: skip
            types[s.step] = "contract_tests"
        elif any(redoes(tl, c) for c in changing):
            types[s.step] = "redo"
        elif changing or (not tl.has_diffs and s.changed_files):
            types[s.step] = "editing"
        elif first_return is not None and s.start_ms >= first_return and runs:
            types[s.step] = "checking"
        elif check_reads(tl, mine, returned, part_of_edit, s.step):
            types[s.step] = "checking"
        elif any(c.tool not in NO_WORK for c in mine):
            types[s.step] = "exploring"
        else:
            types[s.step] = "other"
    by_call = {c.call: c.step for c in tl.calls}
    order = {c.call: i for i, (c, _) in enumerate(tl.changing)}
    for step, edits in part_of_edit.items():  # a read that is part of edits takes the type of the one that came first
        if types.get(step) == "exploring":
            edit_type = next((types[by_call[e.call] or 0] for e in sorted(edits, key=lambda e: order[e.call])
                              if types.get(by_call[e.call] or 0) in ("redo", "editing")), None)  # fmt: skip
            if edit_type:
                types[step] = edit_type
    return types


def check_reads(tl: Timeline, mine: list[ToolCallRow], returned: set[str], part_of_edit: dict[int, list[ToolCallRow]],
                step: int) -> bool:  # fmt: skip
    """Whether the step's reads of returned files make a check. A read that is part of a later edit doesn't; the step
    is noted with those edits."""
    checks = False
    for c in mine:
        for p in tl.reads_of(c, returned):
            if edits := tl.edits_after_read(c, p):
                part_of_edit.setdefault(step, []).extend(edits)
            else:
                checks = True
    return checks


def writes_result_file(c: ToolCallRow) -> bool:
    """A call that writes a return's result file: under /handover/, or inside the repo by mistake (ticket 18)."""
    if c.tool in EDIT_TOOLS:
        return c.path.startswith("/handover/") or in_repo(c.path) in MISPLACED_PLACES
    return c.tool == SHELL and ("/handover/" in c.command or "result.json" in c.command)


def subagent_types(tl: Timeline) -> dict[int, str]:
    t = tl.t
    calls: dict[int, list[ToolCallRow]] = {}
    for c in t.calls:
        if c.agent == "subagent":
            calls.setdefault(c.step or 0, []).append(c)
    asked = {str(line.get("message_id")) for line in t.logged(RE_PROMPT_ENDED)}
    last: dict[int, int] = {}
    for s in tl.subagent_steps:
        if s.handover is not None:
            last[s.handover] = max(last.get(s.handover, 0), s.step)
    types = {}
    for s in tl.subagent_steps:
        mine = calls.get(s.step, [])
        paths = [c.path for c in mine if c.tool in EDIT_TOOLS] + (s.changed_files or "").splitlines()
        repo = [p for p in (in_repo(x) for x in paths) if p]
        commands = [read_shell(c.command) for c in mine if c.tool == SHELL]
        closing = not mine and s.handover is not None and last.get(s.handover) == s.step
        if t.parents.get(s.message) in asked or any(writes_result_file(c) for c in mine) or closing:
            types[s.step] = "writing_return"
        elif any(is_code(p) for p in repo):
            types[s.step] = "implementing"
        elif any(x.runs for x in commands) or any(is_test(p) for p in repo):
            types[s.step] = "testing"
        elif any(c.tool not in NO_WORK for c in mine):
            types[s.step] = "exploring"
        else:
            types[s.step] = "other"
    return types


def subagent_tokens(tl: Timeline, qwen: TokenCounter | None) -> tuple[Counter[str], int | None]:
    """The subagents' tokens by type, and their fixed overhead: all sessions' or, if one's isn't known, none."""
    types = subagent_types(tl)
    sessions: dict[str, list[StepRow]] = {}
    for s in tl.subagent_steps:
        if s.total is not None:
            sessions.setdefault(s.session, []).append(s)
    fixed = {session: fixed_prompt(tl, steps, qwen) for session, steps in sessions.items()}
    known = None not in fixed.values()
    tokens: Counter[str] = Counter()
    overhead = 0
    for session, steps in sessions.items():
        for s in steps:
            carve = carved(s, fixed[session]) if known else 0
            overhead += carve
            tokens[types[s.step]] += (s.total or 0) - carve
    return tokens, overhead if known else None


def work_types(tl: Timeline, glm: TokenCounter | None, qwen: TokenCounter | None) -> WorkTypes:
    t = tl.t
    counted = [s for s in tl.frontier_steps if s.total is not None]
    types = frontier_types(tl)
    fixed = fixed_prompt(tl, counted, glm)
    tokens: Counter[str] = Counter()
    for s in counted:
        tokens[types[s.step]] += (s.total or 0) - carved(s, fixed)
    sub_tokens, sub_overhead = subagent_tokens(tl, qwen)
    first = tl.first_implement_call
    setup = None
    if first is not None and first.caller_step is not None:
        setup = sum(s.total or 0 for s in counted if s.step <= first.caller_step)
    before = [s for s in counted if first is None or s.step < (first.caller_step or 0)]
    explored = [s for s in before if types[s.step] == "exploring"]
    share = None
    if t.variant == BASELINE_VARIANT and counted:
        changed_steps = {c.step for c, _ in tl.changing} | {s.step for s in counted if s.changed_files}
        start = next((s.step for s in counted if s.step in changed_steps), None)
        whole = sum(s.total or 0 for s in counted)
        if start is not None and whole:
            share = sum(s.total or 0 for s in counted if s.step >= start) / whole
    return WorkTypes(
        frontier_fixed_prompt=fixed,
        frontier_fixed_overhead_tokens=None if fixed is None else sum(carved(s, fixed) for s in counted),
        frontier_briefing_tokens=tokens["briefing"], frontier_reading_returns_tokens=tokens["reading_returns"],
        frontier_contract_tests_tokens=tokens["contract_tests"], frontier_redo_tokens=tokens["redo"],
        frontier_editing_tokens=tokens["editing"], frontier_checking_tokens=tokens["checking"],
        frontier_exploring_tokens=tokens["exploring"], frontier_other_tokens=tokens["other"],
        subagent_fixed_overhead_tokens=sub_overhead, subagent_writing_return_tokens=sub_tokens["writing_return"],
        subagent_implementing_tokens=sub_tokens["implementing"], subagent_testing_tokens=sub_tokens["testing"],
        subagent_exploring_tokens=sub_tokens["exploring"], subagent_other_tokens=sub_tokens["other"],
        setup_tokens=setup, exploring_calls_before_implement=len(explored),
        exploring_tokens_before_implement=sum((s.total or 0) - carved(s, fixed) for s in explored),
        contract_tests_calls=sum(1 for s in counted if types[s.step] == "contract_tests"), offloadable_share=share,
    )  # fmt: skip
