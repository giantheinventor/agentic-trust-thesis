"""The study's CPU job: runs a set of tasks in a set of variants, one Harbor trial each, with everything that holds
across trials (decisions.md, "Scheduling", "Two Slurm jobs", "Limits", "Stop reasons and retries"; ticket 21).

    python -m run.study NAME --role pilot --at-once 6 --agent-timeout-multiplier 3 [--variants b p0 …] [--first N]

run-study.sh starts it as the job's main process (run/README.md has the commands). Everything goes to
<project share>/jobs/NAME/ (run/ledger.py). The same command in a later CPU job goes on where the last one ended: trials
with a result aren't run again, and a trial that ran when the last job ended counts as interrupted.

The pieces: run/queue.py decides which trial starts next, run/gate.py whether it may start now, run/attempt.py runs it,
run/stop_reason.py says how it ended, run/ledger.py keeps it, and run/guard.py watches the job's memory meanwhile.
"""

import argparse
import asyncio
import csv
import json
import os
import signal
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

# Harbor imports this, and with it 2,700 modules, when it first reads a model's name: while the first trial is made. From
# the project share that held the whole program up for 25 s (job 3487679). So it's imported here, before anything runs.
import harbor.llms.litellm_config  # noqa: F401
from harbor.models.task.task import Task
from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig, VerifierConfig
from harbor.trial.hooks import TrialEvent, TrialHookEvent
from harbor.trial.trial import Trial

from backend.cores import job_cores
from backend.bundle_copy import BUNDLE_MOUNT, BundleNotAsBuiltError, job_copies, make_job_copy
from backend.enroot import KEY_FILE, PROJ, EnrootEnvironment
from backend.relay import read_key
from backend.servers import slurm_job_runs
from bundle.variant_configs import VARIANTS
from run.attempt import Attempts, HarborTrial
from run.gate import Gate
from run.guard import GIB, JobGuard, Node
from run.ledger import Ledger
from run.node import JobNode
from run.queue import Place, Queue, places
from run.stop_reason import INFRASTRUCTURE, Stop, first_line
from run.window import Window, longest_trial

SEED = "agentic-trust-2026-11-20"  # the task list's own (tasks/select_tasks.py): here it shuffles each task's variants
MODEL = "glm/nvidia/GLM-5.3-Flash-NVFP4"  # the frontier model; the subagents run on Qwen
OPENCODE = {"version": "1.19.5", "skip_install": True}  # from the bundle (decisions.md, "Agents and tools")
TASK_LIST = Path(__file__).resolve().parent.parent / "tasks/task-list.tsv"
DATASET = PROJ / "tasks/swe-rebench-leaderboard"
ASK_EVERY_SEC: float = 30  # how often a held queue asks again
JOB_ENDED = Stop(INFRASTRUCTURE, "the CPU job ended")
SIGNALS = {signal.SIGUSR1: "Slurm ends this job in 10 minutes (USR1)",
           signal.SIGTERM: "this job is being ended (TERM)"}  # fmt: skip
# Harbor's OpenCode adapter would add these to the agent's commands (ticket 22); run-study.sh unsets them.
FORBIDDEN_VARIABLES = ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE")


@dataclass
class Settings:
    """What a study folder's trials have in common: it never changes between the CPU jobs that run them."""

    tasks: list[str]  # in their order
    variants: list[str]
    model: str
    multiplier: float  # of the tasks' own agent time limit (task.toml)
    tasks_dir: str
    archive: bool = False  # every container is saved in its trial folder before it is deleted, as in the pilot


def pick_tasks(role: str, first: int | None) -> list[str]:
    """The tasks of that role, in the task list's seeded order; the first of them, if given."""
    with TASK_LIST.open(newline="") as f:
        tasks = [row["task"] for row in csv.DictReader(f, delimiter="\t") if row["role"] == role]
    return tasks[:first]


def settings_for(role: str, *, first: int | None, variants: list[str], model: str, multiplier: float) -> Settings:
    """The settings of a study of the pilot's tasks or the main tasks (tasks/task-list.tsv). The pilot saves every
    container before it is deleted (decisions.md, "One trial", step 12; backend/archive.py)."""
    return Settings(pick_tasks(role, first), variants, model, multiplier, str(DATASET), archive=role == "pilot")


