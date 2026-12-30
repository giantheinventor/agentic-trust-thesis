"""Ticket 13 diagnosis: which GPU pairs of a node can't talk directly, and which 4-GPU sets hang NCCL's setup.

GLM's start hung twice on gx35 with the same 4 GPUs (jobs 3454266 and 3455237), inside NCCL's first all-reduce
(vLLM's pynccl._init_comm); other sets on the same node started fine. The suspect is a broken direct (P2P) link over
PCIe between two of them. p2p-check.sh runs this inside the vLLM image (same torch and NCCL as vLLM), with every GPU of
the job visible:

    python3 p2p_check.py main OUT_DIR        the whole check; one RESULT line per test, a summary at the end
    python3 p2p_check.py pair I J            one direct copy from GPU I to GPU J (run by main, with a time limit)
    python3 p2p_check.py nccl                one NCCL setup + all-reduce over all visible GPUs (run by main)
"""

import itertools
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PAIR_SEC = 60  # a direct copy of 1 GiB takes well under a second; a broken link hangs
NCCL_SEC = 120  # NCCL's setup on 4 GPUs takes seconds (vLLM: the next log line 1 s later); a hang never ends
# NCCL as serve.sh's vLLM gets it (try a2's settings), then the variants that might avoid the hang
BASE_ENV = {"NCCL_SOCKET_IFNAME": "lo", "GLOO_SOCKET_IFNAME": "lo", "NCCL_IB_DISABLE": "1"}
MODES = {
    "default": {},
    "cumem-off": {"NCCL_CUMEM_ENABLE": "0"},  # older vLLM versions set this themselves
    "p2p-off": {"NCCL_P2P_DISABLE": "1"},  # data between GPUs through host memory
}


def pair(i: int, j: int) -> None:
    import torch  # ty: ignore[import-not-found]  # only in the vLLM image

    can = torch.cuda.can_device_access_peer(i, j)
    x = torch.randint(0, 255, (1 << 30,), dtype=torch.uint8, device=f"cuda:{i}")
    torch.cuda.synchronize(i)
    start = time.perf_counter()
    y = x.to(f"cuda:{j}")  # ATen copies directly (P2P) when the two GPUs can reach each other
    torch.cuda.synchronize(j)
    seconds = time.perf_counter() - start
    same = bool(torch.equal(x[: 1 << 20].cpu(), y[: 1 << 20].cpu()))
    print(f"peer_access={can} {1 / seconds:.1f} GiB/s same_bytes={same}", flush=True)


def _nccl_rank(rank: int, world: int, init_file: str) -> None:
    import torch  # ty: ignore[import-not-found]  # only in the vLLM image
    import torch.distributed as dist  # ty: ignore[import-not-found]  # only in the vLLM image

    torch.cuda.set_device(rank)
    dist.init_process_group("nccl", init_method=f"file://{init_file}", rank=rank, world_size=world,
                            device_id=torch.device(f"cuda:{rank}"))  # fmt: skip
    t = torch.ones(1 << 20, device=f"cuda:{rank}")
    dist.all_reduce(t)
    torch.cuda.synchronize()
    assert t[0].item() == world, t[0].item()
    dist.destroy_process_group()


def nccl() -> None:
    import torch  # ty: ignore[import-not-found]  # only in the vLLM image
    import torch.multiprocessing as mp  # ty: ignore[import-not-found]  # only in the vLLM image

    world = torch.cuda.device_count()
    init_file = str(Path(tempfile.mkdtemp(prefix="nccl-")) / "init")
    mp.spawn(_nccl_rank, args=(world, init_file), nprocs=world)
    version = torch.cuda.nccl.version()
    version = ".".join(map(str, version)) if isinstance(version, tuple) else version
    print(f"all-reduce over {world} GPUs: OK, NCCL {version}", flush=True)


def _run(args: list[str], env: dict[str, str], seconds: int, log: Path) -> tuple[str, float, str]:
    """Run this script with args in a fresh process. Returns OK, HUNG (killed after seconds) or FAIL, the time taken,
    and its last line."""
    start = time.monotonic()
    with log.open("w") as out:
        # Its own process group, so a hang's NCCL workers (mp.spawn's children) go with it and free their GPUs
        child = subprocess.Popen([sys.executable, __file__, *args], env={**os.environ, **env}, stdout=out,
                                 stderr=subprocess.STDOUT, start_new_session=True)  # fmt: skip
        try:
            code = child.wait(timeout=seconds)
            status = "OK" if code == 0 else f"FAIL({code})"
        except subprocess.TimeoutExpired:
            status = "HUNG"
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait()
    time.sleep(2)  # the killed processes' GPU memory to be freed
    lines = [line for line in log.read_text(errors="replace").splitlines() if line.strip()]
    return status, time.monotonic() - start, (lines[-1] if lines else "")[:200]


def _transports(log: Path) -> str:
    """How NCCL connected the GPUs, from its INFO lines: "via P2P/CUMEM", "via SHM/direct/direct", ..."""
    found = {line.split(" via ", 1)[1].strip() for line in log.read_text(errors="replace").splitlines()
             if " via " in line and "Channel" in line}  # fmt: skip
    return ", ".join(sorted(found)) or "none logged"


def main(out_dir: str) -> None:
    import torch  # ty: ignore[import-not-found]  # only in the vLLM image

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    n = torch.cuda.device_count()
    print(f"{n} GPUs visible, torch {torch.__version__}:", flush=True)
    for i in range(n):
        props = torch.cuda.get_device_properties(i)
        uuid = str(getattr(props, "uuid", "?"))
        print(f"    GPU {i}: GPU-{uuid.removeprefix('GPU-')[:8]}  {props.name}", flush=True)
    results: list[str] = []

    print("\n=== Direct copies between every pair of GPUs (1 GiB each way)", flush=True)
    for i, j in itertools.permutations(range(n), 2):
        status, seconds, last = _run(["pair", str(i), str(j)], {}, PAIR_SEC, out / f"pair-{i}-{j}.txt")
        line = f"RESULT pair {i}->{j}: {status} in {seconds:.0f} s  {last}"
        print(line, flush=True)
        results.append(line)

    print(f"\n=== NCCL's setup and one all-reduce, for every set of 4 GPUs (as GLM uses them), in {len(MODES)} ways",
          flush=True)  # fmt: skip
    sets = list(itertools.combinations(range(n), 4)) if n > 4 else [tuple(range(n))]
    for mode, extra in MODES.items():
        for gpus in sets:
            env = {**BASE_ENV, **extra, "NCCL_DEBUG": "INFO", "CUDA_VISIBLE_DEVICES": ",".join(map(str, gpus))}
            log = out / f"nccl-{mode}-{''.join(map(str, gpus))}.txt"
            status, seconds, last = _run(["nccl"], env, NCCL_SEC, log)
            listed = ",".join(map(str, gpus))
            line = f"RESULT nccl {mode} GPUs {listed}: {status} in {seconds:.0f} s  ({_transports(log)})"
            print(line, flush=True)
            results.append(line)

    print("\n=== SUMMARY", flush=True)
    bad = [r for r in results if ": OK" not in r]
    for r in bad:
        print(r, flush=True)
    print(f"{len(results) - len(bad)} of {len(results)} tests OK" + ("" if bad else ": NO HANG"), flush=True)


if __name__ == "__main__":
    command, *rest = sys.argv[1:]
    if command == "pair":
        pair(int(rest[0]), int(rest[1]))
    elif command == "nccl":
        nccl()
    else:
        main(rest[0])
