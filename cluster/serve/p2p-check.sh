#!/usr/bin/env bash
# Ticket 13 diagnosis: which GPU pairs of this node can't talk directly over PCIe (P2P), and which 4-GPU sets hang
# NCCL's setup, with P2P on and off (p2p_check.py has the tests). GLM's start hung twice on gx35 with the same 4 GPUs
# (jobs 3454266, 3455237; technical-notes.md). serve/README.md has the command; pin it to the node with -w.
# Output: the job output; each test's own log in serve/<job id>-p2p/.

set -uo pipefail
umask 077
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/serve/${JOB}-p2p"
RAM="/dev/shm/agentic-trust-p2p-${JOB}"
IMAGE="${PROJ}/images/vllm/vllm-openai-v0.34.0-x86_64.sqsh"   # serve.sh's image: the same torch and NCCL as vLLM
mkdir -p "${OUT}" "${RAM}"
cleanup() { enroot remove -f vllm-p2p > /dev/null 2>&1; rm -rf "${RAM}"; }
trap cleanup EXIT

echo "$(date '+%F %T') node $(hostname -s)   job ${JOB}   output ${OUT}"
# The job's GPUs, in PCI order: index, UUID, bus id, and IOMMU group (no group: the IOMMU is off for that device)
mapfile -t UUIDS < <(nvidia-smi --query-gpu=uuid --format=csv,noheader \
    ${CUDA_VISIBLE_DEVICES:+-i "${CUDA_VISIBLE_DEVICES}"})
echo "the job's GPUs (index inside the check: UUID, bus id, IOMMU group):"
i=0
for u in "${UUIDS[@]}"; do
    bus=$(nvidia-smi --query-gpu=pci.bus_id --format=csv,noheader -i "${u}")
    sys="$(tr 'A-F' 'a-f' <<< "${bus#0000}")"   # 00000000:B0:00.0 -> 0000:b0:00.0, as sysfs names it
    group=$(basename "$(readlink -f "/sys/bus/pci/devices/${sys}/iommu_group" 2> /dev/null)" 2> /dev/null)
    echo "    GPU ${i}: ${u:0:12}  ${bus}  iommu_group ${group:-none}"
    i=$((i + 1))
done
echo "kernel command line: $(cat /proc/cmdline)"
echo "IOMMU groups on the node: $(ls /sys/kernel/iommu_groups 2> /dev/null | wc -l)"
echo "=== nvidia-smi topo -m"
nvidia-smi topo -m 2>&1 | sed 's/^/    /'
for kind in r w; do
    echo "=== nvidia-smi topo -p2p ${kind}: P2P $([ "${kind}" = r ] && echo reads || echo writes)," \
        "as the driver reports them"
    nvidia-smi topo -p2p "${kind}" 2>&1 | sed 's/^/    /'
done

# The vLLM image, unpacked into node RAM, with every GPU of the job; this folder mounted read-only for the test
unset ENROOT_SYSCONF_PATH
export ENROOT_DATA_PATH="${RAM}/data" ENROOT_RUNTIME_PATH="${RAM}/run" ENROOT_CACHE_PATH="${RAM}/cache" \
    ENROOT_TEMP_PATH="${RAM}/tmp"
mkdir -p "${ENROOT_DATA_PATH}" "${ENROOT_RUNTIME_PATH}" "${ENROOT_CACHE_PATH}" "${ENROOT_TEMP_PATH}"
enroot create -n vllm-p2p "${IMAGE}" > "${OUT}/create.log" 2>&1 || { echo "couldn't unpack ${IMAGE}"; exit 1; }
printf 'exec "$@"\n' > "${RAM}/rc"   # in place of the image's own start command (vllm serve)
NVIDIA_VISIBLE_DEVICES="$(IFS=,; echo "${UUIDS[*]}")" NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    CUDA_VISIBLE_DEVICES="$(seq -s, 0 $((${#UUIDS[@]} - 1)))" CUDA_DEVICE_ORDER=PCI_BUS_ID \
    enroot start --rw --rc "${RAM}/rc" \
    --mount "${HERE}:/check:none:x-create=dir,bind,ro,nosuid,nodev" \
    --mount "${OUT}:/out:none:x-create=dir,bind,rw,nosuid,nodev" \
    --env NVIDIA_VISIBLE_DEVICES --env NVIDIA_DRIVER_CAPABILITIES --env CUDA_VISIBLE_DEVICES --env CUDA_DEVICE_ORDER \
    vllm-p2p python3 /check/p2p_check.py main /out
echo "$(date '+%F %T') done"
