#!/usr/bin/env bash
# Ticket 04 check: the Enroot backend on a cluster CPU node, as one Slurm job. backend/README.md has the command.
#   1. check_methods.py drives the backend's methods on one real task container;
#   2. a Harbor job with the oracle agent (it applies the official fix), the backend and its verifier: 2 kept tasks,
#      both at once;
#   3. check_oracle_job.py: both trials got reward 1, the verifier's output is copied out, conda was on, nothing is
#      left in RAM, no process is left in the job.
# Needs setup/install-harbor.sh and setup/import-images.sh done (the venv, task folders and images on the project share).
# Output: the job's output file ends with a summary; the trial folders go to ${PROJ}/checks/enroot-backend/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TASKS=(delgan__loguru-1451 marshmallow-code__marshmallow-2925_interface) # kept, 3/3 with the fix, tests take ~1 s
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/enroot-backend/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot and backend.verifier
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   output: ${OUT}"

echo
echo "=== 1. The backend's methods on one container (${TASKS[0]})"
python "${REPO}/backend/tests/check_methods.py" "${TASKS[0]}" "${OUT}/methods"
rc1=$?

echo
echo "=== 2. Harbor job, oracle agent: ${TASKS[*]}"
include=()
for t in "${TASKS[@]}"; do include+=(-i "${t}"); done
harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" "${include[@]}" -a oracle \
    -e backend.enroot:EnrootEnvironment --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" \
    -n 2 -o "${OUT}/jobs" --job-name oracle -y
rc2=$?
echo "harbor run exited with ${rc2}"

echo
echo "=== 3. The oracle job's trials"
python "${REPO}/backend/tests/check_oracle_job.py" "${OUT}/jobs/oracle" "${RAM}" "${TASKS[@]}"
rc3=$?

echo
echo "=== SUMMARY"
echo "backend methods: $([ ${rc1} = 0 ] && echo PASS || echo FAIL)   harbor run: exit ${rc2}   oracle job: $([ ${rc3} = 0 ] && echo PASS || echo FAIL)"
[ ${rc1} = 0 ] && [ ${rc2} = 0 ] && [ ${rc3} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
