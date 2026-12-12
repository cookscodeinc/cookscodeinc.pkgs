# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for roles/claude_desktop: interface, key check, reuse of the utils roles and removal."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/claude_desktop"
FINGERPRINT = "31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def names(tasks: list[dict]) -> list[str]:
    return [task["name"] for task in tasks]


def test_every_input_has_a_default_and_a_specification() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert set(defaults) == set(options)
    for name, spec in options.items():
        assert spec.get("description"), name
    assert options["claude_desktop_state"]["choices"] == [
        "present",
        "absent",
        "teardown",
    ]
    assert defaults["claude_desktop_install_recommends"] is True
    assert defaults["claude_desktop_cowork_users"] == []
    assert defaults["claude_desktop_load_vhost_vsock"] is False
    assert defaults["claude_desktop_key_fingerprint"] == FINGERPRINT


def test_defaults_follow_the_upstream_instructions() -> None:
    defaults = load("defaults/main.yml")
    base = defaults["claude_desktop_download_url"]
    assert base == "https://downloads.claude.ai/claude-desktop"
    assert defaults["claude_desktop_key_url"].replace(
        "{{ claude_desktop_download_url }}", base
    ) == ("https://downloads.claude.ai/claude-desktop/key.asc")
    assert defaults["claude_desktop_repo_url"].replace(
        "{{ claude_desktop_download_url }}", base
    ) == ("https://downloads.claude.ai/claude-desktop/apt/stable")
    assert (
        defaults["claude_desktop_repo_suite"],
        defaults["claude_desktop_repo_component"],
    ) == ("stable", "main")


def test_state_dispatch() -> None:
    main = load("tasks/main.yml")
    includes = {
        t["ansible.builtin.include_tasks"]: t.get("when")
        for t in main
        if "ansible.builtin.include_tasks" in t
    }
    for state, path in (
        ("present", "install"),
        ("absent", "uninstall"),
        ("teardown", "teardown"),
    ):
        assert f"state/{path}.yml" in includes
        assert f"== '{state}'" in includes[f"state/{path}.yml"]
    teardown = load("tasks/state/teardown.yml")
    assert teardown[0]["ansible.builtin.include_tasks"] == "uninstall.yml"


def test_key_is_verified_before_repo_add_trusts_it() -> None:
    install = load("tasks/state/install.yml")
    block = next(t for t in install if "block" in t)
    steps = block["block"]
    assert steps[0]["ansible.builtin.include_tasks"] == "configure/key.yml"
    repo = steps[-1]
    assert repo["ansible.builtin.include_role"]["name"] == "cookscodeinc.utils.repo_add"
    signed_by = repo["vars"]["repo_add_debian_signed_by"]
    assert "claude_desktop_key_dir.path" in signed_by and "url" not in signed_by
    assert block["always"][0]["ansible.builtin.file"]["state"] == "absent"
    key = load("tasks/configure/key.yml")
    check = key[-1]["ansible.builtin.assert"]
    assert "regex_findall('(?m)^fpr:+([0-9A-F]{40}):')" in check["that"][0]
    assert "== [claude_desktop_key_fingerprint" in check["that"][0]
    assert (
        "--homedir" in key[2]["ansible.builtin.command"]["argv"]
    )  # no keyring in root's home


def test_install_proves_its_result() -> None:
    install = load("tasks/state/install.yml")
    assert install[-1]["ansible.builtin.include_tasks"] == "verify.yml"
    verify = load("tasks/verify.yml")
    that = next(t for t in verify if "ansible.builtin.assert" in t)[
        "ansible.builtin.assert"
    ]["that"]
    assert any("claude_desktop_key_fingerprint" in check for check in that)
    assert any("install ok installed" in check for check in that)
    assert any("claude_desktop_apt_policy" in check for check in that)


def test_removal_reuses_the_utils_roles_and_takes_back_only_what_was_added() -> None:
    uninstall = load("tasks/state/uninstall.yml")
    roles = [
        t["ansible.builtin.include_role"]
        for t in uninstall
        if "ansible.builtin.include_role" in t
    ]
    assert roles[0]["name"] == "cookscodeinc.utils.pkg_manager"
    roles_vars = [t["vars"] for t in uninstall if "ansible.builtin.include_role" in t]
    assert (
        roles_vars[0]["pkg_manager_remove_level"] == "purge"
    )  # never a blanket autoremove
    assert roles[1]["name"] == "cookscodeinc.utils.repo_add"
    assert roles_vars[1]["repo_add_state"] == "absent"
    text = (ROLE / "tasks/state/uninstall.yml").read_text(encoding="utf-8")
    assert "intersect(claude_desktop_record.packages_added)" in text
    assert "claude_desktop_record.kvm_members_added" in text
    assert "claude_desktop_record.modules_load_file_created" in text


