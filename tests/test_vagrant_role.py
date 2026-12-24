# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for the vagrant role after the role pattern cleanup (decided, batch 2)."""

from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "vagrant"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8")) or []


def test_preflight_runs_before_every_state() -> None:
    main = load("tasks/main.yml")
    names = [
        t.get("ansible.builtin.import_tasks")
        or t.get("ansible.builtin.include_tasks")
        or ""
        for t in main
    ]
    for state in ("install", "uninstall", "teardown"):
        assert names.index("preflight/main.yml") < names.index(f"state/{state}.yml")
    spec = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert spec["vagrant_state"]["choices"] == ["present", "absent", "teardown"]


def test_teardown_never_destroys_vms() -> None:
    """Removing Vagrant must not take VMs with it: teardown removes the repository and ~/.vagrant.d only."""
    text = (ROLE / "tasks/state/teardown.yml").read_text(encoding="utf-8")
    assert "vagrant destroy" not in text
    assert "VirtualBox VMs" not in text
    assert "{{ sudo_user_home }}/.vagrant.d" in text


def test_every_enabled_box_must_exist() -> None:
    checks = load("tasks/preflight/02_packages.yml")
    boxes = next(
        t
        for t in checks
        if t["name"] == "Require every enabled box to be one the role knows"
    )
    assert boxes["ansible.builtin.assert"]["that"] == [
        "vagrant_unknown_boxes | length == 0"
    ]
    known = {
        box["server_vars"]
        for box in yaml.safe_load((ROLE / "vars/main.yml").read_text())["vagrant_boxes"]
    }
    assert known <= {path.name for path in (ROLE / "vars/vms").glob("*.yml")}


def test_plugin_diagnostics_only_with_debug() -> None:
    """The diagnostic dump ran on every install and failed as root (no plugin list registered)."""
    plugins = load("tasks/configure/02_plugins.yml")
    show = next(
        t for t in plugins if t["name"] == "Show the installed and requested plugins"
    )
    assert show["when"] == ["vagrant_debug | bool", 'sudo_user != "root"']


def test_vm_steps_keep_their_includes() -> None:
    create = (ROLE / "tasks/configure/vms/create.yml").read_text(encoding="utf-8")
    assert (
        "include_tasks: directory.yml" in create
        and "include_tasks: files.yml" in create
    )
    vms = load("tasks/configure/vms/main.yml")
    assert [t["ansible.builtin.include_tasks"] for t in vms] == [
        "create.yml",
        "admin_user.yml",
    ]


def test_vm_definitions_pass_only_settings_their_roles_have() -> None:
    """A setting a role no longer has is ignored without a word, and the VM silently loses what it asked for."""
    seen = 0
    for path in sorted((ROLE / "vars/vms").glob("*.yml")):
        for entry in yaml.safe_load(path.read_text(encoding="utf-8")).get("vagrant_roles") or []:
            collection, _, name = entry["role"].rpartition(".")
            if collection != "cookscodeinc.pkgs":
                continue
            spec = ROLE.parent / name / "meta/argument_specs.yml"
            options = yaml.safe_load(spec.read_text(encoding="utf-8"))["argument_specs"]["main"]["options"]
            unknown = sorted(set(entry.get("vars") or {}) - set(options))
            assert not unknown, f"{path.name} passes settings {entry['role']} does not have: {unknown}"
            seen += 1
    assert seen >= 4
