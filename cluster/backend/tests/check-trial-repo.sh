#!/usr/bin/env bash
# Ticket 06 check: the trial repo in real task containers, as one Slurm job. backend/README.md has the command.
#   1. check_trial_repo.py: every kept task's container through the Enroot backend, which hides the AI-agent files at
#      start; checks the repo's history with git's own tools, puts the files back, and counts the tasks that have them;
#   2. a Harbor job with the oracle agent, the backend and our verifier, on ticket 04's 2 tasks and 2 kept tasks with
#      AI-agent files (huggingface_hub-4056 also has .opencode/);
#   3. check_oracle_job.py: reward 1 as in the oracle check, the AI-agent files put back.
# Needs setup/install-harbor.sh and setup/import-images.sh done. Output: the job's output file ends with a summary; the
# tables and trial folders go to ${PROJ}/checks/trial-repo/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/trial-repo/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot and backend.verifier
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   output: ${OUT}"

echo
echo "=== 1. The trial repo in every kept task's container"
python "${REPO}/backend/tests/check_trial_repo.py" "${OUT}"
rc1=$?

TASKS=(delgan__loguru-1451 marshmallow-code__marshmallow-2925_interface huggingface__huggingface_hub-4056
       macbre__sql-metadata-625_interface)
echo
echo "=== 2. Harbor job, oracle agent, our verifier: ${TASKS[*]}"
include=()
for t in "${TASKS[@]}"; do include+=(-i "${t}"); done
harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" "${include[@]}" -a oracle \
    -e backend.enroot:EnrootEnvironment --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" \
    -n 4 -o "${OUT}/jobs" --job-name oracle -y
rc2=$?
echo "harbor run exited with ${rc2}"

echo
echo "=== 3. The oracle job's trials"
python "${REPO}/backend/tests/check_oracle_job.py" "${OUT}/jobs/oracle" "${RAM}" "${TASKS[@]}"
rc3=$?

echo
echo "=== SUMMARY"
echo "trial repo, all kept tasks: $([ ${rc1} = 0 ] && echo PASS || echo FAIL)   harbor run: exit ${rc2}   oracle job: $([ ${rc3} = 0 ] && echo PASS || echo FAIL)"
[ ${rc1} = 0 ] && [ ${rc2} = 0 ] && [ ${rc3} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
