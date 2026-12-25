# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""bind9: no backup copies of generated files; old copies are removed, and only those (decided)."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "bind9"


def load(name: str) -> Any:
    return yaml.safe_load((ROLE / name).read_text("utf-8"))


def test_templates_keep_no_backup_copies() -> None:
    for task in load("tasks/configure/os/debian.yml"):
        template = task.get("ansible.builtin.template")
        if template:
            assert "backup" not in template, task["name"]
        assert "ansible.builtin.debug" not in task


def test_old_copies_are_removed_when_asked() -> None:
    include = next(
        t
        for t in load("tasks/configure/main.yml")
        if t["name"] == "Remove the role's old backup copies"
    )
    assert include["when"] == "bind9_remove_old_backups | bool"
    assert load("defaults/main.yml")["bind9_remove_old_backups"] is True
    find = load("tasks/configure/old_backups.yml")[0]["ansible.builtin.find"]
    assert find["use_regex"] is True
    assert find["recurse"] is False


def pattern() -> str:
    """The backup pattern as Ansible renders it with the role's Debian layout."""
    with tempfile.TemporaryDirectory() as tmp:
        play = Path(tmp) / "play.yml"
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
                                    "msg": "{{ __bind9_old_backup_pattern }}"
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
                json.dumps(
                    {
                        "bind9_second_level_domain": "example",
                        "bind9_reverse_ip_address_space": "2.0.192",
                    }
                ),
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


def test_pattern_matches_only_the_roles_backup_copies() -> None:
    """Names as in a real /etc/bind (2026-12-11), in the documentation domain."""
    rule = re.compile(pattern())
    for name in (
        "named.conf.1235480.2026-08-06@08:08:00~",
        "named.conf.local.13525.2026-06-14@20:47:00~",
        "named.conf.options.1247034.2026-08-06@09:58:55~",
        "named.conf.controls.219579.2026-06-09@04:03:43~",
        "named.conf.log.219610.2026-06-09@04:03:47~",
        "db.example.zone.4166.2026-06-14@19:36:49~",
        "db.reverse-2.0.192.zone.4166.2026-06-14@19:36:49~",
    ):
        assert rule.match(name), name
    for name in (
        "named.conf",
        "named.conf.local",
        "named.conf.default-zones",
        "bind.keys",
        "rndc.key",
        "db.local",
        "zones.rfc1918",
        "db.example.zone",
        "db.example.zone.signed",
        "named.conf.keys.1.2026-06-14@19:36:49~",
        "named.conf.1235480.2026-08-06@08:08:00~.extra",
    ):
        assert not rule.match(name), name


def test_debug_mode_shows_records_and_checks_without_changing_anything() -> None:
    include = next(
        t for t in load("tasks/install.yml") if t["name"] == "Bind9 debug output"
    )
    assert include["when"] == "bind9_debug_mode | bool"
    assert load("defaults/main.yml")["bind9_debug_mode"] is False
    tasks = load("tasks/debug.yml")
    names = [t["name"] for t in tasks]
    assert "DEBUG: Bind9 zone records" in names
    for task in tasks:
        command = task.get("ansible.builtin.command")
        if command:
            assert command["argv"][0] in ("named-checkconf", "named-checkzone")
            assert task["changed_when"] is False
            assert task["failed_when"] is False


def test_dynamic_updates_name_the_key_tsig_keygen_made() -> None:
    """tsig-keygen -a ALG CLIENT makes key "CLIENT"; allow-update must name that key, not its file."""
    template = (ROLE / "templates" / "debian" / "named.conf.local.j2").read_text(
        "utf-8"
    )
    assert "{%- set keyname = server -%}" in template
    assert "-tsig.key' -%}" not in template
    tsig = load("tasks/keys/tsig.yml")
    keygen = next(t for t in tsig if t["name"].startswith("Generate TSIG key"))
    assert keygen["ansible.builtin.command"].rstrip().endswith("{{ client_fqdn }}")


def test_the_clients_are_a_default_that_a_site_can_change() -> None:
    """A role's vars/ is stronger than every inventory; the argument specs have to say the same."""
    assert "bind9_acl_clients" not in load("vars/main.yml")
    default = load("defaults/main.yml")["bind9_acl_clients"]
    assert default == [
        "127.0.0.0/8",
        "{{ bind9_ip_address_space }}.0/{{ bind9_prefix_length }}",
    ]
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert options["bind9_acl_clients"]["default"] == default
