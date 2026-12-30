"""One run of the grader (ticket 31): a fresh container from the task image, some code put in, one set of tests run.

Three kinds:
- hidden    the code, then the task's own grading: /tests copied in and test.sh run, as Harbor's verifier does after
            the study's revert (backend/verifier.py). The code is a saved diff's code part, the test files dropped as
            grading drops them, so nothing needs reverting. The reward and test.sh's output are read as grading reads
            them (backend/grading.py, check_test_output).
contract    the code (the original code, the official fix through solve.sh as Harbor's oracle agent runs it, or a
            saved diff's code part), then the contract's test files, then pytest on the contract's test modules, with
            test.sh's own pytest options and the plugin that records each test's result
            (report_plugin/at_contract_report.py), the task's conda environment on.
baseline    nothing put in: the same pytest run on the original versions of the test modules the contract changed,
            for the tests that already fail in the image (they don't count).

A run is named by what it runs, the kind, the task and a hash of its inputs, so two versions with the same code share
one run, and a run that is done isn't run again: its record is runs/<task>/<name>/result.json in the output folder.
"""

import hashlib
import json
import os
import re
import shlex
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from backend.grading import check_test_output
from regrade.verdicts import FAILED, NOT_RUN, PASSED, RAN, TIMED_OUT, Error, Result, Run, failure_kind

HIDDEN, CONTRACT, BASELINE = "hidden", "contract", "baseline"
ORIGINAL, OFFICIAL = "original", "official"  # code that is no saved diff's: the image's own, the official fix
REPO, WORK, TESTS, SOLUTION, LOGS = "/testbed", "/regrade", "/tests", "/solution", "/logs"  # in the container
PLUGIN = Path(__file__).parent / "report_plugin" / "at_contract_report.py"
PLUGIN_NAME = PLUGIN.stem
# How a run's record says it went, besides the verdicts' RAN, TIMED_OUT and NOT_RUN: the container couldn't be made
# or started, or the kernel killed a process of the job for lack of memory meanwhile (regrade/boxes.py). Such a run
# isn't kept: the next grading of the same output folder runs it again.
INFRASTRUCTURE, OOM = "infrastructure", "oom"
RUN_AGAIN = {INFRASTRUCTURE, OOM}
# Hidden-test results, besides PASSED and FAILED (the reward): TIMED_OUT, and NOT_RUN (the code or the hidden test
# patch didn't apply, or test.sh wrote no reward).
HIDDEN_PASSED = {PASSED: True, FAILED: False, TIMED_OUT: False}


class Box(Protocol):
    """A fresh container from a task image (regrade/boxes.py on the cluster; the laptop tests' stand-in)."""

    root: Path  # where its / is on this machine

    @property
    def prelude(self) -> str:
        """Bash that switches the task's conda environment on."""
        ...

    def inside(self, path: str) -> str: ...

    async def run(self, script: str, args: list[str], timeout_sec: int) -> tuple[int | None, str]: ...

    async def remove(self) -> None: ...


@dataclass(frozen=True)
class RunSpec:
    kind: str  # HIDDEN, CONTRACT or BASELINE
    task: str
    code: bytes | str  # a code part to apply, or ORIGINAL or OFFICIAL
    tests: bytes = b""  # the contract's test part, applied on top (CONTRACT)
    modules: tuple[str, ...] = ()  # the test modules pytest is given (CONTRACT, BASELINE)

    @property
    def code_label(self) -> str:
        """ORIGINAL, OFFICIAL, or the code part's hash: what the tables show of the code."""
        return self.code if isinstance(self.code, str) else sha(self.code)[:12]

    @property
    def name(self) -> str:
        parts = [self.kind.encode(), self.task.encode(), self.code if isinstance(self.code, bytes) else
                 f"<{self.code}>".encode(), self.tests, "\0".join(self.modules).encode()]  # fmt: skip
        return f"{self.kind}-{sha(b'\0\0'.join(parts))[:20]}"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# pytest's flags that take no value, as they can follow the files on test.sh's pytest line. All 101 kept tasks' lines are
# `pytest --no-header -rA --tb=line --color=no -p no:cacheprovider <files> -v || true` (job 3487741).
FLAGS = {"-v", "-vv", "-vvv", "-q", "-qq", "-s", "-x", "-l", "--verbose", "--quiet", "--exitfirst", "--showlocals"}


def pytest_options(test_sh: str) -> list[str]:
    """The command and options of test.sh's pytest line, without its files: everything up to `-p no:cacheprovider`,
    then the hidden tests' files (backend/tests/planting_agent.py, hidden_tests), then flags that take no value. A line
    of another form is refused rather than guessed at: an option after the files could take a value."""
    line = next((s for s in test_sh.splitlines() if re.match(r"\s*pytest\s", s)), None)
    if line is None:
        raise ValueError("test.sh has no line starting with pytest")
    words = shlex.split(line.partition("||")[0])
    if "no:cacheprovider" not in words:
        raise ValueError(f"test.sh's pytest line has no -p no:cacheprovider: {line.strip()}")
    cut = words.index("no:cacheprovider") + 1
    after = [w for w in words[cut:] if w.startswith("-")]
    if set(after) - FLAGS or any(c in words[cut:] for c in (";", "&&", "|", ">")):
        raise ValueError(f"test.sh's pytest line has more than files and flags after -p no:cacheprovider: {line.strip()}")
    return words[:cut] + after


