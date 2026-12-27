# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check the guarded standalone runtime configuration and lifecycle."""

import json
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
    [apt] = [t["ansible.builtin.apt"] for t in uninstall if "ansible.builtin.apt" in t]
    assert apt["purge"] is False and apt["autoremove"] is False
    # The only files taken away are the role's own proxy drop-in and its marker.
    [files] = [t for t in uninstall if "ansible.builtin.file" in t]
    assert all(item.startswith("{{ containerd_file.proxy }}") for item in files["loop"])
    assert (
        tasks("tasks/state/teardown.yml")[0]["ansible.builtin.include_tasks"]
        == "uninstall.yml"
    )


@pytest.mark.parametrize(
    ("major", "plugin", "field"),
    [
        ("1", "io.containerd.grpc.v1.cri", "sandbox_image"),
        ("2", "io.containerd.cri.v1.images", "pinned_images"),
    ],
)
def test_explicit_sandbox_image(major: str, plugin: str, field: str) -> None:

    env = Environment(trim_blocks=True, keep_trailing_newline=True)
    env.filters["to_json"] = json.dumps
    template = env.from_string((ROLE / "templates/config.toml.j2").read_text())
    image = "registry.k8s.io/pause:3.10.2"
    config = tomllib.loads(
        template.render(containerd_config_major=major, containerd_sandbox_image=image)
    )
    value = config["plugins"][plugin][field]
    assert (value if major == "1" else value["sandbox"]) == image


def test_preloaded_profile_is_bounded() -> None:
    defaults = tasks("defaults/main.yml")
    options = tasks("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    for key in (
        "containerd_install_profile",
        "containerd_preloaded_guest_uuid",
        "containerd_preloaded_config_sha256",
        "containerd_sandbox_image",
        "containerd_enable_service",
    ):
        assert defaults[key] == options[key]["default"]
    preloaded = tasks("tasks/state/preloaded.yml")
    assert not any("ansible.builtin.apt" in task for task in preloaded)
    assert "containerd_preloaded_guest_uuid" in str(preloaded[0])
    assert "containerd_package_version" in str(preloaded[0])
    assert "containerd_fresh_install_approved" in str(preloaded)
    assert "containerd_original_data.stat.exists" in str(preloaded)
    assert "containerd_preloaded_config_sha256" in str(preloaded)
    start = next(t for t in preloaded if "ansible.builtin.systemd_service" in t)
    assert start["ansible.builtin.systemd_service"]["enabled"] is False
    assert "RuntimeReady" in str(preloaded[-1])
    assert "state/preloaded.yml" in str(tasks("tasks/main.yml"))


def test_preloaded_template_matches_validated_pilot() -> None:
    env = Environment(trim_blocks=True, keep_trailing_newline=True)
    env.filters["to_json"] = json.dumps
    template = env.from_string((ROLE / "templates/config.toml.j2").read_text())
    rendered = template.render(
        containerd_config_major="2",
        containerd_install_profile="preloaded",
        containerd_sandbox_image="registry.k8s.io/pause:3.10.2",
    )
    assert rendered == """# Managed standalone Kubernetes runtime configuration.
version = 3

[plugins."io.containerd.cri.v1.runtime".containerd]
  default_runtime_name = "runc"

[plugins."io.containerd.cri.v1.runtime".containerd.runtimes.runc]
  runtime_type = "io.containerd.runc.v2"

[plugins."io.containerd.cri.v1.runtime".containerd.runtimes.runc.options]
  SystemdCgroup = true

[plugins."io.containerd.cri.v1.images".pinned_images]
  sandbox = "registry.k8s.io/pause:3.10.2"
"""
