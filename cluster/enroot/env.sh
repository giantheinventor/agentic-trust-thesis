# Source this file before running "enroot start" or "enroot exec" for task containers:
#   source <repo>/enroot/env.sh
#
# ENROOT_SYSCONF_PATH  points Enroot at system/ in this folder instead of the cluster's /etc/enroot hooks, mounts and
#                      environment files. (Enroot still reads /etc/enroot/enroot.conf; sandbox.conf overrides it.)
# ENROOT_CONFIG_PATH   points at user/, which is empty, so nothing in ~/.config/enroot applies to task containers.
#                      The image import job must NOT use this: it needs the Docker Hub token in ~/.config/enroot.
# AT_ENROOT_CONF       the --conf file to pass to "enroot start".
#
# The caller still sets ENROOT_DATA_PATH, ENROOT_RUNTIME_PATH, ENROOT_TEMP_PATH and ENROOT_CACHE_PATH
# (all in node RAM, /dev/shm/agentic-trust-<jobid>/...).

AT_ENROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export ENROOT_SYSCONF_PATH="${AT_ENROOT_DIR}/system"
export ENROOT_CONFIG_PATH="${AT_ENROOT_DIR}/user"
export AT_ENROOT_CONF="${AT_ENROOT_DIR}/sandbox.conf"
