# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test download-only preparation without contacting repositories."""

import hashlib
import json
import runpy
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"
STAGE = runpy.run_path(str(ROLE / "files/stage_kubernetes_offline.py"))
VERSIONS = {
    "containerd": "2.2.1-0ubuntu1~22.04.2",
    "runc": "1.3.4-0ubuntu1~22.04.1",
    "kubeadm": "1.36.7-1.1",
    "kubelet": "1.36.7-1.1",
    "kubectl": "1.36.7-1.1",
    "cri-tools": "1.36.0-1.1",
    "kubernetes-cni": "1.9.1-1.1",
}


def fixture(root: Path) -> tuple[Path, Path, dict[str, Any]]:
    lock = root / "lock.json"
    key = root / "keyring.gpg"
    key.write_bytes(b"synthetic key; never used for signature verification")
    data = {
        "schema": 1,
        "repository": "https://pkgs.k8s.io/core:/stable:/v1.36/deb/",
        "inrelease_sha256": "a" * 64,
        "selected_packages": [
            {
                "Package": p,
                "Version": v,
                "Architecture": "amd64",
                "SHA256": "b" * 64,
                "Size": "123",
            }
            for p, v in VERSIONS.items()
            if p not in ("containerd", "runc")
        ],
    }
    lock.write_text(json.dumps(data))
    return lock, key, data


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_lock(lock: Path, key: Path) -> Any:
    return STAGE["load_lock"](
        (lock, digest(lock)), (key, digest(key)), VERSIONS, "1.36.7"
    )


def test_lock_and_actual_isolated_apt_config(tmp_path: Path) -> None:
    if not shutil.which("apt-config"):
        pytest.skip("APT configuration tool unavailable")
    lock, key, _ = fixture(tmp_path)
    reviewed = read_lock(lock, key)
    assert reviewed.series == "v1.36"
    baseline = tmp_path / "baseline"
    baseline.write_text(
        "Package: fixture\nStatus: install ok installed\nArchitecture: amd64\nVersion: 1\n"
    )
    workspace, _ = STAGE["prepare_workspace"](
        tmp_path, baseline, digest(baseline), reviewed
    )
    assert (workspace / "etc/kubernetes.gpg").read_bytes() == key.read_bytes()
    assert len((workspace / "etc/sources.list").read_text().splitlines()) == 4
    assert "Pin-Priority: -1" in (workspace / "etc/preferences").read_text()
    dump = (workspace / "effective-config.txt").read_text()
    assert 'APT::Get::AllowUnauthenticated "false"' in dump
    assert 'Acquire::Check-Valid-Until "true"' in dump


@pytest.mark.parametrize(
    "mutation", ["repository", "index", "version", "architecture", "duplicate"]
)
def test_lock_rejects_invalid_metadata(tmp_path: Path, mutation: str) -> None:
    lock, key, data = fixture(tmp_path)
    if mutation == "repository":
        data["repository"] = "https://example.org/"
    elif mutation == "index":
        data["inrelease_sha256"] = "bad"
    elif mutation == "version":
        data["selected_packages"][0]["Version"] = "1"
    elif mutation == "architecture":
        data["selected_packages"][0]["Architecture"] = "arm64"
    else:
        data["selected_packages"][0] = data["selected_packages"][1]
    lock.write_text(json.dumps(data))
    with pytest.raises(SystemExit):
        read_lock(lock, key)


def test_key_digest_is_independent(tmp_path: Path) -> None:
    lock, key, _ = fixture(tmp_path)
    with pytest.raises(SystemExit):
        STAGE["load_lock"]((lock, digest(lock)), (key, "0" * 64), VERSIONS, "1.36.7")


def test_entry_point_is_explicit_and_local() -> None:
    tasks = yaml.safe_load((ROLE / "tasks/prepare_offline.yml").read_text())
    assert "ansible_play_hosts_all" in str(tasks[0])
    assert "kubernetes_offline_prepare_approved" in str(tasks[0])
    assert tasks[1]["become"] is False
    assert "stage_kubernetes_offline.py" in str(tasks[1])
    assert "kubernetes_offline_prepared_receipt" in str(tasks[-1])
