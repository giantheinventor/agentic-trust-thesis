#!/usr/bin/env bash
# Ticket 14: the long-session check. Full-length B trials on the 4-bit GLM, all pilot tasks at once, then the analysis
# that decides whether GLM stays, proposes the step caps and compares reasoning effort high with max (decisions.md,
# "Choosing the frontier model", item 2, and "Constants"). One CPU job, submitted together with a job serving GLM
# alone, at reasoning effort EFFORT (backend/README.md, "On the cluster, the long-session check", has the commands):
#   1. wait until GLM answers (python -m backend.servers), counting only the server job given;
#   2. the server's reasoning effort, from the vLLM command it ran (serve/<job>/commands.txt), must be EFFORT: no
#      trial otherwise;
#   3. the B trials with Harbor, every task at once (AT_ONCE), OpenCode from the bundle with the B config, the Enroot
#      backend and our verifier. Each task's agent time limit is raised TIME_FACTOR times (3000 s to 9000 s), so the
#      trials end on their own: the step caps are proposed from their full lengths;
#   4. check_trial.py on each trial, as for the first P0 trial (ticket 11): graded, the bundle and offline flags, the
#      agent's end, OpenCode's data folder agreeing with the relay, the manipulation check, the wait;
#   5. the parser's tables (python -m parser);
#   6. check_long_session.py over these trials, and over EARLIER_TRIALS (the max job gets the high job's trials): the
#      boxes of ticket 14, with one row per trial in long-session.tsv;
#   7. end the server job, so its GPUs are free again and the next one in the chain can start.
# Before step 1, it stops if the bundle's B config or prompt differs from this repo's: the chain's bundle job builds it.
# Needs setup/build-bundle.sh (with variants/b.json and prompts/base.md), setup/install-harbor.sh and the task images.
# Usage: [EFFORT=high] [TASKS="t1 t2 …"] [AT_ONCE=n] [TIME_FACTOR=3] [EARLIER_TRIALS="high=FOLDER …"] \
#        [OUTPUT_CAP=64000] bash check-long-session.sh SERVER_JOB_ID
#   OUTPUT_CAP: a test of another output cap for the frontier model, on top of b.json: OpenCode's limit.output through
#   OPENCODE_CONFIG_CONTENT, which it merges deeply over the config, and OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX, its own
#   cap of 32,000 (provider/transform.ts sends the smaller of the two). The trials are then labelled <effort>-out<cap>,
#   so check_long_session.py reports them without deciding anything.
#   TASKS: by default the 5 pilot tasks of tasks/task-list.tsv; AT_ONCE: by default all of them.
# Output: the job's output file ends with a summary; everything else goes to ${PROJ}/checks/long-session/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
EFFORT="${EFFORT:-high}"
read -r -a TASK_LIST <<< "${TASKS:-$(awk -F'\t' '$2 == "pilot" {printf "%s ", $1}' "${REPO}/tasks/task-list.tsv")}"
AT_ONCE="${AT_ONCE:-${#TASK_LIST[@]}}"
TIME_FACTOR="${TIME_FACTOR:-3}"
OUTPUT_CAP="${OUTPUT_CAP:-}"
LABEL="${EFFORT}${OUTPUT_CAP:+-out${OUTPUT_CAP}}"
read -r -a EARLIER <<< "${EARLIER_TRIALS:-}"
FRONTIER_MODEL=glm/nvidia/GLM-5.3-Flash-NVFP4
VARIANT_CONFIG=/opt/bundle/variants/b.json   # inside the container
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/long-session/${JOB}"
TRIALS="${OUT}/jobs/b-${LABEL}"
RAM="/dev/shm/agentic-trust-${JOB}"
SERVER_JOB="${1:?usage: check-long-session.sh SERVER_JOB_ID}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot and backend.verifier
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   server job: ${SERVER_JOB}   $(enroot version 2>&1)   output: ${OUT}"
echo "reasoning effort: ${EFFORT}   frontier model: ${FRONTIER_MODEL}   config: ${VARIANT_CONFIG}" \
    "  output cap: ${OUTPUT_CAP:-as in the config}"
CAP_ENV=()
if [ -n "${OUTPUT_CAP}" ]; then
    # OpenCode checks each config source against its schema on its own, before merging, and a model's limit needs both
    # context and output (packages/core/src/v1/config/provider.ts). Without the context, OpenCode exited at once (job
    # 3486607). So it comes along, as b.json has it.
    CONTEXT=$(python -c 'import json, sys; c = json.load(open(sys.argv[1])); print(c["provider"][sys.argv[2]]["models"][sys.argv[3]]["limit"]["context"])' \
        "${REPO}/bundle/variants/b.json" "${FRONTIER_MODEL%%/*}" "${FRONTIER_MODEL#*/}") || exit 1
    CAP_ENV=(--ae "OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX=${OUTPUT_CAP}" --ae "OPENCODE_CONFIG_CONTENT={\"provider\":{\"${FRONTIER_MODEL%%/*}\":{\"models\":{\"${FRONTIER_MODEL#*/}\":{\"limit\":{\"context\":${CONTEXT},\"output\":${OUTPUT_CAP}}}}}}}")
    echo "    agent environment for it: ${CAP_ENV[*]}"
