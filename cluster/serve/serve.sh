#!/usr/bin/env bash
# GPU job: serve the study's two models with vLLM 0.34.0 until the job ends (context/decisions.md, "Models" and
# "Constants"; todo.md section 1). Submit it yourself; serve/README.md has the commands.
#
#   GLM-5.3-Flash (frontier)         on GLM_GPUS GPUs (tensor parallelism); GLM_GPUS=0 serves no GLM
#   Qwen3.6-35B-A3B-FP8 (subagent)   on 1 GPU, unless QWEN=0
# Both can run in one job, or each in its own job (Qwen then on any single GPU with native FP8, such as an RTX Pro
# 6000). Each server writes its own address file, so the CPU job finds both either way.
#
# Settings are environment variables, so the same script serves the GLM test, a Qwen-only job and the study:
#   GLM_GPUS=4  QWEN=1  REASONING_EFFORT=high  MAX_MODEL_LEN=262144  GLM_GPU_UTIL=0.92  MAX_NUM_SEQS=32
#   GLM_VARIANT=nvfp4 NVIDIA's 4-bit version (190 GiB instead of 306), the study's frontier model (decisions.md,
#                     2026-11-23). It fits on 4 RTX Pro 6000s and answers correctly there with vLLM 0.34.0 (job 3438345);
#                     with 0.32.0 it gave noise (jobs 3432541, 3437570). It's served under its own name, with the
#                     official template. fp8 serves the official FP8 checkpoint, which hung on 8 RTX Pro 6000s (job 3438346).
#   TEST=1   a test job: after the smoke test, run bench.py (a rough throughput check), then stop and end the job
#            by itself, so it uses the GPUs only as long as needed. No address files are written.
#   RETRIES=2  how often a server that gets stuck while starting is started again, within the job (see below)
#   LINK_FIX, STUCK_MIN, EXTRA_ENV, EXTRA_ARGS, RUN_TAG, IMAGE_TAG   for checks such as glm-check.sh; see below.
#
# Steps:
#   1. Log the node, the NVIDIA driver and the GPUs Slurm gave the job. vLLM 0.34.0 (CUDA 13 build) needs driver 580
#      or newer; IMAGE_TAG picks another imported image (setup/import-vllm.sh).
#   2. Unpack the image into node RAM, one container per server, each given only its own GPUs. The models come from
#      the project share, read-only and offline.
#   3. Wait until the servers answer, save vLLM's startup lines on memory and attention, and run smoke_test.py
#      against each server.
#   4. Write each server's address file for the CPU job, then keep serving. When the job ends, or a server dies,
#      this job's servers stop and its address files go.
#
# The study's server jobs come from serve/server_jobs.py (ticket 13). It runs this script as the job's main process
# (--wrap "exec bash …/serve.sh") and has Slurm send it USR1 5 minutes before the time limit (--signal=B:USR1@300).
# Only then does the cleanup run when the job doesn't end by itself: with `bash serve.sh` under --wrap's sh, Slurm's
# signal ends the sh at once and the rest of the job is killed with it (jobs 3429442, 3438352, 3440717, 3440822,
# 3451859: no cleanup).
#
# Results in /sc/projects/sci-group/swe-bench/agentic-trust/serve/:
#   <job id>/      gpus.txt, commands.txt, glm.log, qwen.log, startup.txt, smoke-glm.txt, smoke-qwen.txt
#                  (<job id>-<tag>/ with RUN_TAG); end.txt: why the job stopped, and when its cleanup was done
#   glm.address    job, node, URL and model of the running GLM server; removed by the cleanup, or by the next
#                  server job when the cleanup didn't run
#   qwen.address   the same for Qwen
# The API key is in ~/.config/agentic-trust/vllm-api-key, created on first use and readable only by you. vLLM gets it
# as an environment variable (VLLM_API_KEY), so it never shows up in the node's process list.

set -uo pipefail
# Everything this job creates is readable only by you, the API key included.
umask 077
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

