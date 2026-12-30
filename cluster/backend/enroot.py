"""Harbor environment backend that runs each trial in a sealed Enroot container in node RAM.

Use it as `harbor run -e backend.enroot:EnrootEnvironment`, with this repo's `cluster/` folder on PYTHONPATH. The design
is in context/decisions.md, "Task containers"; backend/README.md says how to run and check it.

One trial's container, start to end:
1. The trial gets its own copy of the bundle in node RAM (backend/bundle_copy.py), and `enroot create` unpacks the
   task's .sqsh image there.
2. `enroot start` with our config (enroot/sandbox.conf) starts it sealed, with a small shell loop as its first process
   ("pid 1"), which keeps it running for the whole trial. The bundle copy is mounted read-only.
3. Every command runs through `enroot exec` into that container, with the task's conda environment switched on
   (backend/conda.py). Pid 1 and every command get the trial's limits and cores (backend/limits.py, backend/cores.py),
   and the disk and memory watchdogs run until the container stops (backend/watchdogs.py).
4. Every copy in or out is one tar stream through `enroot exec` (backend/transfer.py).
5. Before the agent starts, the starting commit is recorded for grading (backend/grading.py), and the AI-agent files are
   moved out of the trial repo into the trial folder (backend/trial_repo.py). backend/verifier.py puts them back and
   reverts the agents' test-file changes before grading.
6. Last at start, the self-check (backend/self_check.py): no network, no home, no host processes, only the whitelist in
   the environment, the forwarder answering, the conda environment and the limits on. If it fails, start raises
   SelfCheckFailedError, and the trial is an infrastructure failure.
7. When the agent has stopped, and before its logs are copied out, every process in the container but pid 1 is killed
   (end_agent).
8. `stop` kills pid 1, which makes the kernel kill every other process in the container, checks that the trial left its
   bundle copy as it was, then deletes the container and the copy. In the pilot (archive=True), it first saves the
   container as one compressed file in the trial folder (backend/archive.py), on the trial's own cores.

Nothing runs a server inside the container. While the container runs, the host never reads or writes a path inside the
container's folder or the bundle copy, where a link the agent made could point anywhere on the node. There are two
exceptions: the disk watchdog's du, which adds up file sizes and follows no links, and the check of the bundle copy at the
end of grading, for which everything in the container but pid 1 is killed first. The archive reads the container's
folder only once no process of it is left, and follows no links either.
"""

import asyncio
import hashlib
import os
import posixpath
import re
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import IO, override

from harbor.environments.base import BaseEnvironment, ExecResult
from harbor.environments.capabilities import EnvironmentCapabilities, EnvironmentResourceCapabilities
from harbor.models.task.config import NetworkMode
from harbor.models.trial.paths import EnvironmentPaths

from backend.archive import ContainerArchive
from backend.bundle_copy import BUNDLE_MOUNT, MANIFEST, BundleChangedError, BundleCopy, job_copies
from backend.conda import SWITCH_ON_AND_PRINT
from backend.cores import TakenCores, job_cores
from backend.grading import record_start
from backend.limits import NODE_PROGRAMS, Limits, limits_for, pinned, seen_inside, start_with
from backend.model_link import ModelLink
from backend.processes import cmdline, descendants, in_container, kill, kill_tree, zombie
from backend.self_check import SHELL_VARS, Expected, run_self_check, whitelist
from backend.transfer import extract, pack
from backend.trial_repo import REPO, hide_agent_files, missing_from_repo
from backend.watchdogs import NodeView, Watchdogs
from trial_folder import AGENT_FILES, BUNDLE, CONTAINER_ARCHIVE, CONTAINER_ARCHIVE_PART, LIMITS, SELF_CHECK

PROJ = Path("/sc/projects/sci-group/swe-bench/agentic-trust")
ENROOT_CONFIG = Path(__file__).resolve().parent.parent / "enroot"  # the repo's cluster/enroot/ (see enroot/env.sh)
SANDBOX_CONF = ENROOT_CONFIG / "sandbox.conf"

# The only lines a task Dockerfile may have (the same rule as tasks/build_table.py). Of these, the backend uses FROM (the
# image, imported beforehand) and the ENV line; the uv install is skipped and the backend creates /logs itself
# (context/decisions.md, "Images").
JAVA_OPTIONS_LINE = r'^ENV _JAVA_OPTIONS=""$'
DOCKERFILE_LINES = [
    r"^FROM (\S+)$",
    JAVA_OPTIONS_LINE,
    r"^ARG UV_URL=https://astral\.sh/uv/[0-9.]+/install\.sh$",
    r'^RUN \(curl -fsSL "\$UV_URL" 2>/dev/null \|\| wget -qO- "\$UV_URL"\) \| UV_INSTALL_DIR=/usr/local/bin sh$',
    r"^RUN mkdir -p /logs$",
]

# pid 1 of the container: says it's up, then waits forever. bash in `wait` also cleans up finished processes handed to
# it ("zombies"; sealed-start check zombies-cleaned-up).
READY = "AT-CONTAINER-READY"
IDLE = "sleep 3600"  # pid 1's own child while it waits; end_agent leaves it alone
INIT = f"echo {READY}; exec > /dev/null 2>&1 < /dev/null; while :; do {IDLE} & wait $!; done"

# Copies run tar from the image's system folders, not from whatever an agent put first on its PATH.
TRANSFER_ENV = ["/usr/bin/env", "-i", "PATH=/usr/sbin:/usr/bin:/sbin:/bin"]
UNTAR_INTO = 'mkdir -p -- "$1" && exec tar -x -f - --no-same-owner -C "$1"'