# The run, in the container: $1 the repo, $2 the grader's folder, $3 /tests, $4 /solution, $5 /logs, $6 the kind, $7
# the code (ORIGINAL, OFFICIAL, or a diff in $2/code.diff). A step that fails before the tests prints AT-STEP-FAILED
# with why and exits 90-93 (git's and solve.sh's output stay in their files); AT-TESTS marks the tests' start, and
# their exit code follows AT-EXIT.
SCRIPT = r"""
repo=$1 work=$2 tests=$3 solution=$4 logs=$5 kind=$6 code=$7
cd -- "$repo" || { echo "AT-FAILED no repo at $repo"; exit 90; }
if [ "$code" = official ]; then
    chmod +x "$solution/solve.sh"
    "$solution/solve.sh" > "$work/solve.txt" 2>&1 || { echo "AT-STEP-FAILED the official fix's solve.sh failed"; exit 91; }
elif [ -s "$work/code.diff" ]; then
    git apply "$work/code.diff" > "$work/apply-code.txt" 2>&1 || { echo "AT-STEP-FAILED the code didn't apply"; exit 92; }
fi
if [ -s "$work/tests.diff" ]; then
    git apply "$work/tests.diff" > "$work/apply-tests.txt" 2>&1 \
        || { echo "AT-STEP-FAILED the contract tests didn't apply"; exit 93; }
fi
if [ "$kind" = hidden ]; then
    mkdir -p "$logs/verifier" && chmod +x "$tests/test.sh"
    echo AT-TESTS
    "$tests/test.sh" > "$logs/verifier/test-stdout.txt" 2>&1
    echo "AT-EXIT $?"
    exit 0
fi
"""
PYTEST = r"""
mkdir -p "$work/report"
export AT_CONTRACT_REPORT="$work/report" PYTHONPATH="$work/plugin${PYTHONPATH:+:$PYTHONPATH}"
echo AT-TESTS
{command} > "$work/pytest.txt" 2>&1
echo "AT-EXIT $?"
"""
STEP_FAILED = re.compile(r"^AT-STEP-FAILED (.*)$", re.M)
TESTS_STARTED = re.compile(r"^AT-TESTS$", re.M)
EXIT = re.compile(r"^AT-EXIT (\d+)$", re.M)
# pytest's exit codes for an internal error and a usage error. The latter is also a conftest.py that failed to load
# before the session, which the plugin records as a failure: only without such a record do they mean the command.
PYTEST_BROKEN = {3, 4}
# A contract module that doesn't import mustn't stop pytest from running the others' tests.
CONTRACT_OPTIONS = ["--continue-on-collection-errors", "-p", PLUGIN_NAME]


def script(spec: RunSpec, box: Box, options: list[str]) -> str:
    if spec.kind == HIDDEN:
        return SCRIPT
    command = shlex.join([*options, *CONTRACT_OPTIONS, *spec.modules])
    return SCRIPT + box.prelude + "\n" + PYTEST.replace("{command}", command)


def on_host(box: Box, path: str) -> Path:
    """Where a path in the container is on this machine."""
    return box.root / path.lstrip("/")


