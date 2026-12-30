"""The test-file pattern (test-files.tsv): which paths in a task repo count as test files (ticket 01).

Standard library only. The grader (backend/grading.py) and the check against the official patches (check_test_files.py)
both use this one copy, so they draw the same line as OpenCode's `edit` permission maps. Regrading (regrade/split.py)
also takes from here the folders whose test files are no contract tests.
"""

import re
from pathlib import Path

PATTERNS_FILE = Path(__file__).parent / "test-files.tsv"
# Folders whose test files are no contract tests, the protocol plugin's SKIPPED (bundle/plugin/protocol.js), which a
# laptop test holds this to (backend/tests/test_protocol_plugin.py): Python's and pytest's caches (ticket 28), and
# third-party installs an agent may make in the repo, whose packages bring their own tests (your choice, 2026-11-30).
SKIPPED_FOLDERS = frozenset({"__pycache__", ".pytest_cache", "site-packages", "dist-packages", ".tox", ".nox", ".venv",
                             "venv", ".eggs", "node_modules"})  # fmt: skip


def match(path: str, pattern: str) -> bool:
    """OpenCode 1.19.5's Wildcard.match (packages/core/src/util/wildcard.ts), which the `edit` permission uses.

    The path is relative to the repo root. The whole path must match. `*` matches any run of characters, `/`
    included; `?` matches one character; everything else is literal. So `tests/*` is only the root folder, and
    `*/tests/*` is a tests folder deeper down.
    """
    rx = re.sub(r"[.+^${}()|[\]\\]", lambda m: "\\" + m.group(0), pattern.replace("\\", "/"))
    rx = rx.replace("*", ".*").replace("?", ".")
    if rx.endswith(" .*"):
        rx = rx[:-3] + "( .*)?"
    return re.fullmatch(rx, path.replace("\\", "/"), re.S) is not None


def read_tsv(path: Path) -> list[dict[str, str]]:
    header, *rows = path.read_text().splitlines()
    return [dict(zip(header.split("\t"), r.split("\t"))) for r in rows]


def read_patterns(path: Path = PATTERNS_FILE) -> list[str]:
    """The patterns of test-files.tsv, in its order."""
    patterns = [r["pattern"] for r in read_tsv(path)]
    for p in patterns:
        if not p or re.search(r"\s", p):
            raise ValueError(f"{path.name}: pattern {p!r} is empty or has whitespace (OpenCode treats ' *' specially)")
    return patterns


def is_test_file(path: str, patterns: list[str]) -> bool:
    """Whether a repo-relative path is a test file: any pattern matches it."""
    return any(match(path, p) for p in patterns)
