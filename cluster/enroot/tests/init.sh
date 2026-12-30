#!/bin/bash
# PID 1 of the test container. It must:
# - clean up finished processes whose parent is gone ("zombies"), which the kernel hands to PID 1. Plain "sleep"
#   never does this, so zombies would pile up during a trial and count against the process cap. bash waiting in
#   "wait" is expected to do it; sealed-start.sh checks that.
# - exit on SIGTERM. Enroot forwards SIGTERM to PID 1, and when PID 1 exits the kernel kills everything else inside.
trap 'exit 0' TERM INT
echo ready > /.at-ready
while :; do
  sleep 3600 &
  wait $!
done
