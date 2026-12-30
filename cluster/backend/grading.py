"""Grading: the agents' changes to test files undone before the hidden tests run, and whether they ran (decisions.md,
"One trial", step 10; tickets 15 and 32).

record_start       at start, before the AI-agent files are hidden: the starting commit, and the test files that already
                   differ from it (none in the kept tasks' images), into the trial folder. The Enroot backend calls it.
revert_test_files  before grading, once the AI-agent files are back: every test file the agents changed or deleted is
                   restored from the starting commit, every one they added is deleted. backend/verifier.py calls it.
check_test_output  after test.sh: whether the hidden test patch applied and pytest ran a test. If the patch isn't known
                   to have applied, the verifier raises GradingDidNotRunError: the trial is an infrastructure failure.
                   If it did and no test ran, the trial keeps the reward test.sh wrote: the agents' code is taken to be
                   the cause (the exception, a process killed for memory, is for ticket 21).

The records go to grading/ in the trial folder: start.json, reverted.json and hidden-tests.json, by the trial-folder
module's names (trial_folder/README.md).

A test file is a path that matches the test-file pattern (tasks/test-files.tsv, matched as OpenCode does). What differs
is decided against a fresh index made from the starting commit, not the repo's own index, so nothing the agents did
to that index (`git add`, a commit, skip-worktree or assume-unchanged marks) can hide a change.
"""

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from backend.trial_repo import REPO, Container, run_script
from tasks.testfiles import is_test_file, read_patterns
from trial_folder import GRADING_START, REVERTED

# Prints the paths that differ from the commit given: first those it has that the work tree changed or lacks, then an
# empty entry, then those it lacks (untracked, ignored ones included), NUL-separated. The fresh index has no stat
# information, so the refresh hashes the work tree's files once.
DIFFERING = r"""
set -eu
cd -- "$1"
index=$(mktemp)
trap 'rm -f -- "$index"' EXIT
git read-tree --index-output="$index" "$2"
export GIT_INDEX_FILE="$index"
git update-index -q --refresh > /dev/null
git diff-files -z --name-only
printf '\0'
git ls-files -z --others
"""
DELETE = r"""cd -- "$1" && shift && for p in "$@"; do rm -rf -- "$p"; done"""
# Removes the repo's index lock, printing its path, if a git command left it there. Every process in the container has
# been killed before grading (end_agent), so no git command holds it any more; left there, it would stop the revert's
# git reset and test.sh's own git checkout.
UNLOCK = r"""
set -eu
cd -- "$1"
lock=$(git rev-parse --git-path index.lock)
if [ -e "$lock" ] || [ -L "$lock" ]; then rm -f -- "$lock" && printf '%s' "$lock"; fi
"""
# Writes the given paths from the commit into the work tree, over whatever is there (a changed file, a folder, a link).
RESTORE = r"""
set -eu
cd -- "$1"
index=$(mktemp)
trap 'rm -f -- "$index"' EXIT
git read-tree --index-output="$index" "$2"
shift 2
printf '%s\0' "$@" | GIT_INDEX_FILE="$index" git checkout-index -f -z --stdin
"""
# The repo's own index for the given paths as in the commit, without marks that would hide them from git (each mark in
# its own call: given both, update-index applies only the last).
REINDEX = r"""
set -eu
cd -- "$1"
start=$2
shift 2
git --literal-pathspecs reset -q "$start" -- "$@"
git --literal-pathspecs ls-files -z -- "$@" | git update-index -z --no-skip-worktree --stdin
git --literal-pathspecs ls-files -z -- "$@" | git update-index -z --no-assume-unchanged --stdin
"""
# Folders that running tests fills by itself: Python's bytecode caches, which it checks against their source file, and
# pytest's cache. The agents' are deleted with the test files they added, but counted apart from them.
CACHE_FOLDERS = frozenset({"__pycache__", ".pytest_cache"})
ARGS_PER_CALL = 64_000  # bytes of paths per command: Linux allows 128 KiB for the one string `bash -c` runs


@dataclass
class Differing:
    """Paths that differ from the starting commit."""

    changed: list[str]  # in the commit, but changed or missing in the work tree
    added: list[str]  # not in the commit

    @property
    def paths(self) -> list[str]:
        return self.changed + self.added


