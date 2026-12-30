#!/usr/bin/env bash
# Runs INSIDE a sealed task container, as its first process; offline-check.sh starts it. Ticket 03.
#
# The bundle is mounted read-only at /opt/bundle. This script checks that OpenCode runs from it, finds ripgrep on PATH,
# and tries to reach nothing:
#   - dns-log.py stands in for a DNS server and writes down every name lookup. Two controls first show that it
#     really sees lookups: one from Python (the C library's resolver) and one from OpenCode itself (Bun's resolver),
#     which tries to download ripgrep from github.com when rg isn't on PATH.
#   - Then OpenCode runs with the bundle on PATH and the flags from /opt/bundle/offline.env: --version, its resolved
#     config (the first start in this home, so the time includes setting up its database), its model list, a search
#     through its own ripgrep, and 30 s of an idle loaded session (config, plugins, language servers, file snapshots
#     and whatever they start in the background). None of these may cause a single lookup, and nothing may be
#     downloaded to disk.
#   - For information, the idle session once more without npm_config_offline, to show what that flag prevents.
# Each OpenCode command gets a clean environment (env -i), as the backend will give it.
#
# Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check; lines starting with "    | " are details.

set -u
trap 'exit 143' TERM INT
B=/opt/bundle
T=/opt/at-test
W=/tmp/at-bundle-check
DNSLOG="${W}/dns.log"
IMAGE_PATH="${PATH}"
P="${B}/bin:${IMAGE_PATH}"
PROMPT_S=15          # "returns promptly": an OpenCode command that needs no model must finish within this many seconds
mkdir -p "${W}"

out() { printf 'CHECK %-30s %-4s %s\n' "$1" "$2" "${3-}"; }
show() { sed -e 's/^/    | /' | cut -c1-200; }
lookups() { wc -l < "${DNSLOG}"; }
# names_since N: the names looked up after the first N lines of the log
names_since() { tail -n +"$(($1 + 1))" "${DNSLOG}" | cut -f4 | sort -u | xargs; }

# The offline flags, as KEY=VALUE words for env. NO_NPM is the same without the npm_config_* lines.
mapfile -t OFFLINE < <(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "${B}/offline.env")
mapfile -t NO_NPM < <(printf '%s\n' "${OFFLINE[@]}" | grep -v '^npm_config_')
FLAGS=("${OFFLINE[@]}")

# oc NAME SECONDS HOME PATH ARGS...: run the bundle's opencode in /testbed with a clean environment: HOME and PATH as
# given, the image's language settings, and the flags in FLAGS. OpenCode's own log (level WARN) goes to stderr.
# Output in ${W}/NAME.out and NAME.err. Sets RC (124, or 137 if it had to be killed: still running when the time ran
# out) and SECS.
oc() {
    local name="$1" secs="$2" home="$3" path="$4" t0
    shift 4
    t0=$(date +%s.%N)
    (cd /testbed && timeout -k 5 "${secs}" env -i HOME="${home}" PATH="${path}" ${LANG:+LANG="${LANG}"} \
        ${LC_ALL:+LC_ALL="${LC_ALL}"} "${FLAGS[@]}" "${B}/bin/opencode" --print-logs --log-level WARN "$@") \
        > "${W}/${name}.out" 2> "${W}/${name}.err" < /dev/null
    RC=$?
    SECS=$(awk -v s="${t0}" -v e="$(date +%s.%N)" 'BEGIN { printf "%.1f", e - s }')
    sleep 0.5   # let a last lookup reach the log
}

# The config Harbor will write, reduced to one model on a server that isn't there (nothing listens on port 9).
# No command here asks the model anything.
write_config() {
    mkdir -p "$1/.config/opencode"
    cat > "$1/.config/opencode/opencode.json" << 'EOF'
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "vllm": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "vLLM (offline test)",
      "options": { "baseURL": "http://127.0.0.1:9/v1" },
      "models": { "test-model": { "name": "test model", "limit": { "context": 32768, "output": 4096 } } }
    }
  },
  "model": "vllm/test-model"
}
EOF
}

# ---- the image and the node
os=$(. /etc/os-release 2> /dev/null && echo "${PRETTY_NAME:-?}")
glibc=$(getconf GNU_LIBC_VERSION 2> /dev/null | awk '{ print $2 }')
cpu=$(awk -F': ' '/^model name/ { print $2; exit }' /proc/cpuinfo)
avx2=$(grep -qw avx2 /proc/cpuinfo && echo yes || echo no)
out image INFO "${os}; glibc ${glibc:-?} (OpenCode needs 2.30+); python3 $(command -v python3)"
out node-cpu INFO "${cpu:-?}; AVX2 ${avx2} (the baseline build doesn't need it)"

