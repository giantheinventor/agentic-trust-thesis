#! /usr/bin/env bash
# Give the container its own /etc/hosts, /etc/hostname and /etc/resolv.conf, and the fixed hostname "task".
#
# Enroot's default (20-config.fstab) bind-mounts the node's copies of these files, which list cluster hosts and DNS
# servers the container can't reach anyway. Docker also writes its own. "localhost" must resolve to 127.0.0.1,
# because OpenCode reaches the model relay there and some task tests start local servers.

set -eu

etc="${ENROOT_ROOTFS}/etc"
mkdir -p "${etc}"

# Remove first, so we never write through a symlink that an image might contain.
rm -f "${etc}/hosts" "${etc}/hostname" "${etc}/resolv.conf"

printf '127.0.0.1\tlocalhost\n::1\tlocalhost ip6-localhost ip6-loopback\n127.0.1.1\ttask\n' > "${etc}/hosts"
printf 'task\n' > "${etc}/hostname"
printf '# No DNS: the container has no network.\n' > "${etc}/resolv.conf"

# This hook already runs inside the container's own hostname namespace (--uts), so the node's hostname is untouched.
hostname task 2> /dev/null || printf 'warning: could not set the container hostname\n' >&2