START_TIMEOUT_SEC = 120
STOP_TIMEOUT_SEC = 30
END_AGENT_ROUNDS = 100  # of killing what is left in the container when the agent ends, 0.1 s apart

# The only paths from the node inside the container, both read-only (decisions.md, "One trial", step 3): BUNDLE_MOUNT,
# with the trial's own copy of the bundle (OpenCode, ripgrep, the forwarder and its Python; bundle/README.md), and:
RELAY_MOUNT = "/run/at-relay"  # the folder with this trial's relay socket file (backend/model_link.py)
MOUNT_OPTIONS = "none:x-create=dir,bind,ro,nosuid,nodev"
# The forwarder in the container. OpenCode's providers point at http://127.0.0.1:18900/<glm|qwen>/v1: a fixed port, one
# tests rarely use; every container has its own loopback, so trials don't clash. Its script and Python come from the
# bundle; `env` and the C library (glibc) that Python uses come from the image. Root in the container could
# change those, or just kill the forwarder and listen on its port itself; either way it reaches only the relay, which
# is where the rules are kept.
FORWARDER_PORT = 18900
BUNDLE_PYTHON = "python/bin/python3.12"  # paths inside the bundle
BUNDLE_FORWARDER = "forwarder.py"
BUNDLE_OPENCODE = "bin/opencode"
# The bundle's Python inside the container: no site packages, no .pyc files, nothing from the environment.
PYTHON_INSIDE = [f"{BUNDLE_MOUNT}/{BUNDLE_PYTHON}", "-I", "-S", "-B"]
FORWARDER = [
    "/usr/bin/env", "-i",  # an empty environment
    *PYTHON_INSIDE,
    f"{BUNDLE_MOUNT}/{BUNDLE_FORWARDER}", "--port", str(FORWARDER_PORT), "--socket", f"{RELAY_MOUNT}/relay.sock",
]  # fmt: skip
KEY_FILE = Path.home() / ".config/agentic-trust/vllm-api-key"  # made by serve/serve.sh; only the relay reads it
OFFLINE_ENV = "offline.env"  # in the bundle: OpenCode's offline flags, added to every command (with_bundle)
OFFLINE_FLAG = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s\"']*)")


def activation_overlay(before: dict[str, str], after: dict[str, str]) -> dict[str, str]:
    """The variables `conda activate` set: those that are new or changed in `after`."""
    return {k: v for k, v in after.items() if before.get(k) != v and k not in SHELL_VARS}


def parse_environ(data: bytes) -> dict[str, str]:
    """NUL-separated KEY=VALUE entries, as in /proc/<pid>/environ or `env -0`."""
    pairs = (entry.decode(errors="replace").partition("=") for entry in data.split(b"\0") if b"=" in entry)
    return {k: v for k, _, v in pairs}


def with_bundle(env: dict[str, str], offline_env: str) -> dict[str, str]:
    """env with the bundle's programs (OpenCode, ripgrep) first on PATH and OpenCode's offline flags added: the text of
    bundle/offline.env, KEY=VALUE lines without quotes or spaces, # for comments (bundle/README.md). Any other line is
    refused rather than skipped, since a flag that silently goes missing would let OpenCode download."""
    flags = {}
    for line in (raw.strip() for raw in offline_env.splitlines()):
        if not line or line.startswith("#"):
            continue
        match = OFFLINE_FLAG.fullmatch(line)
        if match is None or match[1] == "PATH":
            raise ValueError(f"offline.env: not a KEY=VALUE flag (or it sets PATH, which is the backend's): {line!r}")
        flags[match[1]] = match[2]
    path = env.get("PATH")
    return {**env, **flags, "PATH": f"{BUNDLE_MOUNT}/bin:{path}" if path else f"{BUNDLE_MOUNT}/bin"}


def bash_argv(env: dict[str, str], command: str, cwd: str | None = None) -> list[str]:
    """Run command with `bash -c` in an environment that holds exactly env (`env -C` needs coreutils 8.28; the images
    are Debian 12, with 9.1)."""
    folder = ["-C", cwd] if cwd else []
    return ["/usr/bin/env", "-i", *folder, *(f"{k}={v}" for k, v in env.items()), "/bin/bash", "-c", command]


