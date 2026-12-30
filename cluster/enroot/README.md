# Enroot config for sealed task containers

Every SWE-rebench trial runs in its own Enroot container that can't reach anything outside itself except, later, the model relay. The design and its reasons are in `context/decisions.md`, section "Task containers".

## Files

| File | What it does |
|---|---|
| `sandbox.conf` | Passed to `enroot start --conf`. Its `#ENROOT_…` directives seal the container: own process list, network (loopback only), IPC and hostname; user remapped to root; writable root filesystem; no home mount; no login shell. Directives override the cluster's `/etc/enroot/enroot.conf`, which Enroot always reads. |
| `env.sh` | Sourced before `enroot start`/`exec`. Points `ENROOT_SYSCONF_PATH` at `system/` and `ENROOT_CONFIG_PATH` at `user/`, so none of the cluster's or your own hooks, mounts or environment files apply. |
| `system/hooks.d/10-devices.sh` | A minimal `/dev` and a private 64 MB `/dev/shm`. The node's `/dev/shm` holds every trial's container, so it must never be visible. |
| `system/hooks.d/20-etc.sh` | The container's own `/etc/hosts` (localhost → 127.0.0.1), `/etc/hostname`, an empty `/etc/resolv.conf`, and hostname `task`. |
| `system/environ.d/10-base.env` | `HOME=/root`. Otherwise the environment is only the image's own variables, because Enroot clears everything else. |
| `system/mounts.d/` | Empty on purpose; its README lists the default mounts this removes. |
| `user/` | Empty on purpose. |
| `tests/sealed-start.sh` | Build step 1 test: imports one task image into node RAM, starts it sealed, and checks it from inside (`tests/probe.sh`) and outside. |

What we don't use from the cluster's Enroot setup: the hooks for home, NVIDIA, Mellanox, Slurm, cgroups, local time, `/etc/passwd` and apt; the node's `/proc`, `/sys`, `/dev`, `/dev/shm`, `/etc/hosts` and `resolv.conf`; and the tmpfs on `/tmp`.

## Running the step 1 test

From the laptop:

```
rsync -a /path/to/agentic-trust/cluster/ cluster:~/agentic-trust/
ssh cluster 'sbatch -A sci-group-swe-bench -p pot-hpi-cpu-batch -c 4 --mem=24G --time=00:20:00 -o ~/job-output/sealed-start.txt --wrap "bash ~/agentic-trust/enroot/tests/sealed-start.sh"'
```

It takes about 2–3 minutes. The output ends with a summary; every check should be PASS.