async def differing(container: Container, commit: str, repo: str = REPO) -> Differing:
    out = await run_script(container, DIFFERING, repo, commit)
    entries = out.split("\0")
    cut = entries.index("")
    return Differing(changed=entries[:cut], added=[e for e in entries[cut + 1 :] if e])


@dataclass
class Reverted:
    """What revert_test_files did."""

    restored: list[str]  # test files the agents changed or deleted, back as in the starting commit
    deleted: list[str]  # test files the agents added
    kept: list[str]  # test files that already differed from the starting commit at the start, left as they are
    caches: list[str]  # files the agents added in CACHE_FOLDERS below test folders, deleted too
    stale_lock: bool  # a git command killed at the agent's end had left the index locked; the lock was removed

    def summary(self) -> str:
        """For the trial log: the count of test files reverted, and the rest."""
        files = self.restored + self.deleted
        return (
            f"Reverted {len(files)} test file(s) the agents changed or added: {len(self.restored)} restored, "
            f"{len(self.deleted)} deleted{': ' + ', '.join(files[:20]) if files else ''}; also deleted "
            f"{len(self.caches)} cache file(s); {len(self.kept)} left as at the start"
        )


async def record_start(container: Container, folder: Path, repo: str = REPO) -> list[str]:
    """Save the starting commit and the test files that already differ from it, into the trial folder given; returns
    those test files."""
    commit = (await run_script(container, 'cd -- "$1" && git rev-parse --verify HEAD', repo)).strip()
    patterns = read_patterns()
    found = await differing(container, commit, repo)
    already = sorted(p for p in found.paths if is_test_file(p, patterns))
    (folder / GRADING_START).parent.mkdir(parents=True, exist_ok=True)
    (folder / GRADING_START).write_text(json.dumps({"commit": commit, "differing": already}, indent=1) + "\n")
    return already


def is_cache(path: str) -> bool:
    return not CACHE_FOLDERS.isdisjoint(Path(path).parent.parts)


def _batches(paths: list[str]) -> list[list[str]]:
    """The paths in groups of at most ARGS_PER_CALL bytes, each path counted with the quotes and space around it."""
    batches: list[list[str]] = []
    size = ARGS_PER_CALL  # so the first path starts a group
    for p in paths:
        if size + len(p) + 3 > ARGS_PER_CALL:
            batches.append([])
            size = 0
        batches[-1].append(p)
        size += len(p) + 3
    return batches


async def revert_test_files(container: Container, folder: Path, repo: str = REPO) -> Reverted:
    """Restore every test file the agents changed or deleted and delete every one they added, as at record_start. Then
    look again: if a test file still differs, raise, since grading would run on the agents' test files."""
    if not (folder / GRADING_START).is_file():
        raise FileNotFoundError(f"No {folder / GRADING_START}: the trial didn't start through backend.enroot")
    start = json.loads((folder / GRADING_START).read_text())
    commit, already = start["commit"], set(start["differing"])
    patterns = read_patterns()

    def new(path: str) -> bool:
        """A test file that didn't differ from the starting commit at the start."""
        return is_test_file(path, patterns) and path not in already

    stale_lock = bool(await run_script(container, UNLOCK, repo))
    found = await differing(container, commit, repo)
    restore = sorted(filter(new, found.changed))
    added = sorted(filter(new, found.added))
    kept = sorted(already & set(found.paths))
    for batch in _batches(added):
        await run_script(container, DELETE, repo, *batch)
    for batch in _batches(restore):
        await run_script(container, RESTORE, repo, commit, *batch)
    for batch in _batches(restore + added):
        await run_script(container, REINDEX, repo, commit, *batch)
    after = await differing(container, commit, repo)
    left = sorted(filter(new, after.paths))
    if left:
        raise RuntimeError(f"Test files that still differ from the starting commit after the revert: {left[:20]}")
    reverted = Reverted(
        restored=restore,
        deleted=[p for p in added if not is_cache(p)],
        kept=kept,
        caches=[p for p in added if is_cache(p)],
        stale_lock=stale_lock,
    )
    (folder / REVERTED).write_text(json.dumps(asdict(reverted), indent=1) + "\n")
    return reverted


