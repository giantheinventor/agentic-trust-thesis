"""What the agents did in a trial, as rows: their model calls, tool calls and compactions, each in the handover it
belongs to."""

from typing import NamedTuple

from parser.compactions import CompactionRow, compaction_rows
from parser.steps import StepRow, step_rows
from parser.tool_calls import ToolCallRow, tool_call_rows
from parser.windows import Window, windows
from trial_folder import TrialFolder


class Work(NamedTuple):
    windows: list[Window]  # when each handover ran
    steps: list[StepRow]
    tool_calls: list[ToolCallRow]
    compactions: list[CompactionRow]

    def during(self, handover: int) -> "Work":
        """The part of it that belongs to one handover."""
        return Work([w for w in self.windows if w.handover == handover],
                    [s for s in self.steps if s.handover == handover],
                    [c for c in self.tool_calls if c.handover == handover],
                    [c for c in self.compactions if c.handover == handover])  # fmt: skip


def read_work(t: TrialFolder) -> Work:
    ran = windows(t)
    steps, step_of = step_rows(t, ran)
    return Work(ran, steps, tool_call_rows(t, steps, step_of), compaction_rows(t, ran, steps))
