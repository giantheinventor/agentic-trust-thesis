"""Hand-made trials for the measures' tests: the parser's rows (steps, tool calls, handovers), the plugin's log, the
grader's verdicts and the saved diffs, written as a trial would leave them, step by step.

A frontier step is one model call of the frontier agent with its tool calls. Time runs on as the trial goes: each step
starts 1 s after the last one ended, each of its tool calls starts 1 s after the step and takes 1 s, a handover as long
as its subagent's steps. The repo's change so far (`self.repo`) is what the next call's before.diff holds; a call that
changes the repo is given the change after it, its after.diff."""

from dataclasses import dataclass, field

from measures.lines import Change
from measures.trial import TrialLogs
from parser.handovers import HandoverRow
from parser.steps import StepRow
from parser.tool_calls import ToolCallRow
from trial_folder.tests.made import log_line

SEC = 1000
FRONTIER_SESSION, SUB = "ses_root", "ses_sub"


@dataclass
class Sub:
    """A subagent's model call in a handover: its tool calls as (tool, path or command), what it changed."""

    tools: list[tuple[str, str]] = field(default_factory=list)
    changed: tuple[str, ...] = ()  # absolute paths, as OpenCode's patch part names them
    tokens: tuple[int, int, int, int] = (100, 900, 20, 10)
    finish: str = "tool-calls"
    parent: str = ""  # the message it answers, if it is a re-prompt's


@dataclass
class Call:
    """A tool call of a frontier step, before it gets its times."""

    tool: str
    path: str = ""
    command: str = ""
    output: str = ""
    exit_code: int | None = 0
    after: str | None = None  # the repo's change after it; None: it changed nothing
    before: str | None = None  # the repo's change before it, if not the change so far (a call beside a handover)
    status: str = "completed"
    # a handover's
    role: str = ""
    brief: str = ""
    returned: str = "Done."
    subs: list[Sub] = field(default_factory=list)
    started: bool = True
    call_id: str = ""


def read(path: str) -> Call:
    return Call("read", path=path)


def bash(command: str, output: str = "", exit_code: int | None = 0, after: str | None = None) -> Call:
    return Call("bash", command=command, output=output, exit_code=exit_code, after=after)


def edit(path: str, after: str) -> Call:
    return Call("edit", path=path, after=after)


def task(role: str, after: str | None = None, brief: str = "Do it.", returned: str = "Done.",
         subs: list[Sub] | None = None, status: str = "completed", started: bool = True) -> Call:  # fmt: skip
    return Call("task", role=role, after=after, brief=brief, returned=returned, subs=subs or [Sub()], status=status,
                started=started)  # fmt: skip


