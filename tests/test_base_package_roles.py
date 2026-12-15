# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The base package roles: one list of plain distribution packages per OS family, through pkg_manager."""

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
def test_defaults_hold_two_lists_per_family_and_a_gui_switch(role: str) -> None:
    defaults = load(ROOT / "roles" / role / "defaults/main.yml")
    assert defaults[f"{role}_state"] == "present"
    assert defaults[f"{role}_debug"] is False
    assert defaults[f"{role}_gui"] is True
    cli, gui = defaults[f"{role}_packages"], defaults[f"{role}_gui_packages"]
    assert set(cli) == set(FAMILIES) == set(gui)
    for family in FAMILIES:
        names = cli[family] + gui[family]
        assert names and all(isinstance(name, str) and name for name in names), (
            role,
            family,
        )
        assert len(names) == len(set(names)), (role, family)  # no package on both lists


@pytest.mark.parametrize("role", BASE_ROLES)
def test_state_dispatch_and_no_state_passed_to_a_module(role: str) -> None:
    spec = load(ROOT / "roles" / role / "meta/argument_specs.yml")
    options = spec["argument_specs"]["main"]["options"]
    assert options[f"{role}_state"]["choices"] == ["present", "absent", "teardown"]
    assert options[f"{role}_packages"]["type"] == "dict"
    assert options[f"{role}_gui_packages"]["type"] == "dict"
    assert (
        options[f"{role}_gui"]["type"] == "bool"
        and options[f"{role}_gui"]["default"] is True
    )
    main = (ROOT / "roles" / role / "tasks/main.yml").read_text(encoding="utf-8")
    assert f"{role}_state | default('present') in ['absent', 'teardown']" in main
    assert f"{role}_state | default('present') == 'present'" in main
    assert not re.search(rf"state: \"\{{\{{ {role}_state", main)
    tasks = load(ROOT / "roles" / role / "tasks/main.yml")
    roles = [
        t["ansible.builtin.include_role"]["name"]
        for t in tasks
        if "ansible.builtin.include_role" in t
    ]
    assert roles == ["cookscodeinc.utils.pkg_manager", "cookscodeinc.utils.pkg_manager"]


def test_no_base_list_installs_a_package_another_role_owns() -> None:
    """A package with a role of its own (nano, code, git, ...) stays out of the base lists, so it is installed once."""
    owned = {
        path.name.replace("_", "-")
        for path in (ROOT / "roles").iterdir()
        if path.is_dir()
    }
    owned |= {path.name for path in (ROOT / "roles").iterdir() if path.is_dir()}
    for role in BASE_ROLES:
        defaults = load(ROOT / "roles" / role / "defaults/main.yml")
        lists = [
            *defaults[f"{role}_packages"].values(),
            *defaults[f"{role}_gui_packages"].values(),
        ]
        clash = sorted({name for names in lists for name in names} & owned)
        assert not clash, (role, clash)
