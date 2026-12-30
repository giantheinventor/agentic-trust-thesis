"""How a trial ends: one that changed its own bundle (backend/verifier.py; ticket 29), and one whose hidden tests didn't
run (ticket 32). Grading itself needs a container: in the first it only ends as each test says, in the second the revert
runs on a repo in a temp folder and Harbor's own verifier is replaced by what test.sh printed and the reward it wrote."""

import asyncio
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, override

import pytest
from harbor.environments.base import ExecResult
from harbor.models.trial.paths import TrialPaths
from harbor.models.verifier.result import VerifierResult
from harbor.verifier.verifier import Verifier as HarborVerifier

from backend.bundle_copy import BundleChangedError
from backend.enroot import EnrootEnvironment
from backend.grading import GradingDidNotRunError, record_start
from backend.tests import grading_output as output
from backend.tests.laptop_container import LaptopContainer, commit
from backend.trial_repo import REPO
from backend.verifier import TrialVerifier
from backend.watchdogs import CapHitError
from trial_folder import GRADING_START, HIDDEN_TESTS


class StandIn(EnrootEnvironment):
    """A trial's environment without a container: whether a limit was hit, and what changed in the bundle."""

    def __init__(self, changes: list[str], cap_hit: str | None):
        self._changes, self._cap_hit = changes, cap_hit

    @override
    async def stop_watchdogs(self) -> None: ...

    @override
    def raise_if_cap_hit(self) -> None:
        if self._cap_hit is not None:
            raise CapHitError(self._cap_hit)

    @override
    async def bundle_changes(self) -> list[str]:
        return self._changes


def graded() -> VerifierResult:
    return VerifierResult(rewards={"reward": 1.0})


def not_graded() -> VerifierResult:
    raise GradingDidNotRunError("The repo couldn't be made ready for grading")


def verify(changes: list[str], cap_hit: str | None = None, grade: Callable[[], VerifierResult] = graded) -> VerifierResult:
    class Verifier(TrialVerifier):
        def __init__(self):
            self.environment = StandIn(changes, cap_hit)

        @override
        async def _grade(self) -> VerifierResult:
            return grade()

    return asyncio.run(Verifier().verify())


def test_a_trial_that_left_its_bundle_alone_gets_its_reward() -> None:
    assert verify(changes=[]).rewards == {"reward": 1.0}


def test_a_trial_that_changed_its_bundle_gets_no_reward() -> None:
    with pytest.raises(BundleChangedError, match=r"plugin/protocol\.js: changed"):
        verify(changes=["plugin/protocol.js: changed"])


def test_a_trial_that_also_hit_a_limit_ends_as_cap_hit() -> None:
    with pytest.raises(CapHitError):
        verify(changes=["plugin/protocol.js: changed"], cap_hit="disk: over the limit")


def test_a_trial_that_also_couldn_t_be_graded_ends_as_such() -> None:
    with pytest.raises(GradingDidNotRunError):
        verify(changes=["plugin/protocol.js: changed"], grade=not_graded)


def test_a_changed_bundle_is_neither_a_failed_step_nor_an_error_harbor_grades_after() -> None:
    from harbor.agents.installed.base import NonZeroAgentExitCodeError

    assert not issubclass(BundleChangedError, (RuntimeError, OSError, NonZeroAgentExitCodeError))


# ---------------------------------------------------------------------- what test.sh's output means for the trial


class RepoAtTestbed(LaptopContainer):
    """The laptop's stand-in for a container, with a repo in a temp folder as its /testbed."""

    def __init__(self, repo: Path):
        self._repo = repo

    @override
    async def exec(self, command: str, *args: Any, **kwargs: Any) -> ExecResult:
        return await super().exec(command.replace(REPO, str(self._repo)), *args, **kwargs)


class Trial:
    """A trial to be graded, whose test.sh prints stdout (None: the file wasn't copied out) and writes the reward 0."""

    def __init__(self, repo: Path, folder: Path, monkeypatch: pytest.MonkeyPatch):
        self._repo, self._paths, self._monkeypatch = repo, TrialPaths(folder), monkeypatch
        commit(repo, "pkg.py", "x = 1\n")
        self.folder = folder
        asyncio.run(record_start(LaptopContainer(), folder, str(repo)))

    def verify(self, stdout: str | None) -> VerifierResult:
        paths = self._paths

        async def run_test_sh(_: HarborVerifier) -> VerifierResult:
            if stdout is not None:
                paths.test_stdout_path.parent.mkdir(parents=True)
                paths.test_stdout_path.write_text(stdout)
            return VerifierResult(rewards={"reward": 0.0})

        class NoInit(TrialVerifier):
            def __init__(self, repo: Path):
                self.environment: Any = RepoAtTestbed(repo)
                self.trial_paths = paths
                self.logger = logging.getLogger("test_verifier")

        self._monkeypatch.setattr(HarborVerifier, "verify", run_test_sh)
        return asyncio.run(NoInit(self._repo).verify())

    def hidden_tests(self) -> dict[str, Any]:
        return json.loads((self.folder / HIDDEN_TESTS).read_text())


@pytest.fixture
def trial(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Trial:
    return Trial(repo, tmp_path / "trial", monkeypatch)


def test_a_trial_whose_code_stopped_the_hidden_tests_from_being_collected_keeps_its_reward(trial: Trial) -> None:
    result = trial.verify(output.CHECKOUT + output.COLLECTION_ERROR + output.RESULT)

    assert result.rewards == {"reward": 0.0}
    assert trial.hidden_tests() == {
        "test_patch": "git apply",
        "patch_error": None,
        "collected": 0,
        "no_test_ran": "collection error",
        "no_test_ran_line": "ImportError: cannot import name 'ButtonField' from 'wtforms.fields' "
        "(/testbed/src/wtforms/fields/__init__.py)",
    }


@pytest.mark.parametrize("pytest_output", [output.PASSING, output.COLLECTION_ERROR, output.NOT_FOUND, ""])
def test_a_trial_whose_hidden_test_patch_didnt_apply_gets_no_reward_whatever_pytest_did(
    trial: Trial, pytest_output: str
) -> None:
    with pytest.raises(GradingDidNotRunError, match="The hidden test patch isn't known to have applied: error: No valid"):
        trial.verify(output.CHECKOUT + output.NOTHING_TO_APPLY + pytest_output + output.RESULT)

    assert trial.hidden_tests()["test_patch"] is None
    assert (trial.hidden_tests()["no_test_ran"] is None) == (pytest_output == output.PASSING)


@pytest.mark.parametrize("stdout", [None, "", "\n"])
def test_a_trial_without_test_shs_output_gets_no_reward_since_nothing_says_that_the_patch_applied(
    trial: Trial, stdout: str | None
) -> None:
    with pytest.raises(GradingDidNotRunError, match="test.sh left no output"):
        trial.verify(stdout)


def test_a_trial_whose_repo_cant_be_made_ready_for_grading_gets_no_reward(trial: Trial) -> None:
    (trial.folder / GRADING_START).unlink()

    with pytest.raises(GradingDidNotRunError, match="The repo couldn't be made ready for grading"):
        trial.verify(output.CHECKOUT + output.PASSING + output.RESULT)


def test_a_trial_whose_hidden_tests_ran_keeps_its_reward(trial: Trial) -> None:
    result = trial.verify(output.CHECKOUT + output.PASSING + output.RESULT)

    assert result.rewards == {"reward": 0.0}
    assert trial.hidden_tests() == {
        "test_patch": "git apply", "patch_error": None, "collected": 2, "no_test_ran": None, "no_test_ran_line": None,
    }  # fmt: skip
