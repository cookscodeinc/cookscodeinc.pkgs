#!/bin/sh
# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
# After K3s was stopped: ends its containers, and takes away their mounts and network links. Safe to run again.
# Needs cgroup v2 with cgroup.kill (Linux 5.14 or newer). Prints "ended" when something was there.
set -u
for group in /sys/fs/cgroup/kubepods.slice /sys/fs/cgroup/kubepods /sys/fs/cgroup/system.slice/k3s.service; do
    [ -w "$group/cgroup.kill" ] || continue
    echo 1 > "$group/cgroup.kill" && echo ended
done
sleep 1
awk '$2 ~ "^/run/k3s/|^/var/lib/kubelet/pods/|^/var/lib/kubelet/plugins/|^/run/netns/cni-" {print $2}' /proc/self/mounts |
    sort -r | while read -r place; do
        umount "$place" && echo ended
    done
for link in cni0 flannel.1; do
    [ -e "/sys/class/net/$link" ] && ip link delete "$link" && echo ended
done
exit 0
