"""The saved diffs: the repo's change so far, as the plugin saves it before and after a call (ticket 19 writes them,
bundle/plugin/protocol.js; decisions.md, "Protocol enforcement"; parser/README.md has the layout and what a diff is
taken against). The trial-folder module reads them (trial_folder/README.md): a folder per call, named by its id, with
before.diff and after.diff. An empty file says that nothing had changed yet; no file, that nothing was saved."""

from typing import NamedTuple

from trial_folder import AFTER, BEFORE, TrialFolder

EDIT_TOOLS = ("edit", "write", "apply_patch")  # OpenCode's tools that change files
DIFF_ROLES = ("implement", "test")  # the roles whose handovers have saved diffs


class SavedDiffs(NamedTuple):
    before: str | None
    after: str | None

    def saved(self, needed: bool) -> bool | None:
        """Whether both are there; None if neither is and the call needs none."""
        there = [d for d in self if d is not None]
        return len(there) == 2 if needed or there else None


def saved_diffs(t: TrialFolder, call_id: str) -> SavedDiffs:
    """A call's saved diffs, their line ends as they are; a byte that is no UTF-8 as its escape (\\xe9)."""
    before, after = (t.saved_diff(call_id, when) for when in (BEFORE, AFTER))
    return SavedDiffs(*(d.decode("utf-8", "backslashreplace") if d is not None else None for d in (before, after)))
