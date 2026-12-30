#!/usr/bin/env bash
# One-time job: import the 110 task images into the project share as .sqsh files, each pinned by digest.
# Submit it yourself; setup/README.md has the command. Safe to resubmit: images already imported are skipped.
#
# - Reads tasks/swe-rebench-2026_03.tsv (task, image, digest). The Dockerfile check ran when that table was built.
# - Logs in to Docker Hub with ~/.config/enroot/.credentials (setup/README.md, step 1). Enroot only uses the login
#   when the user name is part of the image address, so every address here is docker://<user>@<image>@<digest>.
# - Before each image it asks Docker Hub how many pulls are left (asking doesn't count) and waits if too few are left.
#   Enroot uses 2 pulls per image.
# - Each import runs in node RAM (/dev/shm); only the finished .sqsh is copied to the project share.
#
# Result: /sc/projects/sci-group/swe-bench/agentic-trust/images/<task>.sqsh, plus images/import-log.tsv

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
OUT="${PROJ}/images"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TABLE="${REPO}/tasks/swe-rebench-2026_03.tsv"
CREDS="${HOME}/.config/enroot/.credentials"
WORKERS=4
RAM="/dev/shm/agentic-trust-import-${SLURM_JOB_ID:-$$}"
LOG="${OUT}/import-log.tsv"

trap 'rm -rf "${RAM}"' EXIT
mkdir -p "${OUT}" "${RAM}"
echo "node: $(hostname)   job: ${SLURM_JOB_ID:-none}   $(enroot version 2> /dev/null | head -1)"

# --- Docker Hub login file
[ -f "${CREDS}" ] || { echo "No ${CREDS}. Do step 1 in setup/README.md first."; exit 1; }
[ "$(stat -c %a "${CREDS}")" = 600 ] || { echo "${CREDS} must be readable only by you: chmod 600 it."; exit 1; }
DH_USER=$(awk '$1 == "machine" && $2 == "registry-1.docker.io" { print $4; exit }' "${CREDS}")
[ -n "${DH_USER}" ] || { echo "${CREDS} needs a 'machine registry-1.docker.io' line."; exit 1; }
grep -q '^machine auth.docker.io ' "${CREDS}" || { echo "${CREDS} needs a 'machine auth.docker.io' line."; exit 1; }

# Prints "<limit> <remaining> <source>" for the logged-in account, e.g. "200;w=21600 187 <account id>".
# It uses a HEAD request, which Docker Hub doesn't count as a pull.
allowance() {
    local token
    token=$(curl -fsS --netrc-file "${CREDS}" \
        "https://auth.docker.io/token?service=registry.docker.io&scope=repository:ratelimitpreview/test:pull" \
        | jq -r .token) || return 1
    curl -fsSI -H "Authorization: Bearer ${token}" https://registry-1.docker.io/v2/ratelimitpreview/test/manifests/latest \
        | tr -d '\r' | awk -F': ' '
            tolower($1) == "ratelimit-limit"         { l = $2 }
            tolower($1) == "ratelimit-remaining"     { r = $2; sub(/;.*/, "", r) }
            tolower($1) == "docker-ratelimit-source" { s = $2 }
            END { print (l == "" ? "none" : l), (r == "" ? "none" : r), s }'
}

if ! read -r LIMIT REMAINING SOURCE < <(allowance); then
    echo "Docker Hub rejected the login in ${CREDS}. Check the user name and token (step 1 in setup/README.md)."
    exit 1
fi
# Without a login, Docker Hub reports the IP address as the source; with one, an account id.
if [[ "${SOURCE}" =~ [.:] ]]; then
    echo "Docker Hub treated the request as anonymous (source ${SOURCE}). Check ${CREDS}."
    exit 1
fi
echo "Docker Hub: logged in as ${DH_USER}; ${REMAINING} pulls left (limit ${LIMIT}, w = window in seconds)"

wait_for_allowance() {
    local l r s
    while :; do
        read -r l r s < <(allowance) || r=""
        if [ "${r}" = none ] || { [[ "${r}" =~ ^[0-9]+$ ]] && [ "${r}" -ge $((2 * WORKERS)) ]; }; then
            return 0
        fi
        echo "$(date +%H:%M) only ${r:-?} Docker Hub pulls left; waiting 10 min"
        sleep 600
    done
}

import_one() {
    local task="$1" image="$2" digest="$3"
    local final="${OUT}/${task}.sqsh" w="${RAM}/${task}" start=${SECONDS} size
    mkdir -p "${w}/cache" "${w}/data" "${w}/tmp"
    if ENROOT_CONFIG_PATH="${HOME}/.config/enroot" ENROOT_CACHE_PATH="${w}/cache" ENROOT_DATA_PATH="${w}/data" \
        ENROOT_TEMP_PATH="${w}/tmp" ENROOT_MAX_CONNECTIONS=4 \
        enroot import -o "${w}/image.sqsh" "docker://${DH_USER}@${image%:*}@${digest}" > "${w}/log" 2>&1 \
        && cp "${w}/image.sqsh" "${final}.partial" && mv "${final}.partial" "${final}"; then
        size=$(stat -c %s "${final}")
        printf '%s\t%s\t%s\t%s\tOK\n' "${task}" "${digest}" "${size}" "$((SECONDS - start))" >> "${LOG}"
        echo "OK    ${task}  $((size / 1000000)) MB  $((SECONDS - start)) s"
    else
        printf '%s\t%s\t\t%s\tFAIL\n' "${task}" "${digest}" "$((SECONDS - start))" >> "${LOG}"
        echo "FAIL  ${task}"
        tail -n 5 "${w}/log" | sed 's/^/      /'
        rm -f "${final}.partial"
    fi
    grep -q 'Using credentials from file' "${w}/log" || touch "${RAM}/anonymous"
    rm -rf "${w}"
}

# --- Import: the first image alone (to confirm Enroot used the login), then WORKERS at a time.
first=1 skipped=0
while IFS=$'\t' read -r task _repo _created _interface image digest; do
    if [ -s "${OUT}/${task}.sqsh" ]; then skipped=$((skipped + 1)); continue; fi
    wait_for_allowance
    import_one "${task}" "${image}" "${digest}" &
    if [ "${first}" = 1 ]; then
        wait
        first=0
        if [ -e "${RAM}/anonymous" ]; then
            echo "Enroot pulled the first image without the login. Stopping, so the rest don't use the shared allowance."
            exit 1
        fi
    fi
    while [ "$(jobs -rp | wc -l)" -ge "${WORKERS}" ]; do wait -n; done
done < <(tail -n +2 "${TABLE}")
wait

# --- Summary
total=0 have=0
while IFS=$'\t' read -r task _; do
    total=$((total + 1))
    [ -s "${OUT}/${task}.sqsh" ] && have=$((have + 1))
done < <(tail -n +2 "${TABLE}")
echo
echo "=== SUMMARY"
echo "skipped (already there): ${skipped}"
echo "images on the project share: ${have} of ${total}"
du -sh "${OUT}"
[ "${have}" -eq "${total}" ] && echo "ALL OK" || { echo "PROBLEM: resubmit to retry the missing ones (FAIL lines above)"; exit 1; }