GLM_GPUS="${GLM_GPUS:-4}"
QWEN="${QWEN:-1}"
REASONING_EFFORT="${REASONING_EFFORT:-high}"     # decisions.md: high, pinned; the model's own default is max
MAX_MODEL_LEN="${MAX_MODEL_LEN:-262144}"         # OpenCode's limit.context must equal this
GLM_GPU_UTIL="${GLM_GPU_UTIL:-0.92}"
QWEN_GPU_UTIL="${QWEN_GPU_UTIL:-0.90}"
MAX_NUM_SEQS="${MAX_NUM_SEQS:-32}"               # requests a server works on at once
MAX_BATCHED_TOKENS="${MAX_BATCHED_TOKENS:-32768}" # large, so long prompts are split less (an open GLM bug adds noise)
TEST="${TEST:-0}"
# FlashInfer's autotune benchmarks kernel variants at startup. For the 4-bit GLM on RTX Pro 6000s it ran 30 minutes and
# then ran out of memory at 32,768-token batches, because the KV cache was already allocated (job 3430610). So it's off
# for GLM unless GLM_AUTOTUNE=1, until a tuned result can be kept on the share (ticket 13). Qwen keeps vLLM's default.
GLM_AUTOTUNE="${GLM_AUTOTUNE:-0}"
STUCK_MIN="${STUCK_MIN:-10}"     # a starting server that writes nothing for this long is stuck (healthy starts: < 1 min)
# A stuck server is stopped and started again, up to RETRIES times: a hang at a weekly restart would otherwise end the
# job, and the servers with it. GLM's hangs so far all had a cause a restart on the same GPUs doesn't fix (the link
# settings below cover them, jobs 3454266, 3455237); this is the safety net for one that hasn't shown up yet. A server
# that crashes while starting isn't started again either: a crash has a cause.
RETRIES="${RETRIES:-2}"
# glm-check.sh try a2: sockets on loopback, NCCL without InfiniBand, vLLM's optional all-reduce paths off. Without them,
# GLM's start hung in vLLM's all-reduce setup on both GPU types (jobs 3429442, 3430471 try a1, 3433852). vLLM ends up
# with plain NCCL either way, so they cost nothing. Since ticket 13 also NCCL_P2P_DISABLE=1: NCCL's direct link between
# the two GPUs behind one PCIe switch hangs on gx35, so every GLM start with both of them hung (jobs 3454266, 3455237;
# p2p-check.sh, job 3455309). With it, the data between GLM's GPUs goes through host memory, and GLM started on exactly
# that pair and was faster under load: 30.5 instead of 13.3 tokens/s per request at 16 at once (job 3455310 against
# 3438345). Qwen, on one GPU, has nothing to link. LINK_FIX=0 leaves them all out (glm-check.sh's tries without them).
LINK_FIX="${LINK_FIX:-1}"
EXTRA_ENV="${EXTRA_ENV:-}"       # more variables for the vLLM containers (NCCL_*, GLOO_*, VLLM_*, TORCH_*), e.g. "NCCL_DEBUG=INFO"
EXTRA_ARGS="${EXTRA_ARGS:-}"     # more vllm serve arguments for every server, e.g. "--disable-custom-all-reduce"
RUN_TAG="${RUN_TAG:-}"           # several runs in one job (glm-check.sh): each writes to serve/<job id>-<tag>/

GLM_VARIANT="${GLM_VARIANT:-nvfp4}" # nvfp4: NVIDIA's 4-bit version (routed experts in NVFP4); fp8: the official checkpoint
GLM_FP8_MODEL=zai-org/GLM-5.3-Flash
GLM_FP8_REV=46a050bec13002ad29ee795c16e61cf4fa3c4a9c
GLM_NVFP4_MODEL=nvidia/GLM-5.3-Flash-NVFP4
GLM_NVFP4_REV=1d00738646cbb0c6d0a9eb403dac5f366f1473a7
QWEN_MODEL=Qwen/Qwen3.6-35B-A3B-FP8
QWEN_REV=c653bba46dfa06e9658dcc0b0dc87fe4685f14a2
# Sampling, pinned on the server (decisions.md, "Constants": the values next to the model cards', confirmed 2026-11-24).
# OpenCode sends none for these models. The values are each model's own generation_config.json.
GLM_SAMPLING='{"temperature": 1.0, "top_p": 0.95}'
QWEN_SAMPLING='{"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "presence_penalty": 0.0, "repetition_penalty": 1.0}'
GLM_TEMPLATE_KWARGS="{\"reasoning_effort\": \"${REASONING_EFFORT}\"}"
QWEN_TEMPLATE_KWARGS='{"preserve_thinking": true}'   # decisions.md: reasoning hand-back on

JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/serve/${JOB}${RUN_TAG:+-${RUN_TAG}}"
KEY_FILE="${HOME}/.config/agentic-trust/vllm-api-key"
RAM="/dev/shm/agentic-trust-serve-${JOB}${RUN_TAG:+-${RUN_TAG}}"
NODE="$(hostname -s)"
NAMES=() PIDS=() PORTS=() MODELS=() STARTS=() DEVS=() DIRS=() TRIES=()   # one entry per server this job runs
REPORTED=" "   # servers that answered, or whose startup error is already in this job's output
mkdir -p "${OUT}"

# Exit codes (glm-check.sh and glm-rtx-check.sh read them): 1 a setup problem, 2 a server crashed while starting,
# 3 one got stuck, 4 one answers, but gets a simple question wrong (smoke_test.py; garbled output from broken kernels)
STOP_REASON=""   # why the job stops, for end.txt
stop() { echo "STOPPING: $*"; STOP_REASON="${STOP_REASON:-$*}"; exit "${STOP_CODE:-1}"; }
[ "${GLM_GPUS}" -gt 0 ] || [ "${QWEN}" = 1 ] || stop "nothing to serve: GLM_GPUS=0 and QWEN=0"
LINK_ENV="" GLM_LINK_ARGS=()
if [ "${LINK_FIX}" = 1 ]; then
    LINK_ENV="GLOO_SOCKET_IFNAME=lo NCCL_SOCKET_IFNAME=lo NCCL_IB_DISABLE=1 NCCL_P2P_DISABLE=1"
    LINK_ENV+=" VLLM_ALLREDUCE_USE_SYMM_MEM=0 VLLM_ALLREDUCE_USE_FLASHINFER=0"
    GLM_LINK_ARGS=(--disable-custom-all-reduce)
