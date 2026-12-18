# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Loop variables never reuse a name the role already sets.

A loop_var with the same name as a variable in the role's defaults or vars makes Ansible warn ("The loop variable ...
is already in use") on every run and hides the role's own value inside the loop. The mdadm role set mdadm_device in
vars/main.yml while 01_array.yml looped with loop_var mdadm_device (seen on server1, 2026-12-16).
"""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = sorted(p for p in (ROOT / "roles").iterdir() if (p / "tasks").is_dir())


def _role_variables(role: Path) -> set[str]:
    names: set[str] = set()
    for folder in ("defaults", "vars"):
        for path in sorted((role / folder).glob("*.yml")) if (role / folder).is_dir() else []:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                names.update(data)
    return names


def _loop_vars(node: object) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        control = node.get("loop_control")
        if isinstance(control, dict) and isinstance(control.get("loop_var"), str):
            found.append(control["loop_var"])
        for value in node.values():
            found.extend(_loop_vars(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_loop_vars(value))
    return found


@pytest.mark.parametrize("role", ROLES, ids=[r.name for r in ROLES])
def test_no_loop_var_reuses_a_role_variable(role: Path) -> None:
    variables = _role_variables(role)
    clashes = []
    for path in sorted((role / "tasks").rglob("*.yml")):
        for name in _loop_vars(yaml.safe_load(path.read_text(encoding="utf-8"))):
            if name in variables:
                clashes.append(f"{path.relative_to(ROOT)}: loop_var {name}")
    assert not clashes, "loop_var names that a role variable already uses:\n" + "\n".join(clashes)


def test_the_check_finds_the_mdadm_clash_it_was_written_for() -> None:
    tasks = [{"name": "t", "debug": {}, "loop": [1], "loop_control": {"loop_var": "mdadm_device"}}]
    assert _loop_vars({"block": tasks}) == ["mdadm_device"]
