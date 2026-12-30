#!/usr/bin/env bash
# Tickets 17, 18, 19, 30, 33 and 34 check: the protocol plugin (bundle/plugin/) inside OpenCode 1.19.5, against a
# scripted model. One CPU job, no GPU, no server job (backend/README.md, "On the cluster, the protocol plugin", has the
# command):
#   1. a bundle of its own in node RAM: a copy of the share's (OpenCode, ripgrep, Python, as pinned), then
#      setup/build-bundle.sh over it with this repo's configs, prompts and plugin. The share's bundle stays as it is,
#      so jobs that mount it meanwhile (ticket 14's trials) keep theirs;
#   2. check_plugin.py: per variant, one sealed container through the backend with that bundle, and OpenCode run as
#      Harbor runs it, against scripted_model.py's stand-in model, which has address files of its own in node RAM: no
#      server job, and none of the share's address files read or written. Each variant plays its scenario; the check
#      reads opencode.db, the plugin's log and the relay's prompt store (check_plugin.py says what it checks);
#   3. the bundle copy is removed.
# Needs setup/install-harbor.sh, the task images and the share's bundle (setup/build-bundle.sh, any earlier build).
# Usage: [VARIANTS="b p0 p1 p2 p3 p4"] [TASK=...] bash check-plugin.sh
# Output: the job's output file ends with a summary; everything else goes to ${PROJ}/checks/plugin/<jobid>/.

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
read -r -a VARIANTS <<< "${VARIANTS:-b p0 p1 p2 p3 p4}"
TASK="${TASK:-spack__spack-52244}"   # the B and P0 trials' task (tickets 09, 11); any kept task would do
JOB="${SLURM_JOB_ID:-$$}"
OUT="${PROJ}/checks/plugin/${JOB}"
BUNDLE="/dev/shm/agentic-trust-${JOB}-plugin-bundle"
export PYTHONPATH="${REPO}"
export PATH="${PROJ}/venv/bin:${PATH}"
remove_bundle() { if [ -d "${BUNDLE}" ]; then chmod -R u+w "${BUNDLE}"; rm -rf "${BUNDLE}"; fi; }
trap remove_bundle EXIT
mkdir -p "${OUT}"
echo "node: $(hostname)   job: ${JOB}   $(enroot version 2>&1)   output: ${OUT}"
echo "variants: ${VARIANTS[*]}   task: ${TASK}   bundle for this check: ${BUNDLE}"

echo
echo "=== 1. A bundle of this check's own: the share's, with this repo's configs, prompts and plugin"
# -R, not -a: the share's access lists (ACLs) can't be kept in node RAM, and -a warned about each file (job 3486525).
# The permission bits come along anyway, and links stay links.
cp -R --preserve=timestamps "${PROJ}/bundle" "${BUNDLE}"
BUNDLE="${BUNDLE}" bash "${REPO}/setup/build-bundle.sh" > "${OUT}/build-bundle.txt" 2>&1
rc1=$?
grep -E '^(already there|OK|FAIL)' "${OUT}/build-bundle.txt"
tail -n 1 "${OUT}/build-bundle.txt"
for f in $(cd "${REPO}/bundle" && ls variants/*.json prompts/* plugin/*.js); do
    if ! cmp -s "${BUNDLE}/${f}" "${REPO}/bundle/${f}"; then echo "FAIL  ${f} differs from the repo's"; rc1=1; fi
done

rc2=skipped
if [ "${rc1}" = 0 ]; then
    echo
    echo "=== 2. The plugin in each variant, against the scripted model"
    python "${REPO}/backend/tests/check_plugin.py" "${TASK}" "${BUNDLE}" "${OUT}" "${VARIANTS[@]}"
    rc2=$?
else
    echo "The bundle copy failed: no check."
fi

pass() { [ "$1" = 0 ] && echo PASS || echo "FAIL ($1)"; }
echo
echo "=== SUMMARY"
echo "bundle copy: $(pass "${rc1}")   plugin check: $(pass "${rc2}")"
[ "${rc1}" = 0 ] && [ "${rc2}" = 0 ] && echo "ALL OK" || { echo "PROBLEM"; exit 1; }
