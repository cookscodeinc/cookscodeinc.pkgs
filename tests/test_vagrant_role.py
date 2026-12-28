# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for the vagrant role after the role pattern cleanup."""

from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "vagrant"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8")) or []


def test_preflight_runs_before_every_state() -> None:
    main = load("tasks/main.yml")
    names = [t.get("ansible.builtin.import_tasks") or t.get("ansible.builtin.include_tasks") or "" for t in main]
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


def test_plugin_diagnostics_only_with_debug() -> None:
    """The diagnostic dump ran on every install and failed as root (no plugin list registered)."""
    plugins = load("tasks/configure/02_plugins.yml")
    show = next(t for t in plugins if t["name"] == "Show the installed and requested plugins")
    assert show["when"] == ["vagrant_debug | bool", 'sudo_user != "root"']


def test_enterprise_linux_gets_hashicorps_repository_and_teardown_takes_it_away() -> None:
    """The package is not in the distribution there, so without the repository the role cannot install."""
    on_el = ["ansible_facts['os_family'] == 'RedHat'", "ansible_facts['distribution'] != 'Fedora'"]
    found = {}
    for state in ("install", "teardown"):
        task = next(t for t in load(f"tasks/state/{state}.yml") if "ansible.builtin.include_role" in t)
        assert task["ansible.builtin.include_role"]["name"] == "cookscodeinc.utils.repo_add"
        assert task["when"] == on_el
        found[state] = task["vars"]
    assert found["install"]["repo_add_id"] == found["teardown"]["repo_add_id"] == "hashicorp"
    assert found["teardown"]["repo_add_state"] == "absent"
    names = load("vars/main.yml")
    assert found["install"]["repo_add_redhat_baseurl"] == "{{ vagrant_rpm_repo_url }}"
    assert names["vagrant_rpm_repo_url"].startswith("https://rpm.releases.hashicorp.com/RHEL/$releasever/")
    assert found["install"]["repo_add_redhat_gpgkey"] == "{{ vagrant_rpm_repo_key_url }}"
    assert names["vagrant_rpm_repo_key_url"] == "https://rpm.releases.hashicorp.com/gpg"


def test_every_package_step_goes_through_pkg_manager() -> None:
    steps = {}
    for path in sorted((ROLE / "tasks").rglob("*.yml")):
        for task in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
            assert not {"ansible.builtin.apt", "ansible.builtin.dnf", "ansible.builtin.package"} & set(task), path.name
            role = task.get("ansible.builtin.include_role", {}).get("name")
            if role == "cookscodeinc.utils.pkg_manager":
                wanted = task["vars"]
                steps[path.name] = (wanted["pkg_manager_pkgs"], wanted["pkg_manager_state"])
    assert steps == {
        "01_repository.yml": (["gnupg"], "present"),
        "install.yml": ("{{ vagrant_pkg_names }}", "present"),
        "uninstall.yml": ("{{ vagrant_pkg_names }}", "absent"),
    }
