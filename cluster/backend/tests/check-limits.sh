#!/usr/bin/env bash
# Ticket 20 check: each limit of the trial containers triggers, and does what decisions.md, "Limits", says. One CPU job,
# no model and no new bundle needed. backend/README.md has the command.
#   1. containers: the process cap in two containers at once, and in a third the real one; CPUs and "kill me first"
#      scores as the node sees them (check_limits.py containers);
#   2. seven Harbor jobs on one task, with tests/limit_agent.py: the official fix, then a program that runs into a limit:
#      none: no limit; file: a 6 GiB file; processes: more processes than a cap of 300; memory: a program that takes
#      memory until it's killed: each must go on, with reward 1;
#      disk: files past the disk limit; grading: the same, by the hidden tests; opencode: OpenCode the biggest process
#      over the memory limit: each must end as "cap hit" (CapHitError), not graded;
#   3. check_limits.py trials checks the seven jobs, and that nothing is left in RAM or running.
# The disk, grading and memory jobs declare less than the task does (--override-storage-mb, --override-memory-mb), so
# they are over their limits sooner; the limits are twice what is declared. The cap of 300 is the test backend's: a trial
# at the real one would start 4096 processes on a node others use too.
# Needs 8 CPUs: 3 containers at once, a core each, and one for Harbor. Needs setup/install-harbor.sh,
# setup/import-images.sh and setup/build-bundle.sh done, and the key file (backend/README.md, "Settings").
# Output: the job's output file ends with a summary; everything else goes to ${PROJ}/checks/limits/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TASK=delgan__loguru-1451 # ticket 04's; about 3.2 GB unpacked, its tests take a second
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/limits/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot, backend.verifier and the test agent
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   code: ${REPO}   output: ${OUT}"
echo "CPUs: $(nproc)   $(prlimit --version)   $(choom --version)   $(taskset --version)   $(nsenter --version)"

echo
echo "=== 1. The process cap, the CPUs and the scores, in three containers"
python "${REPO}/backend/tests/check_limits.py" containers "${OUT}" "${TASK}"
rc1=$?

limit_job() {  # the limit, the backend, then harbor run's own arguments
    local limit=$1 backend=$2
    shift 2
    echo
    echo "=== 2. Harbor job ${limit}: ${TASK}"
    harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" -i "${TASK}" \
        -a backend.tests.limit_agent:LimitAgent --ak "limit=${limit}" \
        --ak "task_dir=${PROJ}/tasks/swe-rebench-leaderboard/${TASK}" \
        -e "${backend}" --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" \
        -o "${OUT}/jobs" --job-name "${limit}" -y "$@"
    echo "harbor run exited with $?"
}

BACKEND=backend.enroot:EnrootEnvironment
limit_job none "${BACKEND}"
limit_job file "${BACKEND}"
limit_job processes backend.tests.constructed:CappedEnvironment --ek processes=300
limit_job memory "${BACKEND}" --override-memory-mb 1024
limit_job disk "${BACKEND}" --override-storage-mb 4096
limit_job grading "${BACKEND}" --override-storage-mb 4096
limit_job opencode "${BACKEND}" --override-memory-mb 512

echo
echo "=== 3. The seven jobs' trials"
python "${REPO}/backend/tests/check_limits.py" trials "${OUT}/jobs" "${RAM}" "${TASK}"
rc2=$?

echo
echo "=== SUMMARY"
echo "process cap, CPUs, scores: $([ ${rc1} = 0 ] && echo PASS || echo FAIL)   limit trials:" \
    "$([ ${rc2} = 0 ] && echo PASS || echo FAIL)"
[ ${rc1} = 0 ] && [ ${rc2} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
