"""Harbor's verifier, with the study's steps before and after grading (decisions.md, "One trial", steps 8 to 10;
tickets 06, 15, 29 and 32).

Use it as `harbor run --verifier backend.verifier:TrialVerifier`, together with the Enroot backend, which records the
start for grading and hides the AI-agent files. Without this verifier, the backend stops the trial when grading starts
with them still hidden.
"""

import json
from dataclasses import asdict
from typing import override

from harbor.models.verifier.result import VerifierResult
from harbor.verifier.verifier import Verifier

from backend.bundle_copy import BundleChangedError
from backend.enroot import EnrootEnvironment
from backend.grading import GradingDidNotRunError, check_test_output, revert_test_files
from backend.trial_repo import restore_agent_files
from trial_folder import AGENT_FILES, HIDDEN_TESTS


class TrialVerifier(Verifier):
    """Ends the agent, puts the AI-agent files back, undoes the agents' test-file changes, grades as Harbor's own
    verifier does, then checks that the hidden test patch applied and records whether a test ran. A trial that a limit
    ended meanwhile isn't graded: it ends with CapHitError (backend/watchdogs.py), whatever the step it cut short ended
    with. A trial that changed its own bundle gets no reward either: it ends with BundleChangedError
    (backend/bundle_copy.py)."""

    @override
    async def verify(self) -> VerifierResult:
        try:
            result = await self._grade()
            if isinstance(self.environment, EnrootEnvironment):
                await self.environment.stop_watchdogs()  # so that none ends the trial once it has its reward
        except Exception:
            self._raise_if_cap_hit()
            raise
        self._raise_if_cap_hit()
        await self._raise_if_bundle_changed()
        return result

    async def _raise_if_bundle_changed(self) -> None:
        """Last, so that what the tests run from the agents' code did to the bundle counts too."""
        if isinstance(self.environment, EnrootEnvironment):
            if changes := await self.environment.bundle_changes():
                raise BundleChangedError(changes)

    def _raise_if_cap_hit(self) -> None:
        if isinstance(self.environment, EnrootEnvironment):
            self.environment.raise_if_cap_hit()

    async def _grade(self) -> VerifierResult:
        if isinstance(self.environment, EnrootEnvironment):
            # Step 8. It has run already, when Harbor copied the agent's logs out; it runs only once. Here it makes sure
            # nothing the agent started can change the repo while it is graded.
            await self.environment.end_agent()

        folder = self.trial_paths.trial_dir
        try:
            put_back = await restore_agent_files(self.environment, folder / AGENT_FILES)
            reverted = await revert_test_files(self.environment, folder)
        except (RuntimeError, OSError) as e:  # a step in the container failed, or the start record is missing
            raise GradingDidNotRunError(f"The repo couldn't be made ready for grading: {e}") from e
        if put_back.replaced:
            self.logger.warning(
                "The agent had written to, or brought back from git, hidden AI-agent files; the originals replaced "
                f"them: {', '.join(put_back.replaced)}"
            )
        if put_back.files:
            self.logger.info(
                f"Put back {len(put_back.files)} AI-agent file(s) before grading: {', '.join(put_back.files)}"
            )

        self.logger.info(reverted.summary())
        if reverted.stale_lock:
            self.logger.warning("A git command killed at the agent's end had left the index locked; lock removed")

        result = await super().verify()

        stdout = self.trial_paths.test_stdout_path
        run = check_test_output(stdout.read_text(errors="replace") if stdout.is_file() else "")
        (folder / HIDDEN_TESTS).write_text(json.dumps(asdict(run), indent=1) + "\n")
        if run.patch_error is not None:
            raise GradingDidNotRunError(f"The hidden test patch isn't known to have applied: {run.patch_error}")
        patch = f"test patch applied by {run.test_patch}"
        if run.no_test_ran is not None:
            # The trial is finished and unresolved (decisions.md, "One trial", step 10): it keeps its reward.
            self.logger.warning(f"No hidden test ran ({run.no_test_ran}): {run.no_test_ran_line or '-'}; {patch}")
        else:
            self.logger.info(f"Hidden tests ran: {patch}, {run.collected} test(s) collected")
        return result
