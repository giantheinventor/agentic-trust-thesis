#!/usr/bin/env bash
# Ticket 03 test: OpenCode runs from the bundle, offline, in sealed task containers. Run it as a Slurm job on a CPU
# node; bundle/README.md has the command. It needs setup/build-bundle.sh done, and the task images on the project share.
#
# 1. Checks that the bundle on the share matches the pins in bundle/sources.tsv and bundle/offline.env.
# 2. For each task image (default: the first 2 pilot tasks in tasks/task-list.tsv), one after the other:
#    unpacks it into node RAM, starts it sealed with our Enroot config (enroot/sandbox.conf: no network, no home) and
#    the bundle mounted read-only at /opt/bundle, and runs inside.sh in it. inside.sh prints the checks.
# 3. Checks that the bundle is unchanged afterwards.
# Everything lives in /dev/shm/agentic-trust-<jobid>/ and is deleted on exit, also after errors and time-outs.
#
# Usage: bash offline-check.sh [TASK ...]
# Output: one "CHECK <name> PASS|FAIL|INFO <detail>" line per check, then a summary. Every check should PASS.

set -u
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "${HERE}/../.." && pwd)"
BUNDLE="${BUNDLE:-${PROJ}/bundle}"
IMAGES="${PROJ}/images"
RAM="/dev/shm/agentic-trust-${SLURM_JOB_ID:-$$}"
CHECKS="${RAM}/checks.log"
MIN_IMAGES="${MIN_IMAGES:-2}"   # the ticket asks for at least 2 different task images

source "${REPO}/enroot/env.sh"
chmod +x "${REPO}"/enroot/system/hooks.d/*.sh
export ENROOT_DATA_PATH="${RAM}/data" ENROOT_RUNTIME_PATH="${RAM}/run" ENROOT_TEMP_PATH="${RAM}/tmp" ENROOT_CACHE_PATH="${RAM}/cache"
mkdir -p "${ENROOT_DATA_PATH}" "${ENROOT_RUNTIME_PATH}" "${ENROOT_TEMP_PATH}" "${ENROOT_CACHE_PATH}"
: > "${CHECKS}"
cleanup() { chmod -R u+w "${RAM}" 2> /dev/null; rm -rf "${RAM}"; }
trap cleanup EXIT
trap 'exit 143' TERM INT

check() { printf 'CHECK %-30s %-4s %s\n' "$1" "$2" "${3-}" | tee -a "${CHECKS}"; }
sha() { sha256sum "$1" | cut -d' ' -f1; }
bundle_hashes() { (cd "${BUNDLE}" && find . -type f -print0 | sort -z | xargs -0 sha256sum); }
# tag N TASK: mark the check lines after line N with the image they belong to, for the summary.
tag() { sed -i "$(($1 + 1)),\$ s/\$/  [$2]/" "${CHECKS}"; }

if [ $# -gt 0 ]; then TASKS=("$@"); else mapfile -t TASKS < <(awk -F'\t' '$2 == "pilot" { print $1 }' "${REPO}/tasks/task-list.tsv" | head -n 2); fi
echo "node: $(hostname)   job: ${SLURM_JOB_ID:-none}   $(enroot version 2> /dev/null | head -n 1)"
echo "bundle: ${BUNDLE}"
echo "images: ${TASKS[*]}"
echo

# ---- 1. the bundle matches its pins
echo "=== bundle"
while IFS=$'\t' read -r name version _ _ member want install; do
    # A row installing a whole folder (install ends with /) pins the program inside it, at the archive's own path.
    if [[ "${install}" == */ ]]; then rel="${member}"; else rel="${install}"; fi
    f="${BUNDLE}/${rel}"
    if [ ! -f "${f}" ]; then
        check "bundle-${name}" FAIL "${f} is missing: run setup/build-bundle.sh first"
    elif [ "$(sha "${f}")" = "${want}" ]; then
        check "bundle-${name}" PASS "${rel} is ${name} ${version}, SHA-256 as pinned in bundle/sources.tsv"
    else
        check "bundle-${name}" FAIL "${rel} has SHA-256 $(sha "${f}"), the pin is ${want}"
    fi
