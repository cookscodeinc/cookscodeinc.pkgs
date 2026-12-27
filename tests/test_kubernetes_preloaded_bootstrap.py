# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Protect the bounded opt-in control-plane bootstrap."""

import json
import runpy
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
        (
            t["ansible.builtin.include_tasks"]["file"]
            if isinstance(t["ansible.builtin.include_tasks"], dict)
            else t["ansible.builtin.include_tasks"]
        ): i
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
        kubernetes_api_advertise_address="192.168.100.18",
        kubernetes_kubelet_resolv_conf_effective="",
    )
    rendered = env.from_string(
        (ROLE / "templates/kubeadm-init-config.yaml.j2").read_text()
    ).render(**values)
    init, cluster, _ = list(yaml.safe_load_all(rendered))
    # In both profiles: the node is known by the address that was given.
    assert init["nodeRegistration"]["kubeletExtraArgs"] == [
        {"name": "node-ip", "value": "192.168.100.18"}
    ]
    if profile == "online":
        assert "imagePullPolicy" not in init["nodeRegistration"]
        assert "apiServer" not in cluster
    else:
        assert init["nodeRegistration"]["imagePullPolicy"] == "Never"
        assert cluster["apiServer"]["extraArgs"] == [
            {"name": "enable-bootstrap-token-auth", "value": "false"}
        ]
        assert init["skipPhases"] == ["addon"]
        assert (
            init["patches"]["directory"]
            == "/etc/kubernetes/cookscodeinc-offline-patches"
        )


def test_local_image_checks_do_not_pull() -> None:
    tasks = load("tasks/cluster/preloaded_images.yml")
    commands = [t for t in tasks if "ansible.builtin.command" in t]
    assert len(commands) == 3
    assert commands[0]["ansible.builtin.command"]["argv"][:3] == [
        "kubeadm",
        "config",
        "validate",
    ]
    assert commands[1]["ansible.builtin.command"]["argv"][:4] == [
        "kubeadm",
        "config",
        "images",
        "list",
    ]
    assert "inspecti" in commands[2]["ansible.builtin.command"]["argv"]
    assert commands[2]["no_log"] is True
    assert "repoTags" in str(tasks[-1])
    assert "repoDigests" in str(tasks[-1])
    assert tasks[-1]["no_log"] is True


def test_preloaded_lifecycle_requires_identity_and_explicit_approval() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert defaults["kubernetes_preloaded_bootstrap_approved"] is False
    assert options["kubernetes_preloaded_bootstrap_approved"]["default"] is False
    assert defaults["kubernetes_preloaded_guest_uuid"] == ""
    tasks = load("tasks/state/install.yml")
    gate = next(
        t
        for t in tasks
        if t["name"] == "Require the bounded preloaded control-plane profile"
    )
    assert (
        "kubernetes_preloaded_bootstrap_approved | bool"
        in gate["ansible.builtin.assert"]["that"]
    )
    identity = next(
        t
        for t in tasks
        if t.get("ansible.builtin.include_tasks") == "cluster/preloaded_lifecycle.yml"
    )
    assert tasks.index(identity) < next(
        i
        for i, t in enumerate(tasks)
        if t.get("ansible.builtin.include_tasks") == "configure/main.yml"
    )
    preflight = load("tasks/cluster/preflight.yml")
    service = next(
        t["ansible.builtin.systemd_service"]
        for t in preflight
        if "ansible.builtin.systemd_service" in t
    )
    assert service["enabled"] == "{{ kubernetes_bootstrap_profile == 'online' }}"
    assert service["state"] == "started"
    kubeadm = load("tasks/cluster/kubeadm.yml")
    assert (
        next(t for t in kubeadm if t.get("register") == "kubernetes_kubeadm_init")[
            "no_log"
        ]
        is True
    )
    assert kubeadm[-1]["ansible.builtin.include_tasks"] == "preloaded_startup.yml"


@pytest.mark.parametrize(
    ("api", "pods", "services", "accepted"),
    [
        ("192.168.100.18", "10.240.0.0/16", "10.241.0.0/20", True),
        ("192.168.100.19", "10.240.0.0/16", "10.241.0.0/20", False),
        ("192.168.100.18", "10.240.0.0/16", "10.240.0.0/20", False),
        ("192.168.100.18", "192.168.100.0/24", "10.241.0.0/20", False),
        ("192.168.100.18", "10.240.0.0/16", "192.168.100.16/28", False),
        ("192.168.100.18", "8.0.0.0/8", "10.241.0.0/20", False),
        ("127.0.0.1", "10.240.0.0/16", "10.241.0.0/20", False),
    ],
)
def test_private_network_plan(
    api: str, pods: str, services: str, accepted: bool
) -> None:

    validate = runpy.run_path(str(ROLE / "files/kubernetes_bootstrap_network.py"))[
        "validate"
    ]
    links = [
        {
            "ifname": "lo",
            "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8}],
        },
        {
            "ifname": "enp1s0",
            "addr_info": [
                {"family": "inet", "local": "192.168.100.18", "prefixlen": 28}
            ],
        },
    ]
    if accepted:
        validate(api, pods, services, links)
    else:
        with pytest.raises(ValueError):
            validate(api, pods, services, links)


def test_preloaded_authentication_checks_precede_configuration_and_follow_init() -> (
    None
):
    lifecycle = load("tasks/cluster/preloaded_lifecycle.yml")
    assert lifecycle[-2]["ansible.builtin.include_tasks"] == "preloaded_api_policy.yml"
    assert lifecycle[-2]["when"] == "kubernetes_preloaded_state.results[0].stat.exists"
    assert (
        lifecycle[-1]["ansible.builtin.include_tasks"] == "preloaded_static_policy.yml"
    )
    kubeadm = load("tasks/cluster/kubeadm.yml")
    assert any(
        t.get("ansible.builtin.include_tasks") == "preloaded_api_policy.yml"
        for t in kubeadm
    )
    assert "InternalIP" in str(kubeadm)
    assert "NoSchedule" in str(kubeadm)
    policy = load("tasks/cluster/preloaded_api_policy.yml")
    assert policy[0]["no_log"] is True and policy[1]["no_log"] is True
    assert "--enable-bootstrap-token-auth=false" in str(policy[1])