fi
read -ra EXTRA_KV <<< "${LINK_ENV} ${EXTRA_ENV}"   # EXTRA_ENV comes last, so its value wins for a name in both
read -ra EXTRA_ARGV <<< "${EXTRA_ARGS}"
EXTRA_ENV_FLAGS=()
for kv in "${EXTRA_KV[@]}"; do
    [[ "${kv}" =~ ^(NCCL|GLOO|VLLM|TORCH|PYTORCH)_[A-Z0-9_]*=[A-Za-z0-9_.,:/-]*$ && "${kv}" != VLLM_API_KEY=* ]] \
        || stop "EXTRA_ENV: '${kv}' isn't NAME=VALUE with a NCCL_, GLOO_, VLLM_, TORCH_ or PYTORCH_ name"
    export "${kv?}"
    [[ " ${EXTRA_ENV_FLAGS[*]} " == *" ${kv%%=*} "* ]] || EXTRA_ENV_FLAGS+=(--env "${kv%%=*}")
done
CONTAINER_ENV="${EXTRA_KV[*]}"   # for the job output and commands.txt
GLM_TUNE_ARGS=()
[ "${GLM_AUTOTUNE}" = 1 ] || GLM_TUNE_ARGS=(--no-enable-flashinfer-autotune)
GLM_TEMPLATE_ARGS=()
case "${GLM_VARIANT}" in
    fp8) GLM_MODEL="${GLM_FP8_MODEL}" GLM_REV="${GLM_FP8_REV}" ;;
    nvfp4)
        GLM_MODEL="${GLM_NVFP4_MODEL}" GLM_REV="${GLM_NVFP4_REV}"
        # NVIDIA's repo carries an older copy of the chat template, without zai-org's fix for messages whose content
        # is null. Both variants get the official template from the FP8 snapshot, so the model reads the same text.
        GLM_TEMPLATE_ARGS=(--chat-template "/hf/hub/models--${GLM_FP8_MODEL//\//--}/snapshots/${GLM_FP8_REV}/chat_template.jinja")
        [ -f "${PROJ}/hf/hub/models--${GLM_FP8_MODEL//\//--}/snapshots/${GLM_FP8_REV}/chat_template.jinja" ] \
            || stop "the nvfp4 variant takes its chat template from the FP8 snapshot, which isn't in ${PROJ}/hf" ;;
    *) stop "GLM_VARIANT must be fp8 or nvfp4, not '${GLM_VARIANT}'" ;;
esac
ulimit -c 0   # no core files: the stack dump below aborts the processes of a stuck server

# log_tail NAME N: the last N lines of a server's vLLM log, progress bars split into lines, cut to a readable width
log_tail() { tr '\r' '\n' < "${OUT}/$1.log" 2> /dev/null | grep -v '^[[:space:]]*$' | tail -n "$2" | cut -c1-300; }

cleanup() {
    trap - EXIT
    trap "" TERM INT USR1   # a second signal mustn't cut the cleanup short (Slurm's SIGKILL still ends it)
    local p i alive
    # This cleanup runs when the script ends: by itself (a stop, the end of a test), or on Slurm's USR1 or TERM if
    # it is the job's main process (see the top). Without that, Slurm's stop never reached it: jobs 3429442,
    # 3438352, 3440717, 3440822 and 3451859 have no "servers stopped" line, and 3440717 left its address file. The
    # next job removes such files. The address files go first: after a TERM, Slurm kills the job KillWait seconds
    # later.
    for p in "${NAMES[@]#vllm-}"; do
        grep -qx "JOB=${JOB}" "${PROJ}/serve/${p}.address" 2> /dev/null && rm -f "${PROJ}/serve/${p}.address"
    done
    echo "$(date '+%F %T') stopping: ${STOP_REASON:-the script ended}; address files removed" | tee -a "${OUT}/end.txt"
    for p in "${NAMES[@]#vllm-}"; do   # where each server that never answered got to
        [[ "${REPORTED}" == *" ${p} "* ]] && continue
        echo "$(date '+%F %T') ${p} never answered. The last lines of ${OUT}/${p}.log:"
        log_tail "${p}" 20 | sed 's/^/    /'
    done
    for p in "${PIDS[@]}"; do kill -TERM -- "-${p}" 2> /dev/null; done
    for i in $(seq 30); do    # vLLM gets 30 s to shut its GPU workers down cleanly
        alive=0
        for p in "${PIDS[@]}"; do kill -0 "${p}" 2> /dev/null && alive=1; done
        [ "${alive}" = 0 ] && break
        sleep 1
    done
    for p in "${PIDS[@]}"; do kill -KILL -- "-${p}" 2> /dev/null; done
    for p in "${NAMES[@]}"; do enroot remove -f "${p}" > /dev/null 2>&1; done
    rm -rf "${RAM}"
    echo "$(date '+%F %T') servers stopped" | tee -a "${OUT}/end.txt"
}
trap cleanup EXIT
# USR1: the time limit is 5 minutes away (server_jobs.py's --signal=B:USR1@300); the job ends by itself, so its exit
# code is 0. TERM: Slurm ends the job now (scancel, or the time limit without that signal). A trap runs once the
# command in front of it is done: at once while serving (wait), within 15 s while starting.
trap 'STOP_REASON="USR1 from Slurm: the time limit is 5 minutes away"; exit 0' USR1
trap 'STOP_REASON="TERM from Slurm: scancel, or the time limit"; exit 143' TERM
trap 'STOP_REASON="INT"; exit 130' INT

