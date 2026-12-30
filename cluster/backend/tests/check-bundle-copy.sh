#!/usr/bin/env bash
# Ticket 29 check: whatever an agent does inside its container, the other trials run the bundle as built, and a trial
# that changed its own bundle is an infrastructure failure (backend/bundle_copy.py). One CPU job, no model and no new
# bundle needed. backend/README.md has the command.
#   1. containers: in one container, root does everything ticket 07's check tried, and writes; the checksums in
#      MANIFEST.tsv must still hold in a second one, in a third started afterwards, and on the share
#      (check_bundle_copy.py containers). Nothing is tried unless the containers have their own copies;
#   2. thirteen Harbor jobs on one task, with tests/bundle_agent.py: the official fix, then a program that changes the
#      bundle. none leaves it alone and must go on, with reward 1; every other change must end without a reward and be on
#      record in bundle.json, also when the trial ends for another reason. failed-start is one that the self-check stops
#      (tests/constructed.py). They only run if 1 passed;
#   3. check_bundle_copy.py trials checks the jobs, the share's bundle again, and that nothing of the trials is left in
#      RAM or running.
# The cap job declares less storage than the task does, and the timeout job has a hundredth of the task's time limit.
# Needs setup/install-harbor.sh, setup/import-images.sh and setup/build-bundle.sh done, and the key file
# (backend/README.md, "Settings"). Output: the job's output file ends with a summary; everything else goes to
# ${PROJ}/checks/bundle-copy/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TASK=delgan__loguru-1451 # ticket 04's; its tests take a second
DATASET="${PROJ}/tasks/swe-rebench-leaderboard"
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/bundle-copy/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
export SLURM_JOB_ID="${JOB}"                 # the job's copy of the bundle is found by it (outside Slurm, too)
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot, backend.verifier and the test agent
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   code: ${REPO}   output: ${OUT}"

harbor_job() {  # the change, then harbor run's own arguments
    local change=$1
    shift
    echo
    echo "=== 2. Harbor job ${change}: ${TASK}"
    harbor run -p "${DATASET}" -i "${TASK}" -a backend.tests.bundle_agent:BundleAgent --ak "change=${change}" \
        --ak "task_dir=${DATASET}/${TASK}" \
        -e backend.enroot:EnrootEnvironment --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" \
        -o "${OUT}/jobs" --job-name "${change}" -y "$@"
    echo "harbor run exited with $?"
}

echo
echo "=== 1. Root inside one container changes its bundle; the others'"
python "${REPO}/backend/tests/check_bundle_copy.py" containers "${OUT}" "${TASK}"
rc1=$?

rc2=skipped
if [ "${rc1}" = 0 ]; then
    for change in none write restore mapped unmount cover cover-root rebind grading error timeout cap; do
        case "${change}" in
            timeout) harbor_job "${change}" --agent-timeout-multiplier 0.01 ;;
            cap) harbor_job "${change}" --override-storage-mb 4096 ;;
            *) harbor_job "${change}" ;;
        esac
    done
    echo
    echo "=== 2. Harbor job failed-start: ${TASK}"
    harbor run -p "${DATASET}" -i "${TASK}" -a oracle -e backend.tests.constructed:ConstructedEnvironment \
        --ek construct=forwarder-stopped --ek "ram_dir=${RAM}" --verifier backend.verifier:TrialVerifier \
        -o "${OUT}/jobs" --job-name failed-start -y
    echo "harbor run exited with $?"

    echo
    echo "=== 3. The thirteen jobs' trials"
    python "${REPO}/backend/tests/check_bundle_copy.py" trials "${OUT}/jobs" "${RAM}"
    rc2=$?
fi

echo
echo "=== SUMMARY"
echo "containers: $([ "${rc1}" = 0 ] && echo PASS || echo FAIL)   trials that change their bundle:" \
    "$([ "${rc2}" = 0 ] && echo PASS || echo "FAIL (${rc2})")"
[ "${rc1}" = 0 ] && [ "${rc2}" = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
