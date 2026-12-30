#!/usr/bin/env bash
# Oracle check (context/decisions.md, "Task selection"). For every task, each run in a fresh sealed container:
#   fix1, fix2, fix3   apply the official fix, then run the hidden tests;
#   nofix              run the hidden tests with no change at all.
# A task is kept if it passes 3 of 3 with the fix and fails without it.
#
# One run, the same scripts and order as Harbor's oracle agent and verifier:
#   1. unpack the task image into node RAM (enroot create);
#   2. copy in /solution and run /solution/solve.sh (not in nofix), output to /logs/agent/oracle.txt;
#   3. copy in /tests and run /tests/test.sh, output to /logs/verifier/test-stdout.txt; it writes reward.txt (1 or 0)
#      and report.json (each FAIL_TO_PASS and PASS_TO_PASS test's result);
#   4. copy /logs out (links are copied as links, never followed) and delete the container.
# Steps 2 and 3 each start the container sealed with our Enroot config (enroot/sandbox.conf): no network, no home,
# no project share, own process list. When a step ends, all its processes end with it.
#
# Memory: an unpacked container sits in node RAM, and that counts against the job's --mem. So each run reserves its
# image's size (our .sqsh files are uncompressed, so about the unpacked size) plus the memory its task declares in
# task.toml (8 GB in all 110). A run starts only while all reservations fit into --mem minus a 4 GB margin, so large
# images (keras, 8 GB) run fewer at a time. If the kernel still kills a process for lack of memory (an "OOM kill"),
# that process may have belonged to any run going at that moment. All of those are marked OOM_KILL instead of getting
# a result, and a resubmit retries them.
#
# Usage: bash oracle-check.sh [TASK ...]     no arguments: all 110 tasks in tasks/swe-rebench-2026_03.tsv
# Needs: setup/import-images.sh and setup/install-harbor.sh done. Safe to resubmit: finished runs are skipped.
# Results in /sc/projects/sci-group/swe-bench/agentic-trust/oracle/:
#   runs/<task>/<run>/   the logs of one run, and its line for runs.tsv
#   runs.tsv             one line per run
#   tasks.tsv            one line per task: keep yes/no, fix runs passed, reward without fix, flags

set -uo pipefail
PROJ=/sc/projects/sci-group/swe-bench/agentic-trust
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "${HERE}/.." && pwd)"
TABLE="${REPO}/tasks/swe-rebench-2026_03.tsv"
IMAGES="${PROJ}/images"
TASKS="${PROJ}/tasks/swe-rebench-leaderboard"
OUT="${PROJ}/oracle"
WORKERS="${WORKERS:-8}"                        # at most this many runs at once
MEM_MB="${MEM_MB:-${SLURM_MEM_PER_NODE:-}}"    # the job's memory (--mem), in MB
MARGIN_MB=4096                                 # kept free for everything besides the containers and their tests
SOLVE_TIMEOUT=600    # the official fix only applies a patch; the tasks allow 3000 s
TEST_TIMEOUT=3000    # [verifier] timeout_sec, the same in all 110 task.toml files
RAM="/dev/shm/agentic-trust-${SLURM_JOB_ID:-$$}"

