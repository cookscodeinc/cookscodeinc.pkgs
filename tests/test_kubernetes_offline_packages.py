# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exercise the authenticated package entry point without host installation."""

import hashlib
import json
import runpy
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"
INSTALL = runpy.run_path(str(ROLE / "files/install_kubernetes_offline.py"))
ERROR = INSTALL["RejectedError"]
VERSIONS = {
    "containerd": "2.2.1-0ubuntu1~22.04.2",
    "runc": "1.3.4-0ubuntu1~22.04.1",
    "kubeadm": "1.36.7-1.1",
    "kubectl": "1.36.7-1.1",
    "kubelet": "1.36.7-1.1",
    "cri-tools": "1.36.0-1.1",
    "kubernetes-cni": "1.9.1-1.1",
}
BASELINE = "Package: baseline-pkg\nStatus: install ok installed\nArchitecture: amd64\nVersion: 1\n"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def bundle(root: Path) -> dict[str, Any]:
    (root / "archives").mkdir()
    (root / "baseline").write_text(BASELINE)
    rows = []
    for package, version in VERSIONS.items():
        path = root / "archives" / f"{package}_{version}_amd64.deb"
        payload = package.encode()
        path.write_bytes(payload)
        rows.append(
            {
                "filename": path.name,
                "package": package,
                "version": version,
                "architecture": "amd64",
                "bytes": len(payload),
                "sha256": digest(payload),
            }
        )
    return {
        "schema": 1,
        "profile": "kubernetes-1.36.7",
        "ubuntu": "22.04",
        "architecture": "amd64",
        "baseline_sha256": digest(BASELINE.encode()),
        "requested_packages": INSTALL["requested_packages"](VERSIONS),
        "archives": rows,
    }


def verify(root: Path, data: dict[str, Any], versions: dict[str, str]) -> Any:
    payload = json.dumps(data).encode()
    (root / "bundle-manifest.json").write_bytes(payload)
    return INSTALL["verify"](
        root, digest(payload), digest(BASELINE.encode()), versions, "1.36.7"
    )


def test_exact_closure_and_plan(tmp_path: Path) -> None:
    data = bundle(tmp_path)
    before, expected, archives, paths = verify(tmp_path, data, VERSIONS)
    assert before == {("baseline-pkg", "amd64"): "1"}
    assert expected == {
        **before,
        **{(p, "amd64"): v for p, v in VERSIONS.items()},
    }
    assert len(paths) == 7
    plan = "\n".join(
        f"{action} {p} ({v} local [amd64])"
        for action in ("Inst", "Conf")
        for p, v in VERSIONS.items()
    )
    assert INSTALL["compare_plan"](plan, archives) == 7
    for invalid in (
        plan + "\nRemv baseline-pkg",
        plan.replace("Inst runc", "Inst runc [0]"),
        plan.replace("Conf kubelet", "Conf wrong"),
    ):
        with pytest.raises(ERROR):
            INSTALL["compare_plan"](invalid, archives)


@pytest.mark.parametrize(
    "mutation", ["baseline", "archive", "extra", "wrong_version", "request", "profile"]
)
def test_rejects_manifest_and_archive_drift(tmp_path: Path, mutation: str) -> None:
    data = bundle(tmp_path)
    versions = dict(VERSIONS)
    if mutation == "baseline":
        (tmp_path / "baseline").write_text("wrong")
    elif mutation == "archive":
        (tmp_path / "archives" / data["archives"][0]["filename"]).write_bytes(b"bad")
    elif mutation == "extra":
        (tmp_path / "archives/extra.deb").touch()
    elif mutation == "wrong_version":
        versions["runc"] = "1"
    elif mutation == "request":
        data["requested_packages"].append("unreviewed")
    else:
        data["profile"] = "kubernetes-1.35.1"
    with pytest.raises(ERROR):
        verify(tmp_path, data, versions)


def test_ansible_entry_is_explicit_and_bounded() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    specs = yaml.safe_load((ROLE / "meta/argument_specs.yml").read_text())
    assert defaults["kubernetes_offline_install_approved"] is False
    assert "offline_packages" in specs["argument_specs"]
    tasks = yaml.safe_load((ROLE / "tasks/offline_packages.yml").read_text())
    assert "kubernetes_offline_guest_uuid" in str(tasks[0])
    assert "kubernetes_offline_manifest_sha256" in str(tasks[0])
    assert "kubernetes_offline_install_approved" in str(tasks[0])
    assert tasks[-1]["become"] is True
    assert "rescue" in tasks[-1]
    assert "install_kubernetes_offline.py" in str(tasks[-1])
