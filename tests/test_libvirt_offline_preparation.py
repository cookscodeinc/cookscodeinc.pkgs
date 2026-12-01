# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Controller staging contract, with no live repository or package writes."""

import hashlib
import runpy
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/libvirt"
MODULE = runpy.run_path(str(ROLE / "files/stage_offline.py"))
PLAN = "Inst new-package (1.0 Ubuntu:22.04 [amd64])"


@pytest.mark.parametrize(
    "plan",
    [
        "Inst new-package [0.9] (1.0 Ubuntu:22.04 [amd64])",
        "Remv installed-package [1.0]",
        "Purg installed-package",
        PLAN.replace("amd64", "arm64"),
        PLAN + "\n" + PLAN,
    ],
)
def test_unsafe_plan_rejected(plan: str) -> None:
    with pytest.raises(SystemExit):
        MODULE["plan_entries"](plan)


def test_new_package_plan() -> None:
    assert MODULE["plan_entries"](PLAN) == {("new-package", "1.0", "amd64")}


def test_baseline_hash_rejected_before_apt(tmp_path: Path) -> None:
    tmp_path.chmod(0o700)
    baseline = tmp_path / "baseline"
    baseline.write_text("synthetic")
    baseline.chmod(0o600)
    with (
        patch("os.geteuid", return_value=1000),
        pytest.raises(SystemExit, match="Baseline differs"),
    ):
        MODULE["validate_inputs"](tmp_path, baseline, "0" * 64, ["new-package"])


def test_archive_must_match_authenticated_metadata(tmp_path: Path) -> None:
    cache = tmp_path / "cache/archives"
    cache.mkdir(parents=True)
    path = cache / "new-package_1.0_amd64.deb"
    path.write_bytes(b"synthetic")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()

    def fake(args: list[str], env: dict[str, str], *, capture: bool = False) -> str:
        if args[0] == "/usr/bin/dpkg-deb":
            return {
                "Package": "new-package",
                "Version": "1.0",
                "Architecture": "amd64",
            }[args[-1]]
        assert args[0] == "/usr/bin/apt-cache"
        return f"Package: new-package\nVersion: 1.0\nArchitecture: amd64\nSHA256: {sha}\nSize: 9\n"

    globals_: dict[str, Any] = MODULE["verify_archives"].__globals__
    with patch.dict(globals_, {"run": fake}):
        rows = MODULE["verify_archives"](
            tmp_path, {}, {("new-package", "1.0", "amd64")}
        )
        assert rows[0]["sha256"] == sha
        path.write_bytes(b"corrupted")
        with pytest.raises(SystemExit, match="Archive hash"):
            MODULE["verify_archives"](tmp_path, {}, {("new-package", "1.0", "amd64")})


def test_preparation_is_opt_in_and_local() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["libvirt_offline_auto_prepare"] is False
    task = yaml.safe_load(
        (ROLE / "tasks/configure/01_prepare_offline.yml").read_text()
    )[0]
    assert task["delegate_to"] == "localhost"
    assert task["become"] is False
    assert "libvirt_pkg_names" in task["ansible.builtin.command"]["argv"]
