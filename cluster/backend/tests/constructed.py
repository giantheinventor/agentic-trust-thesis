"""The Enroot backend changed on purpose, for the cluster checks.

ConstructedEnvironment has one thing wrong, for the self-check's check (check-self-check.sh; ticket 22). Each wrong thing
is one the self-check must catch, so that the trial ends as an infrastructure failure (SelfCheckFailedError) before the
agent runs.

    harbor run -e backend.tests.constructed:ConstructedEnvironment --ek construct=NAME ...

forwarder-stopped  the forwarder is stopped just before the self-check, as if it had died
extra-variable     Enroot's environment files (environ.d) gain AT_EXTRA_VARIABLE=constructed, as a site config that lets
                   a variable of the node through would (Enroot's site defaults pass HF_HOME, VLLM_* and ENROOT_*:
                   context/cluster.md, "Enroot isolation check")
extra-mount        Enroot's mount files (mounts.d) gain a folder of the node at /root/node-home, as Enroot's site defaults
                   mount the home at /root. The folder is an empty one in node RAM, standing in for the home.

The last two run Enroot with a copy of our config (enroot/system/) in node RAM with the one file added; the copy is
deleted at stop.

UnlimitedEnvironment has limits no trial reaches and all of the job's CPUs, for the limits' check
(check-limits-oracle.sh; ticket 20): a task that fails with the limits runs again without them.

    harbor run -e backend.tests.constructed:UnlimitedEnvironment ...

CappedEnvironment has another process cap, for the limits' check (check-limits.sh; ticket 20): a test of the cap itself
then needs a few hundred processes rather than 4096.

    harbor run -e backend.tests.constructed:CappedEnvironment --ek processes=300 ...
"""

import dataclasses
import os
import resource
import shutil
from pathlib import Path
from typing import override

from backend.cores import TakenCores
from backend.enroot import ENROOT_CONFIG, EnrootEnvironment
from backend.limits import Limits

EXTRA_VARIABLE = "AT_EXTRA_VARIABLE"
EXTRA_MOUNT = "/root/node-home"
# Each construct: the one check of the self-check that must fail, and what its detail must name.
CONSTRUCTS = {
    "forwarder-stopped": ("forwarder", "no answer"),
    "extra-variable": ("environment", EXTRA_VARIABLE),
    "extra-mount": ("mounts", EXTRA_MOUNT),
}


class ConstructedEnvironment(EnrootEnvironment):
    def __init__(self, *args, construct: str, **kwargs):
        if construct not in CONSTRUCTS:
            raise ValueError(f"construct must be one of {', '.join(CONSTRUCTS)}, not {construct!r}")
        self._construct = construct
        super().__init__(*args, **kwargs)
        self._construct_dir = self._ram / "constructed" / self._name  # the config copy, and the stand-in home

    @property
    def _sysconf(self) -> Path:
        return self._construct_dir / "system"

    @override
    def _enroot_env(self) -> dict[str, str]:
        env = super()._enroot_env()
        if self._construct != "forwarder-stopped":
            env["ENROOT_SYSCONF_PATH"] = str(self._sysconf)
        return env

    @override
    async def start(self, force_build: bool) -> None:
        if self._construct != "forwarder-stopped":
            shutil.copytree(ENROOT_CONFIG / "system", self._sysconf)  # keeps the hooks executable
        if self._construct == "extra-variable":
            (self._sysconf / "environ.d/90-constructed.env").write_text(f"{EXTRA_VARIABLE}=constructed\n")
        if self._construct == "extra-mount":
            home = self._construct_dir / "node-home"
            home.mkdir()
            line = f"{home} {EXTRA_MOUNT} none x-create=dir,bind,ro,nosuid,nodev\n"
            (self._sysconf / "mounts.d/90-constructed.fstab").write_text(line)
        await super().start(force_build)

    @override
    async def _self_check(self) -> None:
        if self._construct == "forwarder-stopped":
            await self.model_link.stop_forwarder()
        await super()._self_check()

    @override
    async def stop(self, delete: bool) -> None:
        try:
            await super().stop(delete)
        finally:
            shutil.rmtree(self._construct_dir, ignore_errors=True)


class UnlimitedEnvironment(EnrootEnvironment):
    @override
    def _task_limits(self) -> Limits:
        most = resource.getrlimit(resource.RLIMIT_NPROC)[1]
        return Limits(disk_bytes=2**50, memory_bytes=2**50, file_bytes=2**50, processes=most, cores=1)

    @override
    def _take_cores(self, limits: Limits) -> TakenCores:
        return TakenCores(sorted(os.sched_getaffinity(0)))  # ty: ignore[missing-attribute]  (Linux only)


class CappedEnvironment(EnrootEnvironment):
    def __init__(self, *args, processes: int, **kwargs):
        self._processes = int(processes)
        super().__init__(*args, **kwargs)

    @override
    def _task_limits(self) -> Limits:
        return dataclasses.replace(super()._task_limits(), processes=self._processes)
