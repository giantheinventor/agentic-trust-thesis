#!/usr/bin/env bash
# GPU job: find a setup under which the 4-bit GLM (nvidia/GLM-5.3-Flash-NVFP4) answers correctly on 4 RTX Pro 6000s,
# then measure it (ticket 05). Submit it yourself; serve/README.md has the command.
#
# Why: with vLLM 0.32.0 the 4-bit GLM starts and fits here (KV cache 3.39M tokens), but writes only "!", token 0,
# which is what comes out when the computation gives invalid numbers (NaN). That happened with vLLM's own kernels
# and with Marlin for the experts and for all 4-bit layers (jobs 3432541, 3437570). The same checkpoint answers
# correctly on B200s (job 3430471), so a part that runs only on this GPU family is broken in 0.32.0.
# vLLM 0.34.0 (2026-11-16) has two fixes for NVFP4 NaN and garbage output on this GPU family (vllm#63382, #61755), and
# vLLM ran this very checkpoint correctly on DGX Spark, the same GPU family, at the end of October (#62956).
#
# Tries, each one serve.sh test run, until GLM answers "What is 17 + 25?" correctly (smoke_test.py's first check):
#   n34   vLLM 0.34.0, its own kernel choice
#   n34m  vLLM 0.34.0, the experts on Marlin (--moe-backend marlin), the kernel others found clean on this GPU family
#   e32   vLLM 0.32.0, Marlin for all 4-bit layers, and --enforce-eager: no compiled graphs, no fused kernels. Only a
#         diagnosis, since eager mode is about 5 times slower. If this one answers correctly, the bug is in what 0.32.0
#         compiles; if not, it's in a kernel that runs either way (most likely the attention)
# The first try that answers correctly also runs the rest of the smoke test and bench.py. Each try writes to
# serve/<job id>-<try>/.
# Every try uses the settings that got GLM past the startup hang (glm-check.sh try a2, jobs 3430471 and 3437570).
#
# Result, job 3438345 (2026-11-22): try n34 answered correctly and passed the whole smoke test, so vLLM 0.34.0 fixes it.
# serve.sh has since made vLLM 0.34.0 and try a2's settings its defaults.

set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JOB="${SLURM_JOB_ID:-$$}"
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
# glm-check.sh try a2: sockets on loopback, NCCL without InfiniBand, vLLM's own all-reduce paths off. vLLM ends up
# using plain NCCL anyway (job 3432541 too), so this only skips the probing that hangs.
A2_ENV="NCCL_DEBUG=INFO GLOO_SOCKET_IFNAME=lo NCCL_SOCKET_IFNAME=lo NCCL_IB_DISABLE=1 VLLM_ALLREDUCE_USE_SYMM_MEM=0 VLLM_ALLREDUCE_USE_FLASHINFER=0"
A2_ARGS="--disable-custom-all-reduce"
TRIES=(
    "n34|v0.34.0-x86_64|"
    "n34m|v0.34.0-x86_64|--moe-backend marlin"
    "e32|v0.32.0-x86_64|--moe-backend marlin --linear-backend marlin --enforce-eager"
)

# After a try, wait until the GPUs' memory is free again, so the next try doesn't start short of memory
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

echo "$(date '+%F %T') glm-rtx-check: job ${JOB} on $(hostname -s)"
[ -s "${PROJ}/images/vllm/vllm-openai-v0.34.0-x86_64.sqsh" ] \
    || { echo "=== RESULT: the vLLM 0.34.0 image isn't on the share yet; run setup/import-vllm.sh first"; exit 1; }
result="the output was garbled in every try, so the RTX Pro 6000s are out for the 4-bit GLM"
rc=4
for t in "${TRIES[@]}"; do
    IFS='|' read -r tag image args <<< "${t}"
    echo
    echo "=== $(date '+%F %T') try ${tag}: IMAGE_TAG=${image} EXTRA_ARGS='${args}'"
    env TEST=1 QWEN=0 GLM_VARIANT=nvfp4 GLM_GPUS=4 RETRIES=0 LINK_FIX=0 RUN_TAG="${tag}" IMAGE_TAG="${image}" \
        EXTRA_ENV="${A2_ENV}" EXTRA_ARGS="${A2_ARGS} ${args}" bash "${HERE}/serve.sh"
    rc=$?
    case "${rc}" in
        0) result="GLM-NVFP4 answers correctly with try ${tag} (IMAGE_TAG=${image} EXTRA_ARGS='${args}'); its smoke test and throughput are above"
           [ "${tag}" = e32 ] && result+=". Eager mode is only a diagnosis: the bug is in what vLLM 0.32.0 compiles"
           break ;;
        4) echo "=== try ${tag}: garbled output"
           gpus_free ;;
        *) result="try ${tag} stopped (exit ${rc}) before GLM answered; see above"
           break ;;
    esac
done
echo
echo "=== RESULT: ${result}"
[ "${rc}" = 0 ]
