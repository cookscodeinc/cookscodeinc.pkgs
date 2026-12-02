# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test the actual package-selection expression and lifecycle without installation."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("state", ["present", "absent", "teardown"])
@pytest.mark.parametrize("manage", [False, True])
def test_compose_package_selection(tmp_path: Path, state: str, manage: bool) -> None:
    cli = shutil.which("ansible-playbook")
    if cli is None:
        pytest.skip("Ansible CLI not installed")
    role = tmp_path / "roles/podman"
    shutil.copytree(ROOT / "roles/podman", role)
    for name in ("install", "uninstall"):
        path = role / "tasks/state" / f"{name}.yml"
        tasks = yaml.safe_load(path.read_text())
        for task in tasks:
            package = task.pop("ansible.builtin.package")
            task["ansible.builtin.set_fact"] = {
                "fixture_packages": package["name"],
                "fixture_package_state": package["state"],
            }
            task.pop("become")
        path.write_text(yaml.safe_dump(tasks))
    expected = ["podman", "podman-compose"] if manage else ["podman"]
    play = tmp_path / "fixture.yml"
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "vars": {"ansible_facts": {"os_family": "Debian"}},
                    "roles": ["podman"],
                    "tasks": [
                        {
                            "ansible.builtin.assert": {
                                "that": [
                                    f"fixture_packages == {expected!r}",
                                    "fixture_package_state == "
                                    + repr(
                                        "present" if state == "present" else "absent"
                                    ),
                                ]
                            }
                        }
                    ],
                }
            ]
        )
    )
    values = {"podman_state": state, "podman_manage_compose": manage}
    result = subprocess.run(
        [cli, "-i", "localhost,", str(play), "-e", json.dumps(values)],
        cwd=tmp_path,
        env={
            **os.environ,
            "ANSIBLE_NOCOWS": "1",
            "ANSIBLE_ROLES_PATH": str(role.parent),
        },
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