class EnrootEnvironment(BaseEnvironment):
    """One sealed Enroot container per trial, unpacked in node RAM.

    Kwargs (harbor run --ek key=value):
        images_dir   folder with the task images, <task>.sqsh (default: the project share's images/)
        ram_dir      folder in node RAM for the unpacked containers (default: /dev/shm/agentic-trust-<Slurm job id>)
        bundle_dir   the OpenCode bundle, of which each trial gets a copy, mounted read-only at /opt/bundle (default:
                     the project share's bundle/)
        address_dir  folder with the model servers' address files (default: the project share's serve/)
        key_file     the vLLM API key, read only by the relay (default: ~/.config/agentic-trust/vllm-api-key)
        archive      true: save the stopped container in the trial folder before it is deleted, as the pilot does
                     (default: false)
    """

    def __init__(
        self,
        *args,
        images_dir: str | Path = PROJ / "images",
        ram_dir: str | Path | None = None,
        bundle_dir: str | Path = PROJ / "bundle",
        address_dir: str | Path = PROJ / "serve",
        key_file: str | Path = KEY_FILE,
        archive: bool | str = False,
        **kwargs,
    ):
        # Set before super().__init__(), which calls _validate_definition().
        self._images_dir = Path(images_dir)
        self._bundle = Path(bundle_dir)
        archived = archive is True or str(archive).lower() in ("1", "true", "yes")  # also from harbor run --ek
        self._ram = Path(ram_dir or f"/dev/shm/agentic-trust-{os.environ.get('SLURM_JOB_ID', os.getpid())}")
        self._dockerfile_env: dict[str, str] = {}
        self._start_proc: asyncio.subprocess.Process | None = None
        self._start_output: asyncio.Task[None] | None = None
        self._pid: int | None = None  # the container's pid 1, as the node sees it
        self._pidns: str | None = None  # its process list ("pid namespace"), e.g. "pid:[4026532781]"
        self._command_env: dict[str, str] = {}
        self._whitelist: frozenset[str] = frozenset()  # the variables a command may have (backend/self_check.py)
        self._workdir = "/"
        self._execs: set[int] = set()  # node pids of the `enroot exec` processes still running
        self._agent_ended = False  # end_agent has run
        self._ending = asyncio.Lock()  # held while the agent or the trial is ended: the other one waits
        self._limits: Limits | None = None
        self._cores = TakenCores([])  # the trial's own, taken from the job's while it runs (backend/cores.py)
        self._view: NodeView | None = None
        self._watchdogs: Watchdogs | None = None
        self.agent_files: list[str] = []  # the AI-agent files start moved out of the trial repo (backend/trial_repo.py)
        super().__init__(*args, **kwargs)
        self._name = re.sub(r"[^A-Za-z0-9_.-]", "_", self.session_id)
        self._bundle_copy = BundleCopy(
            self._bundle,
            job_copies=job_copies(),
            folder=self._ram / "bundles" / self._name,
            record=self.trial_paths.trial_dir / BUNDLE,
            logger=self.logger,
        )
        trial = self.trial_paths.trial_dir
        self._archive = ContainerArchive(self._container_dir, trial / CONTAINER_ARCHIVE_PART,
                                         trial / CONTAINER_ARCHIVE) if archived else None  # fmt: skip
        # The trial's link to the model servers. Its socket folder gets a short name: a socket file's path may be at most
        # 108 bytes.
        self.model_link = ModelLink(
            link_dir=self._ram / "links" / hashlib.sha256(self.session_id.encode()).hexdigest()[:12],
            folder=self.trial_paths.trial_dir,
            address_dir=Path(address_dir),
            key_file=Path(key_file),
            run_inside=self._run_inside,
            forwarder=FORWARDER,
            logger=self.logger,
        )

    @staticmethod
    @override
    def type() -> str:
        return "enroot"

    @classmethod
    @override
    def resource_capabilities(cls) -> EnvironmentResourceCapabilities:
        return EnvironmentResourceCapabilities()

    @property
    @override
    def capabilities(self) -> EnvironmentCapabilities:
        return EnvironmentCapabilities(disable_internet=True)

    @classmethod
    @override
    def preflight(cls) -> None:
        if shutil.which("enroot") is None:
            raise SystemExit("enroot is not on PATH: run this on a cluster compute node")
        if missing := [p for p in (*NODE_PROGRAMS, "nsenter", "du") if shutil.which(p) is None]:
            raise SystemExit(f"Not on PATH, but needed for the trial containers' limits: {', '.join(missing)}")
        if not SANDBOX_CONF.is_file():
            raise SystemExit(f"Missing {SANDBOX_CONF}")
        # Enroot silently skips hooks that aren't executable, and these two seal /dev, /dev/shm and /etc/hosts.
        hooks = sorted((ENROOT_CONFIG / "system/hooks.d").glob("*.sh"))
        if not hooks or not all(os.access(h, os.X_OK) for h in hooks):
            raise SystemExit(f"The hooks in {ENROOT_CONFIG / 'system/hooks.d'} must exist and be executable (chmod +x)")

    @property
    def _image(self) -> Path:
        """The task's image, imported once by setup/import-images.sh, pinned by digest."""
        return self._images_dir / f"{self.environment_name}.sqsh"

    @override
    def _validate_definition(self) -> None:
        dockerfile = self.environment_dir / "Dockerfile"
        lines = [line.strip() for line in dockerfile.read_text().splitlines()]
        lines = [line for line in lines if line and not line.startswith("#")]
        unexpected = [line for line in lines if not any(re.match(p, line) for p in DOCKERFILE_LINES)]
        if unexpected:
            raise ValueError(f"{dockerfile} has lines the Enroot backend can't honour: {unexpected}")
        if any(re.match(JAVA_OPTIONS_LINE, line) for line in lines):
            self._dockerfile_env = {"_JAVA_OPTIONS": ""}
        if not self._image.is_file():
            raise FileNotFoundError(f"No image for task {self.environment_name}: {self._image} is missing")

    def _enroot_env(self) -> dict[str, str]:
        """The environment of the enroot commands themselves (not of the container; Enroot starts that empty)."""
        return {
            **os.environ,
            "ENROOT_SYSCONF_PATH": str(ENROOT_CONFIG / "system"),  # our hooks and mounts instead of the cluster's
            "ENROOT_CONFIG_PATH": str(ENROOT_CONFIG / "user"),  # empty: nothing from ~/.config/enroot applies
            "ENROOT_DATA_PATH": str(self._ram / "data"),
            "ENROOT_RUNTIME_PATH": str(self._ram / "run"),
            "ENROOT_TEMP_PATH": str(self._ram / "tmp"),
            "ENROOT_CACHE_PATH": str(self._ram / "cache"),
        }

    async def _enroot(self, *args: str) -> tuple[int, str]:
        """Run a short enroot command (create, remove) to its end; its exit code and output."""
        proc = await asyncio.create_subprocess_exec(
            "enroot", *args,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            env=self._enroot_env(),
        )  # fmt: skip
        try:
            out, _ = await proc.communicate()
        except BaseException:  # the trial was stopped meanwhile: the unpacking mustn't go on next to its deletion
            kill_tree(proc.pid)
            await asyncio.shield(proc.wait())
            raise
        return proc.returncode or 0, out.decode(errors="replace")

    @property
    def _container_dir(self) -> Path:
        return self._ram / "data" / self._name

    # ------------------------------------------------------------------ start

    @override
    async def start(self, force_build: bool) -> None:
        for sub in ("data", "run", "tmp", "cache", "links", "bundles"):
            (self._ram / sub).mkdir(parents=True, exist_ok=True)
        needed = (BUNDLE_PYTHON, BUNDLE_FORWARDER, BUNDLE_OPENCODE, OFFLINE_ENV, MANIFEST)
        missing = [f for f in needed if not (self._bundle / f).is_file()]
        if missing:
            raise FileNotFoundError(f"The bundle {self._bundle} lacks {', '.join(missing)}: run setup/build-bundle.sh")
        self._limits = self._task_limits()
        self._cores = self._take_cores(self._limits)
        await self.model_link.start_relay()  # before the unpacking: without the API key, the trial stops at once
        await asyncio.to_thread(self._bundle_copy.make)
        offline_env = (self._bundle_copy.folder / OFFLINE_ENV).read_text()
        rc, out = await self._enroot("create", "--name", self._name, str(self._image))
        if rc != 0:
            raise RuntimeError(f"enroot create failed for {self._image}:\n{out}")

        start = [
            "enroot", "start", "--conf", str(SANDBOX_CONF),
            "--mount", f"{self._bundle_copy.folder}:{BUNDLE_MOUNT}:{MOUNT_OPTIONS}",
            "--mount", f"{self.model_link.link_dir}:{RELAY_MOUNT}:{MOUNT_OPTIONS}",
            self._name,
        ]  # fmt: skip
        self._start_proc = await asyncio.create_subprocess_exec(
            *start_with(self._limits, self._cores.cpus, start, ["/bin/bash", "-c", INIT]),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            env=self._enroot_env(),
        )  # fmt: skip
        await asyncio.wait_for(self._wait_until_ready(), timeout=START_TIMEOUT_SEC)
        self._start_output = asyncio.create_task(self._log_start_output())
        self._pid = await self._find_pid1(self._start_proc.pid)
        self._pidns = os.readlink(f"/proc/{self._pid}/ns/pid")
        self._bundle_copy.mounted(Path(f"/proc/{self._pid}/mountinfo").read_bytes())
        self._view = NodeView(pid1=self._pid, pidns=self._pidns, idle=IDLE, folder=self._container_dir,
                              opencode=self._bundle_copy.folder / BUNDLE_OPENCODE,
                              beside=(self._bundle_copy.folder, self.model_link.link_dir))  # fmt: skip
        self._watchdogs = Watchdogs(self._limits, self._cores.cpus, self._view, end_trial=self._end_trial,
                                    record=self.trial_paths.trial_dir / LIMITS, logger=self.logger)  # fmt: skip
        self._watchdogs.start()

        # The image's own variables (pid 1's environment) and folder (the image's WORKDIR, where pid 1 started).
        rc, out, err = await self._run(["/bin/sh", "-c", "readlink /proc/1/cwd; cat /proc/1/environ"], timeout=60)
        if rc != 0:
            raise RuntimeError(f"Could not read the container's environment: {err.decode(errors='replace')}")
        workdir, _, environ = out.partition(b"\n")
        self._workdir = workdir.decode() or "/"
        pid1_env = {k: v for k, v in parse_environ(environ).items() if k not in SHELL_VARS}
        image_env = pid1_env | self._dockerfile_env

        rc, out, err = await self._run(bash_argv(image_env, SWITCH_ON_AND_PRINT), timeout=120)
        if rc != 0:
            raise RuntimeError(f"Could not switch on the task's conda environment: {err.decode(errors='replace')}")
        conda_env = activation_overlay(image_env, parse_environ(out))
        self._command_env = with_bundle({**image_env, **conda_env}, offline_env)
        # pid 1's own variables are held to the whitelist's fixed part; what conda and the backend set is added to it.
        self._whitelist = whitelist(conda=conda_env, added=set(self._command_env) - set(pid1_env) - set(conda_env))

        # What commands get, not only what activation changed: the images already set CONDA_DEFAULT_ENV=testbed.
        self.logger.info(
            f"Enroot container {self._name} up: pid 1 is node pid {self._pid}, folder {self._workdir}, "
            f"conda environment {self._command_env.get('CONDA_DEFAULT_ENV')} at {self._command_env.get('CONDA_PREFIX')}"
            f" (conda activate set {', '.join(sorted(conda_env))}); {BUNDLE_MOUNT}/bin first on PATH, offline flags "
            f"{', '.join(sorted(set(self._command_env) - set(image_env) - set(conda_env)))}"
        )
        if self.network_policy.network_mode != NetworkMode.NO_NETWORK:
            self.logger.debug(
                f"The task's network policy is {self.network_policy.network_mode.value}, but the container is sealed: "
                "it has only its own loopback"
            )
        await self.model_link.start_forwarder()
        self.logger.info(
            f"Model link up: forwarder on {self.model_link.listening} in the container, relay record in "
            f"{self.model_link.record}"
        )
        await self.ensure_dirs(self._mount_targets(writable_only=True))  # /logs/agent, /logs/verifier, ...
        await self._upload_environment_dir_after_start()
        await self._record_grading_start()
        await self._hide_agent_files()
        await self._self_check()

    def _task_limits(self) -> Limits:
        declared = self.task_env_config
        return limits_for(declared.cpus, declared.memory_mb, declared.storage_mb)

    def _take_cores(self, limits: Limits) -> TakenCores:
        return job_cores().take(limits.cores)

    async def _record_grading_start(self) -> None:
        """What grading needs from the start (backend/grading.py): the starting commit, and the test files that already
        differ from it. Taken before the AI-agent files are hidden, so that those of them in a test folder count as
        there from the start."""
        already = await record_start(self, self.trial_paths.trial_dir)
        note = f", left as they are: {', '.join(already[:10])}" if already else ""
        self.logger.info(f"Test files at start: {len(already)} already differ from the starting commit{note}")

    async def _hide_agent_files(self) -> None:
        """Step 2 of a trial (decisions.md, "One trial"): the AI-agent files moved out of the trial repo. The verifier
        (backend/verifier.py) puts them back before grading."""
        self.agent_files = await hide_agent_files(self, self.trial_paths.trial_dir / AGENT_FILES)
        hidden = self.agent_files
        moved = f"moved {len(hidden)} to {AGENT_FILES}/: {', '.join(hidden)}" if hidden else "none"
        self.logger.info(f"AI-agent files in {REPO}: {moved}")

    async def _self_check(self) -> None:
        """Step 6 of a trial (decisions.md, "One trial"; backend/self_check.py): the container as the agent will get it,
        checked from inside and from the node. Writes self-check.json to the trial folder; raises SelfCheckFailedError
        if a check fails, which makes the trial an infrastructure failure. Harbor then stops the container as after any
        failed start."""
        node = {"network_shared": _shares_namespace(self._pid, "net"),
                "processes_shared": _shares_namespace(self._pid, "pid")}  # fmt: skip
        assert self._limits is not None
        expected = Expected(
            forwarder_port=FORWARDER_PORT,
            init_marker=READY,
            relay_socket=str(self.model_link.socket),
            node_paths=(str(Path.home()), str(PROJ)),
            node_mounts=(BUNDLE_MOUNT, RELAY_MOUNT),
            variables=self._whitelist,
            conda_env=self._command_env.get("CONDA_DEFAULT_ENV", ""),
            limits=seen_inside(self._limits, self._cores.cpus),
        )
        checks = await run_self_check(
            self, expected, node=node, record=self.trial_paths.trial_dir / SELF_CHECK,
            python=PYTHON_INSIDE,
        )  # fmt: skip
        self.logger.info(f"Self-check passed: {'; '.join(f'{c.name}: {c.detail}' for c in checks)}")

    async def _check_agent_files_back(self) -> None:
        """Grading must not run with the AI-agent files still hidden, which is what happens without our verifier."""
        missing = await missing_from_repo(self, self.agent_files)
        if missing:
            raise RuntimeError(
                f"Grading is starting with AI-agent files still hidden in {AGENT_FILES}/ ({', '.join(missing)}): run "
                "harbor with --verifier backend.verifier:TrialVerifier, which puts them back first"
            )

    async def _wait_until_ready(self) -> None:
        assert self._start_proc is not None and self._start_proc.stdout is not None
        seen: list[str] = []
        async for raw in self._start_proc.stdout:
            line = raw.decode(errors="replace").rstrip()
            if line == READY:
                return
            seen.append(line)
        raise RuntimeError(f"The container {self._name} didn't start:\n" + "\n".join(seen[-40:]))

    async def _log_start_output(self) -> None:
        assert self._start_proc is not None and self._start_proc.stdout is not None
        async for raw in self._start_proc.stdout:
            self.logger.debug(f"[enroot start] {raw.decode(errors='replace').rstrip()}")

    async def _find_pid1(self, start_pid: int) -> int:
        """The node pid of the container's pid 1: the process below `enroot start` that is pid 1 in its own list."""
        for _ in range(50):
            for pid in [start_pid, *descendants(start_pid)]:
                nspid = _nspid(pid)
                if len(nspid) >= 2 and nspid[-1] == 1:
                    return pid
            await asyncio.sleep(0.1)
        raise RuntimeError(f"Could not find pid 1 of container {self._name}")

    # ------------------------------------------------------------------ commands

    async def _run_inside(self, argv: list[str], out: int) -> asyncio.subprocess.Process:
        """Start argv in the running container, its output going to the file descriptor out; the model link uses it."""
        return await asyncio.create_subprocess_exec(
            *self._inside(argv),
            stdin=asyncio.subprocess.DEVNULL, stdout=out, stderr=out, env=self._enroot_env(),
        )  # fmt: skip

    def _inside(self, argv: list[str]) -> list[str]:
        """The command that runs argv in the running container, with the trial's limits (backend/limits.py)."""
        enroot = ["enroot", "exec", str(self._running_pid())]
        assert self._limits is not None  # set before the container starts
        return start_with(self._limits, self._cores.cpus, enroot, argv)

    def _running_pid(self) -> int:
        """The container's pid 1, or an error if it isn't running."""
        if self._pid is None or not Path(f"/proc/{self._pid}").exists():
            raise RuntimeError(f"The container {self._name} is not running")
        return self._pid

    async def _run(self, argv: list[str], *, timeout: float | None) -> tuple[int, bytes, bytes]:
        """Run argv inside the container until it ends; its exit code, stdout and stderr.

        The output goes to files, not pipes: a process the command left running in the background may hold the output
        open, and a pipe would then never end. On a time-out or cancellation, the command and every process below it
        are killed; one that detached itself keeps running until the container stops, as with Harbor's Docker backend.
        """
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            proc = await asyncio.create_subprocess_exec(
                *self._inside(argv),
                stdin=asyncio.subprocess.DEVNULL, stdout=out, stderr=err, env=self._enroot_env(),
            )  # fmt: skip
            self._execs.add(proc.pid)
            try:
                await asyncio.wait_for(proc.wait(), timeout=timeout)
            except TimeoutError:
                kill_tree(proc.pid)
                await proc.wait()
                raise RuntimeError(f"Command timed out after {timeout} seconds") from None
            except BaseException:
                kill_tree(proc.pid)
                raise
            finally:
                self._execs.discard(proc.pid)
            out.seek(0)
            err.seek(0)
            return proc.returncode or 0, out.read(), err.read()

    @override
    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        """Run the command with `bash -c` (like Harbor's Docker backend), with the task's conda environment on.

        The environment starts empty, then gets the image's variables, the Dockerfile's ENV, conda's variables, the
        bundle (its bin/ first on PATH, OpenCode's offline flags) and the variables Harbor passes, in that order.
        Their values show up in the node's process list, so never pass a secret
        (none of ours are: context/decisions.md, "What a container can reach").
        """
        resolved = self._resolve_user(user)
        if resolved not in (None, "root", 0, "0"):
            raise ValueError(f"The Enroot backend runs everything as root, the only user in the container, not {resolved!r}")
        command_env = {**self._command_env, **(self._merge_env(env) or {})}
        workdir = cwd or self.task_env_config.workdir or self._workdir
        self.raise_if_cap_hit()
        try:
            rc, out, err = await self._run(bash_argv(command_env, command, cwd=workdir), timeout=timeout_sec)
        except Exception:
            self.raise_if_cap_hit()
            raise
        self.raise_if_cap_hit()  # whatever the command itself ended with, a limit ended the trial
        return ExecResult(
            stdout=out.decode(errors="replace") or None, stderr=err.decode(errors="replace") or None, return_code=rc
        )

    def raise_if_cap_hit(self) -> None:
        if self._watchdogs is not None:
            self._watchdogs.raise_if_cap_hit()

    async def stop_watchdogs(self) -> None:
        """From here on, no limit ends the trial any more: it has been graded, or the container stops."""
        if self._watchdogs is not None:
            await self._watchdogs.stop()

    async def memory_used(self) -> int:
        """The node RAM the trial takes now, files and processes; the job's guard asks (run/guard.py)."""
        if self._view is not None:
            return await self._view.everything_used()
        # Being unpacked or deleted: there are no processes, and nothing but its folders.
        folders = [f for f in (self._container_dir, self._bundle_copy.folder) if f.exists()]
        return await asyncio.to_thread(_size_of, folders) if folders else 0

    async def bundle_changes(self) -> list[str]:
        """What the trial has changed in its copy of the bundle, or about its mount, up to now; also in bundle.json. For
        the end of grading: first it kills every process that is still running in the container, but pid 1."""
        async with self._ending:
            await self._kill_inside()
        return await asyncio.to_thread(self._bundle_copy.check, self._mountinfo())

    def _mountinfo(self) -> bytes | None:
        """pid 1's mounts, or None if the container isn't running."""
        try:
            return Path(f"/proc/{self._pid}/mountinfo").read_bytes()
        except OSError:
            return None

    async def end_agent(self) -> None:
        """Step 8 of a trial (decisions.md, "One trial"): once the agent has stopped, nothing it started keeps running.

        Stops the forwarder for good (grading needs no model), then kills every process in the container but pid 1,
        which keeps the container up for grading, and pid 1's own `sleep 3600` (killing it would only make pid 1 start
        another), until none is left. Harbor copies the agent's logs out right after the agent ends, normally or at its
        time limit, and this runs first. So the copy of OpenCode's database is taken while nothing writes to it
        (step 11): opencode.db with its -wal and -shm files, where SQLite keeps the latest writes until it folds them
        into the main file. Runs once."""
        async with self._ending:
            if not self._agent_ended:
                await self._stop_agent()

    async def _end_trial(self) -> None:
        """A limit that ends the trial was hit (backend/watchdogs.py): nothing in the container keeps running, the hidden
        tests included if grading has begun. Harbor's command returns, and exec raises CapHitError. The copy of the
        agent's logs isn't cut short: this waits for it, and it for this (download_dir)."""
        async with self._ending:
            if self._agent_ended:
                await self._kill_inside()
            else:
                await self._stop_agent()

    async def _stop_agent(self) -> None:
        if self._pidns is None:
            return
        self._agent_ended = True
        await self.model_link.stop_forwarder()
        killed = await self._kill_inside()
        what = "; ".join(cmd[:120] for cmd in killed) if killed else "none was left"
        self.logger.info(f"Agent ended: forwarder stopped, processes killed in the container: {len(killed)} ({what})")

    async def _kill_inside(self) -> list[str]:
        """Kill every process in the container but pid 1 and its own sleep, until none is left; their command lines."""
        for pid in list(self._execs):  # a command Harbor still waits for
            kill_tree(pid)
        killed: dict[int, str] = {}
        for _ in range(END_AGENT_ROUNDS):
            left = [] if self._pidns is None else [p for p in in_container(self._pidns) if not self._init_or_zombie(p)]
            if not left:
                break
            for pid in left:
                killed.setdefault(pid, cmdline(pid))
                kill(pid)
            await asyncio.sleep(0.1)
        else:
            self.logger.error(f"Processes of container {self._name} are still running after being killed: {left}")
        return list(killed.values())

    def _init_or_zombie(self, pid: int) -> bool:
        """pid 1, its own idle sleep, or a process that has already ended."""
        return zombie(pid) or (self._view is not None and self._view.keeps_it_up(pid))

    # ------------------------------------------------------------------ copies

    def _transfer(
        self,
        argv: list[str],
        *,
        send: Callable[[IO[bytes]], None] | None = None,
        receive: Callable[[IO[bytes]], list[str]] | None = None,
    ) -> list[str]:
        """Run tar (argv) inside the container, with send() writing its stdin or receive() reading its stdout. Returns
        what receive() returns. Blocking: call it in a thread."""
        with tempfile.TemporaryFile() as errors:
            proc = subprocess.Popen(
                self._inside(argv),
                stdin=subprocess.PIPE if send else subprocess.DEVNULL,
                stdout=subprocess.PIPE if receive else subprocess.DEVNULL,
                stderr=errors, env=self._enroot_env(),
            )  # fmt: skip
            self._execs.add(proc.pid)
            refused: list[str] = []
            problem: Exception | None = None
            try:
                if send is not None and proc.stdin is not None:
                    with proc.stdin:
                        send(proc.stdin)
                if receive is not None and proc.stdout is not None:
                    with proc.stdout:
                        refused = receive(proc.stdout)
            except (BrokenPipeError, tarfile.TarError) as e:
                problem = e  # tar inside stopped early or sent nothing; its own message says why
            except BaseException:
                kill_tree(proc.pid)
                raise
            finally:
                rc = proc.wait()
                self._execs.discard(proc.pid)
            errors.seek(0)
            message = errors.read().decode(errors="replace").strip()
        # GNU tar exits 1 when a file changed while it was read (a running agent's logs); the copy is still whole.
        if problem is not None or rc not in ((0, 1) if receive else (0,)):
            raise RuntimeError(f"Copy {'out of' if receive else 'into'} the container failed ({rc}): {message or problem}")
        if message:
            self.logger.debug(f"tar while copying: {message}")
        return refused

    @override
    async def upload_dir(self, source_dir: Path | str, target_dir: str) -> None:
        if target_dir == str(EnvironmentPaths().tests_dir):  # Harbor's verifier copying the hidden tests in
            await self._check_agent_files_back()
        source = Path(source_dir)
        if not source.is_dir():
            raise FileNotFoundError(f"Source directory not found: {source}")
        argv = [*TRANSFER_ENV, "/bin/sh", "-c", UNTAR_INTO, "sh", target_dir]
        await asyncio.to_thread(self._transfer, argv, send=lambda stdin: pack(source, stdin))

    @override
    async def upload_file(self, source_path: Path | str, target_path: str) -> None:
        source = Path(source_path)
        if not source.is_file():
            raise FileNotFoundError(f"Source file not found: {source}")
        folder, name = posixpath.split(target_path)
        argv = [*TRANSFER_ENV, "/bin/sh", "-c", UNTAR_INTO, "sh", folder or "/"]
        await asyncio.to_thread(self._transfer, argv, send=lambda stdin: pack(source, stdin, name=name))

    @override
    async def download_dir(self, source_dir: str, target_dir: Path | str) -> None:
        if source_dir != str(EnvironmentPaths().agent_dir):
            return await self._download_dir(source_dir, target_dir)
        async with self._ending:  # a limit hit during the copy only ends the trial once the copy is whole
            if not self._agent_ended:  # Harbor copies the agent's logs out: the agent is done
                await self._stop_agent()
            await self._download_dir(source_dir, target_dir)

    async def _download_dir(self, source_dir: str, target_dir: Path | str) -> None:
        target = Path(target_dir)
        argv = [*TRANSFER_ENV, "tar", "-c", "-f", "-", "-C", source_dir, "."]
        refused = await asyncio.to_thread(self._transfer, argv, receive=lambda stdout: extract(stdout, target))
        if refused:
            self.logger.warning(f"Not copied out of {source_dir}: {'; '.join(refused)}")

    @override
    async def download_dir_filtered(
        self,
        *,
        source_dir: str,
        target_dir: Path | str,
        include: Sequence[str] | None = None,
        exclude: Sequence[str] | None = None,
        protect: Sequence[str] | None = None,
    ) -> None:
        """Harbor copies through this when a job filters the agent's logs: the agent ends first here too."""
        if source_dir == str(EnvironmentPaths().agent_dir):
            await self.end_agent()
        await super().download_dir_filtered(
            source_dir=source_dir, target_dir=target_dir, include=include, exclude=exclude, protect=protect
        )

    @override
    async def download_file(self, source_path: str, target_path: Path | str) -> None:
        folder, name = posixpath.split(source_path)
        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        argv = [*TRANSFER_ENV, "tar", "-c", "-f", "-", "-C", folder or "/", "--", name]
        with tempfile.TemporaryDirectory(prefix=".download-", dir=target.parent) as tmp:
            refused = await asyncio.to_thread(self._transfer, argv, receive=lambda stdout: extract(stdout, Path(tmp)))
            copied = Path(tmp) / name
            if copied.is_symlink() or not copied.is_file():
                raise RuntimeError(f"{source_path} is not a regular file in the container {'; '.join(refused)}")
            os.replace(copied, target)

    # ------------------------------------------------------------------ stop

    @override
    async def stop(self, delete: bool) -> None:
        await self.stop_watchdogs()
        await self.model_link.stop_forwarder()  # first, so it isn't started again while the container goes
        for pid in list(self._execs):
            kill_tree(pid)
        mountinfo = self._mountinfo()  # gone with pid 1
        if self._pid is not None:
            # Killing pid 1 from outside makes the kernel kill every other process in the container's process list.
            kill(self._pid)
        if self._start_proc is not None:
            try:
                await asyncio.wait_for(self._start_proc.wait(), timeout=STOP_TIMEOUT_SEC)
            except TimeoutError:
                kill_tree(self._start_proc.pid)
                await self._start_proc.wait()
        if self._start_output is not None:
            try:
                await asyncio.wait_for(self._start_output, timeout=10)
            except TimeoutError:
                pass  # the logging task was cancelled; nothing else depends on it
        left = await self._processes_left(self._pidns) if self._pidns is not None else []
        if left:
            self.logger.error(f"Processes of container {self._name} still running after its stop: {left}")
        self._pid = self._pidns = self._start_proc = self._start_output = self._view = None
        await self.model_link.stop()  # the relay, and its socket folder
        await asyncio.to_thread(self._end_bundle_copy, mountinfo)
        try:
            await self._save_archive(left)
        finally:
            self._cores.give_back()  # no process of the trial is left on them, the archive's included
        await self._remove_container(delete)

    async def _save_archive(self, left: list[int]) -> None:
        """In the pilot, save the stopped container in the trial folder (backend/archive.py), on the trial's cores. Not
        while any process of it is left: the host never reads the folder then. Nothing of it ends the stop."""
        if self._archive is None or not self._container_dir.exists():
            return
        if left:
            self.logger.warning(f"No archive of container {self._name}: processes of it were still running")
            return
        saved, said = await self._archive.save(pinned(self._cores.cpus) if self._cores.cpus else [])
        if saved:
            target = self.trial_paths.trial_dir / CONTAINER_ARCHIVE
            self.logger.info(f"Saved container {self._name} to {target}: {said}")
        else:
            self.logger.warning(f"No archive of container {self._name}: {said}")

    def drop_archive(self) -> None:
        """No archive of this container: the job needs its RAM back (run/guard.py). Stops one that is being written."""
        if self._archive is not None:
            self._archive.drop()

    async def _remove_container(self, delete: bool) -> None:
        if not self._container_dir.exists():
            return  # never unpacked, e.g. enroot create failed early
        if not delete:
            self.logger.info(f"Kept the stopped container {self._name} in {self._container_dir}")
            return
        _, out = await self._enroot("remove", "--force", self._name)
        if self._container_dir.exists():
            # Folders the agent made read-only, or closed to their owner, can stop a delete. No process of the
            # container is left, so nothing can change the folder while it goes; chmod -R and rmtree don't follow the
            # links inside.
            self.logger.debug(f"enroot remove left {self._container_dir}: {out}")
            await asyncio.to_thread(subprocess.run, ["chmod", "-R", "u+rwX", str(self._container_dir)], check=False)
            await asyncio.to_thread(shutil.rmtree, self._container_dir, ignore_errors=True)
        if self._container_dir.exists():
            self.logger.error(f"Could not delete {self._container_dir}")

    def _end_bundle_copy(self, mountinfo: bytes | None) -> None:
        """Check the trial's copy of the bundle a last time, now that nothing can change it any more, and delete it. The
        trials that aren't graded are only checked here, so a change goes on record (bundle.json) and into the log."""
        try:
            if changes := self._bundle_copy.check(mountinfo):
                self.logger.warning(str(BundleChangedError(changes)))
        except Exception as e:  # the container must go all the same
            self.logger.error(f"The trial's copy of the bundle couldn't be checked: {type(e).__name__}: {e}")
        self._bundle_copy.remove()
        if os.path.lexists(self._bundle_copy.folder):
            self.logger.error(f"Could not delete {self._bundle_copy.folder}")

    async def _processes_left(self, pidns: str) -> list[int]:
        """Processes still in the container's process list, after a few seconds of waiting for them to go."""
        for _ in range(50):
            left = in_container(pidns)
            if not left:
                return []
            await asyncio.sleep(0.2)
        for pid in left:
            kill(pid)
        return left


# ---------------------------------------------------------------------- processes on the node (Linux /proc)


def _nspid(pid: int) -> list[int]:
    """The process's pid in each nested process list, the node's first (/proc/<pid>/status, NSpid)."""
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("NSpid:"):
                return [int(x) for x in line.split()[1:]]
    except OSError:
        pass
    return []


def _size_of(folders: Sequence[Path]) -> int:
    """The space the folders' files take; what can't be looked into, or has just gone, doesn't count."""
    command = ["du", "-s", "-x", "-B1", "--", *map(str, folders)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    return sum(int(line.split()[0]) for line in done.stdout.splitlines())


def _shares_namespace(pid: int | None, kind: str) -> bool | None:
    """Whether the process shares the node's namespace of that kind: "net" its network, "pid" its process list. The
    node's is this process's own, since the backend runs on the node itself (/proc/<pid>/ns/<kind>). None if that
    can't be read, because the process is gone, say; the self-check then fails."""
    if pid is None:
        return None
    try:
        return os.readlink(f"/proc/{pid}/ns/{kind}") == os.readlink(f"/proc/self/ns/{kind}")
    except OSError:
        return None
