#!/usr/bin/env bash
# Ticket 12 check: the full relay against a running Qwen server. One CPU job, submitted together with a Qwen server job
# (backend/README.md, "On the cluster, the full relay", has the commands):
#   check_relay.py waits for that job's address file, starts three relays as the backend does, and sends them a streamed
#   agent turn with OpenCode's session headers, a long prompt through two relays (the cache_salt test), an answer cut
#   off at the length limit, and a request to a server that isn't running. It checks the records, the prompt store,
#   that the key is in none of the relays' files, and that nothing is left running.
#   Then it ends the Qwen job, which nothing needs any more, so its GPU is free again.
# Needs no bundle and no task images: the relays run on the node, outside any container.
# Usage: bash check-relay.sh QWEN_JOB_ID
# Output: CHECK lines, then a summary; the relays' files go to ${PROJ}/checks/relay/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/relay/${JOB}"
QWEN_JOB="${1:?usage: check-relay.sh QWEN_JOB_ID}"
export PYTHONPATH="${REPO}"
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   qwen job: ${QWEN_JOB}   output: ${OUT}"
echo

python "${REPO}/backend/tests/check_relay.py" "${QWEN_JOB}" "${OUT}"
rc=$?

echo
echo "Ending the Qwen job ${QWEN_JOB}: this check doesn't need it any more"
scancel "${QWEN_JOB}" && echo "scancel ${QWEN_JOB}: done"

echo
echo "=== SUMMARY"
[ ${rc} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
