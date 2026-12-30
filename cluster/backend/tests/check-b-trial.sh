#!/usr/bin/env bash
# Ticket 09 check: the first B trial end to end. One CPU job, submitted together with the job serving the frontier
# model, the 4-bit GLM or Qwen (backend/README.md, "On the cluster, the first B trial", has the commands):
#   1. wait until the frontier model's server answers (python -m backend.servers), as the study's CPU job will; only
#      the server job given counts, not an address file an earlier server job left;
#   2. check_b_config.py: in a sealed task container, `opencode debug config` shows the B config as intended;
#   3. one B trial with Harbor: OpenCode from the bundle (no install step), the B config from the bundle through
#      OPENCODE_CONFIG, the Enroot backend and our verifier, on one pilot task;
#   4. check_b_trial.py: graded, OpenCode's data folder and the relay's record in the trial folder, nothing left;
#   5. check_frontier_output.py: the frontier model's output over the whole session (at least 20 tool calls, no
#      tool-call markup left in the text, clean output), which the 4-bit GLM still has to pass (decisions.md,
#      "Choosing the frontier model");
#   6. end the server job, which nothing needs any more, so its GPUs are free again.
# Needs setup/build-bundle.sh (with variants/ and prompts/, ticket 09), setup/install-harbor.sh and the task images.
# Usage: [FRONTIER_MODEL=...] [TASK=...] bash check-b-trial.sh SERVER_JOB_ID   (the Slurm job serving that model)
# Output: the job's output file ends with a summary; everything else goes to ${PROJ}/checks/b-trial/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# A pilot task with a fix in 3 source files of a large repo, so the agent explores: the frontier check needs at least
# 20 tool calls. Its tests take about 14 s.
TASK="${TASK:-spack__spack-52244}"
# The frontier model, as Harbor passes it to OpenCode (--model): the one address that changes between GLM and Qwen
# (qwen/Qwen/Qwen3.6-35B-A3B-FP8). Its first part names the server the job waits for.
FRONTIER_MODEL="${FRONTIER_MODEL:-glm/nvidia/GLM-5.3-Flash-NVFP4}"
SERVERS=("${FRONTIER_MODEL%%/*}")
VARIANT_CONFIG=/opt/bundle/variants/b.json   # inside the container
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/b-trial/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
SERVER_JOB="${1:?usage: check-b-trial.sh SERVER_JOB_ID}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot and backend.verifier
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   server job: ${SERVER_JOB}   $(enroot version 2>&1)   output: ${OUT}"
echo "task: ${TASK}   frontier model: ${FRONTIER_MODEL}   config: ${VARIANT_CONFIG}"
echo "the task's agent time limit (task.toml): $(sed -n '/^\[agent\]/,/^\[/s/^timeout_sec *= *//p' \
    "${PROJ}/tasks/swe-rebench-leaderboard/${TASK}/task.toml") s"

echo
echo "=== 1. Waiting until the model server answers: ${SERVERS[*]}"
python -m backend.servers "${SERVERS[@]}" --job "${SERVER_JOB}" --every-sec 20 --give-up-min 45 | tee "${OUT}/wait.txt"
rc1=${PIPESTATUS[0]}

echo
echo "=== 2. The B config, resolved inside a sealed container"
python "${REPO}/backend/tests/check_b_config.py" "${TASK}" "${FRONTIER_MODEL}" "${VARIANT_CONFIG}" "${OUT}/config"
rc2=$?

rc3=skipped rc4=skipped rc5=skipped
if [ "${rc1}" = 0 ]; then
    echo
    echo "=== 3. One B trial: ${TASK}"
    harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" -i "${TASK}" \
        -a opencode -m "${FRONTIER_MODEL}" --ak version=1.19.5 --ak skip_install=true \
        --ae "OPENCODE_CONFIG=${VARIANT_CONFIG}" \
        -e backend.enroot:EnrootEnvironment --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" \
        -n 1 -o "${OUT}/jobs" --job-name b-trial -y
    rc3=$?
    echo "harbor run exited with ${rc3}"

    echo
    echo "=== 4. The B trial's folder"
    python "${REPO}/backend/tests/check_b_trial.py" "${OUT}/jobs/b-trial" "${RAM}" "${TASK}" "${FRONTIER_MODEL}" \
        "${SERVER_JOB}" "${OUT}/wait.txt"
    rc4=$?

    echo
    echo "=== 5. The frontier model's output over the session"
    python -m backend.tests.check_frontier_output "${OUT}/jobs/b-trial"
    rc5=$?
else
    echo "The server didn't answer in time: no trial."
fi

echo
echo "=== 6. Ending the server job ${SERVER_JOB}: this check doesn't need it any more"
scancel "${SERVER_JOB}" && echo "scancel ${SERVER_JOB}: done"

pass() { [ "$1" = 0 ] && echo PASS || echo "FAIL ($1)"; }
echo
echo "=== SUMMARY"
echo "server answered: $(pass "${rc1}")   B config: $(pass "${rc2}")   harbor run: exit ${rc3}   B trial: $(pass "${rc4}")" \
    "  frontier output: $(pass "${rc5}")"
[ "${rc1}" = 0 ] && [ "${rc2}" = 0 ] && [ "${rc3}" = 0 ] && [ "${rc4}" = 0 ] && [ "${rc5}" = 0 ] && echo "ALL OK" \
    || { echo "PROBLEM"; exit 1; }
