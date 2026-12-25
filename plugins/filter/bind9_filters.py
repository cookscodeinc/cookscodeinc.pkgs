# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looks at a list of clients as BIND's named would."""

import ipaddress
from collections.abc import Callable
from typing import Any

DOCUMENTATION = """
    name: bind9_clients_look
    author: Jared W. Cook (jcook3701)
    version_added: "1.0.0"
    short_description: Say whom a list of BIND clients leaves out, and whether it is open to everybody.
    description:
        - Compares addresses with the networks of the list. As in BIND the first entry that fits decides, and one with "!" in
          front refuses.
        - missing holds the addresses that no entry surely answers. What localnets and the name of another list stand for is
          known on the server only, so they answer for none of the addresses; localhost answers for loopback addresses.
        - everybody holds the entries that answer every address, such as any and 0.0.0.0/0.
        - An entry that is no address and no network is passed over; named-checkconf has the right words for it.
    positional_arguments_description:
        - clients: The list, as it goes into the configuration.
        - addresses: The addresses that have to be answered.
"""


def _network(entry: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    try:
        return ipaddress.ip_network(entry, strict=False)
    except ValueError:
        return None


def _fits(entry: str, address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if entry == "localhost":
        return address.is_loopback
    network = _network(entry)
    return entry == "any" or (network is not None and network.version == address.version and address in network)


def _answered(entries: list[tuple[str, bool]], address: str) -> bool:
    return next((answers for entry, answers in entries if _fits(entry, ipaddress.ip_address(address))), False)


def bind9_clients_look(clients: list[Any], addresses: list[str]) -> dict[str, list[str]]:
    """The addresses that the list leaves out, and its entries that answer everybody."""
    texts = [str(client).strip() for client in clients]
    entries = [(text.removeprefix("!").strip(), not text.startswith("!")) for text in texts]
    open_to_all = [
        entry
        for entry, answers in entries
        if answers and (entry == "any" or getattr(_network(entry), "prefixlen", 1) == 0)
    ]
    return {"missing": [one for one in addresses if not _answered(entries, one)], "everybody": open_to_all}


class FilterModule:
    """Ansible FilterModule interface for registration within Jinja2 engines."""

    def filters(self) -> dict[str, Callable[..., Any]]:
        return {"bind9_clients_look": bind9_clients_look}
