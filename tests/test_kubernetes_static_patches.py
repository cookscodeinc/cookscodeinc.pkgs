# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verify exact static Pod patches and fail-closed convergence."""

import json
import os
import runpy
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"
HELPER = runpy.run_path(str(ROLE / "files/kubernetes_static_patches.py"))
LOCK = {
    "registry.k8s.io/"
    + name
    + ":v1.36.7": "registry.k8s.io/"
    + name
    + "@sha256:"
    + str(i) * 64
    for i, name in enumerate(HELPER["COMPONENTS"], 1)
}


def test_exact_patches_and_repeat(tmp_path: Path) -> None:
    old = os.umask(0o077)
    try:
        target = tmp_path / "patches"
        assert HELPER["prepare"](target, LOCK) is True
        assert HELPER["prepare"](target, LOCK) is False
        for name, image in HELPER["locked_images"](LOCK).items():
            data = json.loads((target / (name + "+strategic.json")).read_bytes())
            assert data["spec"]["containers"] == [
                {"name": name, "image": image, "imagePullPolicy": "Never"}
            ]
    finally:
        os.umask(old)


@pytest.mark.parametrize(
    "drift", ["missing", "extra", "content", "symlink", "permissions"]
)
def test_existing_patches_are_not_repaired(tmp_path: Path, drift: str) -> None:
    old = os.umask(0o077)
    try:
        target = tmp_path / "patches"
        assert HELPER["prepare"](target, LOCK)
        item = target / "etcd+strategic.json"
        if drift == "missing":
            item.unlink()
        elif drift == "extra":
            (target / "unreviewed.yaml").write_text("unexpected")
        elif drift == "content":
            item.write_text("{}")
        elif drift == "symlink":
            item.unlink()
            item.symlink_to(target / "kube-apiserver+strategic.json")
        else:
            item.chmod(0o644)
        with pytest.raises(ValueError):
            HELPER["prepare"](target, LOCK)
    finally:
        os.umask(old)


def test_missing_or_mismatched_lock_rejected(tmp_path: Path) -> None:
    target = tmp_path / "patches"
    for lock in (
        {},
        {
            **LOCK,
            "registry.k8s.io/etcd:v1.36.7": "example.invalid/etcd@sha256:" + "1" * 64,
        },
    ):
        with pytest.raises(ValueError):
            HELPER["prepare"](target, lock)
        assert not target.exists()


def test_policy_gates() -> None:
    def load(name: str) -> Any:
        return yaml.safe_load((ROLE / name).read_bytes())

    install = load("tasks/state/install.yml")
    # A plain file name, or {"file": ..., "apply": ...} where the included tasks get the proxy.
    included = [
        t["ansible.builtin.include_tasks"]
        for t in install
        if "ansible.builtin.include_tasks" in t
    ]
    includes = [one if isinstance(one, str) else one["file"] for one in included]
    assert (
        includes.index("cluster/preloaded_images.yml")
        < includes.index("cluster/preloaded_static_patches.yml")
        < includes.index("cluster/main.yml")
    )
    assert "preloaded_static_policy.yml" in str(load("tasks/cluster/kubeadm.yml"))
    assert "preloaded_static_policy.yml" in str(
        load("tasks/cluster/preloaded_lifecycle.yml")
    )
    assert "Never" in str(load("tasks/cluster/preloaded_static_policy.yml"))
