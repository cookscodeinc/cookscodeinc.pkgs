# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for the guest downloads of roles/quickemu: interface, quickget naming, run-once rule, refusal of
an unfinished download, and removal. The virtual machines themselves run under libvirt.
"""

from pathlib import Path
from typing import Any

import jinja2
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/quickemu"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def tasks_of(relative: str) -> list[dict]:
    found: list[dict] = []

    def walk(items: list[dict]) -> None:
        for task in items or []:
            found.append(task)
            for key in ("block", "rescue", "always"):
                walk(task.get(key, []))

    walk(load(relative))
    return found


def files_name(guest: dict) -> str:
    """quickget's name for a guest's files, computed the way tasks/configure/guest.yml does."""
    fact = next(
        t
        for t in tasks_of("tasks/configure/guest.yml")
        if "ansible.builtin.set_fact" in t
    )
    expression = fact["ansible.builtin.set_fact"]["quickemu_guest_files"].strip()
    env = jinja2.Environment()
    env.filters["select"] = lambda items: [i for i in items if i]
    return env.from_string(expression).render(quickemu_guest=guest).strip()


def test_defaults_and_specification_agree() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    for name in (
        "quickemu_guests",
        "quickemu_guest_dir",
        "quickemu_guest_download_timeout",
    ):
        assert name in defaults and name in options
        assert options[name].get("default") == defaults[name]
    assert defaults["quickemu_guests"] == []
    guest_options = options["quickemu_guests"]["options"]
    assert {k for k, v in guest_options.items() if v.get("required")} == {
        "name",
        "os",
        "release",
    }
    assert guest_options["state"]["choices"] == ["present", "absent"]


def test_guest_downloads_start_no_virtual_machine() -> None:
    """Owner decision 2026-12-14 (B1): for agent VMs quickget only acquires the OS and libvirt runs the VM, so the
    guest download starts nothing (running VMs is the separate, optional quickemu_vms feature).
    """
    for name in ("tasks/configure/02_guests.yml", "tasks/configure/guest.yml"):
        text = (ROLE / name).read_text(encoding="utf-8")
        assert "systemd_service" not in text and "quickemu --vm" not in text


@pytest.mark.parametrize(
    ("guest", "expected"),
    [
        ({"os": "windows", "release": "11"}, "windows-11"),
        ({"os": "windows", "release": 11}, "windows-11"),
        ({"os": "ubuntu", "release": "24.04", "edition": ""}, "ubuntu-24.04"),
        ({"os": "fedora", "release": "41", "edition": "KDE"}, "fedora-41-KDE"),
    ],
)
def test_files_name_follows_quickget(guest: dict, expected: str) -> None:
    assert files_name(guest) == expected


def test_quickget_runs_once_and_an_unfinished_download_stops_the_run() -> None:
    tasks = tasks_of("tasks/configure/guest.yml")
    download = next(t for t in tasks if "ansible.builtin.command" in t)
    assert download["ansible.builtin.command"]["creates"].endswith(
        "/{{ quickemu_guest_files }}.conf"
    )
    assert download["async"] == "{{ quickemu_guest_download_timeout }}"
    check = next(t for t in tasks if "ansible.builtin.assert" in t)
    assert "isdir" in " ".join(check["ansible.builtin.assert"]["that"])


def test_absent_and_teardown_delete_the_downloads() -> None:
    tasks = tasks_of("tasks/configure/guest.yml")
    delete = next(
        t for t in tasks if t.get("ansible.builtin.file", {}).get("state") == "absent"
    )
    assert delete["ansible.builtin.file"]["path"] == "{{ quickemu_guest_path }}"
    teardown = load("tasks/state/teardown.yml")
    assert {"path": "{{ quickemu_guest_dir }}", "state": "absent"} in [
        t.get("ansible.builtin.file") for t in teardown
    ]