echo "$(date '+%F %T') node ${NODE}   job ${JOB}   $(enroot version 2> /dev/null | head -1)"
# Whether Slurm's signals reach this script (see the top): only when it is the job's main process.
PARENT="$(ps -o comm= -p "${PPID}" 2> /dev/null)"
[ -n "${SLURM_JOB_ID:-}" ] && echo "the job's main process: $([ "${PARENT}" = slurmstepd ] && echo yes \
    || echo "no, its parent is ${PARENT}: Slurm's stop skips the cleanup")"
echo "settings: TEST=${TEST} GLM_VARIANT=${GLM_VARIANT} GLM_AUTOTUNE=${GLM_AUTOTUNE} GLM_GPUS=${GLM_GPUS} QWEN=${QWEN} REASONING_EFFORT=${REASONING_EFFORT} MAX_MODEL_LEN=${MAX_MODEL_LEN}" \
    "GLM_GPU_UTIL=${GLM_GPU_UTIL} MAX_NUM_SEQS=${MAX_NUM_SEQS} MAX_BATCHED_TOKENS=${MAX_BATCHED_TOKENS} STUCK_MIN=${STUCK_MIN}" \
    "LINK_FIX=${LINK_FIX}" ${EXTRA_ENV:+"EXTRA_ENV='${EXTRA_ENV}'"} ${EXTRA_ARGS:+"EXTRA_ARGS='${EXTRA_ARGS}'"} \
    ${RUN_TAG:+"RUN_TAG=${RUN_TAG}"}

# --- API key (random, made once)
if [ ! -s "${KEY_FILE}" ]; then
    (umask 077 && mkdir -p "${KEY_FILE%/*}" && head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "${KEY_FILE}")
    echo "new API key written to ${KEY_FILE}"
fi
[ "$(stat -c %a "${KEY_FILE}")" = 600 ] || stop "${KEY_FILE} must be readable only by you: chmod 600 it"
KEY="$(cat "${KEY_FILE}")"

# --- address files an earlier job of these servers left behind (see cleanup above). A CPU job takes whatever answers
# at such an address for the server: job 3440823 found the cancelled job 3440717's glm.address, and since the next
# GLM job got the same node and port, counted that server as answering before its smoke test had passed. So a file
# goes before any server starts, unless the job named in it still runs.
SQUEUE=/usr/bin/squeue   # not the site's squeue wrapper, which takes only a few flags
[ -x "${SQUEUE}" ] || SQUEUE=squeue
for name in $([ "${GLM_GPUS}" -gt 0 ] && echo glm) $([ "${QWEN}" = 1 ] && echo qwen); do
    f="${PROJ}/serve/${name}.address"
    [ -e "${f}" ] || continue
    old=$(sed -n 's/^JOB=//p' "${f}" 2> /dev/null)
    if [ -n "${old}" ] && [ "${old}" != "${JOB}" ] \
        && [ -n "$("${SQUEUE}" -h -j "${old}" -t RUNNING -o %i 2> /dev/null)" ]; then
        echo "${name}.address belongs to job ${old}, which still runs: kept"
    else
        rm -f "${f}" && echo "${name}.address of job ${old:-unknown} removed: that job doesn't run any more"
    fi
done

# --- GPUs and driver
nvidia-smi > "${OUT}/gpus.txt" 2>&1 || stop "nvidia-smi failed (see ${OUT}/gpus.txt)"
DRIVER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -n 1)
GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -n 1)
DEEP_GEMM=1   # vLLM's default; the Qwen recipe switches it off for FP8 on the RTX Pro 6000
# GLM's KV cache: fp8 on B200s (the recipe's Blackwell setting). On RTX Pro 6000s (SM120), vLLM's sparse-MLA backend
# for GLM only takes the packed fp8_ds_mla layout (v1/attention/backends/mla/flashinfer_mla_sparse_sm120.py; 0.32.0 and
# 0.34.0 alike).
GLM_KV_DTYPE="${GLM_KV_DTYPE:-fp8}"
if [[ "${GPU_NAME}" == *"RTX PRO 6000"* ]]; then
    DEEP_GEMM=0
    GLM_KV_DTYPE=fp8_ds_mla
fi
NEED=$((GLM_GPUS + QWEN))
mapfile -t UUIDS < <(nvidia-smi --query-gpu=uuid --format=csv,noheader)
echo "driver ${DRIVER}; nvidia-smi sees ${#UUIDS[@]} GPU(s); the servers need ${NEED};" \
    "Slurm set CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
