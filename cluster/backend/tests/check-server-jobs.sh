#!/usr/bin/env bash
# Ticket 13 check: the study's server jobs across a restart, from a CPU job (check_server_jobs.py has the steps).
# serve/server_jobs.py --check submits it, with --dependency=after on the first server job, so it starts once that
# job does (serve/README.md, "The study's server jobs").
# Usage: bash check-server-jobs.sh FIRST_SERVER_JOB SECOND_SERVER_JOB
# Output: CHECK lines, then "=== ALL CHECKS PASSED" or "=== N FAILED: ...".

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONPATH="${REPO}"                  # backend.* and serve.server_jobs
export PATH="${PROJ}/venv/bin:${PATH}"
FIRST="${1:?usage: check-server-jobs.sh FIRST_SERVER_JOB SECOND_SERVER_JOB}" SECOND="${2:?}"
echo "node: $(hostname)   job: ${SLURM_JOB_ID:-$$}   server jobs: ${FIRST}, then ${SECOND}"
python -m backend.tests.check_server_jobs "${FIRST}" "${SECOND}"
