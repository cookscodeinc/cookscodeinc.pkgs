# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Protect the standalone Kubernetes runtime profile and default compatibility."""

from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def test_opt_in_profile_documented() -> None:
    defaults = load("defaults/main.yml")
    spec = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert defaults["kubernetes_runtime_profile"] == "existing"
    assert spec["kubernetes_runtime_profile"]["default"] == "existing"
    assert spec["kubernetes_runtime_profile"]["choices"] == ["existing", "standalone"]
    assert "`kubernetes_runtime_profile`" in (ROLE / "README.md").read_text()


def test_standalone_preflight_precedes_cluster_configuration() -> None:
    tasks = load("tasks/state/install.yml")
    includes = {
        # a plain file name, or {"file": ..., "apply": ...} where the included tasks get the proxy
        (
            task["ansible.builtin.include_tasks"]
            if isinstance(task["ansible.builtin.include_tasks"], str)
            else task["ansible.builtin.include_tasks"]["file"]
        ): index
        for index, task in enumerate(tasks)
        if "ansible.builtin.include_tasks" in task
    }
    idx = includes["cluster/standalone.yml"]
    assert idx < includes["configure/main.yml"] < includes["cluster/main.yml"]
    assert tasks[idx]["when"] == [
        'kubernetes_runtime_profile == "standalone"',
        "kubernetes_manage_cluster | bool",
    ]


def test_runtime_checks_are_read_only_and_redacted() -> None:
    tasks = load("tasks/cluster/standalone.yml")
    assert all(
        set(task).intersection(
            {
                "ansible.builtin.service_facts",
                "ansible.builtin.assert",
                "ansible.builtin.stat",
                "ansible.builtin.command",
                "ansible.builtin.include_tasks",
            }
        )
        for task in tasks
    )
    commands = [task for task in tasks if "ansible.builtin.command" in task]
    assert len(commands) == 1
    assert commands[0]["ansible.builtin.command"]["argv"] == [
        "crictl",
        "--runtime-endpoint=unix:///run/containerd/containerd.sock",
        "info",
    ]
    assert commands[0]["no_log"] is True
    assert commands[0]["changed_when"] is False
    assert load("tasks/cluster/standalone_validate.yml")[0]["no_log"] is True
