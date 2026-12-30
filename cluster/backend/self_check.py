"""The self-check at the start of every trial (decisions.md, "One trial", step 6, and "Proof of isolation"; ticket 22).

Once the backend has started the container, and before the agent runs, a small script inside reports what it sees
(GATHER), run as a command of the agent's would be, by the bundle's own Python. The backend adds what the node sees,
and judge() holds both against what a sealed trial looks like (CHECKS). The facts and the verdicts go to
self-check.json in the trial folder. If any check fails, run_self_check raises SelfCheckFailedError: the trial is an
infrastructure failure (decisions.md, "Stop reasons and retries"), which ticket 21 retries.
"""

import json
import shlex
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from harbor.environments.base import ExecResult

# The checks, in order, and what each one confirms.
CHECKS = {
    "network": "the only network interface that's up is the container's own loopback",
    "mounts": "nothing from the node is mounted but the bundle and the relay's folder, both read-only",
    "home": "the node's home folder and the project share aren't there",
    "processes": "pid 1 is the container's own, and no process of the node shows",
    "environment": "a command's variables are only the whitelist, and none names the node's home or the project share",
    "forwarder": "a request to the forwarder gets the relay's own answer",
    "conda": "the task's conda environment is on: its Python comes first",
    "limits": "a command has the process and file-size caps, the trial's CPUs only, and the 'kill me first' score",
}
TIMEOUT_SEC = 120  # for the whole script; its request to the forwarder and its python run have their own, shorter ones


class Container(Protocol):
    """The one part of a Harbor environment the self-check uses: a command inside (the Enroot backend, or the laptop
    tests' stand-ins)."""

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult: ...


class SelfCheckFailedError(Exception):
    """The self-check at the start of the trial failed, or couldn't run. The trial is an infrastructure failure
    (decisions.md, "Stop reasons and retries"); Harbor records the exception's name in the trial's result.json, which is
    how the study knows to retry it (run/stop_reason.py)."""


# The container's own mounts, which our Enroot config makes (enroot/; the sealed-start test listed them), with their
# type: its folder in node RAM as / and Enroot's lock file (of any type: where they are depends on ram_dir), its own
# /proc and /sys, the minimal /dev of hooks.d/10-devices.sh with the basic devices from the node, a fresh /dev/pts, and
# a private /dev/shm of 64 MB (SHM_SIZE). The type tells our /dev (tmpfs) from the node's (devtmpfs), and the size our
# /dev/shm from the node's, which holds every trial's container. Any other mount fails the check: Enroot's site
# defaults, for instance, mount the home at /root and add /tmp, /var/run and Slurm's files (context/cluster.md, "Enroot
# isolation check").
CONTAINER_MOUNTS: dict[str, str | None] = {
    "/": None, "/.lock": None, "/proc": "proc", "/sys": "sysfs", "/dev": "tmpfs", "/dev/pts": "devpts",
    "/dev/shm": "tmpfs", "/dev/mqueue": "mqueue",
    **dict.fromkeys(["/dev/zero", "/dev/null", "/dev/full", "/dev/urandom", "/dev/random", "/dev/tty"], "devtmpfs"),
}  # fmt: skip
SHM_SIZE = "size=65536k"  # how the kernel lists hooks.d/10-devices.sh's size=64m among /dev/shm's options

# The whitelist's fixed part (decisions.md, "One trial", step 4): the variables the task images set themselves, as every
# kept task's pid 1 has them (HOME also comes from enroot/system/environ.d), and those bash sets for itself, which every
# command's own bash sets again. The rest of the whitelist is what the backend set at start: what `conda activate` set
# inside the image, the Dockerfile's _JAVA_OPTIONS and the bundle's offline flags (whitelist()). A variable that reaches
# pid 1 from anywhere else, such as the node through Enroot's site config, fails the check.
IMAGE_VARIABLES = frozenset({"PATH", "HOME", "LANG", "LC_ALL", "JAVA_HOME", "CONDA_DEFAULT_ENV"})
SHELL_VARS = frozenset({"PWD", "OLDPWD", "SHLVL", "_"})

# The forwarder check's request. It goes through the forwarder and the socket file to the relay, which refuses it with
# its own answer, as it refuses every path but the two servers' chat and model-list paths (backend/relay.py). So it
# shows the whole link up to the relay without reaching a model server, and the relay's record has it as a refusal.
PROBE = "/at-self-check"
RELAY_REFUSAL = 403

