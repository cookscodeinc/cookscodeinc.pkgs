# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The base package roles follow the collection's pattern (openldap, kerberos)."""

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
def test_native_names_live_in_the_os_family_vars_files(role: str) -> None:
    base = ROOT / "roles" / role
    assert set(load(base / "defaults/main.yml")) == {
        f"{role}_state",
        f"{role}_gui",
        f"{role}_debug",
    }
    built = (base / "vars/main.yml").read_text(encoding="utf-8")
    assert f"_{role}_pkg_names_override" in built
    assert (
        f"{role}_os_cli_pkg_names | default([])" in built
        and f"{role}_os_gui_pkg_names | default([])" in built
    )
    for family in FAMILIES:
        native = load(base / "vars" / f"{family}.yml")
        assert set(native) == {
            f"{role}_os_cli_pkg_names",
            f"{role}_os_gui_pkg_names",
        }, (role, family)
        both = native[f"{role}_os_cli_pkg_names"] + native[f"{role}_os_gui_pkg_names"]
        assert both and all(isinstance(name, str) and name for name in both), (
            role,
            family,
        )
        assert len(both) == len(set(both)), (role, family)


@pytest.mark.parametrize("role", BASE_ROLES)
def test_state_tasks_and_no_state_passed_to_a_module(role: str) -> None:
    spec = load(ROOT / "roles" / role / "meta/argument_specs.yml")
    options = spec["argument_specs"]["main"]["options"]
    assert options[f"{role}_state"]["choices"] == ["present", "absent", "teardown"]
    assert options[f"{role}_gui"]["default"] is True
    tasks = ROOT / "roles" / role / "tasks"
    main = (tasks / "main.yml").read_text(encoding="utf-8")
    assert "Loading variables file" in main and "package_facts" in main
    for state in ("install", "uninstall", "teardown"):
        assert f"state/{state}.yml" in main
        text = (tasks / "state" / f"{state}.yml").read_text(encoding="utf-8")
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
            native = load(ROOT / "roles" / role / "vars" / f"{family}.yml")
            clash = sorted(
                set(
                    native[f"{role}_os_cli_pkg_names"]
                    + native[f"{role}_os_gui_pkg_names"]
                )
                & owned
            )
            assert not clash, (role, family, clash)
