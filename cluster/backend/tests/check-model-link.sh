#!/usr/bin/env bash
# Ticket 07 check: a sealed trial container reaches the Qwen server through forwarder and relay. One CPU job, submitted
# together with a Qwen server job (backend/README.md, "On the cluster, the model link", has the commands):
#   check_model_link.py waits for that job's address file, starts one trial container through the backend, and from
#   inside it sends streamed chat requests (1, then 3 at once), requests the relay must refuse, a direct connection to
#   the server, and a kill -9 of the forwarder; then it checks the relay's record, that the key is nowhere in the
#   container, that the bundle mounted there is the trial's own copy (ticket 29), and that stop leaves nothing running. It
#   also records whether root inside can make the read-only mounts writable (INFO).
# Needs setup/build-bundle.sh (with the bundle's Python and forwarder), setup/install-harbor.sh and the task images.
# Usage: bash check-model-link.sh QWEN_JOB_ID
# Output: CHECK lines, then a summary; the trial folder goes to ${PROJ}/checks/model-link/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TASK=delgan__loguru-1451   # ticket 04's first task: kept, small, its tests take about a second
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/model-link/${JOB}"
QWEN_JOB="${1:?usage: check-model-link.sh QWEN_JOB_ID}"
export PYTHONPATH="${REPO}"
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   qwen job: ${QWEN_JOB}   $(enroot version 2>&1)   output: ${OUT}"
echo

python "${REPO}/backend/tests/check_model_link.py" "${QWEN_JOB}" "${TASK}" "${OUT}"
rc=$?

echo
echo "=== SUMMARY"
[ ${rc} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