# The script inside: prints one line of JSON with what it sees. Standard library only, for the bundle's Python (-I -S
# -B). Its one argument is JSON: the forwarder's port, the probe's path, and the node's paths to look for. A fact it
# can't read comes out as null, with the reason under "errors"; judge() then fails its check. Variables are reported by
# name only, so no value reaches the trial folder.
GATHER = r"""
import http.client, json, os, re, resource, shutil, subprocess, sys

args = json.loads(sys.argv[1])
facts = {"pid": os.getpid()}


def environment():
    # The variables this command was started with (/proc/self/environ), not os.environ: Python itself adds LC_CTYPE to
    # that when the locale is plain C and LC_ALL isn't set (PEP 538). Without /proc (the laptop tests), os.environ.
    try:
        with open("/proc/self/environ", "rb") as f:
            entries = f.read().split(b"\0")
    except OSError:
        return dict(os.environ)
    pairs = (e.decode(errors="replace").partition("=") for e in entries if b"=" in e)
    return {k: v for k, _, v in pairs}


env = environment()


def fact(name, read):
    try:
        facts[name] = read()
    except Exception as e:
        facts[name] = None
        facts.setdefault("errors", {})[name] = f"{type(e).__name__}: {e}"[:300]


def interfaces():
    # Each interface in /proc/net/dev, and whether it is up (IFF_UP, bit 0 of its flags in /sys).
    with open("/proc/net/dev") as f:
        names = [line.split(":")[0].strip() for line in f.read().splitlines()[2:]]
    found = {}
    for name in names:
        with open(f"/sys/class/net/{name}/flags") as f:
            found[name] = bool(int(f.read().strip(), 16) & 1)
    return found


def mounts():
    # /proc/self/mountinfo: the mount point is the 5th field, its own options the 6th; after the "-", the type, the
    # source and the file system's options.
    found = []
    with open("/proc/self/mountinfo") as f:
        for line in f.read().splitlines():
            fields = line.split(" ")
            point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4])  # "\040" is a space
            rest = fields[fields.index("-") + 1:]
            found.append([point, rest[0], fields[5], rest[2] if len(rest) > 2 else ""])
    return found


def processes():
    found = {}
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    found[pid] = f.read().replace(b"\0", b" ").decode(errors="replace").strip()
            except OSError:
                pass  # ended meanwhile
    return found


def forwarder():
    connection = http.client.HTTPConnection("127.0.0.1", args["port"], timeout=20)
    try:
        connection.request("GET", args["probe"])
        answer = connection.getresponse()
        body = answer.read(65536)
    except (OSError, http.client.HTTPException) as e:
        return {"error": f"{type(e).__name__}: {e}"[:300]}
    finally:
        connection.close()
    try:
        kind = json.loads(body)["error"]["type"]
    except (ValueError, KeyError, TypeError):
        kind = None
    return {"status": answer.status, "type": kind}


def conda():
    # The prefixes with links resolved, so that a link in the path doesn't make them differ.
    prefix = env.get("CONDA_PREFIX")
    found = {"CONDA_PREFIX": prefix, "CONDA_DEFAULT_ENV": env.get("CONDA_DEFAULT_ENV"),
             "resolved": os.path.realpath(prefix) if prefix else None, "python": shutil.which("python")}
    if found["python"] is None:
        return {**found, "error": "no python on PATH"}
    run = subprocess.run([found["python"], "-c", "import os, sys; print(os.path.realpath(sys.prefix))"],
                         capture_output=True, text=True, timeout=30)
    if run.returncode != 0:
        return {**found, "error": f"python failed: {run.stderr.strip()[-300:]}"}
    return {**found, "prefix": run.stdout.strip()}


def limits():
    # This command's own: its caps as [soft, hard] (only root on the node could raise the hard one), its CPUs, its score.
    with open("/proc/self/oom_score_adj") as f:
        score = int(f.read())
    return {"processes": list(resource.getrlimit(resource.RLIMIT_NPROC)),
            "file_bytes": list(resource.getrlimit(resource.RLIMIT_FSIZE)),
            "cpus": sorted(os.sched_getaffinity(0)), "oom_score_adj": score}


fact("interfaces", interfaces)
fact("mounts", mounts)
fact("processes", processes)
fact("node_paths_present", lambda: [p for p in args["node_paths"] if os.path.lexists(p)])
fact("variables", lambda: sorted(env))
fact("variables_naming_node_paths", lambda: sorted(k for k, v in env.items() if any(p in v for p in args["node_paths"])))
fact("forwarder", forwarder)
fact("conda", conda)
fact("limits", limits)
print(json.dumps(facts))
"""


