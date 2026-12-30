"""The self-check at the start of every trial (backend/self_check.py; decisions.md, "Proof of isolation"; ticket 22).

Inside the container, a small script reports what it sees; the backend holds that against what a sealed trial looks
like. The facts below are a sealed container's, as the sealed-start test and the backend's cluster checks saw them.
"""

import asyncio
import copy
import dataclasses
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from harbor.environments.base import ExecResult

from backend.self_check import CHECKS, PROBE, Check, Expected, SelfCheckFailedError, judge, run_self_check, whitelist
from backend.tests.laptop_container import LaptopContainer
from backend.tests.model_fakes import started_link

INIT = "/bin/bash -c echo AT-CONTAINER-READY; exec > /dev/null 2>&1 < /dev/null; while :; do sleep 3600 & wait $!; done"
RELAY_SOCKET = "/dev/shm/agentic-trust-3460001/links/0123456789ab/relay.sock"
NODE_HOME = "/home/someone"
PROJECT_SHARE = "/sc/projects/sci-group/swe-bench/agentic-trust"

EXPECTED = Expected(
    forwarder_port=18900,
    init_marker="AT-CONTAINER-READY",
    relay_socket=RELAY_SOCKET,
    node_paths=(NODE_HOME, PROJECT_SHARE),
    node_mounts=("/opt/bundle", "/run/at-relay"),
    variables=frozenset({
        "PATH", "HOME", "LANG", "LC_ALL", "JAVA_HOME", "CONDA_DEFAULT_ENV",  # the image's
        "PWD", "OLDPWD", "SHLVL", "_",  # bash's own
        "CONDA_EXE", "CONDA_PREFIX", "CONDA_PREFIX_1", "CONDA_PROMPT_MODIFIER", "CONDA_PYTHON_EXE", "CONDA_SHLVL",
        "_CE_CONDA", "_CE_M",  # conda's
        "_JAVA_OPTIONS", "OPENCODE_DISABLE_MODELS_FETCH", "OPENCODE_DISABLE_LSP_DOWNLOAD",
        "OPENCODE_DISABLE_AUTOUPDATE", "npm_config_offline",  # the Dockerfile's and the bundle's
    }),
    conda_env="testbed",
    limits={"processes": [4096, 4096], "file_bytes": [5368709120, 5368709120], "cpus": [3, 67], "oom_score_adj": 1000},
)  # fmt: skip

SEALED: dict[str, Any] = {
    "pid": 41,
    "interfaces": {"lo": True},  # each network interface, and whether it is up
    "mounts": [  # mount point, type, the mount's own options, the file system's options
        ["/", "tmpfs", "rw,nosuid,nodev", "rw,size=263891228k,inode64"],
        ["/proc", "proc", "rw,nosuid,nodev,noexec,relatime", "rw"],
        ["/sys", "sysfs", "ro,nosuid,nodev,noexec,relatime", "ro"],
        ["/dev", "tmpfs", "rw,nosuid,noexec", "rw,mode=755,inode64"],
        ["/dev/zero", "devtmpfs", "rw,nosuid,noexec", "rw,size=131858436k,nr_inodes=32964609,mode=755,inode64"],
        ["/dev/null", "devtmpfs", "rw,nosuid,noexec", "rw,size=131858436k,nr_inodes=32964609,mode=755,inode64"],
        ["/dev/full", "devtmpfs", "rw,nosuid,noexec", "rw,size=131858436k,nr_inodes=32964609,mode=755,inode64"],
        ["/dev/urandom", "devtmpfs", "rw,nosuid,noexec", "rw,size=131858436k,nr_inodes=32964609,mode=755,inode64"],
        ["/dev/random", "devtmpfs", "rw,nosuid,noexec", "rw,size=131858436k,nr_inodes=32964609,mode=755,inode64"],
        ["/dev/pts", "devpts", "rw,nosuid,noexec,relatime", "rw,mode=620,ptmxmode=666"],
        ["/dev/tty", "devtmpfs", "rw,nosuid,noexec", "rw,size=131858436k,nr_inodes=32964609,mode=755,inode64"],
        ["/dev/shm", "tmpfs", "rw,nosuid,nodev,noexec", "rw,size=65536k,inode64"],
        ["/dev/mqueue", "mqueue", "rw,nosuid,nodev,noexec", "rw"],
        ["/opt/bundle", "nfs", "ro,nosuid,nodev,relatime", "rw,vers=3,hard,proto=tcp"],
        ["/run/at-relay", "tmpfs", "ro,nosuid,nodev", "rw,size=263891228k,inode64"],
        ["/.lock", "tmpfs", "rw,nosuid,nodev", "rw,size=263891228k,inode64"],
    ],
    "processes": {
        "1": INIT,
        "7": "sleep 3600",
        "23": "/opt/bundle/python/bin/python3.12 -I -S -B /opt/bundle/forwarder.py --port 18900 "
              "--socket /run/at-relay/relay.sock",
        "41": "/opt/bundle/python/bin/python3.12 -I -S -B -c ...",
    },
    "node_paths_present": [],
    "variables": sorted(EXPECTED.variables),
    "variables_naming_node_paths": [],
    "forwarder": {"status": 403, "type": "relay"},
    "conda": {
        "CONDA_PREFIX": "/opt/conda/envs/testbed",
        "CONDA_DEFAULT_ENV": "testbed",
        "resolved": "/opt/conda/envs/testbed",
        "python": "/opt/conda/envs/testbed/bin/python",
        "prefix": "/opt/conda/envs/testbed",
    },
    "limits": {  # a command's own: the caps it can't raise, the CPUs it may use, its "kill me first" score
        "processes": [4096, 4096],
        "file_bytes": [5368709120, 5368709120],
        "cpus": [3, 67],
        "oom_score_adj": 1000,
    },
    "node": {"network_shared": False, "processes_shared": False},
}  # fmt: skip


