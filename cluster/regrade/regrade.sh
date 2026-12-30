#!/usr/bin/env bash
# The grader over finished trials (ticket 31; regrade/README.md): every saved implement diff with the hidden tests, and
# P3's and P4's contract tests on the original code, the official fix, each return's code and the final code, each run
# in a fresh sealed container from the task image, in node RAM. One CPU job, no model, no GPU.
#
# Usage: bash regrade.sh TRIALS_FOLDER OUT_FOLDER [python -m regrade's options]
# Needs: setup/import-images.sh and setup/install-harbor.sh done (the images, the task folders and the venv).
# Safe to resubmit with the same OUT_FOLDER: runs that are done aren't run again.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
JOB="${SLURM_JOB_ID:-$$}"
RAM="/dev/shm/agentic-trust-${JOB}-regrade"
[ $# -ge 2 ] || { echo "usage: bash regrade.sh TRIALS_FOLDER OUT_FOLDER [options]"; exit 2; }

source "${REPO}/enroot/env.sh"
chmod +x "${REPO}"/enroot/system/hooks.d/*.sh
export ENROOT_DATA_PATH="${RAM}/data" ENROOT_RUNTIME_PATH="${RAM}/run" ENROOT_TEMP_PATH="${RAM}/tmp" \
    ENROOT_CACHE_PATH="${RAM}/cache"
mkdir -p "${ENROOT_DATA_PATH}" "${ENROOT_RUNTIME_PATH}" "${ENROOT_TEMP_PATH}" "${ENROOT_CACHE_PATH}"
trap 'chmod -R u+w "${RAM}" 2> /dev/null; rm -rf "${RAM}"' EXIT
trap 'exit 143' TERM INT
export PYTHONPATH="${REPO}" PATH="${PROJ}/venv/bin:${PATH}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   trials: $1   out: $2"
python -m regrade "$@"
