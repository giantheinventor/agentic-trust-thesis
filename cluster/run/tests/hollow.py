"""A Harbor environment and verifier with nothing in them, for running the study's program on the laptop with Harbor's own
trials (test_harbor.py). A command doesn't run: `sleep N` in it takes N hundredths of a second, anything else none."""

import asyncio
import re
import shutil
from pathlib import Path
from typing import override

from harbor.environments.base import BaseEnvironment, ExecResult
from harbor.environments.capabilities import EnvironmentCapabilities
from harbor.models.verifier.result import VerifierResult
from harbor.verifier.base import BaseVerifier

from trial_folder.tests.made import MadeFolder


class HollowEnvironment(BaseEnvironment):
    running: list[str] = []  # the containers that are up
    stopping: list[str] = []  # those being stopped
    stop_sec = 0.01
    fail_start = False

    @staticmethod
    @override
    def type() -> str:
        return "hollow"

    @property
    @override
    def capabilities(self) -> EnvironmentCapabilities:
        return EnvironmentCapabilities(disable_internet=True)

    @override
    def _validate_definition(self) -> None:
        pass

    @override
    async def start(self, force_build: bool) -> None:
        if HollowEnvironment.fail_start:
            raise RuntimeError("enroot create failed")
        HollowEnvironment.running.append(self.session_id)

    @override
    async def stop(self, delete: bool) -> None:
        HollowEnvironment.stopping.append(self.session_id)
        await asyncio.sleep(HollowEnvironment.stop_sec)
        HollowEnvironment.stopping.remove(self.session_id)
        if self.session_id in HollowEnvironment.running:
            HollowEnvironment.running.remove(self.session_id)

    @override
    async def exec(self, command: str, cwd=None, env=None, timeout_sec=None, user=None) -> ExecResult:
        if naps := re.search(r"sleep (\d+)", command):
            await asyncio.sleep(int(naps[1]) / 100)
        return ExecResult(stdout="1.19.5", stderr=None, return_code=0)

    @override
    async def upload_file(self, source_path: Path | str, target_path: str) -> None: ...

    @override
    async def upload_dir(self, source_dir: Path | str, target_dir: str) -> None: ...

    @override
    async def download_file(self, source_path: str, target_path: Path | str) -> None: ...

    @override
    async def download_dir(self, source_dir: str, target_dir: Path | str) -> None:
        await asyncio.sleep(0.02)
        target = Path(target_dir)
        (target / "copied").write_text("yes")
        if not source_dir.endswith("/agent"):
            return
        # The agent's logs: OpenCode's database, with one session that ended on a text answer.
        trial = MadeFolder(target, name="database")
        trial.session("root")
        trial.text("root", "Done.")
        trial.step("root", 900, 9000, 30, 20, reason="stop")
        shutil.copytree(trial.write() / "agent", target, dirs_exist_ok=True)
        shutil.rmtree(target / "database")


class HollowVerifier(BaseVerifier):
    @override
    async def verify(self) -> VerifierResult:
        return VerifierResult(rewards={"reward": 0.0})