# ---------------------------------------------------------------------- after test.sh: did the hidden tests run?

# The kept tasks' test.sh files all have one form: `git checkout` of the test-patch files, then
# `git apply /tmp/test_patch.diff || patch --fuzz=5 -p1 -i /tmp/test_patch.diff || true`, then one pytest run, the same
# checkout again and the task's parser, which writes the reward. A patch that didn't apply doesn't stop the script, which
# is why its output is read here. What git and patch print comes before pytest's header; so does what code under test
# prints when pytest starts (a plugin, a conftest).
HEADER = re.compile(r"^=+ test session starts =+$", re.M)
# patch runs only if git apply refused, and then it always prints one of these, unless the patch file is empty. So they
# say whether git refused, and not just any line with "error:", which code under test prints too. Checked with GNU patch
# 2.8, its list of messages included.
PATCHED = re.compile(r"^patching (?:file|symbolic link) ", re.M)
# For a patch that patch didn't apply, or applied only in part.
PATCH_FAILED = re.compile(
    r"^(?:Hunk #\d+ FAILED .*|\d+ out of \d+ hunks? (?:FAILED|ignored).*|.*\b[Ss]kipping patch\b.*"
    r"|can't find file to patch .*|.*\bpatch: \*{4} .*|.* patch detected!.*|.*\brefusing to patch\b.*"
    r"|Not deleting file .*|File .*: (?:git binary diffs are not supported|can't change file type).*"
    r"|Cannot \w+ file without two valid file names"
    r"|.*: patch: command not found|.*: line \d+: +\d+ .*\bpatch --fuzz.*)$",  # the last one: bash, when it was killed
    re.M,
)
# git apply's own words for a patch it refused: the one sign when the patch file is empty, and the better reason to give.
GIT_REFUSED = re.compile(
    r"^error: (?:No valid patches in input.*|can't open patch .*|corrupt patch .*|patch failed: .*"
    r"|.*: patch does not apply|.*: already exists in working directory)$",
    re.M,
)
# pytest's count of the tests it collected (and "0 selected" if it then left all of them out); with xdist (copier-2646,
# qcodes-8039), the workers' count instead.
COLLECTED = re.compile(r"\bcollected (\d+) items?\b.*?(/ 0 selected)?$|^\d+ workers? \[(\d+) items?\]$", re.M)
# The last line of a pytest session ("7 passed in 4.58s"), and the line before it when a collection error stopped the
# session: then no test ran, however many were collected. Inner sessions (anyio's own tests run pytest inside pytest)
# print theirs earlier, so the outer session's is the last one.
SESSION_END = re.compile(r"^=+ (.+) in \d+(?:\.\d+)?s\b.*=+$", re.M)
STOPPED_COLLECTING = re.compile(r"!+ Interrupted: \d+ errors? during collection !+")
WORKERS_DIFFER = re.compile(r"^_+ ERROR collecting gw\d+ _+$", re.M)  # xdist's workers collected different tests
OUTCOMES = re.compile(r"\b\d+ (?:passed|failed|skipped|xfailed|xpassed|errors?)\b")  # in a session's last line
TEST_RAN = re.compile(r"^(?:PASSED|FAILED|XPASS|XFAIL) \S+::", re.M)  # in the summary test.sh asks for (-rA), quiet or not
# Why pytest ran no test: a collection error, or else the first of NO_TEST_CAUSES with a line in pytest's output.
COLLECTION_ERROR = re.compile(r"^_+ ERROR collecting (.+?) _+$", re.M)
SECTION_END = re.compile(r"^(?:_+ [^_ ].* _+|=+ .+ =+)$", re.M)  # not "_ _ _", between a traceback's entries
RAISED = re.compile(r"^E +([\w.]*(?:Error|Exception|Warning)\b.*)$", re.M)
CRASHED = re.compile(r"^INTERNALERROR> (\S.*)$(?!\nINTERNALERROR)", re.M)  # the last of its lines: the exception
NO_TEST_CAUSES = [
    ("conftest didn't load", re.compile(r"^(ImportError while loading conftest .*)$", re.M)),
    ("pytest missing", re.compile(r"^(.*\bpytest: command not found|ModuleNotFoundError: No module named 'pytest')$", re.M)),
    ("pytest killed", re.compile(r"^(.*: line \d+: +\d+ .*\bpytest\b.*)$", re.M)),  # bash's line, whatever the signal
    ("test not found", re.compile(r"(ERROR: (?:file or directory )?not found: .*)$", re.M)),
    ("pytest crashed", CRASHED),
    ("pytest stopped", re.compile(r"^!+ (.+?) !+$", re.M)),
    ("pytest didn't start", re.compile(r"^(pytest: error: .*|ERROR: (?!usage: ).*|Error while loading plugin .*)$", re.M)),
]


