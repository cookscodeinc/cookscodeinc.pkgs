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
          known on the server only, so they answer for none of the addresses, and with "!" in front they may refuse each
          of them. localhost answers for loopback addresses.
        - no_address holds what was given as an address and is none.
        - everybody holds the entries that answer every address, such as any, "!none" and 0.0.0.0/0.
        - As in BIND, none is "!any", and capitals in any, none, localhost and localnets make no difference.
        - An entry that is no address and no network is passed over; named-checkconf has the right words for it.
    positional_arguments_description:
        - clients: The list, as it goes into the configuration.
        - addresses: The addresses that have to be answered.
"""


def _read(text: str) -> tuple[str, bool]:
    """An entry without its "!", and whether it answers."""
    entry, answers = text.removeprefix("!").strip(), not text.startswith("!")
    if entry.lower() in ("any", "none", "localhost", "localnets"):
        entry = entry.lower()
    return ("any", not answers) if entry == "none" else (entry, answers)


def _network(entry: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    """The network of an entry. BIND lets the last zeros of an IPv4 network go: 172.16/12 is 172.16.0.0/12."""
    start, slash, length = entry.partition("/")
    if slash and ":" not in start:
        entry = f"{start}{'.0' * (3 - start.count('.'))}/{length}"
    try:
        return ipaddress.ip_network(entry, strict=False)
    except ValueError:
        return None


def _fits(
    entry: str, answers: bool, address: ipaddress.IPv4Address | ipaddress.IPv6Address
) -> bool:
    if entry == "any" or (entry == "localhost" and address.is_loopback):
        return True
    network = _network(entry)
    if (
        network is None
    ):  # only the server knows whom it means: no yes to rely on, and maybe a no
        return not answers
    return network.version == address.version and address in network


def _is_address(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _answered(entries: list[tuple[str, bool]], address: str) -> bool:
    asked = ipaddress.ip_address(address)
    return next(
        (answers for entry, answers in entries if _fits(entry, answers, asked)), False
    )


def bind9_clients_look(
    clients: list[Any], addresses: list[str]
) -> dict[str, list[str]]:
    """What is no address, the addresses that the list leaves out, and its entries that answer everybody."""
    texts = [str(client).strip() for client in clients]
    entries = [_read(text) for text in texts]
    open_to_all = [
        text
        for text, (entry, answers) in zip(texts, entries, strict=True)
        if answers and (entry == "any" or getattr(_network(entry), "prefixlen", 1) == 0)
    ]
    no_address = [one for one in addresses if not _is_address(one)]
    missing = [
        one
        for one in addresses
        if one not in no_address and not _answered(entries, one)
    ]
    return {"no_address": no_address, "missing": missing, "everybody": open_to_all}


class FilterModule:
    """Ansible FilterModule interface for registration within Jinja2 engines."""

    def filters(self) -> dict[str, Callable[..., Any]]:
        return {"bind9_clients_look": bind9_clients_look}
