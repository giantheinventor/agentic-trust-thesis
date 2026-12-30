#! /usr/bin/env bash

# Copyright (c) 2018-2026, NVIDIA CORPORATION. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# A minimal /dev, like Docker's: the basic devices, a fresh /dev/pts, and a private 64 MB /dev/shm.
#
# Based on Enroot 4.2.1's conf/hooks/10-devices.sh. Differences:
# - It always applies, not only with ENROOT_RESTRICT_DEV or --ipc.
# - /dev/shm is always a new, private tmpfs capped at 64 MB (Docker's default size). Enroot's default bind-mounts the
#   node's /dev/shm instead. That must never happen here: the trial containers themselves are unpacked in the node's
#   /dev/shm, so a container would see every other trial's files.
# - No /dev/log (the node's syslog socket), no /dev/hugepages, no /dev/console.

set -eu

cat << EOF | enroot-mount --root "${ENROOT_ROOTFS}" -
none                    /dev            none    x-detach,nofail,silent
tmpfs                   /dev            tmpfs   x-create=dir,rw,nosuid,noexec,mode=755,slave
/dev/zero               /dev/zero       none    x-create=file,bind,rw,nosuid,noexec,private
/dev/null               /dev/null       none    x-create=file,bind,rw,nosuid,noexec,private
/dev/full               /dev/full       none    x-create=file,bind,rw,nosuid,noexec,private
/dev/urandom            /dev/urandom    none    x-create=file,bind,rw,nosuid,noexec,private
/dev/random             /dev/random     none    x-create=file,bind,rw,nosuid,noexec,private
devpts                  /dev/pts        devpts  x-create=dir,rw,nosuid,noexec,newinstance,ptmxmode=0666,mode=620,slave
/dev/tty                /dev/tty        none    x-create=file,bind,rw,nosuid,noexec,private
tmpfs                   /dev/shm        tmpfs   x-create=dir,rw,nosuid,noexec,nodev,mode=1777,size=64m,private
mqueue                  /dev/mqueue     mqueue  x-create=dir,rw,nosuid,noexec,nodev,private,nofail,silent
EOF

ln -s "/proc/self/fd" "${ENROOT_ROOTFS}/dev/fd"
ln -s "/dev/pts/ptmx" "${ENROOT_ROOTFS}/dev/ptmx"
ln -s "/proc/self/fd/0" "${ENROOT_ROOTFS}/dev/stdin"
ln -s "/proc/self/fd/1" "${ENROOT_ROOTFS}/dev/stdout"
ln -s "/proc/self/fd/2" "${ENROOT_ROOTFS}/dev/stderr"