# ---- the bundle
if [ -x "${B}/bin/opencode" ] && [ -x "${B}/bin/rg" ] && [ -r "${B}/offline.env" ]; then
    if touch "${B}/at-write-test" 2> /dev/null || touch "${B}/bin/opencode" 2> /dev/null; then
        out bundle-read-only FAIL "${B} is writable"
    else
        out bundle-read-only PASS "${B}/bin/opencode, rg and offline.env are there; writing is refused"
    fi
else
    out bundle-read-only FAIL "missing in ${B}: $(ls -A "${B}" 2> /dev/null | xargs)"
fi
out offline-flags INFO "$(printf '%s ' "${OFFLINE[@]}")"

oc_on_path=$(env -i PATH="${P}" bash -c 'command -v opencode')
rg_on_path=$(env -i PATH="${P}" bash -c 'command -v rg')
rg_in_image=$(env -i PATH="${IMAGE_PATH}" bash -c 'command -v rg')
rg_version=$(env -i PATH="${P}" rg --version 2> /dev/null | head -n 1)
if [ "${rg_on_path}" = "${B}/bin/rg" ] && [[ "${rg_version}" == "ripgrep 15.1.0"* ]]; then
    out rg-on-path PASS "${rg_on_path}: ${rg_version}"
else
    out rg-on-path FAIL "command -v rg: '${rg_on_path}'; rg --version: '${rg_version}'"
fi

# ---- the DNS stand-in, and the two controls that show it sees lookups
: > "${DNSLOG}"
python3 "${T}/dns-log.py" "${DNSLOG}" "${W}/dns.ready" 2> "${W}/dns.err" &
for _ in $(seq 1 100); do [ -s "${W}/dns.ready" ] && break; sleep 0.1; done
if [ -s "${W}/dns.ready" ]; then
    out dns-log-listening PASS "$(cat "${W}/dns.ready")"
else
    out dns-log-listening FAIL "dns-log.py didn't start"
    show < "${W}/dns.err"
fi

m=$(lookups)
python3 -c 'import socket
try:
    socket.getaddrinfo("at-selftest.example", 443)
except OSError:
    pass' 2> /dev/null
seen=$(names_since "${m}")
if [[ " ${seen} " == *" at-selftest.example "* ]]; then
    out control-c-library-lookup PASS "Python's lookup of at-selftest.example reached the log"
else
    out control-c-library-lookup FAIL "Python's lookup of at-selftest.example didn't reach the log (seen: ${seen:-none})"
fi

if [ -n "${rg_in_image}" ]; then
    out control-opencode-lookup INFO "skipped: the image has its own rg (${rg_in_image}), so OpenCode wouldn't download one"
else
    m=$(lookups)
    oc control 60 /tmp/at-home-control "${IMAGE_PATH}" debug rg search import --limit 1
    seen=$(names_since "${m}")
    if [[ " ${seen} " == *" github.com "* ]]; then
        out control-opencode-lookup PASS "without rg on PATH, OpenCode looked up github.com to download ripgrep (exit ${RC} after ${SECS} s)"
    else
        out control-opencode-lookup FAIL "without rg on PATH, OpenCode's ripgrep download wasn't seen (seen: ${seen:-none}; exit ${RC})"
        tail -n 5 "${W}/control.err" | show
    fi
fi

# ---- OpenCode from the bundle, offline flags set: nothing may be looked up from here on
# Files under /root before OpenCode's first run, so that files the image already has (pip caches, say) don't count.
home_files() { find /root/.cache /root/.config /root/.local -type f 2> /dev/null | sort; }
home_files > "${W}/home-before.txt"
write_config /root
start=$(lookups)

if [ "${oc_on_path}" = "${B}/bin/opencode" ]; then
    oc version 30 /root "${P}" --version
    v=$(tr -d '\r' < "${W}/version.out" | head -n 1)
    if [ "${RC}" = 0 ] && [ "${v}" = 1.19.5 ]; then
        out opencode-version PASS "${oc_on_path} --version: ${v} (${SECS} s)"
    else
        out opencode-version FAIL "exit ${RC}, printed '${v}'"
        tail -n 5 "${W}/version.err" | show
    fi
else
    out opencode-version FAIL "command -v opencode gives '${oc_on_path}', not ${B}/bin/opencode"
fi

