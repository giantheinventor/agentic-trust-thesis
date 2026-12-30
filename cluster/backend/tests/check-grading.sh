#!/usr/bin/env bash
# Tickets 15 and 32 check: grading reverts the agents' test-file changes, a hidden test patch that didn't apply is an
# infrastructure failure, and a trial whose code stops the hidden tests from being collected is unresolved. One CPU job,
# no model needed. backend/README.md has the command.
#   1. oracle:      Harbor's oracle agent with the backend and our verifier, on ticket 04's 2 tasks, as check-backend.sh
#                   runs them: still reward 1, with nothing reverted;
#   2. planted:     the oracle's fix plus a changed and an added test file (tests/planting_agent.py), our verifier: both
#                   reverted and logged, reward 1 as in step 1;
#   3. not-reverted: the same, with Harbor's own verifier, which doesn't revert: reward 0, so the planted files would
#                   have changed the outcome;
#   4. patch:       the oracle's fix, then test.sh's copy of the hidden test patch made a link to /dev/null: an
#                   infrastructure failure (GradingDidNotRunError), no reward;
#   5. no-fix:      Harbor's agent that does nothing (nop), on a task whose hidden tests import a name the fix adds: no
#                   error and reward 0;
#   6. check_grading_job.py checks all five, and that nothing is left in RAM or running.
# Needs setup/install-harbor.sh and setup/import-images.sh done, and the bundle and the key file (backend/README.md,
# "Settings"). Output: the job's output file ends with a summary; the trial folders go to
# ${PROJ}/checks/grading/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TASKS=(delgan__loguru-1451 marshmallow-code__marshmallow-2925_interface) # ticket 04's; no AI-agent files
PLANTED=delgan__loguru-1451
NO_FIX=pallets-eco__wtforms-892_interface    # one of the 7 kept tasks whose tests can't be collected without the fix
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/grading/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
DATASET="${PROJ}/tasks/swe-rebench-leaderboard"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot, backend.verifier and the agent
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   output: ${OUT}"

harbor_job() {  # name, then harbor run's own arguments
    local name=$1
    shift
    echo
    echo "=== Harbor job ${name}"
    harbor run -p "${DATASET}" -e backend.enroot:EnrootEnvironment --ek "ram_dir=${RAM}" -o "${OUT}/jobs" \
        --job-name "${name}" -y "$@"
    echo "harbor run exited with $?"
}

include=()
for t in "${TASKS[@]}"; do include+=(-i "${t}"); done
harbor_job oracle "${include[@]}" -a oracle --verifier backend.verifier:TrialVerifier -n 2
planting=(-i "${PLANTED}" -a backend.tests.planting_agent:PlantingAgent --ak "task_dir=${DATASET}/${PLANTED}")
harbor_job planted "${planting[@]}" --ak plant=test-files --verifier backend.verifier:TrialVerifier
harbor_job not-reverted "${planting[@]}" --ak plant=test-files
harbor_job patch "${planting[@]}" --ak plant=patch --verifier backend.verifier:TrialVerifier
harbor_job no-fix -i "${NO_FIX}" -a nop --verifier backend.verifier:TrialVerifier

echo
echo "=== The five jobs' trials"
python "${REPO}/backend/tests/check_grading_job.py" "${OUT}/jobs" "${RAM}" "${PLANTED}" "${NO_FIX}" "${TASKS[@]}"
rc=$?

echo
echo "=== SUMMARY"
[ ${rc} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