fi
echo "tasks (${#TASK_LIST[@]}, ${AT_ONCE} at once): ${TASK_LIST[*]}"
for t in "${TASK_LIST[@]}"; do
    limit=$(sed -n '/^\[agent\]/,/^\[/s/^timeout_sec *= *//p' "${PROJ}/tasks/swe-rebench-leaderboard/${t}/task.toml")
    echo "    ${t}: agent time limit ${limit} s (task.toml), x ${TIME_FACTOR} here"
done
[ "${#EARLIER[@]}" -gt 0 ] && echo "earlier trials for the analysis: ${EARLIER[*]}"
for f in variants/b.json prompts/base.md; do
    if ! cmp -s "${PROJ}/bundle/${f}" "${REPO}/bundle/${f}"; then
        echo "${PROJ}/bundle/${f} differs from ${REPO}/bundle/${f}: rebuild the bundle (setup/build-bundle.sh)"
        exit 1
    fi
done

echo
echo "=== 1. Waiting until GLM answers"
python -m backend.servers glm --job "${SERVER_JOB}" --every-sec 20 --give-up-min 45 | tee "${OUT}/wait.txt"
rc1=${PIPESTATUS[0]}

echo
echo "=== 2. The server's reasoning effort"
# serve.sh logs each vLLM command it ran; GLM's has --default-chat-template-kwargs {"reasoning_effort": "…"}.
ran=$(grep -ho '"reasoning_effort": *"[a-z]*"' "${PROJ}/serve/${SERVER_JOB}/commands.txt" 2> /dev/null \
    | sed 's/.*"\([a-z]*\)"$/\1/' | sort -u | tr '\n' ' ')
echo "server job ${SERVER_JOB} ran GLM with reasoning effort: ${ran:-not found}; expected: ${EFFORT}"
[ "${ran}" = "${EFFORT} " ]
rc2=$?

rc3=skipped rc4=skipped rc5=skipped rc6=skipped
if [ "${rc1}" = 0 ] && [ "${rc2}" = 0 ]; then
    echo
    echo "=== 3. The B trials at effort ${EFFORT}"
    include=()
    for t in "${TASK_LIST[@]}"; do include+=(-i "${t}"); done
    harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" "${include[@]}" \
        -a opencode -m "${FRONTIER_MODEL}" --ak version=1.19.5 --ak skip_install=true \
        --ae "OPENCODE_CONFIG=${VARIANT_CONFIG}" "${CAP_ENV[@]}" \
        -e backend.enroot:EnrootEnvironment --verifier backend.verifier:TrialVerifier --ek "ram_dir=${RAM}" \
        -n "${AT_ONCE}" --agent-timeout-multiplier "${TIME_FACTOR}" -o "${OUT}/jobs" --job-name "b-${LABEL}" -y
    rc3=$?
    echo "harbor run exited with ${rc3}"

    echo
    echo "=== 4. Each trial's folder, through the parser"
    failed=()
    for t in "${TASK_LIST[@]}"; do
        echo "--- ${t}"
        python "${REPO}/backend/tests/check_trial.py" "${TRIALS}" "${RAM}" "${t}" "${FRONTIER_MODEL}" \
            "${SERVER_JOB}" "${OUT}/wait.txt" glm || failed+=("${t}")
    done
    rc4=${#failed[@]}
    echo "trials failing their check: ${failed[*]:-none}"

    echo
    echo "=== 5. The parser's tables: ${OUT}/tables"
    python -m parser "${TRIALS}" "${OUT}/tables" > "${OUT}/parser.txt"
    rc5=$?
    tail -n 1 "${OUT}/parser.txt"

    echo
    echo "=== 6. The long-session check: ${OUT}/long-session.tsv"
    python -m backend.tests.check_long_session --tsv "${OUT}/long-session.tsv" "${EARLIER[@]}" "${LABEL}=${TRIALS}"
    rc6=$?
else
    echo "GLM didn't answer in time, or not at reasoning effort ${EFFORT}: no trial."
fi

echo
echo "=== 7. Ending the server job ${SERVER_JOB}: this check doesn't need it any more"
scancel "${SERVER_JOB}" && echo "scancel ${SERVER_JOB}: done"

pass() { [ "$1" = 0 ] && echo PASS || echo "FAIL ($1)"; }
echo
echo "=== SUMMARY"
echo "GLM answered: $(pass "${rc1}")   effort ${EFFORT} on the server: $(pass "${rc2}")   harbor run: exit ${rc3}" \
    "  trial checks: $(pass "${rc4}")   tables: $(pass "${rc5}")   long-session check: $(pass "${rc6}")"
[ "${rc1}" = 0 ] && [ "${rc2}" = 0 ] && [ "${rc3}" = 0 ] && [ "${rc4}" = 0 ] && [ "${rc5}" = 0 ] && [ "${rc6}" = 0 ] \
    && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
