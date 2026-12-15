# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The base package roles: OS names in vars/<os_family>.yml like the collection's other roles, a GUI switch."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BASE_ROLES = (
    "common_base",
    "desktop_base",
    "dev_base",
    "media_base",
    "server_base",
    "business_base",
    "cad_base",
)
FAMILIES = ("debian", "redhat", "archlinux")


def load(path: Path) -> object:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("role", BASE_ROLES)
def test_names_live_in_the_os_family_vars_files(role: str) -> None:
    base = ROOT / "roles" / role
    defaults = load(base / "defaults/main.yml")
    assert set(defaults) == {
        f"{role}_state",
        f"{role}_gui",
        f"{role}_extra_pkg_names",
        f"{role}_exclude_pkg_names",
        f"{role}_debug",
    }
    assert (
        defaults[f"{role}_extra_pkg_names"]
        == []
        == defaults[f"{role}_exclude_pkg_names"]
    )
    combined = (base / "vars/main.yml").read_text(encoding="utf-8")
    assert (
        f"{role}_os_pkg_names | default([])" in combined
        and f"{role}_os_gui_pkg_names | default([])" in combined
    )
    for family in FAMILIES:
        names = load(base / "vars" / f"{family}.yml")
        assert set(names) == {f"{role}_os_pkg_names", f"{role}_os_gui_pkg_names"}, (
            role,
            family,
        )
        both = names[f"{role}_os_pkg_names"] + names[f"{role}_os_gui_pkg_names"]
        assert both and all(isinstance(name, str) and name for name in both), (
            role,
            family,
        )
        assert len(both) == len(set(both)), (role, family)


@pytest.mark.parametrize("role", BASE_ROLES)
def test_state_dispatch_and_no_state_passed_to_a_module(role: str) -> None:
    spec = load(ROOT / "roles" / role / "meta/argument_specs.yml")
    options = spec["argument_specs"]["main"]["options"]
    assert options[f"{role}_state"]["choices"] == ["present", "absent", "teardown"]
    assert options[f"{role}_gui"]["default"] is True
    main = (ROOT / "roles" / role / "tasks/main.yml").read_text(encoding="utf-8")
    assert "ansible_facts['os_family'] | lower }}.yml" in main
    assert f"{role}_state | default('present') == 'present'" in main
    assert f"{role}_state | default('present') in ['absent', 'teardown']" in main
    for name in ("install.yml", "uninstall.yml"):
        text = (ROOT / "roles" / role / "tasks" / name).read_text(encoding="utf-8")
        assert "cookscodeinc.utils.pkg_manager" in text
        assert not re.search(rf"state: \"\{{\{{ {role}_state", text)


def test_no_base_list_installs_a_package_another_role_owns() -> None:
    """A package with a role of its own (nano, code, git, ...) stays out of the base lists, so it is installed once."""
    owned = {
        path.name.replace("_", "-")
        for path in (ROOT / "roles").iterdir()
        if path.is_dir()
    }
    owned |= {path.name for path in (ROOT / "roles").iterdir() if path.is_dir()}
    for role in BASE_ROLES:
        for family in FAMILIES:
            names = load(ROOT / "roles" / role / "vars" / f"{family}.yml")
            clash = sorted(
                set(names[f"{role}_os_pkg_names"] + names[f"{role}_os_gui_pkg_names"])
                & owned
            )
            assert not clash, (role, family, clash)
