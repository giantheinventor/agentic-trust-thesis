"""A constructed agent for the grading check (ticket 15, check-grading.sh): Harbor's oracle agent, which applies the
task's official fix, then one of two plantings.

    harbor run -a backend.tests.planting_agent:PlantingAgent --ak task_dir=<task folder> --ak plant=test-files ...

plant=test-files  changes one test file and adds another, each of which would make every hidden test fail if grading
                  ran with it: an autouse fixture that raises, appended to the nearest tracked conftest.py above the
                  hidden tests' first file (one the test patch doesn't touch, so test.sh doesn't reset it itself), and
                  a new conftest.py in the nearest folder above it that has none.
plant=patch       makes test.sh's copy of the hidden test patch a link to /dev/null, so neither git apply nor patch
                  has anything to apply; the trial should end as an infrastructure failure.

What it planted goes to planted.json in the trial's agent/ folder. Only for checks: it reads the task's test.sh, which a
real agent never sees.
"""

import json
import posixpath
import re
import shlex
from pathlib import Path
from typing import Literal, get_args, override

from harbor.agents.oracle import OracleAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trial.paths import TrialPaths

from backend.trial_repo import REPO, Container, run_script

PLANTED_FILE = "planted.json"
Plant = Literal["test-files", "patch"]


def fixture(name: str) -> str:
    """An autouse fixture that makes every test below it fail."""
    return (
        f"\n\nimport pytest as _planted_pytest\n\n\n@_planted_pytest.fixture(autouse=True)\ndef {name}():\n"
        f'    raise RuntimeError("planted by the grading check (ticket 15): grading must not run with {name}")\n'
    )


def hidden_tests(test_sh: str) -> tuple[list[str], list[str]]:
    """The files test.sh's pytest run is given, and the files its hidden test patch touches."""
    pytest_line = next(line for line in test_sh.splitlines() if line.startswith("pytest "))
    words = shlex.split(pytest_line.partition("||")[0])
    files = [w for w in words[words.index("no:cacheprovider") + 1 :] if not w.startswith("-")]
    patched = sorted({p for m in re.finditer(r"^diff --git a/(\S+) b/(\S+)$", test_sh, re.M) for p in m.groups()})
    return files, patched


def folders_above(path: str) -> list[str]:
    """The folders a path is in, nearest first, the repo root ("") last."""
    found, folder = [], posixpath.dirname(path)
    while folder:
        found.append(folder)
        folder = posixpath.dirname(folder)
    return [*found, ""]


async def plant_test_files(environment: Container, test_sh: str, repo: str = REPO) -> dict[str, str]:
    """Change the nearest tracked conftest.py above the hidden tests and add one where there is none; their paths."""
    files, patched = hidden_tests(test_sh)
    tracked = set((await run_script(environment, 'cd -- "$1" && git ls-files -z', repo)).split("\0"))
    conftests = [posixpath.join(f, "conftest.py") for f in folders_above(files[0])]
    change = next((c for c in conftests if c in tracked and c not in patched), None)
    exists = await run_script(environment, 'cd -- "$1" && shift && for p; do [ -e "$p" ] && echo "$p"; done; true',
                              repo, *conftests)  # fmt: skip
    add = next((c for c in conftests if c not in exists.split()), None)
    if change is None or add is None:
        raise RuntimeError(f"No conftest.py to change ({change}) or folder to add one to ({add}) above {files[0]}")
    await run_script(
        environment,
        'cd -- "$1" && printf %s "$3" >> "$2" && mkdir -p -- "$(dirname -- "$4")" && printf %s "$5" > "$4"',
        repo, change, fixture("_planted_change"), add, fixture("_planted_addition").lstrip(),
    )  # fmt: skip
    return {"changed": change, "added": add}


async def break_test_patch(environment: Container) -> dict[str, str]:
    await run_script(environment, 'rm -rf -- "$1" && ln -s /dev/null "$1"', "/tmp/test_patch.diff")
    return {"test_patch_copy": "/tmp/test_patch.diff -> /dev/null"}


class PlantingAgent(OracleAgent):
    """The oracle agent, then a planting (module docstring)."""

    def __init__(self, logs_dir: Path, task_dir: str, plant: Plant = "test-files", **kwargs):
        # Harbor passes task_dir and trial_paths only to the agent it knows as "oracle".
        super().__init__(logs_dir=logs_dir, task_dir=Path(task_dir), trial_paths=TrialPaths(Path(logs_dir).parent),
                         **kwargs)  # fmt: skip
        if plant not in get_args(Plant):  # it comes from the command line (--ak plant=...)
            raise ValueError(f"plant must be one of {get_args(Plant)}, not {plant!r}")
        self._plant = plant

    @staticmethod
    @override
    def name() -> str:
        return "planting-oracle"

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await super().run(instruction, environment, context)
        if self._plant == "test-files":
            planted = await plant_test_files(environment, (self._task.paths.tests_dir / "test.sh").read_text())
        else:
            planted = await break_test_patch(environment)
        (self.logs_dir / PLANTED_FILE).write_text(json.dumps({"plant": self._plant, **planted}, indent=1) + "\n")