def settle_settings(out: Path, settings: Settings) -> None:
    """Keep the settings in the study's folder; exits if it was started with other ones."""
    file = out / "study.json"
    if not file.is_file():
        out.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(asdict(settings), indent=1) + "\n")
    elif (kept := json.loads(file.read_text())) != asdict(settings):
        differ = [name for name, value in asdict(settings).items() if kept.get(name) != value]
        sys.exit(f"{out} was started with other settings ({', '.join(differ)}): use another name, or the same settings")


def trial_config(place: Place, trials: Path, settings: Settings, backend: dict[str, str]) -> TrialConfig:
    """The Harbor trial of that place, as `harbor run` would set it up. backend: the Enroot backend's settings."""
    tasks_dir = Path(settings.tasks_dir)
    return TrialConfig(
        task=TaskConfig(path=tasks_dir / place.task, source=tasks_dir.name),
        trial_name=place.name,
        trials_dir=trials,
        agent_timeout_multiplier=settings.multiplier,
        agent=AgentConfig(
            name="opencode",
            model_name=settings.model,
            kwargs=dict(OPENCODE),
            env={"OPENCODE_CONFIG": f"{BUNDLE_MOUNT}/variants/{place.variant}.json"},
        ),
        environment=EnvironmentConfig(
            import_path="backend.enroot:EnrootEnvironment",
            kwargs={**backend, **({"archive": True} if settings.archive else {})},
        ),
        verifier=VerifierConfig(import_path="backend.verifier:TrialVerifier"),
    )


class StudyTrial:
    """A Harbor trial in the study's backend, as run/attempt.py runs it."""

    def __init__(self, trial: Trial):
        self._trial = trial
        environment = trial.agent_environment
        declared = environment.task_env_config  # the task's, with any override applied
        self.declared_bytes = ((declared.memory_mb or 0) + (declared.storage_mb or 0)) * 1024**2
        # Harbor stops a container in a task of its own, and doesn't wait for it when it is cancelled meanwhile
        # (trial.py, _stop_agent_environment). So the study keeps each such task, and waits.
        self._stops: list[asyncio.Task[None]] = []
        stop = environment.stop

        async def kept(delete: bool) -> None:
            self._stops.append(asyncio.create_task(stop(delete)))
            await asyncio.shield(self._stops[-1])

        setattr(environment, "stop", kept)

    async def run(self) -> None:
        try:
            await self._trial.run()
        finally:
            if self._stops:
                await asyncio.wait(self._stops)

    def on_up(self, call: Callable[[], None]) -> None:
        async def agent_starts(event: TrialHookEvent) -> None:
            call()

        self._trial.add_hook(TrialEvent.AGENT_START, agent_starts)

    async def memory_used(self) -> int:
        environment = self._trial.agent_environment
        return await environment.memory_used() if isinstance(environment, EnrootEnvironment) else 0

    def drop_archive(self) -> None:
        environment = self._trial.agent_environment
        if isinstance(environment, EnrootEnvironment):
            environment.drop_archive()


def bundle_problem() -> str | None:
    """What is wrong with the bundle on the share; None if it's as built. Makes the job's copy of it, if there is none
    yet, so it's only read whole before the first trial, and after the bundle was built anew."""
    try:
        make_job_copy(PROJ / "bundle", job_copies())
    except (BundleNotAsBuiltError, OSError) as e:
        return first_line(f"{type(e).__name__}: {e}")
    return None


