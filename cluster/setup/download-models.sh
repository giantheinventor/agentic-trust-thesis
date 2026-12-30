#!/usr/bin/env bash
# One-time job: download the model checkpoints to the project share at fixed revisions, then verify every file's
# checksum against Hugging Face. Submit it yourself; setup/README.md has the command.
#
# ONLY=<repo> downloads and checks just that one, e.g. ONLY=nvidia/GLM-5.3-Flash-NVFP4 (added 2026-11-20). Otherwise
# all of them; complete files are skipped, but the checksum check reads every file again (hours for GLM).
#
# Result: /sc/projects/sci-group/swe-bench/agentic-trust/hf/hub/models--*/snapshots/<revision>/
# vLLM later reads them with HF_HOME set to .../agentic-trust/hf, HF_HUB_OFFLINE=1 and --revision <revision>.
# Safe to resubmit: files that are already complete are skipped.

set -euo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
MODELS=(
    # FP8, ~306 GiB. Not the frontier model any more (the 4-bit is, decisions.md 2026-11-23), and its weights were
    # deleted from the share. Its small files stay: the 4-bit takes its chat template from here (serve.sh). So a run
    # without ONLY= downloads the weights again; use ONLY= for the others.
    "zai-org/GLM-5.3-Flash 46a050bec13002ad29ee795c16e61cf4fa3c4a9c"
    "Qwen/Qwen3.6-35B-A3B-FP8 c653bba46dfa06e9658dcc0b0dc87fe4685f14a2"    # FP8, ~35 GiB, subagent
    "nvidia/GLM-5.3-Flash-NVFP4 1d00738646cbb0c6d0a9eb403dac5f366f1473a7"  # 4-bit experts, ~190 GiB, the frontier model
)
ONLY="${ONLY:-}"
if [ -n "${ONLY}" ]; then
    picked=()
    for entry in "${MODELS[@]}"; do [ "${entry%% *}" = "${ONLY}" ] && picked+=("${entry}"); done
    [ "${#picked[@]}" -eq 1 ] || { echo "ONLY=${ONLY} isn't one of: ${MODELS[*]%% *}"; exit 1; }
    MODELS=("${picked[@]}")
fi

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/ensure-uv.sh"
export HF_HOME="${PROJ}/hf"
export HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_PROGRESS_BARS=1
export HF_XET_CHUNK_CACHE_SIZE_BYTES=0   # don't keep a second copy of downloaded chunks
HF=(uvx --from "huggingface_hub[hf_xet]==2.4.0" hf)
echo "node: $(hostname)   job: ${SLURM_JOB_ID:-none}   HF_HOME: ${HF_HOME}"
mkdir -p "${HF_HOME}"

status=0
for entry in "${MODELS[@]}"; do
    read -r repo rev <<< "${entry}"
    echo
    echo "=== ${repo} @ ${rev}"
    start=${SECONDS}
    # 4 parallel files instead of the default 8, to go easy on the cluster's shared internet uplink.
    "${HF[@]}" download "${repo}" --revision "${rev}" --max-workers 4 > /dev/null
    echo "downloaded in $(( (SECONDS - start) / 60 )) min"
    start=${SECONDS}
    if "${HF[@]}" cache verify "${repo}" --revision "${rev}" --fail-on-missing-files; then
        echo "VERIFY ${repo}: OK ($(( (SECONDS - start) / 60 )) min)"
    else
        echo "VERIFY ${repo}: FAILED"
        status=1
    fi
done

echo
echo "=== SUMMARY"
# hf 2.x keeps the large files in a shared store, hub/blobs/; a model's folder holds only links to them. So measure
# through the links (-L), per pinned snapshot.
for entry in "${MODELS[@]}"; do
    read -r repo rev <<< "${entry}"
    du -shL --apparent-size "${HF_HOME}/hub/models--${repo//\//--}/snapshots/${rev}"
done
[ "${status}" -eq 0 ] && echo "ALL OK" || echo "PROBLEM: see VERIFY lines above"
exit "${status}"
