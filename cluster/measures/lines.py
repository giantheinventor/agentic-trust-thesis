"""Line changes from saved diffs (ticket 26): what a call changed, whether a later call changed it again, and who wrote
each line of the final change.

Each saved diff is the repo's whole change so far, against the repo as the trial began (parser/README.md, "Saved
diffs"). So a diff is read as a multiset of lines per file: the lines it adds (sign "+"), and the original lines it
removes (sign "-"). A call's change is the difference between its after.diff and its before.diff:
- **wrote:** "+" lines that came, and original lines that went;
- **undid:** "+" lines that went (lines someone wrote earlier, now changed or deleted), and original lines that came
  back.

A later call **changes the lines** of an earlier one when it undoes what the earlier one wrote, or writes again what
the earlier one undid (decisions.md, "Measures", redid and re-delegated: lines the return changed). The Ledger keeps
who owns each copy of a line, so a call that undoes a line it wrote itself isn't taken to undo an earlier call's copy of
the same text. A line is its file and its exact text, so a line that only moved isn't changed, and a reformat is: the
cross-check on that is "broke correct code", from the grader alone (analysis-plan.md, "Trust in correct and wrong
returns"). A binary file counts as one line, its content.
"""

import hashlib
from collections import Counter
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field

from regrade.split import sections

Key = tuple[str, str, str]  # (path, "+" or "-", the line's text)


def lines_of(diff: str | None, keep: Callable[[str], bool] = lambda path: True) -> Counter[Key]:
    """A saved diff's lines, for the files `keep` lets through; none for an empty diff or none at all."""
    found: Counter[Key] = Counter()
    for s in sections((diff or "").encode("utf-8", "surrogateescape")):
        if not keep(s.path):
            continue
        text = s.text.decode("utf-8", "surrogateescape")
        if "\nGIT binary patch\n" in text or "\nBinary files " in text:
            body = text.split("\n", 1)[1]
            found[(s.path, "+", f"<binary {hashlib.sha256(body.encode('utf-8', 'surrogateescape')).hexdigest()}>")] += 1
            continue
        in_hunk = False
        for line in text.split("\n")[1:]:
            if line.startswith("@@"):
                in_hunk = True
            elif in_hunk and line[:1] in ("+", "-"):
                found[(s.path, line[0], line[1:])] += 1
    return found


@dataclass(frozen=True)
class Change:
    """What one call changed: from its before.diff to its after.diff."""

    wrote: Counter[Key] = field(default_factory=Counter)  # "+" lines that came, original lines that went
    undid: Counter[Key] = field(default_factory=Counter)  # "+" lines that went, original lines that came back

    @classmethod
    def between(cls, before: str | None, after: str | None,
                keep: Callable[[str], bool] = lambda path: True) -> "Change":  # fmt: skip
        b, a = lines_of(before, keep), lines_of(after, keep)
        plus_b, plus_a = (Counter({k: n for k, n in c.items() if k[1] == "+"}) for c in (b, a))
        minus_b, minus_a = (Counter({k: n for k, n in c.items() if k[1] == "-"}) for c in (b, a))
        return cls(wrote=(plus_a - plus_b) + (minus_a - minus_b), undid=(plus_b - plus_a) + (minus_b - minus_a))

    @property
    def files(self) -> set[str]:
        return {path for path, _, _ in self.wrote + self.undid}

    @property
    def size(self) -> int:
        """How many lines it changed: wrote and undid."""
        return sum(self.wrote.values()) + sum(self.undid.values())


class Ledger:
    """Who owns each copy of each line, call by call, in the order the calls ended.

    A line a call writes is its copy until a later call undoes it; a call undoes the latest copy first, so a call that
    undoes a line it wrote itself undoes its own copy, not an earlier call's of the same text (a blank line, a
    `return None`). A call that writes back a copy an earlier call undid puts it back: the copy is its earlier owner's
    again, the undoing no longer counts against that owner, and the call counts as reversing the undoer. So only a net
    change counts: a `git stash` and its `git stash pop` around a test run change nothing of the return's."""

    def __init__(self) -> None:
        self.owners: dict[Key, list[Hashable | None]] = {}  # each copy's writer, the latest last; None: no call's
        # each undone copy: who undid it, and who owned it then, for a later call that writes it back
        self.undone: dict[Key, list[tuple[Hashable, Hashable | None]]] = {}
        self.reversed: Counter[tuple[Hashable, Hashable]] = Counter()  # (earlier, later) → lines

    def apply(self, who: Hashable, change: Change) -> None:
        for key, n in change.undid.items():
            for _ in range(n):
                owner = owners.pop() if (owners := self.owners.get(key)) else None
                if owner is not None:
                    self.reversed[(owner, who)] += 1
                self.undone.setdefault(key, []).append((who, owner))
        for key, n in change.wrote.items():
            for _ in range(n):
                owner: Hashable | None = who
                if undone := self.undone.get(key):
                    undoer, before = undone.pop()
                    self.reversed[(undoer, who)] += 1
                    if before is not None:
                        self.reversed[(before, undoer)] -= 1
                        owner = before
                self.owners.setdefault(key, []).append(owner)

    def reversed_by(self, earlier: Hashable, later: Hashable) -> int:
        """How many of the earlier call's lines the later one changed: undid what it wrote, or wrote back what it
        undid."""
        return self.reversed[(earlier, later)]

    def owners_of(self, final: Counter[Key]) -> Counter[Hashable]:
        """Who owns the lines of the final change: each copy's latest writer; a copy no call wrote belongs to ""."""
        by: Counter[Hashable] = Counter()
        for key, count in final.items():
            owners = self.owners.get(key, [])[-count:] if count else []
            for who in owners:
                by["" if who is None else who] += 1
            if count > len(owners):
                by[""] += count - len(owners)
        return by
