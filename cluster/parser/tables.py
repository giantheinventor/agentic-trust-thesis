"""One trial's logs as rows, one list per table (ticket 25). Every later measure builds on these tables; the parser's
command (parser/__main__.py) writes them."""

from dataclasses import asdict, dataclass
from pathlib import Path

from parser.activity import Activity, read_activity
from parser.compactions import CompactionRow
from parser.handovers import Delegation, HandoverRow, read_delegation
from parser.steps import StepRow
from parser.tokens import SessionRow, Trial, TrialRow, trial_of
from parser.tool_calls import ToolCallRow
from parser.work import read_work
from trial_folder import TrialFolder

# Each table's rows: a dataclass, or several whose columns follow one another.
ROWS: dict[str, list[type]] = {
    "trials": [TrialRow, Delegation, Activity],
    "sessions": [SessionRow],
    "handovers": [HandoverRow],
    "steps": [StepRow],
    "tool_calls": [ToolCallRow],
    "compactions": [CompactionRow],
}


@dataclass
class Tables:
    trial: Trial  # trials.tsv's first columns, and sessions.tsv
    delegation: Delegation  # trials.tsv's next columns
    activity: Activity  # trials.tsv's last columns
    handovers: list[HandoverRow]
    steps: list[StepRow]
    tool_calls: list[ToolCallRow]
    compactions: list[CompactionRow]

    def rows(self) -> dict[str, list[dict]]:
        """The trial's rows of every table in ROWS, as columns with their values."""
        return {
            "trials": [asdict(self.trial.row) | asdict(self.delegation) | asdict(self.activity)],
            "sessions": [asdict(r) for r in self.trial.sessions],
            "handovers": [asdict(r) for r in self.handovers],
            "steps": [asdict(r) for r in self.steps],
            "tool_calls": [asdict(r) for r in self.tool_calls],
            "compactions": [asdict(r) for r in self.compactions],
        }


def read_tables(folder: Path) -> Tables:
    """A trial folder's rows of every table, each of its files read once."""
    return tables_of(TrialFolder(folder))


def tables_of(t: TrialFolder) -> Tables:
    """The trial's rows of every table, read through its TrialFolder (a check passes its own)."""
    trial, work = trial_of(t), read_work(t)
    delegation, handovers = read_delegation(t, trial, work)
    activity = read_activity(t, work, handovers)
    return Tables(trial, delegation, activity, handovers, work.steps, work.tool_calls, work.compactions)
