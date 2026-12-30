#!/usr/bin/env bash
# GPU job: find settings under which GLM starts on this job's B200s, then measure it, first the FP8 checkpoint and
# then NVIDIA's 4-bit version on the same GPUs (ticket 05). Submit it yourself; serve/README.md has the command.
#
# Why: on 2 B200s (job 3429442), GLM hung while vLLM linked the two GPUs. Its last log line was "vLLM is using nccl",
# then nothing for an hour. On RTX Pro 6000s, which have no NVLink, the same step took a second. On NVLink GPUs vLLM
# also sets up its own fast all-reduce paths (custom all-reduce, torch symmetric memory, FlashInfer), and NCCL tries
# NVLink SHARP. One of these, or the sockets the processes use to find each other, hangs.
#
# FP8 tries, each one serve.sh test run with one more thing switched off, until GLM gets past the hang:
#   a1  as before, with NCCL's own log on. If it gets stuck again, the job output shows each Python process's stack:
#       the step that hangs.
#   a2  sockets on loopback (one node needs no network), NCCL without InfiniBand, vLLM's own all-reduce paths off.
#   a3  also NCCL's NVLink SHARP and cuMem off.
#   a4  also NCCL's direct GPU-to-GPU copies off: data goes through host memory. Slow; a last resort.
# A try that hangs is stopped after STUCK_MIN minutes without a new log line (a healthy start has gaps under 1 min).
# If GLM gets past the hang but finds no GPU memory left for the KV cache (RTX job 3429843: -1.54 GiB), the same try
# runs once more with GLM_GPU_UTIL=0.97 and MAX_BATCHED_TOKENS=16384 (smaller prefill chunks need less scratch memory).
#
# Then, if the FP8 model got past the hang, the 4-bit model (GLM_VARIANT=nvfp4, try "n") runs with the same link
# settings, provided it's downloaded and at least 25 minutes of the job are left. So both versions are measured on the
# same GPUs. Every try that starts runs the smoke test, and bench.py if the model answers its first question
# correctly (serve.sh exits 4 if not: garbled output). Each try writes to serve/<job id>-<try>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JOB="${SLURM_JOB_ID:-$$}"
GLM_GPUS="${GLM_GPUS:-2}"
STUCK_MIN="${STUCK_MIN:-8}"
GLM_GPU_UTIL="${GLM_GPU_UTIL:-0.95}"   # as in the first B200 test; vLLM may use this share of each GPU's memory
NVFP4_SNAPSHOT="${PROJ}/hf/hub/models--nvidia--GLM-5.3-Flash-NVFP4/snapshots/1d00738646cbb0c6d0a9eb403dac5f366f1473a7"
OOM='No available memory for the cache blocks|CUDA out of memory'

base="NCCL_DEBUG=INFO"
a2="${base} GLOO_SOCKET_IFNAME=lo NCCL_SOCKET_IFNAME=lo NCCL_IB_DISABLE=1 VLLM_ALLREDUCE_USE_SYMM_MEM=0 VLLM_ALLREDUCE_USE_FLASHINFER=0"
a3="${a2} NCCL_NVLS_ENABLE=0 NCCL_CUMEM_ENABLE=0"
a4="${a3} NCCL_P2P_DISABLE=1"
TRIES=("a1|${base}|" "a2|${a2}|--disable-custom-all-reduce" "a3|${a3}|--disable-custom-all-reduce"
    "a4|${a4}|--disable-custom-all-reduce")

# try TAG EXTRA_ENV EXTRA_ARGS [more settings]: one serve.sh test run; returns serve.sh's exit code. serve.sh has since
# made try a2's settings and vLLM 0.34.0 its defaults; LINK_FIX=0 and IMAGE_TAG keep the tries as they ran (job 3430471).
try() {
    local tag="$1" env="$2" args="$3"
    shift 3
    echo
    echo "=== $(date '+%F %T') try ${tag}: EXTRA_ENV='${env}' EXTRA_ARGS='${args}' $*"
    env TEST=1 QWEN=0 GLM_VARIANT=fp8 GLM_GPUS="${GLM_GPUS}" GLM_GPU_UTIL="${GLM_GPU_UTIL}" STUCK_MIN="${STUCK_MIN}" \
        LINK_FIX=0 IMAGE_TAG=v0.32.0-x86_64 RETRIES=0 RUN_TAG="${tag}" EXTRA_ENV="${env}" EXTRA_ARGS="${args}" "$@" \
        bash "${HERE}/serve.sh"
}

# After a stopped try, wait until the GPUs' memory is free again, so the next try doesn't start short of memory
gpus_free() {
    local i used
    for i in $(seq 60); do
        used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -n | tail -n 1)
        [ "${used:-0}" -lt 2000 ] && return 0
        sleep 2
    done
    echo "=== RESULT: GPU memory still in use 2 minutes after the try stopped (${used} MiB); not trying further"
    exit 1
}

