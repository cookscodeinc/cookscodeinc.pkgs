# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for the rbenv and rustup roles after the role pattern cleanup (decided, batch 2): the
three lifecycle states with a real absent (owner: "follow the correct pattern"), preflight first, and installers that
run only while the tool is missing."""

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("rbenv", "rustup")


def load(relative: str) -> Any:
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


def tasks(role: str, relative: str) -> list[dict[str, Any]]:
    return load(f"roles/{role}/tasks/{relative}") or []


def includes(role: str) -> list[str]:
    main = tasks(role, "main.yml")
    return [
        t.get("ansible.builtin.import_tasks")
        or t.get("ansible.builtin.include_tasks")
        or ""
        for t in main
    ]


@pytest.mark.parametrize("role", ROLES)
def test_preflight_runs_before_every_state(role: str) -> None:
    names = includes(role)
    for state in ("install", "uninstall", "teardown"):
        assert names.index("preflight/main.yml") < names.index(f"state/{state}.yml")
    assert (
        tasks(role, "preflight/main.yml")[0]["ansible.builtin.import_tasks"]
        == "01_state.yml"
    )


@pytest.mark.parametrize("role", ROLES)
def test_the_three_states_are_accepted(role: str) -> None:
    spec = load(f"roles/{role}/meta/argument_specs.yml")["argument_specs"]["main"][
        "options"
    ]
    assert spec[f"{role}_state"]["choices"] == ["present", "absent", "teardown"]


def test_rustup_absent_uninstalls_with_rustup_itself() -> None:
    """absent used to do nothing (an empty uninstall.yml that main.yml never included)."""
    uninstall = tasks("rustup", "state/uninstall.yml")
    command = next(t for t in uninstall if "ansible.builtin.command" in t)[
        "ansible.builtin.command"
    ]
    assert command["argv"][1:] == ["self", "uninstall", "-y"]
    assert command["removes"] == "{{ rustup_bin }}"


def test_rustup_installer_runs_only_while_rustup_is_missing() -> None:
    install = tasks("rustup", "state/install.yml")
    run = next(t for t in install if t["name"] == "Run the rustup installer")[
        "ansible.builtin.command"
    ]
    assert run["creates"] == "{{ rustup_bin }}"
    assert "--default-toolchain" in run["argv"]


def test_rustup_settings_live_in_defaults_so_inventories_can_change_them() -> None:
    """vars/main.yml used to repeat rustup_init_url, which beats any inventory value."""
    assert "rustup_init_url" not in (load("roles/rustup/vars/main.yml") or {})
    assert (
        load("roles/rustup/defaults/main.yml")["rustup_init_url"]
        == "https://sh.rustup.rs"
    )


def test_rbenv_absent_removes_every_bashrc_block_it_added() -> None:
    """The plugin blocks used to stay behind, putting missing directories on PATH."""
    uninstall = tasks("rbenv", "state/uninstall.yml")
    markers = [
        t["ansible.builtin.blockinfile"]["marker"]
        for t in uninstall
        if "ansible.builtin.blockinfile" in t
    ]
    assert markers == [
        "{{ rbenv_marker }}",
        "# {mark} rbenv plugin: {{ rbenv_plugin.name }}",
    ]
    assert all(t.get("become") is True for t in uninstall)


def test_rbenv_build_packages_use_os_names_and_become() -> None:
    assert "rbenv_os_dep_pkg_names" in load("roles/rbenv/vars/debian.yml")
    install = tasks("rbenv", "state/install.yml")
    package = next(t for t in install if "ansible.builtin.package" in t)
    assert package["become"] is True
    assert package["ansible.builtin.package"]["name"] == "{{ rbenv_dep_pkg_names }}"
