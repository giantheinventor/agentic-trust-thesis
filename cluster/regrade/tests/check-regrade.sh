#!/usr/bin/env bash
# Ticket 31's cluster check: the grader on real trials, twice. One CPU job, no model, no GPU (regrade/README.md).
#   1. regrade.sh grades the trials (default: ticket 19's six spack trials, job 3486859) into first/;
#   2. regrade.sh grades them again from scratch, into second/;
#   3. check_regrade.py: every run ran, every implement handover graded, the final code's hidden tests agree with the
#      trial's reward, P3's and P4's contracts judged, both gradings' tables the same.
# Each grading must also end with ALL RUNS RAN and no container left in node RAM.
# TRIALS=<folder> in front of the command grades other trials.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
JOB="${SLURM_JOB_ID:-$$}"
TRIALS="${TRIALS:-${PROJ}/checks/variants/3486859/jobs}"
OUT="${PROJ}/checks/regrade/${JOB}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   trials: ${TRIALS}   output: ${OUT}"

failed=0
for grading in first second; do
    echo
    echo "=== Grading the trials: ${grading}"
    bash "${REPO}/regrade/regrade.sh" "${TRIALS}" "${OUT}/${grading}"
    rc=$?
    echo "regrade.sh exited with ${rc}"
    [ ${rc} = 0 ] || failed=1
done

echo
echo "=== The checks"
export PYTHONPATH="${REPO}" PATH="${PROJ}/venv/bin:${PATH}"
python "${REPO}/regrade/tests/check_regrade.py" "${TRIALS}" "${OUT}/first" "${OUT}/second" \
    "${PROJ}/tasks/swe-rebench-leaderboard"
rc=$?
echo
echo "=== SUMMARY"
[ ${rc} = 0 ] && [ ${failed} = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