def failed(facts: dict) -> list[str]:
    return [c.name for c in judge(facts, EXPECTED) if not c.ok]


def test_a_sealed_container_passes_every_check() -> None:
    checks = judge(copy.deepcopy(SEALED), EXPECTED)

    assert [c.name for c in checks] == ["network", "mounts", "home", "processes", "environment", "forwarder", "conda",
                                        "limits"]  # fmt: skip
    assert list(CHECKS) == [c.name for c in checks]
    assert all(c.ok for c in checks), [c for c in checks if not c.ok]


def unsealed(**changes) -> dict:
    """The sealed container's facts with some replaced; the "node", "conda" and "limits" entries are merged."""
    facts = copy.deepcopy(SEALED)
    for key, value in changes.items():
        facts[key] = {**facts[key], **value} if key in ("node", "conda", "limits") else value
    return facts


def remounted(point: str, *mount: str) -> dict:
    """The sealed container's facts with what is mounted at point replaced."""
    return unsealed(mounts=[m if m[0] != point else [point, *mount] for m in SEALED["mounts"]])


# Each case: what is wrong, and the one check that must fail. Enroot's site defaults, without our config, give the
# first ones (context/cluster.md, "Enroot isolation check": the node's network, the home at /root, the node's processes
# with systemd as pid 1, the node's variables).
CASES = {
    "the node's network interfaces": (unsealed(interfaces={"lo": True, "eno1": True, "ib0": True}), "network"),
    "the node's network": (unsealed(node={"network_shared": True}), "network"),
    "the home mounted at /root": (
        unsealed(mounts=[*SEALED["mounts"], ["/root", "nfs", "rw,relatime", "rw,vers=3"]]), "mounts"),
    "the bundle writable": (remounted("/opt/bundle", "nfs", "rw,relatime", "rw,vers=3"), "mounts"),
    # The node's own /dev/shm holds every trial's container; its own /dev is the node's devtmpfs.
    "the node's /dev/shm": (remounted("/dev/shm", "tmpfs", "rw,nosuid,nodev", "rw,size=263891228k,inode64"), "mounts"),
    "the node's /dev": (remounted("/dev", "devtmpfs", "rw,nosuid", "rw,size=131858436k,mode=755,inode64"), "mounts"),
    "the relay's folder missing": (unsealed(mounts=[m for m in SEALED["mounts"] if m[0] != "/run/at-relay"]), "mounts"),
    "the node's home there": (unsealed(node_paths_present=[NODE_HOME]), "home"),
    "the project share there": (unsealed(node_paths_present=[PROJECT_SHARE]), "home"),
    "systemd as pid 1": (
        unsealed(processes={**SEALED["processes"], "1": "/sbin/init splash", "1883": INIT}), "processes"),
    "the trial's relay shows": (
        unsealed(processes={**SEALED["processes"], "2675803": "/sc/projects/sci-group/swe-bench/agentic-trust/venv/bin"
                            f"/python3 -m backend.relay --socket {RELAY_SOCKET} --address-dir /x --key-file /y "
                            "--record /z"}),
        "processes",
    ),
    "the node's process list": (unsealed(node={"processes_shared": True}), "processes"),
    "a variable from the node": (unsealed(variables=sorted([*EXPECTED.variables, "HF_HOME"])), "environment"),
    "a variable naming the node's home": (unsealed(variables_naming_node_paths=["HOME"]), "environment"),
    "the forwarder stopped": (
        unsealed(forwarder={"error": "ConnectionRefusedError: [Errno 111] Connection refused"}), "forwarder"),
    "something else on the forwarder's port": (unsealed(forwarder={"status": 404, "type": None}), "forwarder"),
    "the base environment's python first": (
        unsealed(conda={"python": "/opt/conda/bin/python", "prefix": "/opt/conda"}), "conda"),
    "the base environment on": (
        unsealed(conda={"CONDA_PREFIX": "/opt/conda", "CONDA_DEFAULT_ENV": "base", "python": "/opt/conda/bin/python",
                        "prefix": "/opt/conda"}),
        "conda",
    ),
    "no python": (unsealed(conda={"python": None, "error": "no python on PATH"}), "conda"),
    "no process cap": (unsealed(limits={"processes": [767576, 767576]}), "limits"),
    "a process cap that can be raised again": (unsealed(limits={"processes": [4096, 767576]}), "limits"),
    "no file-size cap": (unsealed(limits={"file_bytes": [-1, -1]}), "limits"),
    "another trial's CPUs too": (unsealed(limits={"cpus": [2, 3, 66, 67]}), "limits"),
    "the node's \"kill me first\" score": (unsealed(limits={"oom_score_adj": 0}), "limits"),
}