async def run_study(
    settings: Settings,
    out: Path,
    *,
    at_once: int,
    backend: dict[str, str],
    address_dir: Path,
    key: str,
    report: Callable[[str], None],
    node: Node | None = None,
    window: Window | None = None,
    configure: Callable[[TrialConfig, Place], TrialConfig] = lambda config, place: config,
    bundle_problem: Callable[[], str | None] = bundle_problem,
) -> Queue:
    """Run every trial that has no counting attempt yet. node, window: this Slurm job's own, unless given. configure:
    changes a trial's setup, for each attempt anew (the checks do)."""
    queue_places = places(settings.tasks, settings.variants, SEED)
    ledger = Ledger(out, queue_places)
    swept = ledger.sweep()
    if swept:
        report(f"still running when the last CPU job ended, now interrupted: {', '.join(swept)}")

    async def make(place: Place, folder: Path) -> HarborTrial:
        config = configure(trial_config(place, folder.parent, settings, backend), place)
        return StudyTrial(await Trial.create(config))

    attempts = Attempts(make, ledger, report=report)
    job = os.environ.get("SLURM_JOB_ID")
    node = node or JobNode()
    report(f"job memory: {node.limit / GIB:.0f} GiB, {node.used() / GIB:.1f} GiB used, "
           f"{node.shm_free() / GIB:.1f} GiB free in /dev/shm")  # fmt: skip
    guard = JobGuard(node, lambda: list(attempts.running), starting=lambda: attempts.starting,
                     record=out / f"guard-{job or 'laptop'}.json", report=report)  # fmt: skip
    tasks = {task: Task(Path(settings.tasks_dir) / task) for task in settings.tasks}
    gate = Gate(address_dir=address_dir, key=key, guard=guard, window=window or Window(own_job=job),
                longest={name: longest_trial(task, settings.multiplier) for name, task in tasks.items()},
                bundle_problem=bundle_problem)  # fmt: skip
    queue = Queue(queue_places, attempts.run, at_once=at_once, every_sec=ASK_EVERY_SEC,
                  why_not_start=gate.why_not_start, earlier=ledger.earlier(), report=report)  # fmt: skip

    def job_ends(why: str) -> None:
        queue.start_no_more(why)
        attempts.stop_all(JOB_ENDED)

    loop = asyncio.get_running_loop()
    for number, why in SIGNALS.items():
        loop.add_signal_handler(number, job_ends, why)
    watching = asyncio.create_task(guard.watch())
    try:
        await queue.run()
    finally:
        watching.cancel()
        for line in ledger.summary():
            report(line)
    return queue


def claim(out: Path) -> None:
    """Make this job the one that runs the study's folder; exits if another job still does."""
    job, file = os.environ.get("SLURM_JOB_ID", ""), out / "running-job"
    other = file.read_text().strip() if file.is_file() else ""
    if other and other != job and slurm_job_runs(other) is not False:
        sys.exit(f"job {other} still runs {out}: two jobs would run the same trials")
    file.write_text(job + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("name", help="the study folder's name below the project share's jobs/")
    parser.add_argument("--role", choices=["pilot", "main"], required=True, help="the tasks, from tasks/task-list.tsv")
    parser.add_argument("--first", type=int, help="only the first N of them, in the list's order")
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=list(VARIANTS))
    parser.add_argument("--at-once", type=int, required=True, help="how many trials run at once")
    parser.add_argument("--agent-timeout-multiplier", type=float, default=1.0, help="of the tasks' 3000 s")
    parser.add_argument("--model", default=MODEL)
    args = parser.parse_args()

    def report(line: str) -> None:
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}", flush=True)

    if set_here := [v for v in FORBIDDEN_VARIABLES if v in os.environ]:
        sys.exit(f"{', '.join(set_here)} set: Harbor would pass them to the agent (run-study.sh unsets them)")
    EnrootEnvironment.preflight()
    free = job_cores().count
    if free < args.at_once:
        sys.exit(f"{args.at_once} trials at once need as many free cores, and this job has {free}: sbatch -c "
                 f"{2 * args.at_once + 2} (2 CPUs per trial, plus 2)")  # fmt: skip
    out = PROJ / "jobs" / args.name
    settings = settings_for(args.role, first=args.first, variants=args.variants, model=args.model,
                            multiplier=args.agent_timeout_multiplier)  # fmt: skip
    settle_settings(out, settings)
    claim(out)
    report(f"{len(settings.tasks)} tasks x {len(settings.variants)} variants, {args.at_once} at once; output: {out}")
    queue = asyncio.run(run_study(settings, out, at_once=args.at_once, backend={}, address_dir=PROJ / "serve",
                                  key=read_key(KEY_FILE), report=report))  # fmt: skip
    if queue.unrunnable:
        report(f"unrunnable: {', '.join(queue.unrunnable)}")
    report(queue.state())
    sys.exit(0 if queue.done else 1)


if __name__ == "__main__":
    main()