source "${REPO}/enroot/env.sh"
chmod +x "${REPO}"/enroot/system/hooks.d/*.sh
export ENROOT_DATA_PATH="${RAM}/data" ENROOT_RUNTIME_PATH="${RAM}/run" ENROOT_TEMP_PATH="${RAM}/tmp" ENROOT_CACHE_PATH="${RAM}/cache"
mkdir -p "${ENROOT_DATA_PATH}" "${ENROOT_RUNTIME_PATH}" "${ENROOT_TEMP_PATH}" "${ENROOT_CACHE_PATH}" "${OUT}/runs"
trap 'chmod -R u+w "${RAM}" 2> /dev/null; rm -rf "${RAM}"' EXIT
trap 'exit 143' TERM INT
echo "node: $(hostname)   job: ${SLURM_JOB_ID:-none}   workers: ${WORKERS}   $(enroot version 2> /dev/null | head -1)"

# --- which tasks, and are their inputs there?
mapfile -t ALL < <(tail -n +2 "${TABLE}" | cut -f1)
if [ $# -gt 0 ]; then SELECTED=("$@"); else SELECTED=("${ALL[@]}"); fi
missing=0
for task in "${SELECTED[@]}"; do
    printf '%s\n' "${ALL[@]}" | grep -qxF -- "${task}" || { echo "not in the task table: ${task}"; missing=1; continue; }
    [ -s "${IMAGES}/${task}.sqsh" ] || { echo "no image yet: ${IMAGES}/${task}.sqsh"; missing=1; }
    [ -f "${TASKS}/${task}/tests/test.sh" ] || { echo "no task folder yet: ${TASKS}/${task}"; missing=1; }
done
[ "${missing}" = 0 ] || { echo "Stopping. setup/import-images.sh and setup/install-harbor.sh must finish first."; exit 1; }

# --- memory each run reserves: its image's size plus its task's declared memory
# task_mem_mb TASK_TOML: e.g. memory = '8G' gives 8192. A task that declares none gets 8192.
task_mem_mb() {
    local n u
    read -r n u < <(sed -n "s/^memory *= *[\"']\([0-9]*\)\([MG]\)[\"'].*/\1 \2/p" "$1" | head -n 1)
    case "${u:-}" in G) echo $((n * 1024)) ;; M) echo "${n}" ;; *) echo 8192 ;; esac
}
[[ "${MEM_MB}" =~ ^[0-9]+$ ]] || { echo "Unknown job memory: submit with --mem (or set MEM_MB, in MB)."; exit 1; }
BUDGET_MB=$((MEM_MB - MARGIN_MB))
declare -A NEED=()
for task in "${SELECTED[@]}"; do
    NEED["${task}"]=$(($(stat -c %s "${IMAGES}/${task}.sqsh") / 1048576 + $(task_mem_mb "${TASKS}/${task}/task.toml")))
done
echo "memory: ${MEM_MB} MB for the job; runs start while their reservations fit into ${BUDGET_MB} MB"

# --- OOM kills: the job's cgroup counts every process the kernel killed for lack of memory (memory.events, oom_kill)
OOM_EVENTS=""
cg=$(sed -n 's/^0:://p' /proc/self/cgroup 2> /dev/null)
while [ -n "${cg}" ]; do
    if [ -r "/sys/fs/cgroup${cg}/memory.events" ]; then OOM_EVENTS="/sys/fs/cgroup${cg}/memory.events"; break; fi
    cg="${cg%/*}"
done
oom_kills() {
    if [ -n "${OOM_EVENTS}" ]; then awk '$1 == "oom_kill" { print $2 }' "${OOM_EVENTS}"; else echo 0; fi
}
if [ -n "${OOM_EVENTS}" ]; then
    echo "OOM kills are counted in ${OOM_EVENTS} ($(oom_kills) so far)"
else
    echo "WARNING: no memory.events file found, so OOM kills can't be detected"
fi

# start_step NAME TIMEOUT LOG COMMAND: run COMMAND sealed in container NAME. Prints OK, TIMEOUT or START_FAIL.
start_step() {
    local name="$1" secs="$2" log="$3" cmd="$4" rc
    timeout -k 30 "${secs}" enroot start --conf "${AT_ENROOT_CONF}" "${name}" env _JAVA_OPTIONS= bash -c "${cmd}" > "${log}" 2>&1
    rc=$?
    case "${rc}" in
        0) echo OK ;;
        124 | 137) echo TIMEOUT ;;
        *) echo START_FAIL ;;
    esac
}