done < <(tail -n +2 "${REPO}/bundle/sources.tsv")
if cmp -s "${BUNDLE}/offline.env" "${REPO}/bundle/offline.env"; then
    check bundle-offline-env PASS "offline.env is the repo's bundle/offline.env"
else
    check bundle-offline-env FAIL "offline.env differs from the repo's bundle/offline.env (or is missing): rerun setup/build-bundle.sh"
fi
bundle_hashes > "${RAM}/bundle-before.txt"

# ---- 2. each image
tested=0
for task in "${TASKS[@]}"; do
    echo
    echo "=== ${task}"
    n=$(wc -l < "${CHECKS}")
    sqsh="${IMAGES}/${task}.sqsh"
    name="b-${task}"
    root="${ENROOT_DATA_PATH}/${name}"
    if [ ! -s "${sqsh}" ]; then check image-there FAIL "no ${sqsh}"; tag "${n}" "${task}"; continue; fi
    t0=${SECONDS}
    if ! enroot create -n "${name}" "${sqsh}" > "${RAM}/${name}.create.log" 2>&1; then
        check container-unpack FAIL "enroot create failed"
        tail -n 20 "${RAM}/${name}.create.log" | sed 's/^/    | /'
        tag "${n}" "${task}"
        continue
    fi
    check container-unpack INFO "$((SECONDS - t0)) s, $(du -sh "${root}" | cut -f1) in node RAM"
    # The test scripts go into the container's own folder, not into the bundle.
    mkdir -p "${root}/opt/at-test"
    cp "${HERE}/inside.sh" "${HERE}/dns-log.py" "${root}/opt/at-test/"
    timeout -k 10 600 enroot start --conf "${AT_ENROOT_CONF}" \
        --mount "${BUNDLE}:/opt/bundle:none:x-create=dir,bind,ro,nosuid,nodev" \
        "${name}" bash /opt/at-test/inside.sh > "${RAM}/${name}.log" 2>&1
    rc=$?
    grep '^CHECK ' "${RAM}/${name}.log" >> "${CHECKS}"
    # In order, so each detail stays under its check. Anything else (an error from Enroot, say) is marked as a detail.
    awk '/^CHECK / || /^    \| / { print; next } { print "    | " $0 }' "${RAM}/${name}.log"
    if [ "${rc}" = 0 ]; then
        tested=$((tested + 1))
    else
        check container-run FAIL "inside.sh ended with exit ${rc} (124 or 137: it ran out of time)"
    fi
    tag "${n}" "${task}"
    enroot remove -f "${name}" > /dev/null 2>&1 || { chmod -R u+w "${root}" 2> /dev/null; rm -rf "${root}"; }
done

# ---- 3. the bundle is unchanged
echo
echo "=== bundle afterwards"
bundle_hashes > "${RAM}/bundle-after.txt"
if cmp -s "${RAM}/bundle-before.txt" "${RAM}/bundle-after.txt"; then
    check bundle-unchanged PASS "every file in the bundle has the same SHA-256 as before, and none was added"
else
    check bundle-unchanged FAIL "the bundle changed:"
    diff "${RAM}/bundle-before.txt" "${RAM}/bundle-after.txt" | sed 's/^/    | /'
fi

# ---- summary
pass=$(grep -c ' PASS ' "${CHECKS}") fail=$(grep -c ' FAIL ' "${CHECKS}") info=$(grep -c ' INFO ' "${CHECKS}")
echo
echo "=== SUMMARY"
echo "PASS ${pass}   FAIL ${fail}   INFO ${info}   images tested: ${tested} of ${#TASKS[@]}"
grep ' FAIL ' "${CHECKS}" | sed 's/^/  /'
if [ "${fail}" = 0 ] && [ "${tested}" -ge "${MIN_IMAGES}" ]; then
    echo "ALL OK"
else
    echo "PROBLEM"
    exit 1
fi
