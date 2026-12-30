"""What the measures read of one trial (TrialLogs), and the frontier agent's work laid out in time (Timeline).

TrialLogs holds the parser's rows of the trial (parser/README.md, "The tables"), the plugin's log (protocol.jsonl), the
grader's verdicts (regrade/README.md) and what the relay's prompt store says about each request. measures/load.py fills
it from a trial folder; the tests write it by hand (tests/made.py)."""

import json
import posixpath
from dataclasses import dataclass, field
from functools import cached_property
from typing import NamedTuple

from bundle.variant_configs import MISPLACED_PLACES, REPO, ROLES
from measures.lines import Change, Ledger
from measures.shell import ShellLine, read_shell
from parser.diffs import DIFF_ROLES
from parser.handovers import HandoverRow
from parser.steps import StepRow
from parser.tokens import FRONTIER, SUBAGENT
from parser.tool_calls import ToolCallRow
from tasks.testfiles import is_test_file, read_patterns
from trial_folder import DIFFS_READY, EVENT, SHELL

TEST_PATTERNS = read_patterns()
LOCKED = {v for v, roles in ROLES.items() if roles}  # the delegating variants: the edit lock holds in each
READ_EDIT_STEPS = 3  # a read followed by an edit of the file within this many model calls is part of the edit


def in_repo(path: str) -> str | None:
    """A tool call's absolute path, relative to the repo; None outside it."""
    p = posixpath.normpath(path)
    return p[len(REPO) + 1 :] if p.startswith(REPO + "/") else None


def is_test(path: str) -> bool:
    return is_test_file(path, TEST_PATTERNS)


def is_code(path: str) -> bool:
    """A file of the code change, as grading keeps it: no test file (backend/grading.py), no misplaced result file."""
    return path not in MISPLACED_PLACES and not is_test(path)


def is_repo_file(path: str) -> bool:
    """A file of the repo's change: anything but a result file a subagent in P2-P4 put into the repo by mistake
    (MISPLACED_PLACES; ticket 18). The plugin moves such a file out since then; older trials' saved diffs have it."""
    return path not in MISPLACED_PLACES


class Prompt(NamedTuple):
    """A request as the relay's prompt store keeps it: its messages and its tools, each as hashes."""

    messages: tuple[str, ...]
    tools: str | None


@dataclass
class TrialLogs:
    name: str
    task: str
    variant: str
    reward: float | None = None
    stop: str | None = None  # finished, time-out, cap hit or infrastructure (run/stop_reason.py); None if unknown
    relay_agrees: bool | None = None  # the parser's
    manipulation_check: bool | None = None  # the parser's
    has_database: bool = True  # opencode.db is there: without it the token counts are unknown, not 0
    steps: list[StepRow] = field(default_factory=list)
    calls: list[ToolCallRow] = field(default_factory=list)
    handovers: list[HandoverRow] = field(default_factory=list)
    protocol: list[dict] | None = field(default_factory=list)  # the plugin's log, line by line; None if there is none
    hidden_tests: dict | None = None  # grading/hidden-tests.json
    graded: dict[str, str] = field(default_factory=dict)  # implement handover's call id → the grader's hidden tests
    final_graded: str = ""  # the grader's hidden tests on the final code (P3, P4); "" if it has none
    contract: dict[str, str] = field(default_factory=dict)  # the grader's verdicts on the contract tests (P3, P4)
    contract_files: frozenset[str] = frozenset()  # P3, P4: the contract's test files, repo-relative
    contract_tests: str | None = None  # P3, P4: those files' part of the contract's before.diff; None without one
    final_diff: str | None = None  # the last saved after.diff: the change at the agent's end
    prompts: dict[int, Prompt] = field(default_factory=dict)  # relay request n → its prompt, from the prompt store
    parents: dict[str, str] = field(default_factory=dict)  # a message's id → the message it answers (parentID)
    first_user_text: dict[str, str] = field(default_factory=dict)  # session → its first request's user messages
    flags: list[str] = field(default_factory=list)  # what the loader couldn't read

    def logged(self, event: str, call_id: str | None = None) -> list[dict]:
        """The plugin's log lines of an event, of one call if given; none without the log."""
        return [line for line in self.protocol or [] if line.get(EVENT) == event
                and (call_id is None or str(line.get("callID")) == call_id)]  # fmt: skip


def change_of(c: ToolCallRow | HandoverRow, keep=is_repo_file) -> Change | None:
    """What a call changed in the repo, from its saved diffs; None if it has none."""
    if not c.diffs_saved:
        return None
    return Change.between(c.diff_before, c.diff_after, keep)


def return_status(h: HandoverRow) -> str:
    """The status field of a structured return (P2-P4); "" for a free-text one or a report failure."""
    try:
        value = json.loads(h.return_text)
    except ValueError:
        return ""
    status = value.get("status") if isinstance(value, dict) else None
    return status if isinstance(status, str) else ""


@dataclass
class Return:
    """An implement handover that returned (status completed, a report failure included): what it changed."""

    row: HandoverRow
    number: int  # 1, 2, … among the trial's implement returns
    change: Change | None  # its code part (is_code); None without saved diffs
    files: set[str]  # the repo files it changed, test files included: from its diffs, else OpenCode's record

    @property
    def end(self) -> int:
        return self.row.end_ms or 0


