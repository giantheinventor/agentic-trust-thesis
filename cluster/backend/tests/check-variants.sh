#!/usr/bin/env bash
# Ticket 16 check: the six variant configs from the template (bundle/variant_configs.py), as OpenCode resolves them, and
# one trial of each. One CPU job, submitted together with one job serving the 4-bit GLM and Qwen (backend/README.md,
# "On the cluster, the six variants", has the commands):
#   1. wait until both servers answer (python -m backend.servers), counting only the server job given;
#   2. check_config.py for each variant: in a sealed task container, OpenCode resolves the variant's config as intended
#      (every key, the roles the task tool offers, each agent's tools, model, prompt and step cap), and runs or refuses
#      real write and shell calls as its rules say;
#   3. check_step_caps.py: a subagent at its step cap stops and answers in text, and the frontier agent gets it;
#   4. one trial per variant with Harbor, all at once, on one pilot task: OpenCode from the bundle, the variant config
#      through OPENCODE_CONFIG, the Enroot backend and our verifier;
#   5. check_trial.py on each: graded, the database agreeing with the relay, the manipulation check, handovers in the
#      P variants, the reasoning handed back, and the most steps per session;
#   6. the parser's tables for each trial (python -m parser);
#   7. end the server job, which nothing needs any more, so its GPUs are free again; with KEEP_SERVER=1 it stays, for
#      a server job the study still needs, such as the study's own (ticket 35).
# Needs setup/build-bundle.sh (with the six configs and their prompts), setup/install-harbor.sh and the task images.
# Usage: [VARIANTS="b p0 p1 p2 p3 p4"] [FRONTIER_MODEL=...] [TASK=...] [KEEP_SERVER=1] \
#            bash check-variants.sh SERVER_JOB_ID
# Output: the job's output file ends with a summary; everything else goes to ${PROJ}/checks/variants/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
read -r -a VARIANTS <<< "${VARIANTS:-b p0 p1 p2 p3 p4}"
# The task of the B and P0 trials (tickets 09, 11): a fix in 3 source files of a large repo, so there is work to hand
# over.
TASK="${TASK:-spack__spack-52244}"
# The frontier model, as Harbor passes it to OpenCode (--model); the subagents run on Qwen.
FRONTIER_MODEL="${FRONTIER_MODEL:-glm/nvidia/GLM-5.3-Flash-NVFP4}"
SERVERS=("${FRONTIER_MODEL%%/*}")
if [ "${SERVERS[0]}" != qwen ]; then SERVERS+=(qwen); fi
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/variants/${JOB}"
RAM="/dev/shm/agentic-trust-${JOB}"
SERVER_JOB="${1:?usage: check-variants.sh SERVER_JOB_ID}"
export PYTHONPATH="${REPO}"                  # so Harbor can import backend.enroot and backend.verifier
export PATH="${PROJ}/venv/bin:${PATH}"
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   server job: ${SERVER_JOB}   $(enroot version 2>&1)   output: ${OUT}"
echo "variants: ${VARIANTS[*]}   task: ${TASK}   frontier model: ${FRONTIER_MODEL}"
echo "the task's agent time limit (task.toml): $(sed -n '/^\[agent\]/,/^\[/s/^timeout_sec *= *//p' \
    "${PROJ}/tasks/swe-rebench-leaderboard/${TASK}/task.toml") s"