class Made:
    def __init__(self, variant: str = "p0", reward: float | None = 1.0, stop: str | None = "finished"):
        self.t = TrialLogs(name="task__abc", task="task", variant=variant, reward=reward, stop=stop)
        self.clock = 10 * SEC
        self.repo = ""  # the repo's change so far
        self.n_calls = 0

    def _step(self, session: str, agent: str, role: str, start: int, end: int | None, tokens: tuple, finish: str,
              n_tools: int, changed: str | None, handover: int | None, parent: str = "") -> StepRow:  # fmt: skip
        n = len(self.t.steps) + 1
        in_session = sum(s.session == session for s in self.t.steps) + 1
        i, c, o, r = tokens
        row = StepRow(trial=self.t.name, step=n, session=session, session_step=in_session, agent=agent,
                      opencode_agent=role, handover=handover, message=f"msg{n}", start_ms=start, end_ms=end,
                      finish=finish, input=i, cached_input=c, output=o, reasoning=r, total=i + c + o + r,
                      tool_calls=n_tools, changed_files=changed, request=n, request_start_ms=start + 50,
                      request_ms=500, queue_ms=0.0, first_token_ms=1.0, generation_ms=1.0, error="")  # fmt: skip
        self.t.steps.append(row)
        if parent:
            self.t.parents[row.message] = parent
        return row

    def _call(self, step: StepRow, c: Call, start: int, end: int | None, before: str | None, after: str | None,
              agent: str = "frontier", session: str = FRONTIER_SESSION, handover: int | None = None,
              role: str = "frontier") -> ToolCallRow:  # fmt: skip
        self.n_calls += 1
        saved = before is not None and after is not None
        row = ToolCallRow(trial=self.t.name, call=self.n_calls, step=step.step, session=session, agent=agent,
                          opencode_agent=role, handover=handover, part=f"prt{self.n_calls}",
                          call_id=c.call_id or f"call{self.n_calls}", tool=c.tool, status=c.status, start_ms=start,
                          end_ms=end, path=c.path, command=c.command,
                          exit_code=c.exit_code if c.tool == "bash" else None,
                          input="{}", output=c.output, output_chars=len(c.output), diff="", diff_before=before,
                          diff_after=after, diffs_saved=True if saved else None, error="")  # fmt: skip
        self.t.calls.append(row)
        return row

    def frontier(self, *calls: Call, tokens: tuple[int, int, int, int] = (100, 900, 10, 20), finish: str = "") -> int:
        """One model call of the frontier agent making these tool calls; returns its step number."""
        start = self.clock
        step = self._step(FRONTIER_SESSION, "frontier", "frontier", start, None, tokens,
                          finish or ("tool-calls" if calls else "stop"), len(calls), None, None)  # fmt: skip
        changed: list[str] = []
        end = start + SEC
        for c in calls:
            c_start = start + SEC
            if c.tool == "task":
                end = max(end, self._handover(step, c, c_start, changed))
                continue
            c_end = c_start + SEC
            end = max(end, c_end)
            before = c.before if c.before is not None else self.repo
            after = c.after if c.after is not None else before
            keeps = c.tool in ("edit", "write", "apply_patch") or c.after is not None
            row = self._call(step, c, c_start, c_end, before if keeps else None, after if keeps else None)
            if c.after is not None:
                changed += sorted(Change.between(self.repo, c.after).files)
                self.repo = c.after
            del row
        step.end_ms = end + SEC
        step.changed_files = "\n".join(f"/testbed/{p}" for p in changed)
        self.clock = step.end_ms + SEC
        return step.step

    def _handover(self, step: StepRow, c: Call, start: int, changed: list[str]) -> int:
        n = len(self.t.handovers) + 1
        child = f"{SUB}{n}" if c.started else ""
        call_id = c.call_id or f"task{n}"
        c.call_id = call_id
        before = self.repo if c.started and c.role in ("implement", "test") else None
        clock = start + SEC
        sub_rows: list[StepRow] = []
        for s in c.subs if c.started else []:
            row = self._step(child, "subagent", c.role, clock, clock + 5 * SEC, s.tokens, s.finish, len(s.tools),
                             "\n".join(s.changed), n, s.parent)  # fmt: skip
            for tool, what in s.tools:
                sc = Call(tool, path=what if tool != "bash" else "", command=what if tool == "bash" else "")
                self._call(row, sc, clock + SEC, clock + 2 * SEC, None, None, "subagent", child, n, c.role)
            sub_rows.append(row)
            clock += 6 * SEC
        end = clock if c.status != "running" else None
        after = (c.after if c.after is not None else self.repo) if before is not None and end is not None else None
        row = self._call(step, c, start, end, before, after)
        totals = [sum(x) for x in zip(*[(s.input, s.cached_input, s.output, s.reasoning) for s in sub_rows])] or [0] * 4
        self.t.handovers.append(HandoverRow(
            trial=self.t.name, handover=n, caller=FRONTIER_SESSION, caller_step=step.step, tool_call=row.call,
            call=row.part, call_id=call_id, status=c.status if c.started else "error", role=c.role, child_session=child,
            child_session_agent=c.role if c.started else "", model="qwen" if c.started else "", started=c.started,
            resumed=False, steps=len(sub_rows), input=totals[0], cached_input=totals[1], output=totals[2],
            reasoning=totals[3], total=sum(totals), start_ms=start, end_ms=end,
            wait_ms=None if end is None else end - start, relay_requests=len(sub_rows), queue_ms=0.0,
            queue_times_missing=0, wait_net_ms=None if end is None else float(end - start), tool_calls=0,
            compactions=0, brief=c.brief, brief_chars=len(c.brief), return_text=c.returned if c.status == "completed"
            else "", return_chars=len(c.returned), changed_files="", diff_before=before, diff_after=after,
            diffs_saved=True if before is not None and after is not None else None,
            error="" if c.started and c.status != "error" else "Refused by the protocol: …",
        ))  # fmt: skip
        if after is not None:
            self.repo = after
        return (end or clock) + SEC

    def log(self, event: str, **fields) -> None:
        """A line of the plugin's log, protocol.jsonl, made by log_line."""
        if self.t.protocol is None:
            self.t.protocol = []
        self.t.protocol.append(log_line(event, **fields))

    def graded(self, handover: int, hidden: str) -> None:
        """The grader's verdict on an implement handover's code: passed or failed (regrade/, versions.tsv)."""
        self.t.graded[self.t.handovers[handover - 1].call_id] = hidden
