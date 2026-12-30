"""What the implement handovers did to the contract's tests in P3 and P4, and what stood at the end (ticket
main-runs/03; analysis-plan.md, "Contract tests"). implementer_contract_lines (delegation.py) says how many lines of the
contract's files they changed; this says which tests.

- **The contract's tests** are the `def test…` functions in the added lines of its `.py` files: the test part of the
  first implement handover's before.diff (regrade/trial.py, Contract). A test runs to the next line at its indent or
  less that starts a function or class, or another line indented less (but a closing bracket or a comment).
- **Removed and altered:** for each implement handover that changed a contract file (its before.diff and after.diff
  differ there), a test is removed if it is gone from those files afterwards, altered if its text differs. A test
  removed by one handover counts as removed, whatever another did to it.
- **Back at the end:** a removed or altered test is looked for in the final code (the last saved after.diff), first in
  its own file, then by its name in any `.py` file. It is back if a test of that name is there and it isn't the
  implementer's own altered version, identical if its text is the contract's.
- **The implementer's git commands:** an implement subagent ran a shell command with `git stash` or `git checkout`,
  which can put files back to their state at the last commit.
"""

import re
from dataclasses import dataclass
from typing import Annotated

from bundle.variant_configs import TESTS_FIRST
from measures.trial import Timeline
from parser.tokens import SUBAGENT
from regrade.split import sections

TEST = re.compile(r"^(\s*)(?:async\s+)?def\s+(test\w*)\s*\(")
DEFINITION = re.compile(r"^(\s*)(?:async\s+)?(?:def|class)\s+\w+")
GIT_STASH, GIT_CHECKOUT = re.compile(r"git\s+stash"), re.compile(r"git\s+checkout")

Tests = dict[tuple[str, str], str]  # (file, test name) -> the test's text


@dataclass
class ContractTests:
    """trials.tsv's columns: P3 and P4, what the implement handovers did to the contract's tests."""

    contract_tests: Annotated[int | None, "P3, P4: the contract's test functions (def test… in its .py files); empty "
                                          "without a contract"]  # fmt: skip
    contract_tests_removed: Annotated[int | None, "of those, gone after an implement handover that changed a contract "
                                                  "file; empty if a handover's diffs aren't saved"]  # fmt: skip
    contract_tests_altered: Annotated[int | None, "of the others, whose text such a handover changed"]
    contract_tests_back: Annotated[int | None, "of the removed and altered ones, back in the final code: a test of the "
                                               "name there, in its own file or else any, and not the implementer's "
                                               "altered version; empty without the final code"]  # fmt: skip
    contract_tests_back_identical: Annotated[int | None, "of those, with the contract's text"]
    implementer_git_stash: Annotated[bool | None, "P3, P4: an implement subagent ran git stash, which puts files back "
                                                  "to the last commit; empty without opencode.db"]  # fmt: skip
    implementer_git_checkout: Annotated[bool | None, "P3, P4: one ran git checkout, which can do the same"]


def tests_in(diff: str | None, files: frozenset[str] | None = None) -> Tests:
    """The test functions in the added lines of a diff's .py files (of these files only, if given)."""
    found: Tests = {}
    for s in sections((diff or "").encode()):
        if not s.path.endswith(".py") or (files is not None and s.path not in files):
            continue
        lines = [x[1:] for x in s.text.decode().split("\n") if x.startswith("+") and not x.startswith("+++")]
        i = 0
        while i < len(lines):
            m = TEST.match(lines[i])
            if not m:
                i += 1
                continue
            indent, j = len(m.group(1)), i + 1
            while j < len(lines):
                d = DEFINITION.match(lines[j])
                if d and len(d.group(1)) <= indent:
                    break
                less = len(lines[j]) - len(lines[j].lstrip()) < indent
                if lines[j].strip() and less and not lines[j].lstrip().startswith(("#", ")", "]", "}")):
                    break
                j += 1
            found[(s.path, m.group(2))] = "\n".join(x.rstrip() for x in lines[i:j]).rstrip()
            i = j
    return found


def sections_of(diff: str, files: frozenset[str]) -> dict[str, bytes]:
    return {s.path: s.text for s in sections(diff.encode()) if s.path in files}


def contract_tests(tl: Timeline) -> ContractTests:
    t = tl.t
    if t.variant not in TESTS_FIRST:
        return ContractTests(None, None, None, None, None, None, None)
    commands = [c.command for c in t.calls if c.agent == SUBAGENT and c.opencode_agent == "implement"]
    stash = any(GIT_STASH.search(x) for x in commands) if t.has_database else None
    checkout = any(GIT_CHECKOUT.search(x) for x in commands) if t.has_database else None
    if t.contract_tests is None:
        return ContractTests(None, None, None, None, None, stash, checkout)
    files = t.contract_files
    contract = tests_in(t.contract_tests, files)
    if any(h.diff_before is None or h.diff_after is None for h in tl.implements):
        return ContractTests(len(contract), None, None, None, None, stash, checkout)
    removed: set[tuple[str, str]] = set()
    altered: Tests = {}  # the implementer's last version of each test it altered
    for h in tl.implements:
        assert h.diff_before is not None and h.diff_after is not None
        if sections_of(h.diff_before, files) == sections_of(h.diff_after, files):
            continue
        after = tests_in(h.diff_after, files)
        removed |= {k for k in contract if k not in after}
        altered |= {k: after[k] for k in contract if k in after and after[k] != contract[k]}
    changed = removed | set(altered)
    back = identical = None
    if t.final_diff is not None:
        own, anywhere = tests_in(t.final_diff, files), tests_in(t.final_diff)
        found = {k: own.get(k, next((v for (_, name), v in anywhere.items() if name == k[1]), None)) for k in changed}
        back = sum(v is not None and v != altered.get(k) for k, v in found.items())
        identical = sum(v == contract[k] for k, v in found.items())
    return ContractTests(len(contract), len(removed), len(set(altered) - removed), back, identical, stash, checkout)
