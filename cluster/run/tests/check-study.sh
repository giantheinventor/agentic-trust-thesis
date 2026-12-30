#!/usr/bin/env bash
# Ticket 21 check: the study's program (run/study.py) in real containers. One CPU job, no GPU and no server job: the
# model servers are a stand-in (stand_in.py) with address files of its own in node RAM. check_study.py says what it
# checks; run/README.md has the command.
# Needs the share's bundle (setup/build-bundle.sh), setup/install-harbor.sh, the task images and the key file.
# Usage: [TASKS="t1 t2"] bash check-study.sh
# Output: the job's output file ends with a summary; everything else goes to ${PROJ}/checks/study/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
read -r -a TASKS <<< "${TASKS:-delgan__loguru-1451 vprusso__toqito-1538}"   # both about 3.2 GB unpacked, quick tests
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/study/${JOB}"
export PYTHONPATH="${REPO}"
export PATH="${PROJ}/venv/bin:${PATH}"
unset OPENAI_API_KEY OPENAI_BASE_URL OPENAI_API_BASE
export LITELLM_LOCAL_MODEL_COST_MAP=True     # as run-study.sh
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   code: ${REPO}   output: ${OUT}"
echo "CPUs: $(nproc)   --mem: ${SLURM_MEM_PER_NODE:-?} MB   tasks: ${TASKS[*]}"
python "${REPO}/run/tests/check_study.py" "${OUT}" "${TASKS[@]}"
rc=$?
echo
echo "=== SUMMARY"
[ "${rc}" = 0 ] && echo "ALL OK" || { echo "PROBLEM (${rc})"; exit 1; }
