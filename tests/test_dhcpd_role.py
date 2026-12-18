# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""dhcpd on ISC Kea: the generated configuration, Kea's own checks, secrets kept out of logs (decided)."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "dhcpd"

HOME = {
    "dhcpd_interfaces": ["enp3s0"],
    "dhcpd_ip_address_space": "10.0.0",
    "dhcpd_router_ip_address": "10.0.0.1",
    "dhcpd_pool_start": "10.0.0.100",
    "dhcpd_pool_end": "192.0.2.199",
    "dhcpd_domain_name": "example.com",
    "dhcpd_dns_servers": ["10.0.0.2", "192.0.2.24"],
    "dhcpd_ntp_servers": ["10.0.0.2"],
    "dhcpd_extra_options": [{"name": "tftp-server-name", "data": "192.0.2.25"}],
    "dhcpd_reservations": [
        {"hostname": "server1", "mac": "AA:BB:CC:DD:EE:01", "ip": "192.0.2.25"}
    ],
    "dhcpd_enable_dydns": True,
    "dhcpd_tsig_key_name": "192.0.2.25",
    "dhcpd_tsig_secret": "c2VjcmV0c2VjcmV0c2VjcmV0",
    "dhcpd_is_primary": True,
    "dhcpd_peer_server_ip": "192.0.2.24",
    "dhcpd_ha_this_name": "server1",
    "dhcpd_ha_peer_name": "server3",
    "dhcpd_ha_listen_ip": "192.0.2.25",
    "dhcpd_kea_hooks_dir": "/usr/lib/x86_64-linux-gnu/kea/hooks",
}


def load(name: str) -> Any:
    return yaml.safe_load((ROLE / name).read_text("utf-8"))


def render(template: str, **values: Any) -> dict[str, Any]:
    """The role's template as Ansible renders it, with the role's defaults and vars and the given values."""
    with tempfile.TemporaryDirectory() as tmp:
        play = Path(tmp) / "play.yml"
        extra = Path(tmp) / "extra.json"
        extra.write_text(json.dumps({**HOME, **values}), "utf-8")
        play.write_text(
            yaml.safe_dump(
                [
                    {
                        "hosts": "localhost",
                        "gather_facts": False,
                        "vars_files": [
                            str(ROLE / "defaults/main.yml"),
                            str(ROLE / "vars/debian.yml"),
                            str(ROLE / "vars/main.yml"),
                        ],
                        "tasks": [
                            {
                                "ansible.builtin.debug": {
                                    "msg": "{{ lookup('ansible.builtin.template', '"
                                    + str(ROLE / "templates" / template)
                                    + "') | from_json }}"
                                }
                            }
                        ],
                    }
                ]
            ),
            "utf-8",
        )
        run = subprocess.run(
            [
                shutil.which("ansible-playbook") or "ansible-playbook",
                "-i",
                "localhost,",
                "-c",
                "local",
                str(play),
                "-e",
                "@" + str(extra),
            ],
            capture_output=True,
            text=True,
            check=True,
            env={
                **os.environ,
                "ANSIBLE_STDOUT_CALLBACK": "json",
                "ANSIBLE_LOAD_CALLBACK_PLUGINS": "1",
            },
        )
    return json.loads(run.stdout)["plays"][0]["tasks"][0]["hosts"]["localhost"]["msg"]


def test_dhcp4_pool_options_and_fixed_addresses() -> None:
    conf = render("kea-dhcp4.conf.j2")["Dhcp4"]
    assert conf["interfaces-config"]["interfaces"] == ["enp3s0"]
    subnet = conf["subnet4"][0]
    assert subnet["subnet"] == "10.0.0.0/24"
    assert subnet["pools"] == [{"pool": "10.0.0.100 - 192.0.2.199"}]
    assert subnet["option-data"] == [{"name": "routers", "data": "10.0.0.1"}]
    assert subnet["reservations"] == [
        {
            "hostname": "server1",
            "hw-address": "aa:bb:cc:dd:ee:01",
            "ip-address": "192.0.2.25",
        }
    ]
    options = {o["name"]: o["data"] for o in conf["option-data"]}
    assert options == {
        "domain-name-servers": "10.0.0.2, 192.0.2.24",
        "domain-name": "example.com",
        "domain-search": "example.com",
        "ntp-servers": "10.0.0.2",
        "tftp-server-name": "192.0.2.25",
    }
    assert conf["lease-database"]["type"] == "memfile"
    assert conf["dhcp-ddns"]["enable-updates"] is True
    assert conf["ddns-qualifying-suffix"] == "example.com."


