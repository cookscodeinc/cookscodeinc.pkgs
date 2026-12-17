# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for the handbrake, mkchromecast and uxplay roles after the role pattern cleanup (decided, batch 2): preflight before every state, the three lifecycle states, package tasks that raise their own
privileges, and repeat runs that change nothing."""

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("handbrake", "mkchromecast", "uxplay")


def load(relative: str) -> Any:
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


def tasks(role: str, relative: str) -> list[dict[str, Any]]:
    return load(f"roles/{role}/tasks/{relative}") or []


@pytest.mark.parametrize("role", ROLES)
def test_preflight_runs_before_every_state(role: str) -> None:
    main = tasks(role, "main.yml")
    names = [
        task.get("ansible.builtin.import_tasks")
        or task.get("ansible.builtin.include_tasks")
        for task in main
    ]
    preflight = names.index("preflight/main.yml")
    for state in ("install", "uninstall", "teardown"):
        assert preflight < names.index(f"state/{state}.yml")
    step = next(
        task
        for task in main
        if task.get("ansible.builtin.import_tasks") == "preflight/main.yml"
    )
    assert "when" not in step
    first = tasks(role, "preflight/main.yml")[0]
    assert first["ansible.builtin.import_tasks"] == "01_state.yml"


@pytest.mark.parametrize("role", ROLES)
def test_the_three_states_are_accepted_and_dispatched(role: str) -> None:
    spec = load(f"roles/{role}/meta/argument_specs.yml")["argument_specs"]["main"][
        "options"
    ]
    assert spec[f"{role}_state"]["choices"] == ["present", "absent", "teardown"]
    whens = {task.get("when") for task in tasks(role, "main.yml")}
    for state in ("present", "absent", "teardown"):
        assert f"{role}_state == '{state}'" in whens


@pytest.mark.parametrize("role", ROLES)
def test_package_tasks_raise_their_own_privileges(role: str) -> None:
    for state in ("install", "uninstall"):
        for task in tasks(role, f"state/{state}.yml"):
            if "ansible.builtin.package" in task:
                assert task.get("become") is True, (role, state, task["name"])


def test_uxplay_keeps_its_files_up_to_date_when_installed() -> None:
    """Before the cleanup the whole install was skipped once uxplay was installed, so a changed toggle script never
    reached the host."""
    install = next(
        task
        for task in tasks("uxplay", "main.yml")
        if task.get("name") == "Install UxPlay"
    )
    assert install["when"] == "uxplay_state == 'present'"
    teardown = tasks("uxplay", "state/teardown.yml")
    removed = next(task for task in teardown if "ansible.builtin.file" in task)
    assert removed["loop"] == [
        "{{ uxplay_toggle_path }}",
        "{{ uxplay_menu_entry_path }}",
    ]


def test_handbrake_builds_libdvdcss_only_while_it_is_missing() -> None:
    """dpkg-reconfigure libdvd-pkg downloads and builds libdvdcss2; it used to run (and report a change) every time."""
    steps = tasks("handbrake", "configure/01_dvdcss.yml")
    build = next(
        task
        for task in steps
        if task["name"] == "Build and install libdvdcss2 with libdvd-pkg"
    )
    assert "not in handbrake_dvdcss_status.stdout" in build["when"]
    assert load("roles/handbrake/vars/debian.yml")["handbrake_os_dvdcss_build"] is True
    assert load("roles/handbrake/vars/redhat.yml")["handbrake_os_dvdcss_build"] is False


def test_shared_plugins_stay_on_uninstall() -> None:
    """xfce4-genmon-plugin and the GStreamer plugins are shared with other software."""
    for role in ("mkchromecast", "uxplay"):
        names = [
            task["ansible.builtin.package"]["name"]
            for task in tasks(role, "state/uninstall.yml")
        ]
        assert names == [f"{{{{ {role}_pkg_names }}}}"]
