"""Conda switch-on: the shell text that switches a task's conda environment on, and which variables `conda activate`
adds to every command in a task container.

The images switch their conda environment on only in /root/.bashrc, which `bash -c` never reads. The backend activates
the environment once at start, compares the environment before and after, and adds the difference to every command.
Regrading switches it on before the contract's tests in each contract and baseline run.
"""

import os
import subprocess
import sys
from pathlib import Path

from backend.conda import SWITCH_ON_AND_PRINT
from backend.enroot import activation_overlay
from regrade.boxes import EnrootBox

CLUSTER = Path(__file__).resolve().parents[2]  # the repo's cluster/ folder, as on PYTHONPATH

# The texts as they ran in every trial and grading so far (ticket deepening/11 moved them, byte for byte).
START_TEXT = (
    "\n"
    r"""name=$(sed -n 's/.*conda activate[[:space:]]\{1,\}\([[:alnum:]_.-]\{1,\}\).*/\1/p' "${HOME:-/root}/.bashrc" 2> /dev/null | tail -n 1)"""
    "\n"
    "name=${name:-testbed}\n"
    """eval "$(conda shell.bash hook)" && conda activate "$name" || { echo "could not activate conda environment $name" >&2; exit 3; }\n"""
    """[ "${CONDA_DEFAULT_ENV-}" = "$name" ] || { echo "CONDA_DEFAULT_ENV is '${CONDA_DEFAULT_ENV-}', not $name" >&2; exit 4; }\n"""
    "env -0\n"
)  # fmt: skip
PRELUDE_TEXT = (
    "\n"
    r"""name=$(sed -n 's/.*conda activate[[:space:]]\{1,\}\([[:alnum:]_.-]\{1,\}\).*/\1/p' "${HOME:-/root}/.bashrc" 2> /dev/null | tail -n 1)"""
    "\n"
    "name=${name:-testbed}\n"
    """eval "$(conda shell.bash hook)" && conda activate "$name" || { echo "could not activate conda environment $name" >&2; exit 3; }\n"""
    """[ "${CONDA_DEFAULT_ENV-}" = "$name" ] || { echo "CONDA_DEFAULT_ENV is '${CONDA_DEFAULT_ENV-}', not $name" >&2; exit 4; }"""
)  # fmt: skip


def test_the_backends_start_switches_on_and_prints_the_environment_as_before() -> None:
    assert SWITCH_ON_AND_PRINT == START_TEXT


def test_regradings_prelude_switches_on_without_printing_the_environment_as_before() -> None:
    assert EnrootBox.prelude == PRELUDE_TEXT


def test_regrading_takes_the_switch_on_without_loading_the_backends_container_module() -> None:
    loaded = subprocess.run(
        [sys.executable, "-c", "import sys, regrade.boxes; print('backend.enroot' in sys.modules)"],
        env={**os.environ, "PYTHONPATH": str(CLUSTER)}, capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    assert loaded.strip() == "False"


def test_new_and_changed_variables_are_added_and_unchanged_ones_are_not() -> None:
    before = {"PATH": "/opt/conda/bin:/usr/bin", "HOME": "/root", "LANG": "C.UTF-8"}
    after = {
        "PATH": "/opt/conda/envs/testbed/bin:/opt/conda/condabin:/opt/conda/bin:/usr/bin",
        "HOME": "/root",
        "LANG": "C.UTF-8",
        "CONDA_PREFIX": "/opt/conda/envs/testbed",
        "CONDA_DEFAULT_ENV": "testbed",
    }

    assert activation_overlay(before, after) == {
        "PATH": "/opt/conda/envs/testbed/bin:/opt/conda/condabin:/opt/conda/bin:/usr/bin",
        "CONDA_PREFIX": "/opt/conda/envs/testbed",
        "CONDA_DEFAULT_ENV": "testbed",
    }


def test_variables_bash_sets_for_itself_are_left_out() -> None:
    before = {"PATH": "/usr/bin"}
    after = {"PATH": "/usr/bin", "PWD": "/testbed", "OLDPWD": "/", "SHLVL": "1", "_": "/usr/bin/env"}

    assert activation_overlay(before, after) == {}