class GradingDidNotRunError(Exception):
    """The hidden tests weren't run on the agents' code: the repo couldn't be made ready, or their patch isn't known to
    have applied. The trial is an infrastructure failure (decisions.md, "Stop reasons and retries"); Harbor records the
    exception's name in the trial's result.json, and the study retries it (run/stop_reason.py)."""


@dataclass
class HiddenTestRun:
    """What test.sh's output says about one grading run."""

    test_patch: str | None  # "git apply"; "patch" (git refused, patch --fuzz=5 applied all of it); None otherwise
    patch_error: str | None  # why the test patch isn't known to have applied; None if it did
    collected: int | None  # tests pytest collected; None if it never got to collecting, or didn't say
    no_test_ran: str | None  # the cause if pytest ran no test; None if it ran one
    no_test_ran_line: str | None  # the line that says so, if there is one


def check_test_output(text: str) -> HiddenTestRun:
    """Read test.sh's output (verifier/test-stdout.txt): did the hidden test patch apply, and did pytest run a test
    (decisions.md, "One trial", step 10)? A collection error counts as no test (decided 2026-11-24): pytest then stops
    before running any."""
    header = HEADER.search(text)
    # Without a header, nothing says where pytest's part begins: both are read in all of it.
    before, after = (text[: header.start()], text[header.start() :]) if header else (text, text)
    test_patch, patch_error = _test_patch(before) if text.strip() else (None, "test.sh left no output")
    collected = _collected(after)
    cause, line = (None, None) if _test_ran(after, collected) else _why_none_ran(after, collected)
    return HiddenTestRun(
        test_patch=test_patch, patch_error=patch_error, collected=collected, no_test_ran=cause, no_test_ran_line=line
    )


def _test_patch(before: str) -> tuple[str | None, str | None]:
    """What applied the test patch, or why nothing did."""
    refused, failed, patched = GIT_REFUSED.search(before), PATCH_FAILED.search(before), PATCHED.search(before)
    if failed is None and patched is not None:
        return "patch", None
    why = refused or failed
    return ("git apply", None) if why is None else (None, why.group(0))


def _collected(after: str) -> int | None:
    found = COLLECTED.search(after)
    return int(found.group(1) or found.group(3)) if found else None


def _test_ran(after: str, collected: int | None) -> bool:
    if TEST_RAN.search(after):
        return True
    if not collected or WORKERS_DIFFER.search(after):
        return False
    found, ends = COLLECTED.search(after), list(SESSION_END.finditer(after))
    none_selected = bool(found and found.group(2))
    crashed = bool(CRASHED.search(after)) and not (ends and OUTCOMES.search(ends[-1].group(1)))
    last_line = after[: ends[-1].start()].rstrip("\n").rsplit("\n", 1)[-1] if ends else ""
    return not (none_selected or crashed or STOPPED_COLLECTING.fullmatch(last_line))


def _why_none_ran(after: str, collected: int | None) -> tuple[str, str | None]:
    """The cause, and the line that says so."""
    if (error := COLLECTION_ERROR.search(after)) is not None:
        end = SECTION_END.search(after, error.end())
        raised = RAISED.search(after, error.end(), end.start() if end else len(after))
        return "collection error", (raised or error).group(1)
    for cause, pattern in NO_TEST_CAUSES:
        if (found := pattern.search(after)) is not None:
            return cause, found.group(1)
    if collected is None:
        return "no collection line", None
    return ("no test collected" if collected == 0 else "no test selected"), None
