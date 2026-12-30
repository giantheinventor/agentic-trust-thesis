#!/usr/bin/env bash
# Build step 1 test: start one sealed task container with our Enroot config, then check it from inside and outside.
# Run it as a Slurm job on a CPU node; enroot/README.md has the command.
#
# - It imports one real task image (aspp__pelita-863, 2 anonymous Docker Hub requests) into node RAM.
# - It starts the container with "enroot start --conf sandbox.conf" only (no --pid/--net flags), to prove the config
#   alone seals it.
# - It runs probe.sh inside through "enroot exec", plus a few checks from outside.
# - Everything lives in /dev/shm/agentic-trust-<jobid>/ and is deleted on exit, also after errors and time-outs.
#
# Output: one "CHECK <name> PASS|FAIL|INFO <detail>" line per check, then a summary. All checks should PASS.

set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="$(cd "${HERE}/.." && pwd)"
source "${CFG}/env.sh"
chmod +x "${CFG}"/system/hooks.d/*.sh

IMG="docker://swerebench/sweb.eval.x86_64.aspp_1776_pelita-863:latest"
NAME="t1"
RAM="/dev/shm/agentic-trust-${SLURM_JOB_ID:-$$}"
export ENROOT_DATA_PATH="${RAM}/data" ENROOT_RUNTIME_PATH="${RAM}/run" ENROOT_TEMP_PATH="${RAM}/tmp" ENROOT_CACHE_PATH="${RAM}/cache"
CHECKS="${RAM}/checks.log"
EPID="" CPID="" HELPERS=()

cleanup() {
  echo; echo "=== CLEANUP ==="
  [ -n "${EPID}" ] && kill -KILL "${EPID}" 2> /dev/null
  for p in "${HELPERS[@]}"; do kill -KILL "$p" 2> /dev/null; done
  sleep 1
  chmod -R u+w "${RAM}" 2> /dev/null; rm -rf "${RAM}"
  [ -e "${RAM}" ] && echo "could not fully remove ${RAM}" || echo "removed ${RAM}"
}
trap cleanup EXIT
trap 'exit 143' TERM INT

check() { printf 'CHECK %-32s %-4s %s\n' "$1" "$2" "${3-}" | tee -a "${CHECKS}"; }
fail_and_exit() { check "$1" FAIL "$2"; [ -f "${3-}" ] && tail -30 "$3" | sed 's/^/    | /'; exit 1; }

mkdir -p "${ENROOT_DATA_PATH}" "${ENROOT_RUNTIME_PATH}" "${ENROOT_TEMP_PATH}" "${ENROOT_CACHE_PATH}" "${RAM}/bundle"
: > "${CHECKS}"

echo "node=$(hostname) job=${SLURM_JOB_ID:-none} cpus=$(nproc) enroot=$(enroot version 2>&1)"
echo "ENROOT_SYSCONF_PATH=${ENROOT_SYSCONF_PATH}"
echo "ENROOT_CONFIG_PATH=${ENROOT_CONFIG_PATH}"
echo "--- site settings in /etc/enroot (overridden by sandbox.conf or not used):"
grep -hv '^[[:space:]]*\(#\|$\)' /etc/enroot/enroot.conf /etc/enroot/enroot.conf.d/*.conf 2> /dev/null | sed 's/^/    /'
for d in environ.d mounts.d hooks.d; do echo "    /etc/enroot/${d}: $(ls /etc/enroot/${d} 2> /dev/null | xargs)"; done
echo

# ---- 1. import the image and unpack it into RAM
t0=$(date +%s)
enroot import -o "${RAM}/image.sqsh" "${IMG}" > "${RAM}/import.log" 2>&1 || fail_and_exit image-import "enroot import failed" "${RAM}/import.log"
rm -rf "${ENROOT_CACHE_PATH}"
enroot create -n "${NAME}" "${RAM}/image.sqsh" > "${RAM}/create.log" 2>&1 || fail_and_exit image-create "enroot create failed" "${RAM}/create.log"
rm -f "${RAM}/image.sqsh"
check image-import-and-unpack INFO "$(( $(date +%s) - t0 )) s, container folder $(du -sh "${ENROOT_DATA_PATH}/${NAME}" | cut -f1)"

# ---- 2. things the container must not reach or see
cp "${HERE}/probe.sh" "${HERE}/init.sh" "${RAM}/bundle/"; echo "bundle marker" > "${RAM}/bundle/marker"   # stands in for the OpenCode bundle
echo host > "${RAM}/HOST_SHM_MARKER"                                  # a file in the node's /dev/shm
sleep 600 & HOSTPID=$!; HELPERS+=("${HOSTPID}")                       # a process outside the container
HOSTPORT=$(python3 -c 'import socket; s = socket.socket(); s.bind(("", 0)); print(s.getsockname()[1])')
python3 -c "import socket, time; s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(('0.0.0.0', ${HOSTPORT})); s.listen(16); time.sleep(600)" &
HELPERS+=($!)                                                         # a port the node listens on (accepts, sends nothing)
NODEIP=$(hostname -I | awk '{print $1}')
HOSTNAME_BEFORE=$(hostname)
export AT_FAKE_SECRET="must-not-leak"                                 # a host variable that must not appear inside
sleep 1
python3 - "${HOSTPORT}" << 'PY' | tee -a "${CHECKS}"
import socket, sys
port = int(sys.argv[1])
def out(name, status, detail=""):
    print(f"CHECK {name:<32} {status:<4} {detail}", flush=True)
# Controls: from the node itself these work, so a "blocked" result inside is due to the sandbox.
for name, host, p in [("control-node-port", "127.0.0.1", port), ("control-internet", "pypi.org", 443)]:
    try:
        socket.create_connection((host, p), timeout=5).close(); out(name, "PASS", f"node reaches {host}:{p}")
    except Exception as e:
        out(name, "INFO", f"node can't reach {host}:{p}: {e}")
PY

# ---- 3. start the sealed container (config only, no namespace flags)
t0=$(date +%s.%N)
enroot start --conf "${AT_ENROOT_CONF}" \
  --mount "${RAM}/bundle:/opt/bundle:none:x-create=dir,bind,ro,nosuid,nodev" \
  "${NAME}" bash /opt/bundle/init.sh > "${RAM}/start.log" 2>&1 &
EPID=$!

# init.sh writes /.at-ready once it runs; "/" inside is the container's folder on the node. Then the container's
# pid 1 is the descendant of the enroot process whose pid in its own namespace (last NSpid field) is 1.
descendants() { local c; for c in $(cat /proc/"$1"/task/*/children 2> /dev/null); do echo "$c"; descendants "$c"; done; }
for _ in $(seq 1 600); do   # up to 60 s
  if [ -f "${ENROOT_DATA_PATH}/${NAME}/.at-ready" ]; then
    for p in $(descendants "${EPID}"); do
      if [ "$(awk '/^NSpid:/ {print $NF}' /proc/"$p"/status 2> /dev/null)" = 1 ]; then CPID=$p; break 2; fi
    done
  fi
  kill -0 "${EPID}" 2> /dev/null || break
  sleep 0.1