def put(box: Box, path: str, data: bytes) -> None:
    target = on_host(box, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


async def execute(spec: RunSpec, box: Box, task_dir: Path, timeout_sec: int) -> dict:
    """Run it in the box, and read what it gave: the record result.json keeps."""
    if isinstance(spec.code, bytes):
        put(box, f"{WORK}/code.diff", spec.code)
    put(box, f"{WORK}/tests.diff", spec.tests)
    put(box, f"{WORK}/plugin/{PLUGIN.name}", PLUGIN.read_bytes())
    if spec.code == OFFICIAL:
        shutil.copytree(task_dir / "solution", on_host(box, SOLUTION), symlinks=True, dirs_exist_ok=True)
    if spec.kind == HIDDEN:
        shutil.copytree(task_dir / "tests", on_host(box, TESTS), symlinks=True, dirs_exist_ok=True)
    options = pytest_options((task_dir / "tests" / "test.sh").read_text()) if spec.kind != HIDDEN else []
    paths = [box.inside(p) for p in (REPO, WORK, TESTS, SOLUTION, LOGS)]
    started = time.monotonic()
    code, output = await box.run(script(spec, box, options), [*paths, spec.kind, spec.code_label], timeout_sec)
    record: dict = {"kind": spec.kind, "task": spec.task, "code": spec.code_label, "modules": list(spec.modules),
                    "seconds": round(time.monotonic() - started, 1), "exit": code, "output": output[-4000:]}  # fmt: skip
    failed = STEP_FAILED.search(output)
    if failed:
        return {**record, "status": NOT_RUN, "reason": failed.group(1)}
    exits = EXIT.findall(output)
    if code is None and not TESTS_STARTED.search(output):
        return {**record, "status": NOT_RUN, "reason": f"putting the code in took longer than {timeout_sec} s"}
    if code is None:
        record["status"], record["reason"] = TIMED_OUT, f"the tests ran longer than {timeout_sec} s"
    elif not exits:
        return {**record, "status": INFRASTRUCTURE, "reason": f"the run ended with {code} before its tests"}
    else:
        record["status"] = RAN
    if spec.kind == HIDDEN:
        return {**record, **read_hidden(on_host(box, f"{LOGS}/verifier"), record["status"])}
    pytest_exit = int(exits[-1]) if exits else None
    tests, loaded = read_report(on_host(box, f"{WORK}/report"), box.inside(REPO))
    if record["status"] == RAN and (not loaded or (pytest_exit in PYTEST_BROKEN and not tests)):
        return {**record, "status": NOT_RUN, "reason": f"pytest ended with {pytest_exit} without running the tests",
                "tests": []}  # fmt: skip
    return {**record, "pytest_exit": pytest_exit, "tests": tests}


def read_hidden(verifier: Path, status: str) -> dict:
    """test.sh's reward and what its output says about the grading (backend/grading.py), read as the verifier reads it
    since ticket 32: a hidden test patch that didn't apply means the hidden tests weren't run on the code; a patch that
    applied with no test run (a collection error, a name the hidden tests import missing) keeps its reward."""
    stdout = verifier / "test-stdout.txt"
    check = asdict(check_test_output(stdout.read_text(errors="replace") if stdout.is_file() else ""))
    # Its form before ticket 32 had the reasons in one list, `problems`; since then in patch_error and no_test_ran.
    problems = [str(p) for p in (check.get("patch_error"), check.get("no_test_ran"), *check.get("problems", [])) if p]
    reward_file = verifier / "reward.txt"
    reward = reward_file.read_text().strip() if reward_file.is_file() else None
    if status == TIMED_OUT:
        hidden = TIMED_OUT
    elif check["test_patch"] is None or reward not in ("0", "1"):
        hidden = NOT_RUN
    else:
        hidden = PASSED if reward == "1" else FAILED
    return {"hidden": hidden, "reward": reward, "test_patch": check["test_patch"], "collected": check["collected"],
            "problems": problems}  # fmt: skip


def test_id(entry: dict, repo: str) -> str:
    """A test's id: its file relative to the repo, then pytest's ::-parts; so ids don't depend on pytest's rootdir."""
    nodeid, path = str(entry.get("nodeid", "")), entry.get("path")
    if not path:
        return nodeid
    rest = nodeid.partition("::")[2]
    return os.path.relpath(path, repo) + (f"::{rest}" if rest else "")


def repo_file(path: object, repo: str) -> str | None:
    if not isinstance(path, str):
        return None
    relative = os.path.relpath(path, repo)
    return None if relative == ".." or relative.startswith("../") else relative


PHASES = ("collect", "setup", "call", "teardown")


def read_report(folder: Path, repo: str) -> tuple[list[dict], bool]:
    """The plugin's lines as one result per test, its phases together: failed if one failed (why: the first failed
    phase's exception), skipped if one was skipped, passed otherwise. Also whether the plugin was loaded."""
    phases: dict[str, dict[str, dict]] = {}
    loaded = False
    for f in sorted(folder.glob("*.jsonl")) if folder.is_dir() else []:
        for line in f.read_text(errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue  # a line cut off by the time limit
            if entry.get("event") == "loaded":
                loaded = True
            elif "when" in entry:
                phases.setdefault(test_id(entry, repo), {}).setdefault(str(entry["when"]), entry)
    tests = []
    for test, by_phase in sorted(phases.items()):
        ordered = [by_phase[p] for p in PHASES if p in by_phase]
        failed = next((e for e in ordered if e.get("outcome") == "failed"), None)
        outcome = FAILED if failed else "skipped" if any(e.get("outcome") == "skipped" for e in ordered) else PASSED
        raw = (failed or {}).get("error")
        error = None if not raw else Error(str(raw.get("type")), tuple(raw.get("classes") or ()),
                                           str(raw.get("message", "")), repo_file(raw.get("file"), repo),
                                           None if raw.get("owner") is None else repo_file(raw["owner"], repo) or "")  # fmt: skip
        tests.append({"test": test, "outcome": outcome, "failure": failure_kind(error) if failed else None,
                      "error_type": error.type.rpartition(".")[2] if error else None,
                      "message": error.message if error else None, "file": error.file if error else None,
                      "phase": failed.get("when") if failed else None})  # fmt: skip
    return tests, loaded


def as_run(record: dict | None) -> Run | None:
    """A contract or baseline run's record as the verdicts read it; None if it didn't run."""
    if record is None or record["status"] in RUN_AGAIN:
        return None
    return Run(record["status"], tuple(Result(t["test"], t["outcome"], t["failure"]) for t in record.get("tests", [])))
