# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check the guarded standalone runtime configuration and lifecycle."""

import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import Environment

ROLE = Path(__file__).resolve().parents[1] / "roles/containerd"


def tasks(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("major", "format_version", "plugin"),
    [
        ("1", 2, "io.containerd.grpc.v1.cri"),
        ("2", 3, "io.containerd.cri.v1.runtime"),
    ],
)
def test_config_template(major: str, format_version: int, plugin: str) -> None:
    template = Environment(trim_blocks=True, keep_trailing_newline=True).from_string(
        (ROLE / "templates/config.toml.j2").read_text(encoding="utf-8")
    )
    parsed = tomllib.loads(template.render(containerd_config_major=major))
    assert parsed["version"] == format_version
    assert set(parsed["plugins"]) == {plugin}
    runtime = parsed["plugins"][plugin]["containerd"]
    assert runtime["default_runtime_name"] == "runc"
    assert runtime["runtimes"]["runc"] == {
        "runtime_type": "io.containerd.runc.v2",
        "options": {"SystemdCgroup": True},
    }


def test_package_install_is_guarded() -> None:
    install = tasks("tasks/state/install.yml")
    package_index = next(
        i for i, task in enumerate(install) if "ansible.builtin.apt" in task
    )
    package = install[package_index]
    assert package["when"] == "containerd_fresh_node | bool"
    assert package["ansible.builtin.apt"]["fail_on_autoremove"] is True
    assert package["ansible.builtin.apt"]["policy_rc_d"] == 101
    assert any(
        "containerd_fresh_install_approved" in str(task)
        for task in install[:package_index]
    )
    assert any(
        "containerd_package_version" in str(task) for task in install[:package_index]
    )
    assert "containerd.io" in tasks("vars/main.yml")["containerd_conflicting_packages"]
    assert install[-1]["ansible.builtin.systemd_service"]["state"] == "started"


def test_configuration_is_fresh_only() -> None:
    config = tasks("tasks/configure/01_seed.yml")
    template = next(task for task in config if "ansible.builtin.template" in task)
    assert template["when"] == "containerd_fresh_node | bool"
    assert (
        template["ansible.builtin.template"]["validate"]
        == "containerd --config %s config dump"
    )
    assert any("hash(" in str(task) for task in config)
    assert any("stat.islnk" in str(task) for task in config)


def test_retirement_preserves_storage() -> None:
    uninstall = tasks("tasks/state/uninstall.yml")
    assert (
        uninstall[0]["ansible.builtin.assert"]["that"][0]
        == "containerd_removal_approved | bool"
    )
    assert "containerd.service" in str(uninstall[0])
    assert "--simulate" in uninstall[1]["ansible.builtin.command"]["argv"]
    assert uninstall[-1]["ansible.builtin.apt"]["purge"] is False
    assert uninstall[-1]["ansible.builtin.apt"]["autoremove"] is False
    assert not any("ansible.builtin.file" in task for task in uninstall)
    assert (
        tasks("tasks/state/teardown.yml")[0]["ansible.builtin.include_tasks"]
        == "uninstall.yml"
    )
