# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Render the bind9 zone templates: subdomains, one network per reverse zone, extra reverse zones."""

import ast
from pathlib import Path

import jinja2
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/bind9"

RECORDS = [
    {"hostname": "ns1", "ip": "192.0.2.2", "aliases": ["dns"]},
    {"hostname": "box", "ip": "192.0.2.25", "aliases": []},
    {"hostname": "agent-ci", "ip": "192.168.100.66", "subdomain": "agents", "aliases": ["ci"]},
]


def render(template: str, **extra: object) -> str:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(ROLE / "templates/debian")),
        trim_blocks=True,
        keep_trailing_newline=True,
    )
    context = {
        "bind9_zone_serial": 2026121202,
        "bind9_primary_hostname": "ns1",
        "bind9_secondary_hostname": "",
        "bind9_primary_ip": "192.0.2.2",
        "bind9_secondary_ip": "",
        "bind9_domain_name": "example.com",
        "bind9_ip_address_space": "192.0.2",
        "bind9_zone_records": RECORDS,
    }
    context.update(extra)
    return env.get_template(template).render(context)


def records(text: str) -> list[list[str]]:
    return [line.split() for line in text.splitlines() if "\tIN\t" in line]


def test_forward_zone_names_subdomain_records_and_their_aliases() -> None:
    rows = records(render("db.forward.zone.j2"))
    assert ["box", "IN", "A", "192.0.2.25"] in rows
    assert ["agent-ci.agents", "IN", "A", "192.168.100.66"] in rows
    assert ["ci.agents", "IN", "A", "192.168.100.66"] in rows
    assert ["dns", "IN", "A", "192.0.2.2"] in rows


def test_both_zones_have_the_serial_they_are_given() -> None:
    """tasks/configure/zone_serials.yml chooses it and finds it again by this line."""
    for template in ("db.forward.zone.j2", "db.reverse.zone.j2"):
        assert "\n        2026121202  ;Serial, higher with every change\n" in render(template)


def test_main_reverse_zone_takes_only_its_own_network() -> None:
    text = render("db.reverse.zone.j2")
    rows = records(text)
    assert ["25", "IN", "PTR", "box.example.com."] in rows
    assert "2 IN PTR ns1.example.com." in text
    assert not any(row[0] == "66" for row in rows), "a 192.168.100.x record must not land in the 192.0.2 zone"


def test_extra_reverse_zone_has_subdomain_ptr_and_no_name_servers() -> None:
    text = render("db.reverse.zone.j2", bind9_reverse_network="192.168.100")
    rows = records(text)
    assert rows == [["66", "IN", "PTR", "agent-ci.agents.example.com."]]
    assert "IN PTR ns1" not in text


def test_extra_reverse_zones_are_defined_like_the_main_one() -> None:
    expression = yaml.safe_load((ROLE / "vars/main.yml").read_text())["bind9_extra_reverse_zones"]
    env = jinja2.Environment()
    env.filters["bool"] = lambda value: value is True or str(value).lower() in ("true", "yes", "1")
    rendered = env.from_string(expression).render(
        bind9_extra_reverse_networks=["192.168.100"],
        bind9_is_primary=True,
        bind9_directory={"zone": "/var/lib/bind"},
        bind9_dydns_update_servers=[],
        bind9_enable_dydns=False,
        bind9_key_directory={"dnssec": "/var/lib/bind/keys/dnssec"},
        bind9_primary_servers=["192.0.2.2"],
    )
    zones = ast.literal_eval(rendered.strip())
    assert zones == [
        {
            "name": "100.168.192.in-addr.arpa",
            "network": "192.168.100",
            "type": "master",
            "path": "/var/lib/bind",
            "filename": "db.reverse-100.168.192.zone",
            "signed_filename": "db.reverse-100.168.192.signed",
            "allow_update": "none",
            "key_directory": "/var/lib/bind/keys/dnssec/100.168.192.in-addr.arpa",
            "dnssec_policy": "default",
            "inline_signing": "yes",
            "masters_list": ["192.0.2.2"],
        }
    ]


def test_defaults_add_no_extra_zones() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["bind9_extra_reverse_networks"] == []
    variables = yaml.safe_load((ROLE / "vars/main.yml").read_text())
    assert variables["bind9_zones"] == "{{ bind9_base_zones + bind9_extra_reverse_zones }}"
    assert len(variables["bind9_base_zones"]) == 2
    # The network says which template a zone has: none for the forward zone.
    assert ["network" in zone for zone in variables["bind9_base_zones"]] == [False, True]
