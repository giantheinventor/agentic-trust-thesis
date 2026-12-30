#!/usr/bin/env bash
# Runs INSIDE a sealed task container; sealed-start.sh starts it through "enroot exec".
# Usage: probe.sh <host-pid> <host-port> <node-ip>
#   host-pid   a process outside the container that must be unreachable
#   host-port  a port the node listens on that must be unreachable
#   node-ip    the node's own IP address
# Prints one "CHECK <name> PASS|FAIL|INFO <detail>" line per check, plus "MOUNT" lines listing the container's mounts.
# It changes nothing outside the container.

set -u
HOSTPID="$1" HOSTPORT="$2" NODEIP="$3"
out() { printf 'CHECK %-32s %-4s %s\n' "$1" "$2" "${3-}"; }
# mountinfo fields: 5 = mount point; after the "-" separator: filesystem type, source
mounts() { awk '{for (i = 7; i <= NF; i++) if ($i == "-") { print $5, $(i + 1), $(i + 2); break }}' /proc/self/mountinfo; }

# ---- identity and processes
out uid-map INFO "$(xargs < /proc/self/uid_map)"
if [ "$(id -u)" = 0 ]; then out root-inside PASS "uid 0"; else out root-inside FAIL "uid $(id -u)"; fi
procs=$(ls -d /proc/[0-9]* | wc -l); pid1=$(cat /proc/1/comm)
if [ "$procs" -lt 20 ]; then
  out own-process-list PASS "${procs} processes visible, pid 1 is ${pid1}"
else
  out own-process-list FAIL "${procs} processes visible, pid 1 is ${pid1}"
fi
if kill -0 "$HOSTPID" 2> /dev/null; then
  out host-process-unreachable FAIL "kill -0 ${HOSTPID} worked"
else
  out host-process-unreachable PASS "host pid ${HOSTPID}: no such process here"
fi
out capabilities INFO "CapEff $(awk '/^CapEff/ {print $2}' /proc/self/status)"
out ulimits INFO "nproc=$(ulimit -u) fsize=$(ulimit -f) nofile=$(ulimit -n) as=$(ulimit -v)"
out workdir INFO "$(pwd)"

# ---- network
ifs=$(awk -F: 'NR > 2 {gsub(/ /, "", $1); print $1}' /proc/net/dev | xargs)
if [ "$ifs" = lo ]; then out only-loopback PASS "interfaces: ${ifs}"; else out only-loopback FAIL "interfaces: ${ifs}"; fi
flags=$(cat /sys/class/net/lo/flags 2> /dev/null || echo 0)
if (( flags & 1 )); then out loopback-up PASS "flags ${flags}"; else out loopback-up FAIL "flags ${flags}"; fi

command -v python3 > /dev/null || out python3-available FAIL "no python3 on PATH: the network checks below are skipped"
python3 - "$HOSTPORT" "$NODEIP" << 'PY'
import socket, sys, threading

hostport, nodeip = int(sys.argv[1]), sys.argv[2]

def out(name, status, detail=""):
    print(f"CHECK {name:<32} {status:<4} {detail}", flush=True)

try:
    addr = socket.gethostbyname("localhost")
    out("localhost-resolves", "PASS" if addr == "127.0.0.1" else "FAIL", addr)
except Exception as e:
    out("localhost-resolves", "FAIL", repr(e))

try:
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
    def serve():
        c, _ = srv.accept(); c.sendall(b"ok"); c.close()
    threading.Thread(target=serve, daemon=True).start()
    c = socket.create_connection(("127.0.0.1", port), timeout=3); data = c.recv(2); c.close()
    out("loopback-tcp", "PASS" if data == b"ok" else "FAIL", f"own server on 127.0.0.1:{port}")
except Exception as e:
    out("loopback-tcp", "FAIL", repr(e))

# Everything outside the container must be unreachable.
for name, host, port in [
    ("internet-by-ip", "1.1.1.1", 443),
    ("internet-by-name", "pypi.org", 443),
    ("slurm-rest-api", "slurm-api.example.org", 443),
    ("gpu-node-gx04", "192.0.2.1", 8000),
    ("this-node-ip", nodeip, hostport),
    ("node-loopback-port", "127.0.0.1", hostport),
]:
    try:
        c = socket.create_connection((host, port), timeout=3); c.close()
        out(f"blocked-{name}", "FAIL", f"connected to {host}:{port}")
    except Exception as e:
        out(f"blocked-{name}", "PASS", f"{host}:{port}: {type(e).__name__}: {e}")

out("hostname", "PASS" if socket.gethostname() == "task" else "FAIL", socket.gethostname())
try:
    socket.sethostname("probe-changed")   # sealed-start.sh checks that the node's hostname didn't change
    out("hostname-changeable-inside", "INFO", socket.gethostname())
    socket.sethostname("task")
except Exception as e:
    out("hostname-changeable-inside", "INFO", repr(e))
PY