oc config 60 /root "${P}" debug config
if [ "${RC}" = 0 ] && python3 -c 'import json, sys; c = json.load(open(sys.argv[1])); sys.exit(0 if "vllm" in c.get("provider", {}) else 1)' "${W}/config.out" 2> /dev/null; then
    if awk -v s="${SECS}" -v l="${PROMPT_S}" 'BEGIN { exit !(s < l) }'; then
        out debug-config-prompt PASS "printed the resolved config (JSON, with the vllm provider) in ${SECS} s"
    else
        out debug-config-prompt FAIL "printed the config, but took ${SECS} s (limit ${PROMPT_S} s)"
    fi
else
    out debug-config-prompt FAIL "exit ${RC} after ${SECS} s; no JSON config with the vllm provider"
    tail -n 5 "${W}/config.err" | show
fi

oc models 60 /root "${P}" models vllm
if [ "${RC}" = 0 ] && grep -qx 'vllm/test-model' "${W}/models.out"; then
    if awk -v s="${SECS}" -v l="${PROMPT_S}" 'BEGIN { exit !(s < l) }'; then
        out models-from-built-in-list PASS "'opencode models vllm' listed vllm/test-model in ${SECS} s"
    else
        out models-from-built-in-list FAIL "listed vllm/test-model, but took ${SECS} s (limit ${PROMPT_S} s)"
    fi
else
    out models-from-built-in-list FAIL "exit ${RC} after ${SECS} s; output: $(head -c 200 "${W}/models.out" | xargs)"
    tail -n 5 "${W}/models.err" | show
fi

oc rg-search 60 /root "${P}" debug rg search import --limit 3
if [ "${RC}" = 0 ] && grep -q '"path"' "${W}/rg-search.out" && [ ! -e /root/.cache/opencode/bin/rg ]; then
    out opencode-uses-bundled-rg PASS "'opencode debug rg search import' found matches in /testbed; nothing downloaded to ~/.cache/opencode/bin (${SECS} s)"
else
    out opencode-uses-bundled-rg FAIL "exit ${RC}; matches: $(grep -c '"path"' "${W}/rg-search.out"); ~/.cache/opencode/bin: $(ls -A /root/.cache/opencode/bin 2> /dev/null | xargs)"
    tail -n 5 "${W}/rg-search.err" | show
fi

oc idle 30 /root "${P}" debug wait
if [ "${RC}" = 124 ] || [ "${RC}" = 137 ]; then
    out idle-session-30s PASS "a loaded session ran for 30 s until stopped"
else
    out idle-session-30s FAIL "ended by itself after ${SECS} s with exit ${RC}"
    tail -n 5 "${W}/idle.err" | show
fi

seen=$(names_since "${start}")
if [ -z "${seen}" ]; then
    out no-lookups PASS "no name lookups at all in the 5 OpenCode runs above"
else
    out no-lookups FAIL "OpenCode looked up: ${seen}"
    tail -n +"$((start + 1))" "${DNSLOG}" | show
fi

home_files > "${W}/home-after.txt"
comm -13 "${W}/home-before.txt" "${W}/home-after.txt" > "${W}/home-new.txt"
downloads=$(grep -E '/rg$|\.(tar\.gz|tgz|zip|whl)$|/node_modules/[^./]|/packages/' "${W}/home-new.txt" | head -n 5 | xargs)
if [ -z "${downloads}" ]; then
    out nothing-downloaded PASS "$(wc -l < "${W}/home-new.txt") new files under ~/.cache, ~/.config, ~/.local; no rg, archives or npm packages among them"
else
    out nothing-downloaded FAIL "${downloads}"
fi
out opencode-files INFO "$(cd /root && find .config/opencode .cache/opencode .local/share/opencode .local/state/opencode -maxdepth 1 2> /dev/null | xargs)"

warnings=$(cat "${W}"/version.err "${W}"/rg-search.err "${W}"/config.err "${W}"/models.err "${W}"/idle.err 2> /dev/null \
    | grep -E '\b(WARN|ERROR)\b' | sed -E 's/[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z?//g; s/\+[0-9]+ms//g; s/  +/ /g' \
    | sort | uniq -c | sort -rn)
out opencode-warnings INFO "$(printf '%s' "${warnings}" | grep -c . ) distinct WARN/ERROR lines in OpenCode's own log"
[ -n "${warnings}" ] && printf '%s\n' "${warnings}" | head -n 15 | show

# ---- for information: the idle session without npm_config_offline, in a fresh home
FLAGS=("${NO_NPM[@]}")
write_config /tmp/at-home-npm
m=$(lookups)
oc idle-npm 30 /tmp/at-home-npm "${P}" debug wait
seen=$(names_since "${m}")
out without-npm-offline INFO "the same idle session without npm_config_offline looked up: ${seen:-nothing}"
grep -E '\b(WARN|ERROR)\b' "${W}/idle-npm.err" 2> /dev/null | grep -i -m 3 'npm\|install\|depend' | show

exit 0
