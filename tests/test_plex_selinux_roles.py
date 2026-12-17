# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for plex and selinux after the role pattern cleanup (decided, batch 2)."""

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load(relative: str) -> Any:
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


def tasks(role: str, relative: str) -> list[dict[str, Any]]:
    return load(f"roles/{role}/tasks/{relative}") or []


@pytest.mark.parametrize("role", ("plex", "selinux"))
def test_preflight_runs_before_every_state(role: str) -> None:
    main = tasks(role, "main.yml")
    names = [
        t.get("ansible.builtin.import_tasks")
        or t.get("ansible.builtin.include_tasks")
        or ""
        for t in main
    ]
    for state in ("install", "uninstall", "teardown"):
        assert names.index("preflight/main.yml") < names.index(f"state/{state}.yml")
    assert (
        tasks(role, "preflight/main.yml")[0]["ansible.builtin.import_tasks"]
        == "01_state.yml"
    )
    spec = load(f"roles/{role}/meta/argument_specs.yml")["argument_specs"]["main"][
        "options"
    ]
    assert spec[f"{role}_state"]["choices"] == ["present", "absent", "teardown"]


def test_plex_repository_condition_names_redhat_correctly() -> None:
    """The old condition said 'Redhat'; ansible_facts['os_family'] is 'RedHat', so RedHat hosts never got the repo."""
    repo = tasks("plex", "configure/01_repository.yml")[0]
    assert repo["when"] == "ansible_facts['os_family'] in ['Debian', 'RedHat']"


def test_plex_keeps_the_library_on_absent() -> None:
    assert "plex_data_dir" not in yaml.safe_dump(tasks("plex", "state/uninstall.yml"))
    teardown = tasks("plex", "state/teardown.yml")
    assert any(
        t.get("ansible.builtin.file", {}).get("path") == "{{ plex_data_dir }}"
        for t in teardown
    )
    assert any(t.get("vars", {}).get("plex_repo_state") == "absent" for t in teardown)


def test_plex_privileged_tasks_raise_their_own_privileges() -> None:
    for path in sorted((ROOT / "roles/plex/tasks").rglob("*.yml")):
        for task in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
            if any(
                m in task
                for m in (
                    "ansible.builtin.package",
                    "ansible.builtin.systemd",
                    "ansible.builtin.file",
                )
            ):
                assert task.get("become") is True, (path.name, task["name"])


def test_selinux_never_guesses_packages_and_guards_removal() -> None:
    assert load("roles/selinux/defaults/main.yml")["selinux_pkg_names"] == []
    checks = tasks("selinux", "preflight/02_packages.yml")
    removal = next(
        t
        for t in checks
        if "selinux_allow_security_removal | bool"
        in t["ansible.builtin.assert"]["that"]
    )
    assert removal["when"] == "selinux_state in ['absent', 'teardown']"
    assert "selinux_os_known_pkg_names" in load("roles/selinux/vars/debian.yml")