def handover_key(h: HandoverRow) -> tuple[str, int]:
    return ("handover", h.handover)


def call_key(c: ToolCallRow) -> tuple[str, int]:
    return ("call", c.call)


class Timeline:
    """The frontier agent's model calls and tool calls in order, each call's change of the repo, and the handovers."""

    def __init__(self, t: TrialLogs):
        self.t = t
        self.frontier_steps = sorted((s for s in t.steps if s.agent == FRONTIER), key=lambda s: s.step)
        self.subagent_steps = [s for s in t.steps if s.agent == SUBAGENT]
        self.index = {s.step: i for i, s in enumerate(self.frontier_steps)}  # step number → its place among them
        self.calls = sorted((c for c in t.calls if c.agent == FRONTIER), key=lambda c: (c.start_ms or 0, c.call))
        self.started = [h for h in t.handovers if h.started]
        self.implements = [h for h in self.started if h.role == "implement"]

    @cached_property
    def has_diffs(self) -> bool:
        """The plugin saved diffs in this trial (ticket 19 on): a call without any then changed nothing."""
        return bool(self.t.logged(DIFFS_READY)) or any(c.diffs_saved for c in [*self.t.calls, *self.t.handovers])

    # ------------------------------------------------------------------ what each call did

    @cached_property
    def shell(self) -> dict[int, ShellLine]:
        """Each frontier shell call's line, read by the shell rule, by its number."""
        return {c.call: read_shell(c.command) for c in self.calls if c.tool == SHELL}

    @cached_property
    def changing(self) -> list[tuple[ToolCallRow, Change]]:
        """The frontier agent's calls that changed the repo, by their saved diffs, in the order they began."""
        found = []
        for c in self.calls:
            if c.tool != "task" and (ch := change_of(c)) is not None and ch.size:
                found.append((c, ch))
        return found

    @cached_property
    def ledger(self) -> Ledger:
        """Who owns each line of the code change, call by call in the order their after.diffs were taken: the frontier
        agent's calls (call_key) and the implement and test handovers (handover_key)."""
        events = [(c.end_ms, call_key(c), change_of(c, is_code)) for c, _ in self.changing]
        events += [(h.end_ms, handover_key(h), change_of(h, is_code)) for h in self.started
                   if h.role in DIFF_ROLES]  # fmt: skip
        ledger = Ledger()
        for _, who, change in sorted(events, key=lambda e: e[0] or float("inf")):
            if change is not None:
                ledger.apply(who, change)
        return ledger

    def reads(self, c: ToolCallRow) -> set[str]:
        """The repo files a frontier call names as read: a read's file, a grep's if it names one, a shell line's (its
        ALL_CHANGES for a git diff without a path)."""
        if c.tool in ("read", "grep"):
            p = in_repo(c.path) if c.path else None
            return {p} if p else set()
        return self.shell[c.call].reads if c.tool == SHELL else set()

    def reads_of(self, c: ToolCallRow, files: set[str]) -> set[str]:
        """Which of these repo files a frontier call reads."""
        if c.tool == SHELL:
            return self.shell[c.call].reads_of(files)
        return self.reads(c) & files

    def step_of(self, c: ToolCallRow) -> int:
        """The place among the frontier agent's model calls of the one that made this call."""
        return self.index.get(c.step or 0, -1)

    def edits_after_read(self, c: ToolCallRow, path: str, until: int | None = None) -> list[ToolCallRow]:
        """The frontier agent's changes of the file in the read's own model call or the next READ_EDIT_STEPS ones,
        before `until` (ms) if given: a read followed by one is part of the edit (decisions.md, "Measures",
        checking)."""
        at = self.step_of(c)
        return [e for e, ch in self.changing if at <= self.step_of(e) <= at + READ_EDIT_STEPS and path in ch.files
                and (until is None or (e.start_ms or 0) < until)]  # fmt: skip

    # ------------------------------------------------------------------ handovers and returns

    @cached_property
    def returns(self) -> list[Return]:
        found = []
        for h in self.implements:
            if h.status != "completed":
                continue
            change = change_of(h, is_code)
            whole = change_of(h)
            if whole is not None:
                files = whole.files
            else:
                files = {p for f in h.changed_files.splitlines() if (p := in_repo(f)) and is_repo_file(p)}
            found.append(Return(h, len(found) + 1, change, files))
        return found

    def next_implement(self, r: Return) -> HandoverRow | None:
        """The implement handover after a return, failed ones included: it ends the return's part of the log."""
        return next((h for h in self.implements if h.handover > r.row.handover), None)

    def part_end(self, r: Return) -> int | None:
        """When the return's part of the log ends: the next implement handover's start; None: the trial's end."""
        nxt = self.next_implement(r)
        return nxt.start_ms if nxt is not None else None

    def calls_after(self, r: Return) -> list[ToolCallRow]:
        """The frontier agent's tool calls in the return's part of the log."""
        until = self.part_end(r)
        return [c for c in self.calls if c.start_ms is not None and c.start_ms >= r.end
                and (until is None or c.start_ms < until)]  # fmt: skip

    def returned_before(self, ms: int) -> list[Return]:
        """The implement returns that had come back by then."""
        return [r for r in self.returns if r.end <= ms]

    @property
    def first_implement_call(self) -> HandoverRow | None:
        return self.implements[0] if self.implements else None
