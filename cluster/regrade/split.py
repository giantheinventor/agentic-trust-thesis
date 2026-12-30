"""A saved diff split by the test-file pattern (ticket 31): its code part and its test part.

A saved diff (bundle/plugin/protocol.js, parser/README.md, "Saved diffs") is `git diff --binary --no-renames` of the
repo's whole change so far, one section per file, each starting with `diff --git a/<path> b/<path>`. The code part is
every section whose path isn't a test file: what grading leaves of the change, since it reverts the test files
(backend/grading.py). The test part is every test file's section, but for those in the folders where the plugin counts
no contract test, caches and third-party installs (tasks/testfiles.py, SKIPPED_FOLDERS; deepening/10): the contract
tests, when the diff is the first implement handover's before.diff. Each part applies on its own with `git apply` onto
the repo the diff was taken against, the task image as the trial began.

Sections are kept as bytes, so a binary patch or a file in another encoding goes through as it was saved.
"""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from tasks.testfiles import SKIPPED_FOLDERS, is_test_file, read_patterns

HEADER = b"diff --git "
# The escapes git uses in a quoted path (quote.c, sq_quote / quote_c_style): a letter, or three octal digits for a byte.
ESCAPES = {b"a": 7, b"b": 8, b"t": 9, b"n": 10, b"v": 11, b"f": 12, b"r": 13, b'"': 34, b"\\": 92}


@dataclass(frozen=True)
class Section:
    """One file's part of a diff."""

    path: str  # relative to the repo; a byte that is no UTF-8 as its escape (surrogateescape)
    change: str  # "added", "deleted" or "changed"
    text: bytes


@dataclass(frozen=True)
class Parts:
    code: bytes  # every section whose path isn't a test file
    tests: bytes  # every test file's section, but for those in SKIPPED_FOLDERS
    test_files: list[Section]  # those sections


def unquote(text: bytes) -> tuple[bytes, bytes]:
    """A path git quoted ("a/t\\303\\251st.py"), unquoted, and what follows it."""
    out, i = bytearray(), 1
    while text[i : i + 1] != b'"':
        if text[i : i + 1] == b"\\":
            if text[i + 1 : i + 2].isdigit():
                out.append(int(text[i + 1 : i + 4], 8))
                i += 4
                continue
            out.append(ESCAPES[text[i + 1 : i + 2]])
            i += 2
            continue
        out += text[i : i + 1]
        i += 1
    return bytes(out), text[i + 1 :]


def header_path(header: bytes) -> bytes:
    """The path a section's first line names. With --no-renames both sides name the same path: `a/<p> b/<p>`, each
    quoted if git had to quote it."""
    rest = header[len(HEADER) :].rstrip(b"\n")
    if rest.startswith(b'"'):
        path, _ = unquote(rest)
        return path[2:]
    half = (len(rest) - 5) // 2  # "a/" + p + " b/" + p
    path = rest[2 : 2 + half]
    if rest != b"a/" + path + b" b/" + path:
        raise ValueError(f"A diff section's first line names two paths: {header!r}")
    return path


def sections(diff: bytes) -> list[Section]:
    """The diff's sections, in its order."""
    if not diff.strip():
        return []
    if not diff.startswith(HEADER):
        raise ValueError(f"Not a saved diff: it starts with {diff[:80]!r}")
    found = []
    for chunk in re.split(rb"(?m)^(?=diff --git )", diff):
        if not chunk:
            continue
        first, _, body = chunk.partition(b"\n")
        change = "added" if re.search(rb"(?m)^new file mode ", body) else "deleted" if re.search(
            rb"(?m)^deleted file mode ", body) else "changed"  # fmt: skip
        found.append(Section(header_path(first).decode("utf-8", "surrogateescape"), change, chunk))
    return found


def in_skipped_folder(path: str) -> bool:
    """Whether a path lies in a cache or a third-party install, where the plugin counts no contract test: any part of
    it, as the plugin checks it, is one of SKIPPED_FOLDERS (deepening/10)."""
    return not SKIPPED_FOLDERS.isdisjoint(PurePosixPath(path).parts)


def split_diff(diff: bytes) -> Parts:
    patterns = read_patterns()
    all_sections = sections(diff)
    tests = [s for s in all_sections if is_test_file(s.path, patterns)]
    contract = [s for s in tests if not in_skipped_folder(s.path)]
    return Parts(
        code=b"".join(s.text for s in all_sections if s not in tests),
        tests=b"".join(s.text for s in contract),
        test_files=contract,
    )