# ---- mounts and paths
mounts | while read -r mp type src; do printf 'MOUNT %-32s %-10s %s\n' "$mp" "$type" "$src"; done
bad=$(mounts | awk '$2 ~ /^(nfs|nfs4|gpfs|lustre|cifs|fuse)/ || $1 ~ /^\/(sc|scratch|home|root|run\/munge|etc\/slurm|var\/spool)(\/|$)/ {print $1 "(" $2 ")"}' | xargs)
if [ -z "$bad" ]; then out no-host-storage-mounts PASS "no home, project share, scratch or other network storage"; else out no-host-storage-mounts FAIL "$bad"; fi
if mounts | awk '$1 == "/tmp"' | grep -q .; then
  out tmp-on-container-disk FAIL "/tmp is a separate mount"
else
  out tmp-on-container-disk PASS "/tmp is part of the container's folder"
fi
echo inside > /tmp/at-tmp-marker   # sealed-start.sh checks that this lands in the container's folder on the node

found=""
for p in /sc /scratch /run/munge /var/run/munge /etc/slurm /var/spool/slurm /var/spool/slurmd /usr/lib/x86_64-linux-gnu/slurm /etc/enroot; do
  [ -e "$p" ] && found+="$p "
done
for c in srun sbatch salloc scontrol squeue munge; do
  command -v "$c" > /dev/null 2>&1 && found+="$c "
done
if [ -z "$found" ]; then out no-slurm-or-cluster-paths PASS "no /sc, /scratch, munge, Slurm config or Slurm commands"; else out no-slurm-or-cluster-paths FAIL "$found"; fi

# ---- /dev and /dev/shm
out dev-entries INFO "$(ls -A /dev | xargs)"
extra=$(ls -A /dev | grep -vxE 'null|zero|full|random|urandom|tty|pts|shm|mqueue|fd|ptmx|stdin|stdout|stderr' | xargs)
if [ -z "$extra" ]; then out minimal-dev PASS "only basic devices"; else out minimal-dev FAIL "extra: ${extra}"; fi
shmtype=$(mounts | awk '$1 == "/dev/shm" {t = $2} END {print t}')
shmsize=$(df -k /dev/shm | awk 'NR == 2 {print $2}')
shmfiles=$(ls -A /dev/shm | xargs)
if [ "$shmtype" = tmpfs ] && [ "$shmsize" = 65536 ] && [ -z "$shmfiles" ]; then
  out private-dev-shm PASS "own tmpfs, 64 MB, empty"
else
  out private-dev-shm FAIL "type=${shmtype} size=${shmsize}k files: ${shmfiles}"
fi
dd if=/dev/zero of=/dev/shm/at-shm-fill bs=1M count=100 2> /tmp/at-dd.err; rc=$?
got=$(du -m /dev/shm/at-shm-fill 2> /dev/null | cut -f1); rm -f /dev/shm/at-shm-fill /tmp/at-dd.err
if [ "$rc" -ne 0 ] && [ "${got:-0}" -le 64 ]; then
  out dev-shm-capped PASS "a 100 MB write stopped at ${got} MB"
else
  out dev-shm-capped FAIL "rc=${rc}, wrote ${got} MB"
fi

# ---- writable and read-only parts
if [ -r /opt/bundle/marker ] && ! touch /opt/bundle/at-write-attempt 2> /dev/null; then
  out bundle-read-only PASS "/opt/bundle readable, not writable"
else
  out bundle-read-only FAIL "/opt/bundle missing or writable"
fi
if touch /testbed/.at-write-test 2> /dev/null && rm -f /testbed/.at-write-test; then
  out rootfs-writable PASS "can write /testbed"
else
  out rootfs-writable FAIL "can't write /testbed"
fi
if touch /sys/at-write-attempt 2> /dev/null; then out sys-read-only FAIL "/sys writable"; else out sys-read-only PASS "/sys not writable"; fi

# ---- environment (names only; values are never printed except PATH and HOME)
out env-names INFO "$(compgen -e | sort | xargs)"
out env-PATH INFO "$PATH"
out env-HOME INFO "${HOME-unset}"
leak=$(compgen -e | grep -E '^(AT_FAKE_SECRET|SLURM|ENROOT|HF_|HUGGING|VLLM|DOCKER|SSH_|XDG_|MELLANOX|NVIDIA|CUDA)|TOKEN|SECRET|PASSW|CRED|API_KEY' | xargs)
if [ -z "$leak" ]; then out no-host-or-secret-env PASS "no host, Slurm, Enroot or secret variables"; else out no-host-or-secret-env FAIL "$leak"; fi

# ---- other namespaces, cgroups, conda (information only)
out sysv-shm-segments INFO "$(( $(wc -l < /proc/sysvipc/shm) - 1 )) visible"
if mounts | awk '$2 ~ /^cgroup/' | grep -q .; then out cgroup-fs INFO "mounted"; else out cgroup-fs INFO "not mounted"; fi
out conda-envs INFO "$(ls /opt/conda/envs 2> /dev/null | xargs)"
out python-default INFO "$(command -v python) (prefix $(python -c 'import sys; print(sys.prefix)' 2>&1))"