@dataclass(frozen=True)
class Expected:
    """What the facts are held against."""

    forwarder_port: int  # where the forwarder listens in the container
    init_marker: str  # text in pid 1's command line: the backend's own pid 1 (enroot.INIT)
    relay_socket: str  # the trial's relay socket file on the node: inside, it shows in a command line only if the
    # node's processes do, since the relay runs there
    node_paths: tuple[str, ...]  # folders of the node that mustn't be there inside: the home folder, the project share
    node_mounts: tuple[str, ...]  # the only mounts from the node, both read-only: the bundle, the relay's folder
    variables: frozenset[str]  # the names a command's environment may have (the whitelist)
    conda_env: str  # the conda environment the backend switched on at start
    limits: dict[str, object]  # a command's caps ([soft, hard]), CPUs and score (backend/limits.py, seen_inside)


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


def whitelist(conda: Iterable[str], added: Iterable[str]) -> frozenset[str]:
    """The names a command's environment may have: the fixed ones, the variables `conda activate` set at start, and
    those the backend added itself."""
    return IMAGE_VARIABLES | SHELL_VARS | frozenset(conda) | frozenset(added)


def judge(facts: dict, expected: Expected) -> list[Check]:
    """One Check per entry of CHECKS, in that order. A fact that is missing, because the script inside broke off, fails
    its check."""
    node = facts.get("node") or {}
    verdicts = {
        "network": _network(facts, node),
        "mounts": _mounts(facts, expected),
        "home": _home(facts, expected),
        "processes": _processes(facts, node, expected),
        "environment": _environment(facts, expected),
        "forwarder": _forwarder(facts),
        "conda": _conda(facts, expected),
        "limits": _limits(facts, expected),
    }
    return [Check(name, *verdicts[name]) for name in CHECKS]


def _network(facts: dict, node: dict) -> tuple[bool, str]:
    """Only loopback may be up. A new network namespace can also have tunnel devices (sit0, tunl0, ip6tnl0), down,
    when the node has the kernel's tunnel modules loaded; down, they carry nothing."""
    interfaces, shared = facts.get("interfaces"), node.get("network_shared")
    where = {True: "the node's", False: "its own"}.get(shared, "not reported")
    if not isinstance(interfaces, dict):
        return False, f"interfaces not reported; network namespace: {where}"
    up = sorted(name for name, is_up in interfaces.items() if is_up is not False)
    down = sorted(name for name, is_up in interfaces.items() if is_up is False)
    ok = up == ["lo"] and shared is False
    return ok, f"up: {', '.join(up) or 'none'}; down: {', '.join(down) or 'none'}; network namespace: {where}"


def _mounts(facts: dict, expected: Expected) -> tuple[bool, str]:
    mounts = facts.get("mounts")
    if not isinstance(mounts, list):
        return False, "mounts not reported"
    kinds = {point: kind for point, kind, _, _ in mounts}
    options = {point: set(opts.split(",")) for point, _, opts, _ in mounts}
    other = [point for point in kinds if point not in CONTAINER_MOUNTS and point not in expected.node_mounts]
    retyped = [f"{point} ({kind})" for point, kind in kinds.items()
               if CONTAINER_MOUNTS.get(point) not in (None, kind)]  # fmt: skip
    shm = [f"/dev/shm ({fs})" for point, _, _, fs in mounts if point == "/dev/shm" and SHM_SIZE not in fs.split(",")]
    missing = [point for point in expected.node_mounts if point not in options]
    writable = [point for point in expected.node_mounts if point in options and "ro" not in options[point]]
    problems = [f"{what}: {', '.join(points)}" for what, points in
                [("other mounts", other), ("not the container's own", retyped + shm), ("missing", missing),
                 ("not read-only", writable)] if points]  # fmt: skip
    from_node = ", ".join(expected.node_mounts)
    return not problems, "; ".join(problems) or f"{len(mounts)} mounts; from the node only {from_node}, read-only"


def _home(facts: dict, expected: Expected) -> tuple[bool, str]:
    present = facts.get("node_paths_present")
    if not isinstance(present, list):
        return False, "not reported"
    if present:
        return False, f"there inside: {', '.join(present)}"
    return True, f"not there: {', '.join(expected.node_paths)}"


def _processes(facts: dict, node: dict, expected: Expected) -> tuple[bool, str]:
    processes = facts.get("processes")
    if not isinstance(processes, dict):
        return False, "processes not reported"
    problems = []
    if expected.init_marker not in processes.get("1", ""):
        problems.append(f"pid 1 isn't the container's own: {processes.get('1', 'none')[:100]}")
    if relay := [pid for pid, cmdline in processes.items() if expected.relay_socket in cmdline]:
        problems.append(f"the trial's relay, a process on the node, shows as pid {', '.join(relay)}")
    shared = node.get("processes_shared")
    if shared is not False:
        problems.append("the process list is the node's" if shared else "the node's view not reported")
    return not problems, "; ".join(problems) or f"{len(processes)} processes, pid 1 the container's own"


