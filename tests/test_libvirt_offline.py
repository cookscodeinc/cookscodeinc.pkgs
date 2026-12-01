# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validate offline package closure without installing host packages."""

import hashlib
import json
import os
import runpy
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/libvirt"
INSTALL = runpy.run_path(str(ROLE / "files/offline_install.py"))
ERROR = INSTALL["RejectedError"]

BASELINE = (
    "Package: baseline-pkg\nStatus: install ok installed\n"
    "Architecture: amd64\nVersion: 1\n\n"
)
PLAN = (
    "Inst fixture-pkg (2 local-deb [amd64])\n"
    "Conf fixture-pkg (2 local-deb [amd64])\n"
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def bundle(root: Path) -> tuple[Path, dict[str, Any], str]:
    (root / "archives").mkdir()
    path = root / "archives/fixture-pkg_2_amd64.deb"
    path.write_bytes(b"test only")
    (root / "baseline").write_text(BASELINE)
    data = {
        "schema": 1,
        "ubuntu": "22.04",
        "architecture": "amd64",
        "requested_packages": ["baseline-pkg", "fixture-pkg"],
        "baseline_sha256": digest(BASELINE.encode()),
        "archives": [
            {
                "filename": path.name,
                "package": "fixture-pkg",
                "version": "2",
                "architecture": "amd64",
                "bytes": path.stat().st_size,
                "sha256": digest(path.read_bytes()),
            },
        ],
    }
    manifest = root / "bundle-manifest.json"
    manifest.write_text(json.dumps(data))
    return path, data, digest(manifest.read_bytes())


def test_offline_is_explicit_and_identity_bound() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["libvirt_offline"] is False
    validate = yaml.safe_load((ROLE / "tasks/configure/00_validate.yml").read_text())
    conditions = validate[-1]["ansible.builtin.assert"]["that"]
    assert any("product_uuid" in condition for condition in conditions)
    assert any("virtualization_role" in condition for condition in conditions)
    assert any("virtualization_type" in condition for condition in conditions)
    offline = yaml.safe_load((ROLE / "tasks/state/install_offline.yml").read_text())
    assert offline[0]["when"] == "not ansible_check_mode"
    assert offline[0]["become"] is True


def test_verified_bundle_and_exact_plan(tmp_path: Path) -> None:
    _, data, trusted = bundle(tmp_path)
    before, expected, archives, paths = INSTALL["verify"](
        tmp_path, trusted, data["requested_packages"]
    )
    assert before == {("baseline-pkg", "amd64"): "1"}
    assert expected == {**before, ("fixture-pkg", "amd64"): "2"}
    assert len(paths) == 1
    assert INSTALL["compare_plan"](PLAN, archives) == 1


@pytest.mark.parametrize(
    "change", ["digest", "archive", "extra", "baseline", "request"]
)
def test_bundle_rejects_drift(tmp_path: Path, change: str) -> None:
    path, data, trusted = bundle(tmp_path)
    if change == "digest":
        trusted = "0" * 64
    elif change == "archive":
        path.write_bytes(b"wrongfile")
    elif change == "extra":
        (path.parent / "extra.deb").write_bytes(b"extra")
    elif change == "baseline":
        (tmp_path / "baseline").write_text(BASELINE.replace("Version: 1", "Version: 2"))
    elif change == "request":
        data["requested_packages"].append("extra-pkg")
    with pytest.raises(ERROR):
        INSTALL["verify"](tmp_path, trusted, data["requested_packages"])


@pytest.mark.parametrize(
    "plan",
    [
        "Remv baseline-pkg [1]\n" + PLAN,
        PLAN.replace("Inst fixture-pkg", "Inst fixture-pkg [1]"),
        PLAN.replace("[amd64]", "[arm64]"),
        PLAN.replace(" (2 ", " (3 "),
        PLAN.splitlines()[0],
        PLAN + PLAN,
    ],
)
def test_plan_rejects_unreviewed_changes(tmp_path: Path, plan: str) -> None:
    _, data, trusted = bundle(tmp_path)
    _, _, archives, _ = INSTALL["verify"](tmp_path, trusted, data["requested_packages"])
    with pytest.raises(ERROR):
        INSTALL["compare_plan"](plan, archives)


def test_rejects_incomplete_package_database() -> None:
    with pytest.raises(ERROR):
        INSTALL["installed_state"](BASELINE.replace("ok installed", "ok unpacked"))
    with pytest.raises(ERROR):
        INSTALL["compare_state"](
            {("baseline-pkg", "amd64"): "2"}, {("baseline-pkg", "amd64"): "1"}
        )


def test_cache_name_encodes_epoch() -> None:
    assert (
        INSTALL["cache_name"](
            {"package": "fixture-pkg", "version": "1:2-3", "architecture": "amd64"}
        )
        == "fixture-pkg_1%3a2-3_amd64.deb"
    )
    with pytest.raises(ERROR):
        INSTALL["cache_name"](
            {"package": "fixture-pkg", "version": "../escape", "architecture": "amd64"}
        )


def test_real_apt_cache_paths(tmp_path: Path) -> None:
    """Exercise actual APT acquisition with dpkg execution disabled."""
    if not all(shutil.which(tool) for tool in ("apt-get", "dpkg-deb")):
        pytest.skip("APT and dpkg-deb are required")
    root = tmp_path
    for name in (
        "archives",
        "cache/archives/partial",
        "lists/partial",
        "parts",
        "sources",
        "log",
        "state",
    ):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "state/status").write_text("")
    env = {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": str(root),
        "LC_ALL": "C.UTF-8",
    }
    rows = []
    for package, version, architecture, dependency in (
        (
            "qemu-system-x86",
            "1:2-3",
            "amd64",
            "Depends: fixture-pkg (= 2)\nProvides: qemu-kvm\n",
        ),
        ("fixture-pkg", "2", "all", ""),
    ):
        package_root = root / package
        control = package_root / "DEBIAN"
        control.mkdir(parents=True, mode=0o755)
        (control / "control").write_text(
            f"Package: {package}\nVersion: {version}\nArchitecture: {architecture}\n"
            f"Maintainer: Fixture <fixture@example.invalid>\n{dependency}Description: Test only\n"
        )
        archive = root / "archives" / f"{package}.deb"
        subprocess.run(
            ["dpkg-deb", "--build", str(package_root), str(archive)],
            env=env,
            check=True,
        )
        rows.append(
            {
                "package": package,
                "version": version,
                "architecture": architecture,
                "filename": archive.name,
                "sha256": digest(archive.read_bytes()),
            }
        )
    expected = {(r["package"], r["architecture"]): r["version"] for r in rows}
    INSTALL["prepare_cache"](root, rows, ["qemu-kvm", "fixture-pkg"], expected, env)
    cache = root / "cache/archives"
    for row in rows:
        assert (
            digest((cache / INSTALL["cache_name"](row)).read_bytes()) == row["sha256"]
        )
    conf = root / "apt.conf"
    conf.write_text(f"""
Dir::Etc::main "/dev/null";
Dir::Etc::parts "{root}/parts";
Dir::Etc::sourcelist "/dev/null";
Dir::Etc::sourceparts "{root}/sources";
Dir::State "{root}/state";
Dir::State::status "{root}/state/status";
Dir::State::lists "{root}/lists";
Dir::State::extended_states "{root}/state/extended_states";
Dir::Cache "{root}/cache";
Dir::Cache::archives "{cache}";
Dir::Log "{root}/log";
APT::Architecture "amd64";
APT::Install-Recommends "false";
APT::Install-Suggests "false";
APT::Get::AllowUnauthenticated "false";
Debug::NoLocking "true";
Debug::pkgDPkgPM "true";
""")
    result = subprocess.run(
        [
            "apt-get",
            "--no-download",
            "--no-remove",
            "--no-install-recommends",
            "--yes",
            "install",
            *(str(root / "archives" / row["filename"]) for row in rows),
        ],
        env={**env, "APT_CONFIG": str(conf)},
        capture_output=True,
        text=True,
        check=True,
    )
    output = result.stdout + result.stderr
    assert "dpkg" in output and "--unpack" in output
    for row in rows:
        assert str(cache / INSTALL["cache_name"](row)) in output
    assert (root / "state/status").read_text() == ""
    assert not os.path.exists(root / "state/status-old")
