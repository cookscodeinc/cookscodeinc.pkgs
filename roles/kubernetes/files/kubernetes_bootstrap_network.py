# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validate local IPv4 network separation before isolated bootstrap."""

import ipaddress
import json
import subprocess
import sys
from typing import Any


def validate(api: str, pods: str, services: str, links: list[dict[str, Any]]) -> None:
    """Require an assigned API address and separate private IPv4 networks."""
    address = ipaddress.IPv4Address(api)
    pod_net = ipaddress.IPv4Network(pods)
    service_net = ipaddress.IPv4Network(services)
    private = [
        ipaddress.IPv4Network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ]
    if not all(
        any(net.subnet_of(block) for block in private) for net in (pod_net, service_net)
    ):
        raise ValueError("Pod and service networks must use private IPv4 space")
    if pod_net.overlaps(service_net):
        raise ValueError("Pod and service networks overlap")
    matches = []
    for link in links:
        if link["ifname"] == "lo":
            continue
        for entry in link.get("addr_info", []):
            if entry["family"] != "inet":
                continue
            interface = ipaddress.IPv4Interface(
                f"{entry['local']}/{entry['prefixlen']}"
            )
            if interface.ip == address:
                matches.append(interface)
            if any(interface.network.overlaps(net) for net in (pod_net, service_net)):
                raise ValueError("Pod or service network overlaps a node interface")
    if len(matches) != 1 or not any(
        matches[0].network.subnet_of(block) for block in private
    ):
        raise ValueError("API address must belong to one private local interface")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("Expected API address, Pod CIDR, and service CIDR")
    validate(
        sys.argv[1],
        sys.argv[2],
        sys.argv[3],
        json.loads(
            subprocess.check_output(
                ["/usr/sbin/ip", "-j", "-4", "address", "show"], text=True, timeout=10
            )
        ),
    )
    print("PASS: private local API address and disjoint IPv4 networks")