def test_hot_standby_pair_lists_both_servers() -> None:
    hooks = render("kea-dhcp4.conf.j2")["Dhcp4"]["hooks-libraries"]
    assert hooks[0]["library"].endswith("/libdhcp_lease_cmds.so")
    ha = hooks[1]["parameters"]["high-availability"][0]
    assert ha["mode"] == "hot-standby"
    assert ha["this-server-name"] == "server1"
    assert [(p["name"], p["role"], p["url"]) for p in ha["peers"]] == [
        ("server1", "primary", "http://192.0.2.25:8000/"),
        ("server3", "standby", "http://192.0.2.24:8000/"),
    ]
    standby = render(
        "kea-dhcp4.conf.j2",
        dhcpd_is_primary=False,
        dhcpd_peer_server_ip="192.0.2.25",
        dhcpd_ha_this_name="server3",
        dhcpd_ha_peer_name="server1",
        dhcpd_ha_listen_ip="192.0.2.24",
    )["Dhcp4"]["hooks-libraries"][1]["parameters"]["high-availability"][0]
    assert {p["name"]: p["role"] for p in standby["peers"]} == {
        "server3": "standby",
        "server1": "primary",
    }


def test_single_server_has_no_ha_hooks() -> None:
    assert (
        render("kea-dhcp4.conf.j2", dhcpd_peer_server_ip="")["Dhcp4"]["hooks-libraries"]
        == []
    )


def test_ha_auth_reaches_both_sides() -> None:
    conf = render("kea-dhcp4.conf.j2", dhcpd_ha_auth_password="pw")["Dhcp4"]
    peers = conf["hooks-libraries"][1]["parameters"]["high-availability"][0]["peers"]
    assert all(p["basic-auth-password"] == "pw" for p in peers)
    agent = render("kea-ctrl-agent.conf.j2", dhcpd_ha_auth_password="pw")[
        "Control-agent"
    ]
    assert agent["http-host"] == "192.0.2.25"
    assert agent["authentication"]["clients"] == [{"user": "kea-ha", "password": "pw"}]


def test_ddns_updates_forward_and_reverse_zones_with_the_key() -> None:
    conf = render("kea-dhcp-ddns.conf.j2")["DhcpDdns"]
    assert conf["tsig-keys"] == [
        {
            "name": "192.0.2.25",
            "algorithm": "HMAC-SHA256",
            "secret": "c2VjcmV0c2VjcmV0c2VjcmV0",
        }
    ]
    forward = conf["forward-ddns"]["ddns-domains"]
    reverse = conf["reverse-ddns"]["ddns-domains"]
    assert [d["name"] for d in forward] == ["example.com."]
    assert [d["name"] for d in reverse] == ["0.0.10.in-addr.arpa."]
    assert forward[0]["dns-servers"] == [{"ip-address": "10.0.0.2"}]
    assert forward[0]["key-name"] == "192.0.2.25"


def test_configs_are_checked_by_kea_and_secrets_never_logged() -> None:
    tasks = load("tasks/configure/01_config.yml")
    for task in tasks:
        template = task.get("ansible.builtin.template")
        if template:
            assert template["validate"].endswith(" -t %s")
            assert template["mode"] == "0640"
    ddns = next(t for t in tasks if t["name"] == "Write the dynamic DNS configuration")
    assert ddns["no_log"] is True
    specs = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert specs["dhcpd_tsig_secret"]["no_log"] is True
    assert specs["dhcpd_ha_auth_password"]["no_log"] is True


def test_defaults_match_the_argument_specs() -> None:
    defaults = load("defaults/main.yml")
    specs = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert set(defaults) == set(specs)
    for name, spec in specs.items():
        assert spec["default"] == defaults[name], name


def test_role_pattern_layout_checks_the_state_on_every_run() -> None:
    """Batch 2 (decided): the state check used to run only for present, so a typo in dhcpd_state did
    nothing at all instead of stopping the run."""
    main = load("tasks/main.yml")
    names = [
        t.get("ansible.builtin.import_tasks")
        or t.get("ansible.builtin.include_tasks")
        or ""
        for t in main
    ]
    for state in ("install", "uninstall", "teardown"):
        assert names.index("preflight/main.yml") < names.index(f"state/{state}.yml")
    state_check = load("tasks/preflight/01_state.yml")[0]
    assert "when" not in state_check
    settings = load("tasks/preflight/02_settings.yml")[0]
    assert settings["when"] == "dhcpd_state == 'present'"


def test_teardown_stops_kea_before_removing_configuration_and_leases() -> None:
    teardown = load("tasks/state/teardown.yml")
    assert teardown[0]["ansible.builtin.include_tasks"] == "uninstall.yml"
    assert "{{ dhcpd_directory.leases }}" in teardown[1]["loop"]


def test_every_os_family_names_the_legacy_server_to_remove() -> None:
    """vars/redhat.yml had no legacy package list, so install failed on RedHat with an undefined variable."""
    assert load("vars/debian.yml")["dhcpd_os_legacy_pkg_names"] == ["isc-dhcp-server"]
    assert load("vars/redhat.yml")["dhcpd_os_legacy_pkg_names"] == ["dhcp-server"]
