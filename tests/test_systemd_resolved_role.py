# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Render the systemd-resolved drop-in and check the opt-in host entry."""

from pathlib import Path

import jinja2
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/systemd_resolved"


def render(**extra: object) -> str:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(ROLE / "templates")),
        trim_blocks=True,
        keep_trailing_newline=True,
    )
    context = {"systemd_resolved_dns_servers": ["192.0.2.2"], "systemd_resolved_domain_name": "example.com"}
    context.update(extra)
    return env.get_template("10-dns-overrides.conf.j2").render(context)


def test_default_output_is_unchanged() -> None:
    assert [line for line in render(systemd_resolved_routing_domains=[]).splitlines() if line] == [
        "[Resolve]",
        "DNS=192.0.2.2",
        "Domains=example.com",
    ]


def test_routing_domains_are_written_as_routing_only() -> None:
    text = render(systemd_resolved_routing_domains=["example.com", "2.0.192.in-addr.arpa"])
    assert "Domains=example.com ~example.com ~2.0.192.in-addr.arpa" in text.splitlines()


def test_host_entry_is_opt_in_and_replaces_the_loopback_line() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["systemd_resolved_routing_domains"] == []
    assert defaults["systemd_resolved_manage_host_entry"] is False
    tasks = yaml.safe_load((ROLE / "tasks/install.yml").read_text())
    host_task = next(task for task in tasks if "ansible.builtin.lineinfile" in task)
    assert host_task["when"] == "systemd_resolved_manage_host_entry | bool"
    regexp = host_task["ansible.builtin.lineinfile"]["regexp"]
    assert regexp.startswith("^(127\\.0\\.1\\.1|")
    check = next(task for task in tasks if "ansible.builtin.assert" in task)
    assert check["when"] == "systemd_resolved_manage_host_entry | bool"


def test_argument_specs_list_every_new_option() -> None:
    spec = yaml.safe_load((ROLE / "meta/argument_specs.yml").read_text())["argument_specs"]["main"]["options"]
    for name in (
        "systemd_resolved_routing_domains",
        "systemd_resolved_manage_host_entry",
        "systemd_resolved_host_entry_address",
        "systemd_resolved_host_entry_names",
    ):
        assert name in spec
