#!/usr/bin/env bash
# One-time job: import the vLLM server images into the project share as .sqsh files, each pinned by digest.
# Submit it yourself; serve/README.md has the command. Safe to resubmit: images already imported are skipped.
#
# Two builds of the same release (Docker Hub vllm/vllm-openai, x86_64 tags, both single-platform, checked 2026-11-20):
#   v0.32.0-x86_64        CUDA 13.0, needs NVIDIA driver 580 or newer
#   v0.32.0-x86_64-cu129  CUDA 12.9, needs driver 575.51.03 or newer
# gx24's driver version isn't known yet, so both are imported, and serve/serve.sh picks the one the driver can run.
# Both images report VLLM_BUILD_COMMIT 5df63a7203cdb9328d824a27b682e77c7b9928be, the v0.32.0 tag.
#   v0.34.0-x86_64        CUDA 13.0.2, driver 580 or newer; VLLM_BUILD_COMMIT 62d4bc3c7e33b1b6c906e233e6af2d3506c482ca
#                         (the v0.34.0 tag, 2026-11-16), FlashInfer 0.7.3. Added 2026-11-22 for the RTX Pro 6000s, where
#                         0.32.0 gives the 4-bit GLM noise: 0.34.0 has two NVFP4 fixes for NaN and garbage output on this
#                         GPU family (vllm#63382, #61755), and vLLM ran the same checkpoint correctly on DGX Spark (SM121)
#                         at the end of October (#62956). Checked on Docker Hub 2026-11-22. 0.33.0 dropped the CUDA 12.9 build.
#
# Result: /sc/projects/sci-group/swe-bench/agentic-trust/images/vllm/vllm-openai-<tag>.sqsh

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
OUT="${PROJ}/images/vllm"
CREDS="${HOME}/.config/enroot/.credentials"
RAM="/dev/shm/agentic-trust-vllm-import-${SLURM_JOB_ID:-$$}"
IMAGES=(
    "v0.32.0-x86_64 sha256:6ee133356d49ed24cee03dd0cda3d3980279a11c107ce3e752c89e76540f41c9"
    "v0.32.0-x86_64-cu129 sha256:be7326dd2f0731b3c49bd7c09975b46323733dcac74757aa5d5ada60acdee217"
    "v0.34.0-x86_64 sha256:cf5b2fdd087eb4f6d261736967cc5cde974bd22ff4df50365f8fa419b6b4c484"
)

trap 'rm -rf "${RAM}"' EXIT
mkdir -p "${OUT}" "${RAM}"
echo "node: $(hostname)   job: ${SLURM_JOB_ID:-none}   $(enroot version 2> /dev/null | head -1)"

# The Docker Hub login from setup/README.md, step 1. Enroot uses it only when the user name is part of the address.
DH_USER=""
[ -f "${CREDS}" ] && DH_USER=$(awk '$1 == "machine" && $2 == "registry-1.docker.io" { print $4; exit }' "${CREDS}")
[ -n "${DH_USER}" ] || { echo "No Docker Hub login in ${CREDS}. Do step 1 in setup/README.md first."; exit 1; }

failed=0
for entry in "${IMAGES[@]}"; do
    read -r tag digest <<< "${entry}"
    final="${OUT}/vllm-openai-${tag}.sqsh"
    if [ -s "${final}" ]; then echo "already there: ${final}"; continue; fi
    # One image at a time: an import holds about 2.5 times the image's final size in node RAM.
    w="${RAM}/${tag}"
    mkdir -p "${w}/cache"
    start=${SECONDS}
    # Enroot asks Docker Hub for one login token per import, and the token expires after about 5 minutes. Layers that
    # only start downloading later get "401" (job 3438244). Finished layers stay in the cache, so the next attempt
    # fetches only the missing ones, with a new token.
    ok=0
    for attempt in 1 2 3 4 5; do
        rm -rf "${w}/data" "${w}/tmp" "${w}/image.sqsh"
        mkdir -p "${w}/data" "${w}/tmp"
        if ENROOT_CONFIG_PATH="${HOME}/.config/enroot" ENROOT_CACHE_PATH="${w}/cache" ENROOT_DATA_PATH="${w}/data" \
            ENROOT_TEMP_PATH="${w}/tmp" ENROOT_MAX_CONNECTIONS=4 \
            enroot import -o "${w}/image.sqsh" "docker://${DH_USER}@vllm/vllm-openai@${digest}" > "${w}/log" 2>&1; then
            ok=1
            break
        fi
        grep -q 'returned error: 401' "${w}/log" || break
        echo "      attempt ${attempt}: Docker Hub refused a layer (401, the login token expired);" \
            "$(find "${w}/cache" -maxdepth 1 -type f -name '[0-9a-f]*' | wc -l) layers done so far"
    done
    if [ "${ok}" = 1 ] && cp "${w}/image.sqsh" "${final}.partial" && mv "${final}.partial" "${final}"; then
        echo "OK    ${tag}  $(($(stat -c %s "${final}") / 1000000)) MB  $((SECONDS - start)) s"
        grep -q 'Using credentials from file' "${w}/log" || echo "      note: Enroot didn't use the Docker Hub login for this one"
    else
        echo "FAIL  ${tag}"
        tail -n 5 "${w}/log" | sed 's/^/      /'
        rm -f "${final}.partial"
        failed=1
    fi
    rm -rf "${w}"
done

echo
ls -l "${OUT}"
[ "${failed}" = 0 ] && echo "ALL OK" || { echo "PROBLEM: resubmit to retry the missing one (FAIL lines above)"; exit 1; }