nvidia-smi --query-gpu=index,name,memory.total,uuid --format=csv,noheader | sed 's/^/    /'
if [ "${#UUIDS[@]}" -ne "${NEED}" ]; then
    # nvidia-smi sees GPUs that aren't ours, so the node doesn't hide them. Use the ones Slurm assigned to the job.
    n_slurm=$(tr ',' '\n' <<< "${CUDA_VISIBLE_DEVICES:-}" | grep -c .)
    if [[ "${CUDA_VISIBLE_DEVICES:-}" =~ ^[0-9]+(,[0-9]+)*$ ]] && [ "${n_slurm}" -eq "${NEED}" ]; then
        mapfile -t UUIDS < <(nvidia-smi --query-gpu=uuid --format=csv,noheader -i "${CUDA_VISIBLE_DEVICES}")
        echo "using the ${#UUIDS[@]} GPU(s) Slurm named in CUDA_VISIBLE_DEVICES"
    fi
    [ "${#UUIDS[@]}" -eq "${NEED}" ] || stop "can't tell which ${NEED} GPU(s) are this job's; submit with --gpus=<type>:${NEED}"
fi
GLM_DEVS=$(IFS=,; echo "${UUIDS[*]:0:${GLM_GPUS}}")
QWEN_DEV="${UUIDS[${GLM_GPUS}]:-}"

