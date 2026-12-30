#!/usr/bin/env bash
# One-time job: install Harbor (pinned in pyproject.toml and uv.lock) into a Python environment on the project share,
# then download the SWE-rebench dataset, pinned by digest. Submit it yourself; setup/README.md has the command.
#
# Result:
#   /sc/projects/sci-group/swe-bench/agentic-trust/venv/                          Python 3.12 with Harbor
#   /sc/projects/sci-group/swe-bench/agentic-trust/tasks/swe-rebench-leaderboard/  860 task folders
# Safe to resubmit.

set -euo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATASET="swe-rebench/swe-rebench-leaderboard@sha256:ebe7444e313a0d8db94fa541139826eaebe2b0abcd4900c6f73e750494910dca"
TABLE="${REPO}/tasks/swe-rebench-2026_03.tsv"

source "${REPO}/setup/ensure-uv.sh"
export UV_PROJECT_ENVIRONMENT="${PROJ}/venv" UV_LINK_MODE=copy
echo "uv: $(uv --version) at $(command -v uv)   node: $(hostname)   job: ${SLURM_JOB_ID:-none}"

echo "=== Installing Harbor into ${UV_PROJECT_ENVIRONMENT}"
uv sync --frozen --no-dev --project "${REPO}"   # no-dev: the laptop test tools stay out of the study environment
"${PROJ}/venv/bin/harbor" --version

echo "=== Downloading ${DATASET}"
mkdir -p "${PROJ}/tasks"
cd "${PROJ}/tasks"
"${PROJ}/venv/bin/harbor" download "${DATASET}" -o . --overwrite
n=$(find swe-rebench-leaderboard -mindepth 1 -maxdepth 1 -type d | wc -l)
missing=0
while IFS=$'\t' read -r task _; do
    [ -d "swe-rebench-leaderboard/${task}" ] || { echo "MISSING ${task}"; missing=$((missing + 1)); }
done < <(tail -n +2 "${TABLE}")

echo
echo "=== SUMMARY"
echo "task folders: ${n} (expected 860)"
echo "tasks from the 2026_03 table missing: ${missing} (expected 0)"
[ "${n}" -eq 860 ] && [ "${missing}" -eq 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
