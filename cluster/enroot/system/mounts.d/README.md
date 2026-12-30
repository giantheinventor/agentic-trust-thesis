# mounts.d (deliberately empty)

Enroot reads `*.fstab` files from this folder. We use none, which removes every mount from Enroot's defaults:

- `/proc` and `/sys` from the node: with `--pid` and `--net`, Enroot mounts fresh ones that show only the container.
- `/dev` from the node: `hooks.d/10-devices.sh` builds a minimal one.
- the node's `/dev/shm`: it holds every trial's unpacked container, so mounting it would expose them all.
- tmpfs on `/tmp`, `/var/run` and `/var/lock`: `/tmp` stays part of the container's own folder, so the disk watchdog counts it, the same as in Docker.
- the node's `/etc/hosts`, `/etc/hostname`, `/etc/resolv.conf` and `/etc/machine-id`: `hooks.d/20-etc.sh` writes the container's own.

Per-trial mounts (the OpenCode bundle, read-only, and the relay socket) are passed by the backend with `enroot start --mount`.