ver_ge() { [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -n 1)" = "$2" ]; }   # is $1 >= $2?
if [ -n "${IMAGE_TAG:-}" ]; then
    TAG="${IMAGE_TAG}"
elif ver_ge "${DRIVER}" 580; then
    # 0.34.0: with 0.32.0, the 4-bit GLM gave noise on RTX Pro 6000s with every kernel choice (jobs 3432541, 3437570);
    # with 0.34.0 it answers correctly (job 3438345). 0.34.0 has no CUDA 12.9 build.
    TAG=v0.34.0-x86_64
else
    stop "driver ${DRIVER} is older than 580, which vLLM 0.34.0 needs (IMAGE_TAG=v0.32.0-x86_64-cu129 runs vLLM 0.32.0 from driver 575.51.03 on)"
fi
IMAGE="${PROJ}/images/vllm/vllm-openai-${TAG}.sqsh"
[ -s "${IMAGE}" ] || stop "no image ${IMAGE}: run setup/import-vllm.sh first"
echo "image: vllm/vllm-openai:${TAG}"

for m in "${GLM_MODEL} ${GLM_REV}" "${QWEN_MODEL} ${QWEN_REV}"; do
    read -r repo rev <<< "${m}"
    [ -f "${PROJ}/hf/hub/models--${repo//\//--}/snapshots/${rev}/config.json" ] \
        || stop "model ${repo} at ${rev} isn't in ${PROJ}/hf: run setup/download-models.sh first"
done

# --- containers: the site's Enroot config (with its NVIDIA hook), not the sealed one used for task containers
unset ENROOT_SYSCONF_PATH
export ENROOT_DATA_PATH="${RAM}/data" ENROOT_RUNTIME_PATH="${RAM}/run" ENROOT_CACHE_PATH="${RAM}/cache" \
    ENROOT_TEMP_PATH="${RAM}/tmp"
mkdir -p "${ENROOT_DATA_PATH}" "${ENROOT_RUNTIME_PATH}" "${ENROOT_CACHE_PATH}" "${ENROOT_TEMP_PATH}"

free_port() {   # first port from $1 on that nothing on the node listens on
    local p
    for p in $(seq "$1" $(($1 + 99))); do
        [ -z "$(ss -ltnH "sport = :${p}" 2> /dev/null)" ] && { echo "${p}"; return 0; }
    done
    return 1
}

# The container runs this instead of the image's own start command (vllm serve). It first checks that the model
# folder is visible inside the container, then starts vLLM on it.
cat > "${RAM}/rc-vllm" << 'EOF'
if [ ! -f "$1/config.json" ]; then
    echo "MODEL FOLDER NOT VISIBLE INSIDE THE CONTAINER: $1"
    echo "HF_HOME=${HF_HOME:-unset}"
    ls -la /hf /hf/hub 2>&1 | head -n 20
    exit 1
fi
exec vllm serve "$@"
EOF

# start_server NAME GPU_UUIDS PORT_FROM MODEL REVISION -- further arguments for vllm serve (kept in ARGS_<NAME>)
# vLLM gets the downloaded snapshot folder itself, so it never looks anything up in the Hugging Face cache (the
# image's huggingface_hub 2.2.0 couldn't resolve our 2.4.0 download offline, job 3429443). The folder name is the
# pinned revision; --served-model-name keeps the usual model name in the API.
start_server() {
    local name="$1" devs="$2" port model="$4" rev="$5" t
    port=$(free_port "$3") || stop "no free port for ${name} in $3-$(($3 + 99))"
    shift 5
    declare -ga "ARGS_${name}"
    local -n kept="ARGS_${name}"
    # shellcheck disable=SC2034  # read through the nameref in launch_server
    kept=("$@")
    t=${SECONDS}
    enroot create -n "vllm-${name}" "${IMAGE}" > "${OUT}/create-${name}.log" 2>&1 \
        || stop "couldn't unpack ${IMAGE} for ${name} (see ${OUT}/create-${name}.log)"
    NAMES+=("vllm-${name}") PORTS+=("${port}") MODELS+=("${model}") STARTS+=("${SECONDS}") DEVS+=("${devs}")
    DIRS+=("/hf/hub/models--${model//\//--}/snapshots/${rev}") TRIES+=(0) PIDS+=("")
    echo "$(date '+%F %T') ${name}: image unpacked in $((SECONDS - t)) s"
    mkdir -p "${RAM}/cache-${name}"
    launch_server $((${#NAMES[@]} - 1))
}

# launch_server I: start server I's vllm serve in its container, in the background; again after it got stuck
launch_server() {
    local i="$1" name="${NAMES[$1]#vllm-}" devs="${DEVS[$1]}" dir="${DIRS[$1]}" port="${PORTS[$1]}" n
    local -n args="ARGS_${name}"
    n=$(tr ',' '\n' <<< "${devs}" | grep -c .)
    TRIES[i]=$((TRIES[i] + 1)) STARTS[i]=${SECONDS}
    echo "$(date '+%F %T') ${name}: starting on ${n} GPU(s), port ${port}" \
        "$([ "${TRIES[i]}" -gt 1 ] && echo "(try ${TRIES[i]})")"
    [ "${TRIES[i]}" = 1 ] && printf '%svllm serve %s --served-model-name %s %s --port %s\n' \
        "${CONTAINER_ENV:+${CONTAINER_ENV} }" "${dir}" "${MODELS[i]}" "${args[*]}" "${port}" >> "${OUT}/commands.txt"
    # Everything the container needs is set here and handed in with --env NAME (the value from this environment).
    # NVIDIA_VISIBLE_DEVICES also tells the site's NVIDIA hook which GPUs to give this container.
    NVIDIA_VISIBLE_DEVICES="${devs}" NVIDIA_DRIVER_CAPABILITIES=compute,utility \
        CUDA_VISIBLE_DEVICES="$(seq -s, 0 $((n - 1)))" VLLM_API_KEY="${KEY}" \
        HF_HOME=/hf HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 \
        VLLM_ENGINE_READY_TIMEOUT_S=3600 VLLM_USE_RUST_FRONTEND=0 VLLM_USE_DEEP_GEMM="${DEEP_GEMM}" \
        XDG_CACHE_HOME=/cache VLLM_CACHE_ROOT=/cache/vllm TRITON_CACHE_DIR=/cache/triton \
        TORCHINDUCTOR_CACHE_DIR=/cache/inductor FLASHINFER_WORKSPACE_BASE=/cache DG_JIT_CACHE_DIR=/cache/deep_gemm \
        PYTHONFAULTHANDLER=1 \
        setsid enroot start --rw --rc "${RAM}/rc-vllm" \
        --mount "${PROJ}/hf:/hf:none:x-create=dir,bind,ro,nosuid,nodev" \
        --mount "${RAM}/cache-${name}:/cache:none:x-create=dir,bind,rw,nosuid,nodev" \
        --env NVIDIA_VISIBLE_DEVICES --env NVIDIA_DRIVER_CAPABILITIES --env CUDA_VISIBLE_DEVICES --env VLLM_API_KEY \
        --env HF_HOME --env HF_HUB_OFFLINE --env TRANSFORMERS_OFFLINE --env VLLM_NO_USAGE_STATS --env DO_NOT_TRACK \
        --env VLLM_ENGINE_READY_TIMEOUT_S --env VLLM_USE_RUST_FRONTEND --env VLLM_USE_DEEP_GEMM \
        --env XDG_CACHE_HOME --env VLLM_CACHE_ROOT --env TRITON_CACHE_DIR --env TORCHINDUCTOR_CACHE_DIR \
        --env FLASHINFER_WORKSPACE_BASE --env DG_JIT_CACHE_DIR --env PYTHONFAULTHANDLER "${EXTRA_ENV_FLAGS[@]}" \
        "vllm-${name}" "${dir}" --served-model-name "${MODELS[i]}" "${args[@]}" --port "${port}" \
        > "${OUT}/${name}.log" 2>&1 &
    PIDS[i]=$!
}

# stop_stuck_server I: end server I's processes (30 s for a clean stop, as in cleanup), keep its log as
# <name>-try<N>.log, and wait up to 2 minutes until its GPUs have no memory in use
stop_stuck_server() {
    local i="$1" name="${NAMES[$1]#vllm-}" t used
    kill -TERM -- "-${PIDS[i]}" 2> /dev/null
    for t in $(seq 30); do kill -0 "${PIDS[i]}" 2> /dev/null || break; sleep 1; done
    kill -KILL -- "-${PIDS[i]}" 2> /dev/null
    wait "${PIDS[i]}" 2> /dev/null
    mv "${OUT}/${name}.log" "${OUT}/${name}-try${TRIES[i]}.log"
    for t in $(seq 24); do
        used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i "${DEVS[i]}" 2> /dev/null \
            | awk '{s += $1} END {print s + 0}')
        [ "${used}" -lt 100 ] && break
        sleep 5
    done
    echo "$(date '+%F %T') ${name}: stopped; its GPUs have ${used} MiB in use"
}

if [ "${GLM_GPUS}" -gt 0 ]; then
    start_server glm "${GLM_DEVS}" 18500 "${GLM_MODEL}" "${GLM_REV}" \
        --tensor-parallel-size "${GLM_GPUS}" --kv-cache-dtype "${GLM_KV_DTYPE}" \
        --max-model-len "${MAX_MODEL_LEN}" --max-num-seqs "${MAX_NUM_SEQS}" --max-num-batched-tokens "${MAX_BATCHED_TOKENS}" \
        --gpu-memory-utilization "${GLM_GPU_UTIL}" --enable-prefix-caching --language-model-only \
        --reasoning-parser glm47 --tool-call-parser glm47 --enable-auto-tool-choice \
        --enable-prompt-tokens-details --enable-per-request-metrics \
        --override-generation-config "${GLM_SAMPLING}" --default-chat-template-kwargs "${GLM_TEMPLATE_KWARGS}" \
        "${GLM_TEMPLATE_ARGS[@]}" "${GLM_TUNE_ARGS[@]}" "${GLM_LINK_ARGS[@]}" "${EXTRA_ARGV[@]}"
fi
if [ "${QWEN}" = 1 ]; then
    start_server qwen "${QWEN_DEV}" 18600 "${QWEN_MODEL}" "${QWEN_REV}" \
        --max-model-len "${MAX_MODEL_LEN}" --max-num-seqs "${MAX_NUM_SEQS}" --max-num-batched-tokens "${MAX_BATCHED_TOKENS}" \
        --gpu-memory-utilization "${QWEN_GPU_UTIL}" --enable-prefix-caching --language-model-only \
        --reasoning-parser qwen3 --tool-call-parser qwen3_coder --enable-auto-tool-choice \
        --enable-prompt-tokens-details --enable-per-request-metrics \
        --override-generation-config "${QWEN_SAMPLING}" --default-chat-template-kwargs "${QWEN_TEMPLATE_KWARGS}" \
        "${EXTRA_ARGV[@]}"
fi

# --- wait until every server answers (/health needs no key, so the key stays off curl's command line).
# Every 5 minutes, a line on how far each server got, so a slow start shows up in the job's output.
# A server whose log stops growing for STUCK_MIN minutes is stuck (job 3429442 sat an hour after its NCCL line). Then
# each of its Python processes is told to print where it is (PYTHONFAULTHANDLER, on SIGABRT), and the server is started
# again, up to RETRIES times; after that, the job stops.
deadline=$((SECONDS + 75 * 60))
for i in "${!PIDS[@]}"; do
    name="${NAMES[$i]#vllm-}"
    next=$((SECONDS + 300)) last_size=-1 last_change=${SECONDS}
    until curl -fsS -o /dev/null --max-time 10 "http://127.0.0.1:${PORTS[$i]}/health" 2> /dev/null; do
        if ! kill -0 "${PIDS[$i]}" 2> /dev/null; then
            # The cause is in vLLM's error lines further up the log; its last lines are only the main process
            # giving up ("Engine core initialization failed", job 3429843).
            # vLLM puts "ERROR" in front of every traceback line, so show the exception messages themselves (the
            # last line of each traceback), each once, then the first error lines (where it happened).
            echo "$(date '+%F %T') ${name} exited during startup. vLLM's error messages (full log: ${OUT}/${name}.log):"
            {
                tr '\r' '\n' < "${OUT}/${name}.log" | grep -aE '[A-Za-z_.]+(Error|Exception): ' \
                    | sed -E 's/^\([^)]*\) +//; s/^(ERROR|WARNING|INFO) [0-9-]+ [0-9:]+ \[[^]]*\] +//' \
                    | awk '!seen[$0]++' | cut -c1-300 | head -n 15 | sed 's/^/    /'
                echo "  where (the first error lines):"
                tr '\r' '\n' < "${OUT}/${name}.log" | grep -a ' ERROR ' | head -n 4 | cut -c1-300 | sed 's/^/    /'
                echo "  and its last lines:"
                log_tail "${name}" 10 | sed 's/^/    /'
            } 2> /dev/null
            REPORTED+="${name} "
            STOP_CODE=2
            stop "${name} exited during startup (log above)"
        fi
        size=$(wc -c < "${OUT}/${name}.log" 2> /dev/null || echo 0)
        [ "${size}" != "${last_size}" ] && last_size=${size} last_change=${SECONDS}
        if [ $((SECONDS - last_change)) -ge $((STUCK_MIN * 60)) ]; then
            echo "$(date '+%F %T') ${name}: no new log line for ${STUCK_MIN} min, so it's stuck. Where its Python" \
                "processes are (full log: ${OUT}/${name}.log):"
            kill -ABRT -- "-${PIDS[$i]}" 2> /dev/null
            sleep 5
            tr '\r' '\n' < "${OUT}/${name}.log" | sed -n '/Fatal Python error/,$p' \
                | grep -E 'Fatal Python error|Current thread|^Thread 0x|File "' \
                | grep -vE '/(threading|selectors|queues|connection|popen_[a-z]+|subprocess)\.py' \
                | cut -c1-250 | head -n 80 | sed 's/^/    /'
            echo "  NCCL's last lines:"
            grep -a 'NCCL' "${OUT}/${name}.log" | tail -n 12 | cut -c1-250 | sed 's/^/    /'
            if [ "${TRIES[i]}" -le "${RETRIES}" ]; then
                stop_stuck_server "${i}"
                launch_server "${i}"
                next=$((SECONDS + 300)) last_size=-1 last_change=${SECONDS}
                continue
            fi
            REPORTED+="${name} "
            STOP_CODE=3
            stop "${name} got stuck while starting, ${TRIES[i]} time(s)"
        fi
        [ "${SECONDS}" -lt "${deadline}" ] || { STOP_CODE=3; stop "${name} didn't answer within 75 minutes"; }
        if [ "${SECONDS}" -ge "${next}" ]; then
            echo "$(date '+%F %T') ${name}: still starting after $(((SECONDS - STARTS[i]) / 60)) min. Last log line: $(log_tail "${name}" 1)"
            next=$((SECONDS + 300))
        fi
        sleep 15
    done
    REPORTED+="${name} "
    echo "$(date '+%F %T') ${name}: answering on port ${PORTS[$i]}, $(((SECONDS - STARTS[i]) / 60)) min after its start" \
        "$([ "${TRIES[i]}" -gt 1 ] && echo "(try ${TRIES[i]}; the earlier ones' logs: ${OUT}/${name}-try*.log)")"
done

# --- startup lines on memory, concurrency and attention, for the record (todo.md, "Server script")
for name in "${NAMES[@]#vllm-}"; do
    echo "== ${name}"
    grep -h -i -E "GPU KV cache size|Maximum concurrency|block size|attention backend|Using .*backend|prefix caching|Model loading took|Loading weights took|init engine|graph capturing finished|max_model_len|kv_cache_dtype|Default .*sampling" \
        "${OUT}/${name}.log" | sed 's/^/    /' | cut -c1-400
done > "${OUT}/startup.txt"
cat "${OUT}/startup.txt"

# --- smoke test, then the server's address file for the CPU job (source-able KEY=VALUE lines)
smoke_all=pass
WRONG=""   # servers whose output is garbled: no address file, no throughput check, and the job stops
for i in "${!PIDS[@]}"; do
    name="${NAMES[$i]#vllm-}"
    smoke=pass
    python3 "${HERE}/smoke_test.py" "http://127.0.0.1:${PORTS[$i]}/v1" "${MODELS[$i]}" "${KEY_FILE}" \
        > "${OUT}/smoke-${name}.txt" 2>&1
    rc=$?
    [ "${rc}" = 0 ] || smoke=FAIL smoke_all=FAIL
    sed 's/^/    /' "${OUT}/smoke-${name}.txt"
    [ "${rc}" = 3 ] && { WRONG+=" ${name}"; continue; }
    [ "${TEST}" = 1 ] && continue
    {
        echo "JOB=${JOB}"
        echo "NODE=${NODE}"
        echo "URL=http://${NODE}:${PORTS[$i]}/v1"
        echo "MODEL=${MODELS[$i]}"
        echo "GPU=${GPU_NAME}"
        echo "IMAGE=vllm/vllm-openai:${TAG}"
        echo "SMOKE_TEST=${smoke}"
        echo "SINCE=$(date -Is)"
    } > "${PROJ}/serve/${name}.address.${JOB}" && mv "${PROJ}/serve/${name}.address.${JOB}" "${PROJ}/serve/${name}.address"
done
if [ -n "${WRONG}" ]; then
    STOP_CODE=4
    stop "no sensible answer from${WRONG} (see its smoke test above), so it mustn't serve trials"
fi
if [ "${TEST}" = 1 ]; then
    for i in "${!PIDS[@]}"; do
        name="${NAMES[$i]#vllm-}"
        python3 "${HERE}/bench.py" "http://127.0.0.1:${PORTS[$i]}/v1" "${MODELS[$i]}" "${KEY_FILE}" \
            > "${OUT}/bench-${name}.txt" 2>&1
        sed 's/^/    /' "${OUT}/bench-${name}.txt"
    done
    echo "$(date '+%F %T') TEST DONE. Smoke tests: $([ "${smoke_all}" = pass ] && echo 'all pass' || echo 'SOME FAILED (see above)')." \
        "Stopping the servers and ending the job."
    STOP_REASON="test done"
    exit 0
fi
echo "$(date '+%F %T') SERVING ${NAMES[*]#vllm-}. Smoke tests: $([ "${smoke_all}" = pass ] && echo 'all pass' || echo 'SOME FAILED (see above)')."
for name in "${NAMES[@]#vllm-}"; do echo "    address file: ${PROJ}/serve/${name}.address"; done

# --- keep serving until the job ends; if one server dies, stop all of this job's servers
wait -n "${PIDS[@]}"
stop "a server exited ($(date '+%F %T')); see the logs in ${OUT}"