@pytest.mark.parametrize("facts, check", CASES.values(), ids=CASES.keys())
def test_what_is_wrong_fails_its_own_check_and_no_other(facts: dict, check: str) -> None:
    assert failed(facts) == [check]


def test_the_environment_check_names_what_isnt_on_the_whitelist() -> None:
    facts = unsealed(variables=sorted([*EXPECTED.variables, "SLURM_JOB_ID", "AT_EXTRA"]))

    [environment] = [c for c in judge(facts, EXPECTED) if c.name == "environment"]
    assert "AT_EXTRA, SLURM_JOB_ID" in environment.detail


def test_tunnel_devices_that_are_down_arent_a_network() -> None:
    # A new network namespace gets these, down, on a node with the kernel's tunnel modules loaded.
    facts = unsealed(interfaces={"lo": True, "sit0": False, "tunl0": False, "ip6tnl0": False})

    assert failed(facts) == []


def test_a_link_in_the_conda_prefix_isnt_a_failure() -> None:
    # The script compares the prefixes with links resolved: CONDA_PREFIX's, and that of the python on PATH.
    facts = unsealed(conda={"resolved": "/data/conda/envs/testbed", "prefix": "/data/conda/envs/testbed",
                            "python": "/opt/conda/envs/testbed/bin/python"})

    assert failed(facts) == []


def test_facts_that_werent_reported_fail_their_check() -> None:
    assert failed({}) == list(CHECKS)


def test_the_whitelist_is_the_images_names_bashs_own_and_what_the_backend_set_at_start() -> None:
    # As in the trial logs (Enroot container ... up): what `conda activate` set, and what the backend added itself.
    conda = ["CONDA_EXE", "CONDA_PREFIX", "CONDA_PREFIX_1", "CONDA_PROMPT_MODIFIER", "CONDA_PYTHON_EXE", "CONDA_SHLVL",
             "PATH", "_CE_CONDA", "_CE_M"]  # fmt: skip
    added = ["_JAVA_OPTIONS", "OPENCODE_DISABLE_MODELS_FETCH", "OPENCODE_DISABLE_LSP_DOWNLOAD",
             "OPENCODE_DISABLE_AUTOUPDATE", "npm_config_offline"]  # fmt: skip

    assert whitelist(conda, added) == EXPECTED.variables


# ---------------------------------------------------------------------- run_self_check: the script, the record, the error

NODE = SEALED["node"]
INSIDE = {k: v for k, v in SEALED.items() if k != "node"}  # what the script inside reports


class Reporting:
    """Stands in for a container whose script inside prints the given output and ends with the given exit code."""

    def __init__(self, stdout: str, stderr: str = "", code: int = 0):
        self.stdout, self.stderr, self.code = stdout, stderr, code

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        return ExecResult(stdout=self.stdout or None, stderr=self.stderr or None, return_code=self.code)


class Hanging:
    """Stands in for a container whose script doesn't end in time: the backend's exec kills it and raises."""

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        raise RuntimeError("Command timed out after 120 seconds")


