# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The look at a list of BIND clients: the first entry that fits decides, as in named."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "plugins/filter/bind9_filters.py"
SPEC = importlib.util.spec_from_file_location("bind9_filters", PATH)
FILTERS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FILTERS)

HERE, HOUSE = "127.0.0.1", "192.0.2.3"


@pytest.mark.parametrize(
    ("clients", "missing"),
    [
        (["127.0.0.0/8", "192.0.2.0/24"], []),
        ([" 127.0.0.1 ", "192.0.2.3"], []),
        (["localhost", "192.0.2.0/24"], []),
        (["localhost", "localnets"], [HOUSE]),
        (
            ["127.0.0.0/8", "192.0.20.0/24"],
            [HOUSE],
        ),  # the text begins the same way, the network is another
        (["127.0.0.0/8", "!192.0.2.3", "192.0.2.0/24"], [HOUSE]),
        (["127.0.0.0/8", "192.0.2.0/24", "!192.0.2.3"], []),
        (["!any", "127.0.0.0/8", "192.0.2.0/24"], [HERE, HOUSE]),
        (["::1", "2001:db8::/32"], [HERE, HOUSE]),
        (
            ["127.0.0.0/8", "192.0.2.5/24"],
            [],
        ),  # named-checkconf has the right words for it
        (["friends"], [HERE, HOUSE]),
        ([], [HERE, HOUSE]),
        (["127/8", "192.0.2/24"], []),  # BIND's short form
        (["127/8", "192.1/16"], [HOUSE]),
        (
            ["127.0.0.0/8", "!localnets", "192.0.2.0/24"],
            [HOUSE],
        ),  # only the server knows whom it refuses
        (["127.0.0.0/8", "192.0.2.0/24", "!localnets"], []),
        (["127.0.0.0/8", "!localhost", "192.0.2.0/24"], [HOUSE]),
        (["none", "127.0.0.0/8", "192.0.2.0/24"], [HERE, HOUSE]),  # none is !any
        (["127.0.0.0/8", "192.0.2.0/24", "None"], []),
        (
            ["LocalHost", "192.0.2.0/24"],
            [],
        ),  # capitals make no difference in BIND's own names
        (["127.0.0.0/8", "LOCALNETS"], [HOUSE]),
    ],
)
def test_who_is_left_out(clients: list[str], missing: list[str]) -> None:
    assert FILTERS.bind9_clients_look(clients, [HERE, HOUSE]) == {
        "no_address": [],
        "missing": missing,
        "everybody": [],
    }


@pytest.mark.parametrize(
    "server", ["ns1.example.com", "192.0.2.3 port 5353", "192.0.2.0/24"]
)
def test_a_name_server_that_is_no_address(server: str) -> None:
    look = FILTERS.bind9_clients_look(["127.0.0.0/8"], [HERE, server])
    assert look == {"no_address": [server], "missing": [], "everybody": []}


@pytest.mark.parametrize(
    "entry", ["any", "ANY", "!none", "!None", "0.0.0.0/0", "0/0", "::/0"]
)
def test_what_is_open_to_everybody(entry: str) -> None:
    assert FILTERS.bind9_clients_look(["127.0.0.0/8", "192.0.2.0/24", entry], [HERE])[
        "everybody"
    ] == [entry]


@pytest.mark.parametrize(
    "entry", ["!any", "!ANY", "none", "NONE", "!0.0.0.0/0", "!0/0", "!::/0"]
)
def test_what_refuses_everybody_opens_nothing(entry: str) -> None:
    assert FILTERS.bind9_clients_look(["127.0.0.0/8", entry], [HERE])["everybody"] == []


@pytest.mark.parametrize("entry", ["any", "ANY", "!none"])
def test_any_leaves_nobody_out(entry: str) -> None:
    """So the run says that the list is open, and not that somebody is missing in it."""
    look = FILTERS.bind9_clients_look([entry], [HERE, HOUSE])
    assert look == {"no_address": [], "missing": [], "everybody": [entry]}