# The bundle must hold what the template makes: the configs, every prompt they load and the plugin.
for f in $(cd "${REPO}/bundle" && ls variants/*.json prompts/* plugin/*.js); do
    if ! cmp -s "${PROJ}/bundle/${f}" "${REPO}/bundle/${f}"; then
        echo "${PROJ}/bundle/${f} differs from ${REPO}/bundle/${f}: rebuild the bundle (setup/build-bundle.sh)"
        exit 1
    fi
done

echo
echo "=== 1. Waiting until the model servers answer: ${SERVERS[*]}"
python -m backend.servers "${SERVERS[@]}" --job "${SERVER_JOB}" --every-sec 20 --give-up-min 45 | tee "${OUT}/wait.txt"
rc1=${PIPESTATUS[0]}

declare -A rc2 rc4 rc5 harbor
for v in "${VARIANTS[@]}"; do
    echo
    echo "=== 2. The ${v} config, resolved inside a sealed container"
    python "${REPO}/backend/tests/check_config.py" "${TASK}" "${FRONTIER_MODEL}" "/opt/bundle/variants/${v}.json" \
        "${OUT}/config/${v}"
    rc2[${v}]=$?
done

rc3=skipped
if [ "${rc1}" = 0 ]; then
    echo
    echo "=== 3. A subagent's step cap"
    python "${REPO}/backend/tests/check_step_caps.py" "${TASK}" "${FRONTIER_MODEL}" "${OUT}/step-caps"
    rc3=$?

    echo
    echo "=== 4. One trial per variant, all at once: ${TASK}"
    declare -A pids
    for v in "${VARIANTS[@]}"; do
        harbor run -p "${PROJ}/tasks/swe-rebench-leaderboard" -i "${TASK}" \
            -a opencode -m "${FRONTIER_MODEL}" --ak version=1.19.5 --ak skip_install=true \
            --ae "OPENCODE_CONFIG=/opt/bundle/variants/${v}.json" \
            -e backend.enroot:EnrootEnvironment --verifier backend.verifier:TrialVerifier \
            --ek "ram_dir=${RAM}-${v}" \
            -n 1 -o "${OUT}/jobs" --job-name "${v}-trial" -y > "${OUT}/harbor-${v}.txt" 2>&1 &
        pids[${v}]=$!
        echo "${v}: harbor run started (its output: ${OUT}/harbor-${v}.txt)"
        sleep 10   # the containers unpack one after another
    done
    for v in "${VARIANTS[@]}"; do
        wait "${pids[${v}]}"
        harbor[${v}]=$?
        echo "${v}: harbor run exited with ${harbor[${v}]}"
    done

    for v in "${VARIANTS[@]}"; do
        echo
        echo "=== 5. The ${v} trial's folder, through the parser"
        python "${REPO}/backend/tests/check_trial.py" "${OUT}/jobs/${v}-trial" "${RAM}-${v}" "${TASK}" \
            "${FRONTIER_MODEL}" "${SERVER_JOB}" "${OUT}/wait.txt" "${SERVERS[@]}"
        rc4[${v}]=$?

        echo
        echo "=== 6. The ${v} trial's tables: ${OUT}/tables/${v}"
        python -m parser "${OUT}/jobs/${v}-trial" "${OUT}/tables/${v}" > "${OUT}/parser-${v}.txt"
        rc5[${v}]=$?
        tail -n 1 "${OUT}/parser-${v}.txt"
    done
else
    echo "The servers didn't answer in time: no step-cap check and no trial."
fi

echo
if [ "${KEEP_SERVER:-0}" = 1 ]; then
    echo "=== 7. Leaving the server job ${SERVER_JOB} running (KEEP_SERVER=1)"
else
    echo "=== 7. Ending the server job ${SERVER_JOB}: this check doesn't need it any more"
    scancel "${SERVER_JOB}" && echo "scancel ${SERVER_JOB}: done"
fi

pass() { [ "$1" = 0 ] && echo PASS || echo "FAIL ($1)"; }
echo
echo "=== SUMMARY"
echo "servers answered: $(pass "${rc1}")   step cap: $(pass "${rc3}")"
ok=1
[ "${rc1}" = 0 ] && [ "${rc3}" = 0 ] || ok=0
for v in "${VARIANTS[@]}"; do
    echo "${v}: config $(pass "${rc2[${v}]}")   harbor run: exit ${harbor[${v}]:-skipped}" \
        "  trial $(pass "${rc4[${v}]:-skipped}")   tables $(pass "${rc5[${v}]:-skipped}")"
    [ "${rc2[${v}]}" = 0 ] && [ "${harbor[${v}]:-x}" = 0 ] && [ "${rc4[${v}]:-x}" = 0 ] && [ "${rc5[${v}]:-x}" = 0 ] \
        || ok=0
done
[ "${ok}" = 1 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
