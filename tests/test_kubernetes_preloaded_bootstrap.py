# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Protect the bounded opt-in control-plane bootstrap."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import Environment, StrictUndefined

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def test_defaults_preserve_online_behavior() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    for key, expected in (
        ("kubernetes_bootstrap_profile", "online"),
        ("kubernetes_preloaded_package_versions", {}),
        ("kubernetes_preloaded_image_digests", {}),
    ):
        assert defaults[key] == options[key]["default"] == expected


def test_no_online_install_in_preloaded_profile() -> None:
    tasks = load("tasks/state/install.yml")
    package_tasks = [t for t in tasks if "ansible.builtin.include_role" in t]
    assert len(package_tasks) == 3
    for task in package_tasks:
        conditions = task["when"]
        if isinstance(conditions, str):
            conditions = [conditions]
        assert 'kubernetes_bootstrap_profile == "online"' in conditions
    includes = {
        t["ansible.builtin.include_tasks"]: i
        for i, t in enumerate(tasks)
        if "ansible.builtin.include_tasks" in t
    }
    assert (
        includes["cluster/preloaded_packages.yml"] < includes["cluster/standalone.yml"]
    )
    assert (
        includes["configure/main.yml"]
        < includes["cluster/preloaded_images.yml"]
        < includes["cluster/main.yml"]
    )
    assert "not kubernetes_allow_control_plane_workloads | bool" in str(tasks)
    assert "not kubernetes_manage_plugins | bool" in str(tasks)


@pytest.mark.parametrize("profile", ["online", "preloaded"])
def test_kubeadm_image_pull_policy(profile: str) -> None:
    env = Environment(undefined=StrictUndefined, trim_blocks=True)

    env.filters["to_json"] = json.dumps
    env.filters["bool"] = bool
    values = load("defaults/main.yml")
    values.update(
        kubernetes_bootstrap_profile=profile,
        kubernetes_node_name_effective="agent-kube",
        kubernetes_cri_socket_effective="unix:///run/containerd/containerd.sock",
        kubernetes_pod_subnet_effective="10.244.0.0/16",
    )
    rendered = env.from_string(
        (ROLE / "templates/kubeadm-init-config.yaml.j2").read_text()
    ).render(**values)
    init = next(iter(yaml.safe_load_all(rendered)))
    if profile == "online":
        assert "imagePullPolicy" not in init["nodeRegistration"]
    else:
        assert init["nodeRegistration"]["imagePullPolicy"] == "Never"


def test_local_image_checks_do_not_pull() -> None:
    tasks = load("tasks/cluster/preloaded_images.yml")
    commands = [t for t in tasks if "ansible.builtin.command" in t]
    assert len(commands) == 2
    assert commands[0]["ansible.builtin.command"]["argv"][:4] == [
        "kubeadm",
        "config",
        "images",
        "list",
    ]
    assert "inspecti" in commands[1]["ansible.builtin.command"]["argv"]
    assert commands[1]["no_log"] is True
    assert "repoTags" in str(tasks[-1])
    assert "repoDigests" in str(tasks[-1])
    assert tasks[-1]["no_log"] is True
