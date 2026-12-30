#!/usr/bin/env bash
# Ticket 20 check: the limits leave normal trials alone. One CPU job, no model. backend/README.md has the command.
#   1. a Harbor job with the oracle agent (it applies the official fix) and our verifier on every kept task, AT_ONCE at
#      once, each with its limits and its own core;
#   2. check_limits.py oracle: every task got reward 1, no limit was hit, nothing was killed for its memory;
#   3. the tasks that didn't pass once more, without limits (tests/constructed.py, UnlimitedEnvironment), to see whether
#      it was the limits.
# Needs 2 CPUs per trial at once, and 2 for Harbor. Needs setup/install-harbor.sh, setup/import-images.sh,
# setup/build-bundle.sh and oracle/oracle-check.sh done, and the key file (backend/README.md, "Settings").
# Usage: [AT_ONCE=8] [TASKS="t1 t2 …"] bash check-limits-oracle.sh     (default: every kept task)
# Output: the job's output file ends with a summary; everything else goes to ${PROJ}/checks/limits-oracle/<jobid>/,
# limits.tsv with one row per task.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
AT_ONCE="${AT_ONCE:-8}"
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/limits-oracle/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot and backend.verifier
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
read -r -a TASK_LIST <<< "${TASKS:-$(python -c 'from backend.tests.check_trial_repo import kept_tasks; print(*kept_tasks())')}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   code: ${REPO}   output: ${OUT}"
echo "CPUs: $(nproc)   tasks: ${#TASK_LIST[@]}, ${AT_ONCE} at once"

oracle_job() {  # job name, backend, trials at once, then the tasks
    local name=$1 backend=$2 at_once=$3 include=() t
    shift 3
    for t in "$@"; do include+=(-i "${t}"); done
    harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" "${include[@]}" -a oracle \
        -e "${backend}" --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" \
        -n "${at_once}" -o "${OUT}/jobs" --job-name "${name}" -y > "${OUT}/harbor-${name}.txt" 2>&1
    echo "harbor run exited with $?"
}

echo
echo "=== 1. The oracle agent on every task, with limits"
SECONDS=0
oracle_job oracle backend.enroot:EnrootEnvironment "${AT_ONCE}" "${TASK_LIST[@]}"
echo "took ${SECONDS} s"

echo
echo "=== 2. Its trials"
python "${REPO}/backend/tests/check_limits.py" oracle "${OUT}/jobs/oracle" "${RAM}" "${OUT}" "${TASK_LIST[@]}"
rc=$?

if [ -s "${OUT}/failed.txt" ]; then
    echo
    echo "=== 3. The tasks that failed, again without limits"
    mapfile -t FAILED < "${OUT}/failed.txt"
    oracle_job control backend.tests.constructed:UnlimitedEnvironment 2 "${FAILED[@]}"
    python "${REPO}/backend/tests/check_limits.py" control "${OUT}/jobs/control"
fi

echo
echo "=== SUMMARY"
[ ${rc} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
