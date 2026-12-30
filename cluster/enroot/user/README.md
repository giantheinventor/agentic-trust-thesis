# user (deliberately empty)

`env.sh` points `ENROOT_CONFIG_PATH` here. Enroot also reads `hooks.d`, `mounts.d` and `environ.d` from that path, so
pointing it at an empty folder stops anything in `~/.config/enroot` from applying to task containers.