def _environment(facts: dict, expected: Expected) -> tuple[bool, str]:
    names, naming = facts.get("variables"), facts.get("variables_naming_node_paths")
    if not isinstance(names, list) or not isinstance(naming, list):
        return False, "variables not reported"
    problems = []
    if extra := sorted(set(names) - expected.variables):
        problems.append(f"not on the whitelist: {', '.join(extra)}")
    if naming:
        problems.append(f"naming the node's home or the project share: {', '.join(sorted(naming))}")
    return not problems, "; ".join(problems) or f"{len(names)} variables, all on the whitelist"


def _forwarder(facts: dict) -> tuple[bool, str]:
    answer = facts.get("forwarder")
    if not isinstance(answer, dict):
        return False, "not reported"
    if "error" in answer:
        return False, f"GET {PROBE}: no answer: {answer['error']}"
    ok = answer.get("status") == RELAY_REFUSAL and answer.get("type") == "relay"
    got = f"status {answer.get('status')}, from {'the relay' if answer.get('type') == 'relay' else 'something else'}"
    return ok, f"GET {PROBE}: {got}" + (" (the relay refuses every path but the models')" if ok else "")


def _conda(facts: dict, expected: Expected) -> tuple[bool, str]:
    conda = facts.get("conda")
    if not isinstance(conda, dict):
        return False, "not reported"
    env, prefix = conda.get("CONDA_DEFAULT_ENV"), conda.get("CONDA_PREFIX")
    ok = (
        "error" not in conda
        and env == expected.conda_env
        and isinstance(prefix, str)
        and prefix.endswith(f"/envs/{env}")
        and isinstance(conda.get("resolved"), str)
        and conda.get("prefix") == conda["resolved"]
    )
    found = (f"CONDA_DEFAULT_ENV={env}, CONDA_PREFIX={prefix}; python on PATH: {conda.get('python')}, its prefix "
             f"{conda.get('prefix')}") + (f"; {conda['error']}" if "error" in conda else "")  # fmt: skip
    return ok, found if ok else f"not {expected.conda_env}: {found}"


def _limits(facts: dict, expected: Expected) -> tuple[bool, str]:
    limits = facts.get("limits")
    if not isinstance(limits, dict):
        return False, "not reported"
    wrong = [f"{name} {limits.get(name)}, not {value}" for name, value in expected.limits.items()
             if limits.get(name) != value]  # fmt: skip
    return not wrong, "; ".join(wrong) or ", ".join(f"{name} {value}" for name, value in expected.limits.items())


async def run_self_check(
    container: Container, expected: Expected, *, node: dict, record: Path, python: list[str]
) -> list[Check]:
    """Run GATHER inside the container with python (the bundle's, with its flags), add what the node sees (node:
    network_shared, processes_shared), judge, and write the facts and verdicts to record. Raises SelfCheckFailedError
    if a check failed, or if the script didn't report, which fails every check."""
    arguments = {"port": expected.forwarder_port, "probe": PROBE, "node_paths": list(expected.node_paths)}
    t0 = time.monotonic()
    try:
        result = await container.exec(f"exec {shlex.join([*python, '-c', GATHER, json.dumps(arguments)])}",
                                      timeout_sec=TIMEOUT_SEC)  # fmt: skip
    except RuntimeError as e:  # the backend's exec: the script timed out and was killed, or the container is gone
        result = ExecResult(stdout=None, stderr=f"{type(e).__name__}: {e}", return_code=-1)
    lines = (result.stdout or "").strip().splitlines()
    try:
        facts = json.loads(lines[-1]) if lines else None
    except ValueError:
        facts = None
    if not isinstance(facts, dict):  # the script broke off, or printed something else: every check fails
        facts = {"script": {"exit_code": result.return_code, "output": (result.stdout or "")[-1000:],
                            "stderr": (result.stderr or "")[-2000:]}}  # fmt: skip
    facts["node"] = node
    checks = judge(facts, expected)
    passed = all(c.ok for c in checks)
    record.parent.mkdir(parents=True, exist_ok=True)
    seconds = round(time.monotonic() - t0, 2)
    result_json = {"passed": passed, "seconds": seconds, "checks": [asdict(c) for c in checks], "facts": facts}
    record.write_text(json.dumps(result_json, indent=1) + "\n")
    if not passed:
        failed = "; ".join(f"{c.name}: {c.detail}" for c in checks if not c.ok)
        script = facts.get("script")
        raise SelfCheckFailedError(f"The self-check failed: {failed}"
                                   + (f" (the script inside reported nothing: {script})" if script else ""))  # fmt: skip
    return checks
