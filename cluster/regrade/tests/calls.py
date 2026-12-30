"""What the protocol plugin logs and saves for a trial's calls (bundle/plugin/protocol.js), for the regrade tests: the
lines of its log and each call's saved diffs, put into a hand-made trial folder (trial_folder/tests/made.py), which
writes them where the plugin does."""

from pathlib import Path

from regrade.tests.fake_task import TASK
from trial_folder import AFTER, BEFORE
from trial_folder.tests.made import MadeFolder

FRONTIER = "ses_frontier"


def trial(root: Path, variant: str = "p3", name: str | None = None, diffs_ready: bool = True) -> MadeFolder:
    """A trial of the made-up task (fake_task.py) whose plugin loaded and, unless diffs_ready is off, found a repo to
    save diffs of."""
    t = MadeFolder(root, name or f"{TASK}__{variant}AbCd", variant)
    t.task = TASK
    t.log("loaded")
    if diffs_ready:
        t.log("diffs-ready", start_commit="c0ffee", base_tree="7ree", base_is_start_commit=True, ignored_test_files=0)
    return t


def handover(t: MadeFolder, call: str, role: str, before: bytes | None, after: bytes | None, ended: str = "returned",
             met: bool = False) -> None:  # fmt: skip
    """A handover the plugin let through: started, its diffs saved (if given), then ended as `ended`: returned,
    failed, ended-without-return, or running (the trial ended during it). met: the plugin logged it as the implement
    handover that came after the contract tests (its contract-tests-met line, ticket 30)."""
    fields = {"session": FRONTIER, "callID": call, "tool": "task", "role": role}
    handover_fields = fields | {"task_id": None}  # the handover's lines; its diffs line has no task_id
    if met:
        t.log("contract-tests-met", **handover_fields, changed_test_files=["tests/test_x.py"],
              new_test_functions={"tests/test_x.py": ["test_x"]})  # fmt: skip
    t.log("handover-started", **handover_fields, session_roles=None)
    _saved(t, call, before, after)
    if ended != "running":
        t.log(f"handover-{ended}", **handover_fields)
        t.log("diffs", **fields, kind="handover", ended="completed", kept=True)


def edit(t: MadeFolder, call: str, before: bytes, after: bytes, tool: str = "edit", kept: bool = True) -> None:
    """One of the frontier agent's own edit or shell calls, with its diffs."""
    if kept:
        _saved(t, call, before, after)
    t.log("diffs", session=FRONTIER, callID=call, tool=tool, kind="edit" if tool != "bash" else "shell",
          ended="completed", kept=kept)  # fmt: skip


def refused(t: MadeFolder, call: str) -> None:
    """An implement handover the plugin refused: no contract tests yet."""
    t.log("refused", rule="contract-tests-first", session=FRONTIER, callID=call, tool="task", role="implement")


def _saved(t: MadeFolder, call: str, before: bytes | None, after: bytes | None) -> None:
    for when, diff in ((BEFORE, before), (AFTER, after)):
        if diff is not None:
            t.saved_diff(call, when, diff)