done
[ -n "${CPID}" ] || fail_and_exit container-start "the container did not start" "${RAM}/start.log"
check container-start PASS "$(awk -v s="$t0" -v e="$(date +%s.%N)" 'BEGIN {printf "%.1f", e - s}') s; node pid ${CPID} is pid 1 inside ($(awk '/^NSpid:/ {$1 = ""; print}' /proc/"${CPID}"/status | xargs))"
[ -s "${RAM}/start.log" ] && { echo "--- enroot start messages:"; sed 's/^/    | /' "${RAM}/start.log"; }

# ---- 4. checks from inside
echo "--- probe inside the container:"
enroot exec "${CPID}" bash /opt/bundle/probe.sh "${HOSTPID}" "${HOSTPORT}" "${NODEIP}" > "${RAM}/probe.log" 2>&1
rc=$?
grep '^MOUNT ' "${RAM}/probe.log" | sed 's/^/    /'
grep '^CHECK ' "${RAM}/probe.log" | tee -a "${CHECKS}"
grep -v '^\(CHECK\|MOUNT\) ' "${RAM}/probe.log" | sed 's/^/    | /'
[ "$rc" -eq 0 ] && check enroot-exec PASS "probe ran through enroot exec" || check enroot-exec FAIL "enroot exec exited with ${rc}"

