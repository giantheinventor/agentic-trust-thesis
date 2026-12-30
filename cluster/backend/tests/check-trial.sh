#!/usr/bin/env bash
# Ticket 11 check: one trial of a variant end to end, read through the parser; by default the first P0 trial. One CPU
# job, submitted together with the job serving the models the variant needs: the frontier model, and Qwen for the
# subagents of a delegating variant (backend/README.md, "On the cluster, the first P0 trial", has the commands):
#   1. wait until those servers answer (python -m backend.servers), counting only the server job given;
#   2. check_config.py: in a sealed task container, OpenCode resolves the variant config as intended: every key, the
#      frontier agent, the roles the task tool offers, and each agent's tools, model and prompt;
#   3. one trial with Harbor: OpenCode from the bundle, the variant config through OPENCODE_CONFIG, the Enroot backend
#      and our verifier, on one pilot task;
#   4. check_trial.py: graded, OpenCode's data folder and the relay's record in the trial folder, the database agreeing
#      with the relay, the manipulation check, and in a delegating variant at least one handover with its child
#      session, role, model, tokens, brief and return;
#   5. the parser's tables for the trial (python -m parser), next to it, and the frontier agent's tool list as OpenCode
#      sent it (python -m backend.tests.tool_list; ticket 17), for information, saved as tools-<variant>.json;
#   6. check_frontier_output.py on the frontier agent's session, for information: no tool-call markup left in its text
#      and clean output (decisions.md, "Choosing the frontier model"); with handovers it may make fewer than B's 20
#      tool calls, so 1 is enough here;
#   7. end the server job, which nothing needs any more, so its GPUs are free again.
# Needs setup/build-bundle.sh (with the variant config and its prompts), setup/install-harbor.sh and the task images.
# Usage: [VARIANT=p0] [FRONTIER_MODEL=...] [TASK=...] bash check-trial.sh SERVER_JOB_ID
#   SERVER_JOB_ID: the Slurm job serving every model the variant needs; for P0 with the 4-bit GLM as the frontier
#   model, one job serving it and Qwen.
# Output: the job's output file ends with a summary; everything else goes to ${PROJ}/checks/<variant>-trial/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VARIANT="${VARIANT:-p0}"
# The task of the B trials (ticket 09): a fix in 3 source files of a large repo, so there is work to hand over.
TASK="${TASK:-spack__spack-52244}"
# The frontier model, as Harbor passes it to OpenCode (--model); its first part names its server.
FRONTIER_MODEL="${FRONTIER_MODEL:-glm/nvidia/GLM-5.3-Flash-NVFP4}"
SERVERS=("${FRONTIER_MODEL%%/*}")
# A delegating variant's subagents run on Qwen (decisions.md, "Agents and tools").
if [ "${VARIANT}" != b ] && [ "${SERVERS[0]}" != qwen ]; then SERVERS+=(qwen); fi
VARIANT_CONFIG="/opt/bundle/variants/${VARIANT}.json"   # inside the container
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/${VARIANT}-trial/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
SERVER_JOB="${1:?usage: check-trial.sh SERVER_JOB_ID}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot and backend.verifier
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   server job: ${SERVER_JOB}   $(enroot version 2>&1)   output: ${OUT}"
echo "variant: ${VARIANT}   task: ${TASK}   frontier model: ${FRONTIER_MODEL}   config: ${VARIANT_CONFIG}"
echo "the task's agent time limit (task.toml): $(sed -n '/^\[agent\]/,/^\[/s/^timeout_sec *= *//p' \
    "${PROJ}/tasks/swe-rebench-leaderboard/${TASK}/task.toml") s"
if [ ! -f "${PROJ}/bundle/variants/${VARIANT}.json" ]; then
    echo "no ${VARIANT}.json in ${PROJ}/bundle/variants/: rebuild the bundle (setup/build-bundle.sh)"
    exit 1
fi

echo
echo "=== 1. Waiting until the model servers answer: ${SERVERS[*]}"
python -m backend.servers "${SERVERS[@]}" --job "${SERVER_JOB}" --every-sec 20 --give-up-min 45 | tee "${OUT}/wait.txt"
rc1=${PIPESTATUS[0]}

echo
echo "=== 2. The ${VARIANT} config, resolved inside a sealed container"
python "${REPO}/backend/tests/check_config.py" "${TASK}" "${FRONTIER_MODEL}" "${VARIANT_CONFIG}" "${OUT}/config"
rc2=$?

rc3=skipped rc4=skipped rc5=skipped rc6=skipped
if [ "${rc1}" = 0 ]; then
    echo
    echo "=== 3. One ${VARIANT} trial: ${TASK}"
    harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" -i "${TASK}" \
        -a opencode -m "${FRONTIER_MODEL}" --ak version=1.19.5 --ak skip_install=true \
        --ae "OPENCODE_CONFIG=${VARIANT_CONFIG}" \
        -e backend.enroot:EnrootEnvironment --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" \
        -n 1 -o "${OUT}/jobs" --job-name "${VARIANT}-trial" -y
    rc3=$?
    echo "harbor run exited with ${rc3}"

    echo
    echo "=== 4. The ${VARIANT} trial's folder, through the parser"
    python "${REPO}/backend/tests/check_trial.py" "${OUT}/jobs/${VARIANT}-trial" "${RAM}" "${TASK}" \
        "${FRONTIER_MODEL}" "${SERVER_JOB}" "${OUT}/wait.txt" "${SERVERS[@]}"
    rc4=$?

    echo
    echo "=== 5. The parser's tables: ${OUT}/tables"
    python -m parser "${OUT}/jobs/${VARIANT}-trial" "${OUT}/tables" > "${OUT}/parser.txt"
    rc5=$?
    tail -n 1 "${OUT}/parser.txt"
    echo "--- the frontier agent's tool list, as OpenCode sent it (for information): ${OUT}/tools-${VARIANT}.json"
    for t in "${OUT}/jobs/${VARIANT}-trial"/*/; do
        python -m backend.tests.tool_list "${t}" "${OUT}/tools-${VARIANT}.json"
    done

    echo
    echo "=== 6. The frontier model's output over its session (for information)"
    python -m backend.tests.check_frontier_output "${OUT}/jobs/${VARIANT}-trial" 1
    rc6=$?
else
    echo "The servers didn't answer in time: no trial."
fi

echo
echo "=== 7. Ending the server job ${SERVER_JOB}: this check doesn't need it any more"
scancel "${SERVER_JOB}" && echo "scancel ${SERVER_JOB}: done"

pass() { [ "$1" = 0 ] && echo PASS || echo "FAIL ($1)"; }
echo
echo "=== SUMMARY"
echo "servers answered: $(pass "${rc1}")   ${VARIANT} config: $(pass "${rc2}")   harbor run: exit ${rc3}" \
    "  ${VARIANT} trial: $(pass "${rc4}")   tables: $(pass "${rc5}")   frontier output (information): $(pass "${rc6}")"
[ "${rc1}" = 0 ] && [ "${rc2}" = 0 ] && [ "${rc3}" = 0 ] && [ "${rc4}" = 0 ] && [ "${rc5}" = 0 ] && echo "ALL OK" \
    || { echo "PROBLEM"; exit 1; }
