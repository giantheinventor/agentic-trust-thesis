"""A made-up task for the regrade tests, laid out as the grader finds a real one on the cluster, and a stand-in for its
container that runs on the laptop.

The task, acme__widgets-7: `widgets/core.py` has `total(items)`, and the task asks for `discount(items, rate)`. Its
official fix adds that function; its hidden tests (test.sh's test patch) check it. test.sh has the real ones' form
(backend/README.md, "Grading"): apply the hidden test patch, one pytest run, then the reward. Its pytest line is the
one all 101 kept tasks have, files and all (job 3487741): `pytest --no-header -rA --tb=line --color=no -p
no:cacheprovider <files> -v || true`. The repo also has an old
test that already fails in the image (test_broken_in_the_image), which no contract may be judged by.

The stand-in container is a copy of the "image" folder: / is a folder on the laptop, the repo is its testbed/, and
commands run with bash on the laptop, with the Python running the tests (pytest included) first on PATH.
"""

import asyncio
import os
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path

from regrade.tests.repos import plugin_diff, task_repo

TASK = "acme__widgets-7"
START = {
    "conftest.py": "",  # puts the repo on pytest's path
    "widgets/__init__.py": "",
    "widgets/core.py": "def total(items):\n    return sum(items)\n",
    "tests/test_core.py": (
        "from widgets.core import total\n\n\n"
        "def test_total():\n    assert total([1, 2]) == 3\n\n\n"
        "def test_broken_in_the_image():\n    assert total([]) == 1\n"
    ),
}
FIX = "\n\ndef discount(items, rate):\n    return total(items) * (1 - rate)\n"
HIDDEN = (
    "from widgets.core import discount\n\n\n"
    "def test_half():\n    assert discount([10, 10], 0.5) == 10\n\n\n"
    "def test_none():\n    assert discount([3], 0) == 3\n"
)
TEST_SH = r"""#!/bin/bash
# The real ones cd to /testbed and write /logs/verifier/reward.txt; this one finds both next to its own folder.
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root/testbed"
git checkout -q HEAD -- tests/test_core.py
git apply - <<'EOF_HIDDEN'
diff --git a/tests/test_hidden.py b/tests/test_hidden.py
new file mode 100644
--- /dev/null
+++ b/tests/test_hidden.py
@@ -0,0 +1,""" + str(len(HIDDEN.splitlines())) + """ @@
""" + "".join(f"+{line}\n" for line in HIDDEN.splitlines()) + r"""EOF_HIDDEN
{
pytest --no-header -rA --tb=line --color=no -p no:cacheprovider tests/test_hidden.py -v || true
} > "$root/hidden.out" 2>&1
cat "$root/hidden.out"
rm -f tests/test_hidden.py
mkdir -p "$root/logs/verifier"
# as the real ones' parser.py: every hidden test must have passed
if grep -q '^PASSED tests/test_hidden.py::test_half$' "$root/hidden.out" \
    && grep -q '^PASSED tests/test_hidden.py::test_none$' "$root/hidden.out"; then
    echo 1 > "$root/logs/verifier/reward.txt"
else
    echo 0 > "$root/logs/verifier/reward.txt"
fi
"""
SOLVE_SH = f"""#!/bin/bash
cd "$(dirname "$0")/../testbed"
cat >> widgets/core.py <<'EOF_FIX'
{FIX}
EOF_FIX
"""


class FakeTask:
    """The task's folder (tests/, solution/, task.toml) and its "image", a folder holding / with the repo at testbed/."""

    def __init__(self, root: Path, monkeypatch):
        self.root, self.monkeypatch = root, monkeypatch
        self.folder = root / "tasks" / TASK
        self.image = root / "images" / TASK
        task_repo(self.image / "testbed", monkeypatch, START)
        for path, text in {"tests/test.sh": TEST_SH, "solution/solve.sh": SOLVE_SH,
                           "task.toml": "[environment]\nmemory = '1G'\n"}.items():  # fmt: skip
            (self.folder / path).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / path).write_text(text)
        self.scratch = 0

    def diff(self, files: Mapping[str, str | None]) -> bytes:
        """The saved diff of a repo where these files were written (None: deleted), against the image's repo."""
        self.scratch += 1
        repo = self.root / "scratch" / str(self.scratch)
        shutil.copytree(self.image / "testbed", repo, symlinks=True)
        for path, text in files.items():
            if text is None:
                (repo / path).unlink()
            else:
                (repo / path).parent.mkdir(parents=True, exist_ok=True)
                (repo / path).write_text(text)
        return plugin_diff(repo)


class FolderBox:
    """A fresh container from the task's image, on the laptop: a copy of the image folder."""

    prelude = ""  # the tests' own Python is on PATH already: nothing to switch on

    def __init__(self, image: Path, root: Path):
        shutil.copytree(image, root, symlinks=True)
        self.root = root

    def inside(self, path: str) -> str:
        """Where a path in the container is, as commands in it see it."""
        return str(self.root) + path

    async def run(self, script: str, args: list[str], timeout_sec: int) -> tuple[int | None, str]:
        """The script with bash, args as $1, $2, …: its exit code (None at the time limit) and output."""
        env = {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"}
        process = await asyncio.create_subprocess_exec("bash", "-c", script, "bash", *args, env=env,
                                                       stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)  # fmt: skip
        try:
            out, _ = await asyncio.wait_for(process.communicate(), timeout_sec)
        except TimeoutError:
            process.kill()
            await process.wait()
            return None, ""
        return process.returncode, out.decode(errors="replace")

    async def remove(self) -> None:
        shutil.rmtree(self.root)


class FolderBoxes:
    """Makes the stand-in containers, for the grader's runs."""

    def __init__(self, task: FakeTask):
        self.task, self.made = task, 0

    async def create(self, task: str, name: str) -> FolderBox:
        self.made += 1
        return FolderBox(self.task.image, self.task.root / "boxes" / f"{self.made}-{name}")