def test_defaults_are_neutral() -> None:
    for path in ROLE.rglob("*"):
        if path.is_file() and "molecule" not in path.parts:
            text = path.read_text(encoding="utf-8").lower()
            for word in ("user", "server1", "agent", "192.168."):
                assert word not in text, (path, word)


@pytest.mark.parametrize(
    ("policy", "repo", "expected"),
    [
        (
            "claude-desktop:\n  Installed: 18.1\n  Candidate: 18.1\n  Version table:\n"
            " *** 18.1 500\n        500 https://downloads.claude.ai/claude-desktop/apt/stable stable/main amd64 Packages\n"
            "        100 /var/lib/dpkg/status\n",
            "https://downloads.claude.ai/claude-desktop/apt/stable",
            True,
        ),
        (
            "claude-desktop:\n  Installed: 0.0.1~mock\n  Candidate: 0.0.1~mock\n  Version table:\n"
            " *** 0.0.1~mock 500\n        500 file:/opt/claude-desktop-mock/repo stable/main amd64 Packages\n"
            "        100 /var/lib/dpkg/status\n",
            "file:///opt/claude-desktop-mock/repo",
            True,
        ),
        (  # installed by hand from a .deb: only dpkg's status file offers the installed version
            "claude-desktop:\n  Installed: 18.0\n  Candidate: 18.1\n  Version table:\n"
            "     18.1 500\n        500 https://downloads.claude.ai/claude-desktop/apt/stable stable/main amd64 Packages\n"
            " *** 18.0 100\n        100 /var/lib/dpkg/status\n",
            "https://downloads.claude.ai/claude-desktop/apt/stable",
            False,
        ),
        (  # another repository
            "claude-desktop:\n  Installed: 18.1\n  Candidate: 18.1\n  Version table:\n"
            " *** 18.1 500\n        500 https://mirror.example.invalid/claude stable/main amd64 Packages\n"
            "        100 /var/lib/dpkg/status\n",
            "https://downloads.claude.ai/claude-desktop/apt/stable",
            False,
        ),
    ],
)
def test_apt_policy_proof(policy: str, repo: str, expected: bool) -> None:
    template = pytest.importorskip("ansible.template")
    loader = pytest.importorskip("ansible.parsing.dataloader").DataLoader
    trust = getattr(template, "trust_as_template", lambda value: value)
    verify = load("tasks/verify.yml")
    check = next(t for t in verify if "ansible.builtin.assert" in t)[
        "ansible.builtin.assert"
    ]["that"][2]
    match = load("vars/main.yml")["claude_desktop_repo_match"]
    variables = {
        "claude_desktop_repo_url": repo,
        "claude_desktop_repo_suite": "stable",
        "claude_desktop_repo_component": "main",
        "claude_desktop_apt_policy": {"stdout": policy},
    }
    templar = template.Templar(loader=loader(), variables=variables)
    variables["claude_desktop_repo_match"] = templar.template(trust(match))
    templar = template.Templar(loader=loader(), variables=variables)
    assert templar.template(trust("{{ " + check + " }}")) is expected


@pytest.mark.skipif(
    not all(
        shutil.which(tool) for tool in ("gpg", "gpgv", "dpkg-deb", "dpkg-scanpackages")
    ),
    reason="needs gpg, gpgv, dpkg-deb and dpkg-scanpackages",
)
def test_mock_repository_is_signed_and_complete(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "tests/molecule/claude_desktop_mock_repo.py"),
            "--out",
            str(tmp_path / "m"),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    built = json.loads(result.stdout)
    repo = Path(built["repo"])
    assert len(built["fingerprint"]) == 40
    packages = (repo / "dists/stable/main/binary-amd64/Packages").read_text(
        encoding="utf-8"
    )
    assert (
        "Package: claude-desktop\n" in packages
        and "Recommends: claude-desktop-mock-recommended" in packages
    )
    keyring = tmp_path / "key.gpg"
    home = tmp_path / "gnupg"
    home.mkdir(mode=0o700)
    gpg = ["--homedir", str(home), "--batch"]
    subprocess.run(
        ["gpg", *gpg, "--yes", "--dearmor", "--output", str(keyring), built["key"]],
        check=True,
    )
    subprocess.run(
        [
            "gpgv",
            "--homedir",
            str(home),
            "--keyring",
            str(keyring),
            str(repo / "dists/stable/InRelease"),
        ],
        check=True,
    )