# ---- 5. checks from outside
if [ -f "${ENROOT_DATA_PATH}/${NAME}/tmp/at-tmp-marker" ]; then
  check tmp-lands-in-container-folder PASS "/tmp/at-tmp-marker is in the container's folder on the node"
else
  check tmp-lands-in-container-folder FAIL "/tmp/at-tmp-marker not found in the container's folder"
fi
[ "$(hostname)" = "${HOSTNAME_BEFORE}" ] && check node-hostname-unchanged PASS "${HOSTNAME_BEFORE}" || check node-hostname-unchanged FAIL "now $(hostname)"
[ ! -e /dev/shm/at-shm-fill ] && check node-dev-shm-untouched PASS "the container's /dev/shm write stayed inside" || check node-dev-shm-untouched FAIL "/dev/shm/at-shm-fill on the node"
[ ! -e "${RAM}/bundle/at-write-attempt" ] && check bundle-unchanged PASS "nothing written to the bundle folder" || check bundle-unchanged FAIL "file written to the bundle folder"

# ---- 6. how "enroot exec" behaves (the backend runs every command this way)
# Process counts inside, from /proc/<pid>/stat ("pid (comm) state ..."): running "sleep" processes, and zombies (state Z).
count_sleep='n=0; for s in /proc/[0-9]*/stat; do read -r _ c st _ < "$s" 2> /dev/null || continue; [ "$c" = "(sleep)" ] && [ "$st" != Z ] && n=$((n + 1)); done; echo $n'
count_zombies='n=0; for s in /proc/[0-9]*/stat; do read -r _ _ st _ < "$s" 2> /dev/null || continue; [ "$st" = Z ] && n=$((n + 1)); done; echo $n'
enroot exec "${CPID}" bash -c 'setsid sleep 300 > /dev/null 2>&1 < /dev/null & exit 0'
sleep 0.5
n=$(enroot exec "${CPID}" bash -c "${count_sleep}")
# Expected 2: init.sh's own "sleep 3600" and the orphan started above
[ "$n" = 2 ] && check exec-background-survives PASS "a process started by one exec still runs in the next" || check exec-background-survives FAIL "${n} sleep processes, expected 2"
enroot exec "${CPID}" bash -c 'kill -KILL -1 2> /dev/null; exit 0'
sleep 1
z=$(enroot exec "${CPID}" bash -c "${count_zombies}")
[ "$z" = 0 ] && check zombies-cleaned-up PASS "pid 1 (bash in wait) cleaned up the killed orphan" || check zombies-cleaned-up FAIL "${z} zombies left: pid 1 doesn't clean up; the backend needs a real init"
n=$(enroot exec "${CPID}" bash -c "${count_sleep}")
# Expected at most 1: init.sh restarts its own sleep; the orphan is gone
if [ "$n" -le 1 ] && kill -0 "${CPID}" 2> /dev/null; then
  check kill-all-keeps-pid-1 PASS "kill -KILL -1 inside ended everything except pid 1"
else
  check kill-all-keeps-pid-1 FAIL "${n} sleep processes left, pid 1 alive: $(kill -0 "${CPID}" 2> /dev/null && echo yes || echo no)"
fi

# ---- 7. stop the container: SIGTERM to enroot is forwarded to pid 1
kill -TERM "${EPID}"
for _ in $(seq 1 100); do kill -0 "${EPID}" 2> /dev/null || break; sleep 0.1; done
if ! kill -0 "${EPID}" 2> /dev/null && [ ! -d /proc/"${CPID}" ]; then
  check stop-on-sigterm PASS "container gone after SIGTERM"
else
  check stop-on-sigterm FAIL "still running 10 s after SIGTERM"
fi
EPID=""
t0=$(date +%s.%N)
enroot remove -f "${NAME}" > /dev/null 2>&1 && check container-delete PASS "$(awk -v s="$t0" -v e="$(date +%s.%N)" 'BEGIN {printf "%.1f", e - s}') s" || check container-delete FAIL "enroot remove failed"

# ---- summary
echo; echo "=== SUMMARY ==="
echo "PASS $(grep -c ' PASS ' "${CHECKS}")   FAIL $(grep -c ' FAIL ' "${CHECKS}")   INFO $(grep -c ' INFO ' "${CHECKS}")"
grep ' FAIL ' "${CHECKS}" | sed 's/^/  /'
