#!/usr/bin/env bash
# Ticket 22 check: the self-check at the start of every trial (backend/self_check.py). One CPU job, no model and no new
# bundle needed: the self-check's request goes only as far as the relay. backend/README.md has the command.
#   1. survey: every kept task's container started through the backend, 4 at once; each must pass the self-check, with
#      its self-check.json in the trial folder (check_self_check.py survey);
#   2. four Harbor jobs with the oracle agent and our verifier on one task:
#      normal: the backend as it is: still reward 1, the self-check passed and logged;
#      forwarder-stopped, extra-variable, extra-mount: the same trial with one thing wrong (tests/constructed.py): each
#      must end as an infrastructure failure (SelfCheckFailedError) before the agent runs, its self-check.json naming
#      the check that failed;
#   3. check_self_check.py trials checks the four jobs, and that nothing is left in RAM or running.
# Needs setup/install-harbor.sh and setup/import-images.sh done, and the bundle and the key file (backend/README.md,
# "Settings"). Output: the job's output file ends with a summary; the tables and trial folders go to
# ${PROJ}/checks/self-check/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TASK=delgan__loguru-1451 # ticket 04's; no AI-agent files
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/self-check/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot, backend.verifier and the test backend
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   output: ${OUT}"

echo
echo "=== 1. The self-check in every kept task's container"
python "${REPO}/backend/tests/check_self_check.py" survey "${OUT}"
rc1=$?

harbor_job() {  # name, then harbor run's own arguments
    local name=$1
    shift
    echo
    echo "=== 2. Harbor job ${name}: ${TASK}"
    harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" -i "${TASK}" -a oracle \
        --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" -o "${OUT}/jobs" --job-name "${name}" -y "$@"
    echo "harbor run exited with $?"
}

harbor_job normal -e backend.enroot:EnrootEnvironment
for construct in forwarder-stopped extra-variable extra-mount; do
    harbor_job "${construct}" -e backend.tests.constructed:ConstructedEnvironment --ek "construct=${construct}"
done

echo
echo "=== 3. The four jobs' trials"
python "${REPO}/backend/tests/check_self_check.py" trials "${OUT}/jobs" "${RAM}" "${TASK}"
rc2=$?

echo
echo "=== SUMMARY"
echo "self-check, all kept tasks: $([ ${rc1} = 0 ] && echo PASS || echo FAIL)   normal and constructed trials:" \
    "$([ ${rc2} = 0 ] && echo PASS || echo FAIL)"
[ ${rc1} = 0 ] && [ ${rc2} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