# Minutes until this job's time limit ("[days-]h:mm:ss" or "m:ss" from Slurm); 999 outside Slurm or without a limit
minutes_left() {
    local sq=/usr/bin/squeue left
    [ -x "${sq}" ] || sq=squeue
    left=$("${sq}" -h -j "${JOB}" -o %L 2> /dev/null)
    awk -v l="${left}" 'BEGIN { d = 0; if (index(l, "-")) { split(l, a, "-"); d = a[1]; l = a[2] }
        n = split(l, b, ":"); m = (n == 3) ? b[1] * 60 + b[2] : (n == 2) ? b[1] : 999; print d * 1440 + m }'
}

echo "$(date '+%F %T') glm-check: job ${JOB} on $(hostname -s), GLM on ${GLM_GPUS} GPU(s), stuck after ${STUCK_MIN} min"
fp8_result="GLM got stuck in every try"
fp8_rc=3
link=""   # "EXTRA_ENV|EXTRA_ARGS" of the try that got past the hang
for t in "${TRIES[@]}"; do
    IFS='|' read -r tag env args <<< "${t}"
    try "${tag}" "${env}" "${args}"
    fp8_rc=$?
    if [ "${fp8_rc}" = 3 ]; then
        echo "=== try ${tag} got stuck"
        gpus_free
        continue
    fi
    if [ "${fp8_rc}" = 0 ]; then
        fp8_result="GLM started with try ${tag} (EXTRA_ENV='${env}' EXTRA_ARGS='${args}')"
        link="${env}|${args}"
    elif [ "${fp8_rc}" = 2 ] && grep -aqE "${OOM}" "${PROJ}/serve/${JOB}-${tag}/glm.log"; then
        link="${env}|${args}"
        echo "=== try ${tag} got past the hang but ran out of GPU memory; once more with more memory for vLLM"
        gpus_free
        try "${tag}m" "${env}" "${args}" GLM_GPU_UTIL=0.97 MAX_BATCHED_TOKENS=16384
        fp8_rc=$?
        if [ "${fp8_rc}" = 0 ]; then
            fp8_result="GLM started with try ${tag}m (EXTRA_ENV='${env}' EXTRA_ARGS='${args}' GLM_GPU_UTIL=0.97 MAX_BATCHED_TOKENS=16384)"
        elif [ "${fp8_rc}" = 4 ]; then
            fp8_result="GLM started with try ${tag}m, but its output is garbled (see the start of its text above)"
        elif grep -aqE "${OOM}" "${PROJ}/serve/${JOB}-${tag}m/glm.log"; then
            fp8_result="GLM got past the hang with try ${tag}, but doesn't fit on ${GLM_GPUS} of these GPUs, even at 0.97"
        else
            fp8_result="try ${tag}m stopped (exit ${fp8_rc}); see above"
        fi
    elif [ "${fp8_rc}" = 4 ]; then
        fp8_result="GLM started with try ${tag} (EXTRA_ENV='${env}' EXTRA_ARGS='${args}'), but its output is garbled (see the start of its text above)"
        link="${env}|${args}"
    elif [ "${fp8_rc}" = 2 ]; then
        fp8_result="try ${tag} got past the hang, then crashed for another reason (see above)"
        link="${env}|${args}"
    else
        fp8_result="try ${tag} stopped (exit ${fp8_rc}) before GLM started; see above"
    fi
    break
done
echo
echo "=== RESULT FP8: ${fp8_result}"

nvfp4_rc=""
if [ -z "${link}" ]; then
    echo "=== RESULT NVFP4: not tried, because the FP8 model never got past the hang"
elif [ ! -f "${NVFP4_SNAPSHOT}/config.json" ]; then
    echo "=== RESULT NVFP4: not tried, because it isn't downloaded (setup/download-models.sh with ONLY=nvidia/GLM-5.3-Flash-NVFP4)"
elif [ "$(minutes_left)" -lt 25 ]; then
    echo "=== RESULT NVFP4: not tried, because only $(minutes_left) minutes of the job are left"
else
    IFS='|' read -r env args <<< "${link}"
    gpus_free
    try n "${env}" "${args}" GLM_VARIANT=nvfp4
    nvfp4_rc=$?
    echo
    echo "=== RESULT FP8: ${fp8_result}"
    case "${nvfp4_rc}" in
        0) echo "=== RESULT NVFP4: GLM-NVFP4 started with the same settings (try n)" ;;
        2) echo "=== RESULT NVFP4: GLM-NVFP4 crashed while starting (see above)" ;;
        3) echo "=== RESULT NVFP4: GLM-NVFP4 got stuck while starting (see above)" ;;
        4) echo "=== RESULT NVFP4: GLM-NVFP4 started, but its output is garbled (see the start of its text above)" ;;
        *) echo "=== RESULT NVFP4: try n stopped (exit ${nvfp4_rc}); see above" ;;
    esac
fi
[ "${fp8_rc}" = 0 ] || [ "${nvfp4_rc}" = 0 ]
