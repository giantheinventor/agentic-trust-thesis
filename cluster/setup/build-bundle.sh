#!/usr/bin/env bash
# One-time job: build the OpenCode bundle on the project share. Every trial's container gets a copy of its own, mounted
# read-only at /opt/bundle; a file that MANIFEST.tsv doesn't list, or whose checksum differs, never gets there
# (backend/bundle_copy.py). Submit it yourself; bundle/README.md has the command. Safe to resubmit: what already matches
# its pin is kept.
#
# For each row of bundle/sources.tsv it downloads the release archive, checks the archive's SHA-256 against the
# recorded one, unpacks it, checks the SHA-256 of the program it needs too, and only then puts it in place. Nothing that
# doesn't match its pin is ever installed. A row whose "install" ends with / installs the archive's whole folder
# (Python, with its standard library); the others install the one program. It also copies files from the repo:
# bundle/offline.env (OpenCode's offline flags), bundle/forwarder.py (the model link's part in the container), and the
# folders bundle/variants/ (the variant configs), bundle/prompts/ (the prompts and the task tool's description) and
# bundle/plugin/ (the protocol plugin), which it replaces as a whole, so the bundle holds exactly the repo's files
# there. BUNDLE=<folder> builds into another folder than the share's (backend/tests/check-plugin.sh does).
#
# Result: /sc/projects/sci-group/swe-bench/agentic-trust/bundle/
#   bin/opencode   OpenCode 1.19.5 (Linux x86-64 glibc build, "baseline" CPU variant)
#   bin/rg         ripgrep 15.1.0 (static build)
#   python/        Python 3.12.16, a self-contained build (python-build-standalone), for the forwarder
#   offline.env    OpenCode's offline flags
#   forwarder.py   the forwarder (ticket 07)
#   variants/      the six variant configs from bundle/variant_configs.py (ticket 16), loaded via OPENCODE_CONFIG
#   prompts/       the frontier agent's prompts, the roles' prompts, the return schemas and the task tool's description,
#                  which the variant configs load with {file:...}
#   plugin/        the protocol plugin, protocol.js (ticket 17), which every variant's config loads, with its own files:
#                  brief.js, returns.js and Ajv in one file, ajv.js (ticket 18; made by bundle/ajv/build.sh)
#   MANIFEST.tsv   every file in the bundle with its SHA-256, size and source

set -euo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="${REPO}/bundle"
OUT="${BUNDLE:-${PROJ}/bundle}"
TMP="/dev/shm/agentic-trust-bundle-${SLURM_JOB_ID:-$$}"
REPO_DIRS=(variants prompts plugin)   # copied whole: what isn't in the repo any more goes from the bundle too
REPO_FILES=(offline.env forwarder.py $(cd "${SRC}" && find "${REPO_DIRS[@]}" -type f \( -name "*.json" -o -name "*.md" -o -name "*.js" \) | sort))

trap 'chmod -R u+w "${TMP}" 2> /dev/null; rm -rf "${TMP}"' EXIT
mkdir -p "${OUT}/bin" "${TMP}"
echo "node: $(hostname)   job: ${SLURM_JOB_ID:-none}   bundle: ${OUT}"

sha() { sha256sum "$1" | cut -d' ' -f1; }
# The file whose SHA-256 is pinned in the "sha256" column, where it ends up in the bundle.
installed() { if [[ "$2" == */ ]]; then echo "${OUT}/$1"; else echo "${OUT}/$2"; fi; }

failed=0
while IFS=$'\t' read -r name version url archive_sha member want install; do
    target=$(installed "${member}" "${install}")
    if [ -f "${target}" ] && [ "$(sha "${target}")" = "${want}" ]; then
        echo "already there: ${install} (${name} ${version})"
        continue
    fi
    archive="${TMP}/${name}.tar.gz"
    # Three tries, then give up; -f makes an HTTP error a failure instead of saving the error page.
    if ! curl -fsSL --retry 3 --retry-delay 5 -o "${archive}" "${url}"; then
        echo "FAIL  ${name}: download failed: ${url}"; failed=1; continue
    fi
    got=$(sha "${archive}")
    if [ "${got}" != "${archive_sha}" ]; then
        echo "FAIL  ${name}: the archive's SHA-256 is ${got}, the pin is ${archive_sha}"; failed=1; continue
    fi
    mkdir -p "${TMP}/${name}"
    if [[ "${install}" == */ ]]; then
        folder="${install%/}"
        outside=$(tar -tzf "${archive}" | grep -v -c "^${folder}/" || true)
        if [ "${outside}" != 0 ]; then
            echo "FAIL  ${name}: the archive has ${outside} entries outside ${folder}/"; failed=1; continue
        fi
        tar -xzf "${archive}" -C "${TMP}/${name}" --no-same-owner
    elif ! tar -xzf "${archive}" -C "${TMP}/${name}" "${member}"; then
        echo "FAIL  ${name}: ${member} isn't in the archive"; failed=1; continue
    fi
    got=$(sha "${TMP}/${name}/${member}")
    if [ "${got}" != "${want}" ]; then
        echo "FAIL  ${name}: ${member} has SHA-256 ${got}, the pin is ${want}"; failed=1; continue
    fi
    # Copy under a temporary name first, so an interrupted copy never leaves a half-written program in place.
    if [[ "${install}" == */ ]]; then
        rm -rf "${OUT}/${folder}.partial" "${OUT}/${folder}.old"
        cp -a "${TMP}/${name}/${folder}" "${OUT}/${folder}.partial"
        chmod -R a-w "${OUT}/${folder}.partial"
        if [ -d "${OUT}/${folder}" ]; then chmod -R u+w "${OUT}/${folder}"; mv "${OUT}/${folder}" "${OUT}/${folder}.old"; fi
        mv "${OUT}/${folder}.partial" "${OUT}/${folder}"
        if [ -d "${OUT}/${folder}.old" ]; then chmod -R u+w "${OUT}/${folder}.old"; rm -rf "${OUT}/${folder}.old"; fi
        echo "OK    ${install} (${name} ${version})  $(find "${OUT}/${folder}" -type f | wc -l) files, $(du -sm "${OUT}/${folder}" | cut -f1) MB"
    else
        if [ -f "${target}" ]; then chmod u+w "${target}"; fi
        install -m 0555 "${TMP}/${name}/${member}" "${target}.partial"
        mv -f "${target}.partial" "${target}"
        echo "OK    ${install} (${name} ${version})  $(($(stat -c %s "${target}") / 1000000)) MB"
    fi