run_one() {
    local task="$1" kind="$2"
    local name="${task}-${kind}" dir="${OUT}/runs/${task}/${kind}"
    local root="${ENROOT_DATA_PATH}/${task}-${kind}" status=OK solve_s=0 test_s=0 t oom_before
    oom_before=$(oom_kills)
    rm -rf "${dir}"
    mkdir -p "${dir}"
    if ! enroot create -n "${name}" "${IMAGES}/${task}.sqsh" > "${dir}/create.log" 2>&1; then
        status=CREATE_FAIL
    else
        mkdir -p "${root}/logs/agent" "${root}/logs/verifier"
        if [ "${kind}" != nofix ]; then
            cp -rP "${TASKS}/${task}/solution" "${root}/solution"
            t=${SECONDS}
            status=$(start_step "${name}" "${SOLVE_TIMEOUT}" "${dir}/start-solve.log" \
                'chmod +x /solution/solve.sh; (/solution/solve.sh) > /logs/agent/oracle.txt 2>&1; echo $? > /logs/agent/exit-code.txt')
            solve_s=$((SECONDS - t))
            [ "${status}" = OK ] || status="SOLVE_${status}"
        fi
        if [ "${status}" = OK ]; then
            cp -rP "${TASKS}/${task}/tests" "${root}/tests"
            t=${SECONDS}
            status=$(start_step "${name}" "${TEST_TIMEOUT}" "${dir}/start-test.log" \
                'chmod +x /tests/test.sh; (/tests/test.sh) > /logs/verifier/test-stdout.txt 2>&1; echo $? > /logs/verifier/exit-code.txt')
            test_s=$((SECONDS - t))
            [ "${status}" = OK ] || status="TEST_${status}"
        fi
        cp -rP "${root}/logs/." "${dir}/" 2> /dev/null
        enroot remove -f "${name}" > /dev/null 2>&1 || { chmod -R u+w "${root}" 2> /dev/null; rm -rf "${root}"; }
    fi
    # A process killed for lack of memory while this run was going may have been one of this run's.
    if [ "$(oom_kills)" -gt "${oom_before}" ]; then status=OOM_KILL; fi
    python3 "${HERE}/summarize.py" run "${dir}" "${task}" "${kind}" "${status}" "${solve_s}" "${test_s}" > "${dir}/run.tsv"
    # A container that couldn't be unpacked or started, or an OOM kill, is an infrastructure failure, not a result: no
    # "done", so a resubmit retries the run. (summarize.py's RETRIED lists the same statuses.)
    case "${status}" in *CREATE_FAIL | *START_FAIL | OOM_KILL) ;; *) touch "${dir}/done" ;; esac
    awk -F'\t' '{ printf "%-6s %-50s %-12s reward %-3s f2p %s/%s  %4s s  %s\n", $2, $1, $3, $4, $8, $7, $15, $16 }' "${dir}/run.tsv"
}

# --- run everything: at most WORKERS runs at once, and only as many as fit into the memory budget
declare -A RESERVED=() # process id of a run that is going -> MB it reserved
todo=0 skipped=0
for task in "${SELECTED[@]}"; do
    for kind in fix1 fix2 fix3 nofix; do
        if [ -e "${OUT}/runs/${task}/${kind}/done" ]; then skipped=$((skipped + 1)); continue; fi
        todo=$((todo + 1))
        while :; do
            running=" $(jobs -rp | tr '\n' ' ') " used=0
            for pid in "${!RESERVED[@]}"; do
                if [[ "${running}" == *" ${pid} "* ]]; then used=$((used + ${RESERVED[${pid}]})); else unset "RESERVED[${pid}]"; fi
            done
            [ "${#RESERVED[@]}" -eq 0 ] && break    # one run may always start, even one larger than the budget
            [ "${#RESERVED[@]}" -lt "${WORKERS}" ] && [ $((used + ${NEED[${task}]})) -le "${BUDGET_MB}" ] && break
            wait -n
        done
        run_one "${task}" "${kind}" &
        RESERVED[$!]=${NEED[${task}]}
    done
done
wait
echo
echo "runs done now: ${todo}, skipped (already done): ${skipped}"
[ -n "${OOM_EVENTS}" ] && echo "processes killed for lack of memory in this job: $(oom_kills)"
echo
echo "=== SUMMARY (all runs so far, not only this job's)"
python3 "${HERE}/summarize.py" tasks "${OUT}" "${TABLE}"
echo
echo "Details: ${OUT}/tasks.tsv and ${OUT}/runs.tsv"
