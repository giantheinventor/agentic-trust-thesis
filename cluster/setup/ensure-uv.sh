# Sourced by the setup jobs: puts a pinned uv (and uvx) on PATH.
#
# The cluster's own uv isn't available in batch jobs: on 2026-11-19, "bash -lc uv" on the login node gave
# "command not found". The wiki's "installed automagically on first use" seems to work only in interactive shells.
# So the jobs install uv's official standalone build themselves, into ~/.local/uv-<version>/, without touching any
# shell startup files. The same version made cluster/uv.lock.

UV_VERSION=0.11.6
UV_DIR="${HOME}/.local/uv-${UV_VERSION}"
if [ ! -x "${UV_DIR}/uv" ]; then
    mkdir -p "${UV_DIR}"
    # flock: if two jobs start at the same time, the second waits until the first has finished installing.
    flock "${UV_DIR}.lock" bash -c '
        [ -x "$1/uv" ] || curl -LsSf "https://astral.sh/uv/$2/install.sh" | env UV_INSTALL_DIR="$1" UV_NO_MODIFY_PATH=1 sh
    ' _ "${UV_DIR}" "${UV_VERSION}"
fi
export PATH="${UV_DIR}:${PATH}"
command -v uv > /dev/null || { echo "Could not install uv into ${UV_DIR}"; exit 1; }