done < <(tail -n +2 "${SRC}/sources.tsv")

for d in "${REPO_DIRS[@]}"; do
    if [ -d "${OUT}/${d}" ]; then chmod -R u+w "${OUT}/${d}"; rm -rf "${OUT}/${d}"; fi
done
for f in "${REPO_FILES[@]}"; do
    if [ -f "${OUT}/${f}" ]; then chmod u+w "${OUT}/${f}"; fi
    install -D -m 0444 "${SRC}/${f}" "${OUT}/${f}"
done

# MANIFEST.tsv: path, SHA-256, size in bytes, and where the file came from; every file in the bundle.
manifest_rows() {  # PATH-IN-BUNDLE SOURCE: one row per file under that path
    (cd "${OUT}" && find "$1" -type f -print0 | sort -z | xargs -0 sha256sum) | while read -r sum path; do
        printf '%s\t%s\t%s\t%s\n' "${path}" "${sum}" "$(stat -c %s "${OUT}/${path}")" "$2"
    done
}
if [ -f "${OUT}/MANIFEST.tsv" ]; then chmod u+w "${OUT}/MANIFEST.tsv"; fi
{
    printf 'path\tsha256\tbytes\tsource\n'
    while IFS=$'\t' read -r name version url _ member _ install; do
        if [ -e "${OUT}/${install}" ]; then manifest_rows "${install%/}" "${name} ${version}, from ${url}"; fi
    done < <(tail -n +2 "${SRC}/sources.tsv")
    for f in "${REPO_FILES[@]}"; do manifest_rows "${f}" "cluster/bundle/${f} in the repo"; done
} > "${OUT}/MANIFEST.tsv.partial"
mv -f "${OUT}/MANIFEST.tsv.partial" "${OUT}/MANIFEST.tsv"
chmod 0444 "${OUT}/MANIFEST.tsv"

echo
echo "=== SUMMARY"
echo "MANIFEST.tsv: $(($(wc -l < "${OUT}/MANIFEST.tsv") - 1)) files"
while IFS=$'\t' read -r name version _ _ member _ install; do
    f=$(installed "${member}" "${install}")
    if [ -f "${f}" ]; then printf '%s\t%s\t%s\n' "${f#"${OUT}/"}" "$(sha "${f}")" "$(stat -c %s "${f}")"; fi
done < <(tail -n +2 "${SRC}/sources.tsv")
for f in "${REPO_FILES[@]}"; do printf '%s\t%s\t%s\n' "${f}" "$(sha "${OUT}/${f}")" "$(stat -c %s "${OUT}/${f}")"; done
# A first run of each on the node itself. A throwaway HOME, so OpenCode creates its folders there and not in your home.
mkdir -p "${TMP}/home"
echo "opencode --version: $(env -i HOME="${TMP}/home" PATH=/usr/bin:/bin "${OUT}/bin/opencode" --version 2>&1 | head -n 1)"
echo "rg --version: $("${OUT}/bin/rg" --version 2>&1 | head -n 1)"
echo "python: $(env -i "${OUT}/python/bin/python3.12" -I -S -B -c 'import asyncio, sys; print(sys.version.split()[0])' 2>&1 | head -n 1)"
echo "forwarder: $(env -i "${OUT}/python/bin/python3.12" -I -S -B "${OUT}/forwarder.py" --help 2>&1 | head -n 1)"
[ "${failed}" = 0 ] && echo "ALL OK" || { echo "PROBLEM: see the FAIL lines above"; exit 1; }
