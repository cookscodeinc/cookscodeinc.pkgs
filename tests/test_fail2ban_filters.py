# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""fail2ban: extra filters are written as filter.d/<name>.conf files."""

from pathlib import Path

import jinja2
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "fail2ban"


def test_filters_are_written_to_filter_d() -> None:
    tasks = yaml.safe_load((ROLE / "tasks/configure/main.yml").read_text("utf-8"))
    deploy = next(t for t in tasks if t["name"] == "Deploy extra filters")
    assert deploy["ansible.builtin.template"]["dest"] == "{{ fail2ban_directory.filter }}/{{ filter.key }}.conf"
    assert yaml.safe_load((ROLE / "defaults/main.yml").read_text("utf-8"))["fail2ban_filters"] == {}


def test_filter_template_writes_a_definition_section() -> None:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROLE / "templates")))
    text = env.get_template("filter.conf.j2").render(
        ansible_managed="managed", f2b_filter={"failregex": "^<HOST> - x", "ignoreregex": ""}
    )
    assert "[Definition]" in text
    assert "failregex = ^<HOST> - x" in text


def test_extra_jails_are_merged_over_the_shared_jails() -> None:
    tasks = yaml.safe_load((ROLE / "tasks/configure/main.yml").read_text("utf-8"))
    deploy = next(t for t in tasks if t["name"] == "Deploy Traffic Jail Configuration overrides")
    assert deploy["loop"] == "{{ fail2ban_jail_conf | combine(fail2ban_extra_jails | default({})) | dict2items }}"
    assert yaml.safe_load((ROLE / "defaults/main.yml").read_text("utf-8"))["fail2ban_extra_jails"] == {}


def test_sshd_jail_allows_at_least_three_real_tries() -> None:
    jails = yaml.safe_load((ROLE / "defaults/main.yml").read_text("utf-8"))["fail2ban_jail_conf"]
    assert jails["sshd"]["maxretry"] >= 5
    assert jails["sshd"]["findtime"] == "10m"
