# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exercise real role entry-point dispatch without installing anything."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"


@pytest.mark.parametrize(
    ("entry", "approval", "expected_task"),
    [
        (
            "offline_packages",
            "kubernetes_offline_install_approved",
            "Require a reviewed offline package installation contract",
        ),
        (
            "prepare_offline",
            "kubernetes_offline_prepare_approved",
            "Require an explicitly approved local preparation target",
        ),
    ],
)
def test_offline_entry_reaches_approval_gate(
    tmp_path: Path, entry: str, approval: str, expected_task: str
) -> None:
    ansible = shutil.which("ansible-playbook")
    if ansible is None:
        pytest.skip("Ansible execution unavailable")
    collections = tmp_path / "collections"
    roles = collections / "ansible_collections/cookscodeinc/pkgs/roles"
    roles.mkdir(parents=True)
    shutil.copytree(ROLE, roles / "kubernetes")
    helm = roles / "helm/tasks"
    helm.mkdir(parents=True)
    (helm / "main.yml").write_text(
        "---\n- name: Unexpected Helm dependency\n"
        "  ansible.builtin.fail:\n    msg: 'Unexpected Helm dependency'\n"
    )
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\nnocows=true\n")
    playbook = tmp_path / "proof.yml"
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "vars": {
                        approval: False,
                        "kubernetes_offline_bundle_dir": "/nonexistent",
                        "kubernetes_offline_baseline": "/nonexistent",
                        "kubernetes_offline_manifest_sha256": "a" * 64,
                        "kubernetes_offline_baseline_sha256": "b" * 64,
                        "kubernetes_offline_guest_uuid": "00000000-0000-0000-0000-000000000001",
                        "kubernetes_offline_package_versions": {},
                        "kubernetes_kubernetes_version": "1.36.7",
                        "ansible_facts": {
                            "os_family": "Debian",
                            "distribution": "Ubuntu",
                            "distribution_version": "22.04",
                            "architecture": "x86_64",
                        },
                    },
                    "tasks": [
                        {
                            "ansible.builtin.include_role": {
                                "name": "cookscodeinc.pkgs.kubernetes",
                                "tasks_from": entry,
                            }
                        }
                    ],
                }
            ]
        )
    )
    result = subprocess.run(
        [ansible, "-i", "localhost,", str(playbook)],
        env={
            **os.environ,
            "ANSIBLE_CONFIG": str(config),
            "ANSIBLE_COLLECTIONS_PATH": str(collections),
            "ANSIBLE_COLLECTIONS_SCAN_SYS_PATH": "false",
            "ANSIBLE_NOCOWS": "1",
        },
        text=True,
        capture_output=True,
        check=False,
        timeout=45,
    )
    assert result.returncode == 2, result.stdout + result.stderr
    assert expected_task in result.stdout, result.stdout + result.stderr
    assert approval in result.stdout
    assert "Unexpected Helm dependency" not in result.stdout


def test_online_helm_conditions_preserved() -> None:
    metadata = yaml.safe_load((ROLE / "meta/main.yml").read_text())
    assert metadata["dependencies"] == []
    tasks = yaml.safe_load((ROLE / "tasks/state/install.yml").read_text())
    helm = next(
        task
        for task in tasks
        if task.get("ansible.builtin.include_role", {}).get("name")
        == "cookscodeinc.pkgs.helm"
    )
    assert helm["vars"]["helm_state"] == "present"
    assert set(helm["when"]) == {
        'kubernetes_bootstrap_profile == "online"',
        "kubernetes_manage_cluster | bool",
        "kubernetes_manage_plugins | bool",
        "not kubernetes_manage_join | bool",
        'ansible_facts["os_family"] == "Debian"',
    }
