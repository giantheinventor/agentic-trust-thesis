#!/usr/bin/env bash
# The study's CPU job (ticket 21): runs run/study.py as the job's main process, so that Slurm's signals reach it.
# Submit it with --signal=B:USR1@600 and --dependency=after:<the server job>; run/README.md has the command.
# Usage: exec bash run-study.sh NAME --role pilot --at-once N [--agent-timeout-multiplier 3] ... (run/study.py)

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot and backend.verifier
export PATH="${PROJ}/venv/bin:${PATH}"
# Harbor's OpenCode adapter would pass these on to the agent, after the self-check (ticket 22).
unset OPENAI_API_KEY OPENAI_BASE_URL OPENAI_API_BASE
export LITELLM_LOCAL_MODEL_COST_MAP=True     # or litellm, which Harbor loads, fetches a price list from the internet
echo "node: $(hostname)   job: ${SLURM_JOB_ID:-none}   $(enroot version 2>&1)   code: ${REPO}"
# The bundle must hold what the repo has: the configs, every prompt they load and the plugin.
for f in $(cd "${REPO}/bundle" && ls variants/*.json prompts/* plugin/*.js); do
    if ! cmp -s "${PROJ}/bundle/${f}" "${REPO}/bundle/${f}"; then
        echo "${PROJ}/bundle/${f} differs from ${REPO}/bundle/${f}: rebuild the bundle (setup/build-bundle.sh)"
        exit 1
    fi
done
exec python -m run.study "$@"