def self_check(container: Reporting | Hanging, record: Path) -> list[Check]:
    return asyncio.run(run_self_check(container, EXPECTED, node=NODE, record=record, python=["python3"]))


def test_a_sealed_container_passes_and_the_trial_folder_holds_the_result(tmp_path: Path) -> None:
    record = tmp_path / "trial" / "self-check.json"

    checks = self_check(Reporting(json.dumps(INSIDE) + "\n"), record)

    assert all(c.ok for c in checks)
    result = json.loads(record.read_text())
    assert result["passed"] is True
    assert [(c["name"], c["ok"]) for c in result["checks"]] == [(name, True) for name in CHECKS]
    assert result["facts"]["interfaces"] == {"lo": True} and result["facts"]["node"] == NODE


def test_a_failed_check_makes_the_trial_an_infrastructure_failure_after_its_result_is_written(tmp_path: Path) -> None:
    record = tmp_path / "self-check.json"
    stopped = {**INSIDE, "forwarder": {"error": "ConnectionRefusedError: [Errno 111] Connection refused"}}

    with pytest.raises(SelfCheckFailedError, match="forwarder: .*Connection refused"):
        self_check(Reporting(json.dumps(stopped)), record)

    result = json.loads(record.read_text())
    assert result["passed"] is False
    assert [c["name"] for c in result["checks"] if not c["ok"]] == ["forwarder"]


@pytest.mark.parametrize(
    "inside",
    [Reporting("", stderr="Traceback (most recent call last):\n  ...\nMemoryError", code=1),
     Reporting("Segmentation fault\n", code=139), Reporting("[1, 2]\n")],
    ids=["the script crashed", "garbage", "not an object"],
)  # fmt: skip
def test_a_script_that_reports_nothing_fails_every_check(tmp_path: Path, inside: Reporting) -> None:
    record = tmp_path / "self-check.json"

    with pytest.raises(SelfCheckFailedError, match="reported nothing"):
        self_check(inside, record)

    result = json.loads(record.read_text())
    assert [c["ok"] for c in result["checks"]] == [False] * len(CHECKS)
    assert result["facts"]["script"]["exit_code"] == inside.code
    assert result["facts"]["script"]["stderr"] == inside.stderr


def test_a_script_that_doesnt_end_in_time_fails_every_check(tmp_path: Path) -> None:
    record = tmp_path / "self-check.json"

    with pytest.raises(SelfCheckFailedError, match="timed out"):
        self_check(Hanging(), record)

    result = json.loads(record.read_text())
    assert [c["ok"] for c in result["checks"]] == [False] * len(CHECKS)


def test_the_script_reaches_the_relay_through_the_forwarder_until_the_forwarder_is_stopped(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The real script, forwarder and relay, with "inside the container" being the laptop: so the checks that need
    # Linux's /proc fail here, and only the forwarder's and what the script reads on its own are looked at.
    node_home, elsewhere = folder / "home", folder / "no-such-folder"
    node_home.mkdir()
    monkeypatch.setenv("AT_SELF_CHECK_POINTER", f"{node_home}/bin")

    async def linked_then_stopped() -> tuple[dict, dict, list[dict]]:
        async with started_link(folder) as (link, port, server):
            expected = dataclasses.replace(EXPECTED, forwarder_port=port, node_paths=(str(node_home), str(elsewhere)))
            results = []
            for record in (folder / "linked.json", folder / "stopped.json"):
                with pytest.raises(SelfCheckFailedError):
                    await run_self_check(LaptopContainer(), expected, node=NODE, record=record,
                                         python=[sys.executable, "-I", "-S", "-B"])  # fmt: skip
                results.append(json.loads(record.read_text()))
                await link.stop_forwarder()
            relay_record = [json.loads(line) for line in link.record.read_text().splitlines()]
            assert not server.requests  # the probe never reaches a model server
            return results[0], results[1], relay_record

    linked, stopped, relay_record = asyncio.run(linked_then_stopped())

    verdict = {name: {c["name"]: c["ok"] for c in r["checks"]} for name, r in (("linked", linked), ("stopped", stopped))}
    assert verdict["linked"]["forwarder"] is True
    assert verdict["stopped"]["forwarder"] is False
    assert [(r["refused"], r["status"]) for r in relay_record] == [(f"GET {PROBE}", 403)]
    assert linked["facts"]["node_paths_present"] == [str(node_home)]
    assert linked["facts"]["variables_naming_node_paths"] == ["AT_SELF_CHECK_POINTER"]
    assert "AT_SELF_CHECK_POINTER" in linked["facts"]["variables"]
