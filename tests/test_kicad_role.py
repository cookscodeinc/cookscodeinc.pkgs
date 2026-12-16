# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for roles/kicad: interface, vars per distribution, repo_add and pkg_manager use, skip, removal."""

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/kicad"
VARS_FILES = ("ubuntu", "debian", "fedora", "archlinux")


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def tasks_of(relative: str) -> list[dict]:
    found: list[dict] = []

    def walk(items: list[dict]) -> None:
        for task in items or []:
            found.append(task)
            for key in ("block", "rescue", "always"):
                walk(task.get(key, []))

    walk(load(relative))
    return found


def render(expression: Any, variables: dict[str, Any]) -> Any:
    template = pytest.importorskip("ansible.template")
    loader = pytest.importorskip("ansible.parsing.dataloader").DataLoader
    trust = getattr(template, "trust_as_template", lambda value: value)
    templar = template.Templar(loader=loader(), variables=variables)
    return templar.template(trust(expression))


def trusted(value: Any) -> Any:
    """Mark role file strings as templates, as Ansible does for role variables."""
    template = pytest.importorskip("ansible.template")
    trust = getattr(template, "trust_as_template", lambda item: item)
    if isinstance(value, str):
        return trust(value)
    if isinstance(value, list):
        return [trusted(item) for item in value]
    if isinstance(value, dict):
        return {key: trusted(item) for key, item in value.items()}
    return value


def role_variables(vars_file: str = "ubuntu", **overrides: Any) -> dict[str, Any]:
    variables: dict[str, Any] = {
        "ansible_distribution_release": "jammy",
        "ansible_facts": {"packages": {}},
    }
    for relative in ("defaults/main.yml", "vars/main.yml", f"vars/{vars_file}.yml"):
        variables.update(trusted(load(relative)))
    variables.update(overrides)
    return variables


def test_every_input_has_a_default_and_a_specification() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert set(defaults) == set(options)
    for name, value in defaults.items():
        assert options[name]["default"] == value, name
    assert options["kicad_state"]["choices"] == ["present", "absent", "teardown"]
    assert defaults["kicad_series"] == "10.0"
    assert defaults["kicad_packages3d"] is False


def test_the_readme_lists_every_input() -> None:
    readme = (ROLE / "README.md").read_text(encoding="utf-8")
    for name in load("defaults/main.yml"):
        assert f"**`{name}`**" in readme, name


def test_vars_files_follow_docker_ce_and_rhel_has_none() -> None:
    for name in VARS_FILES:
        os_vars = load(f"vars/{name}.yml")
        for key in os_vars:
            assert key.startswith(("kicad_os_", "kicad_debian_", "kicad_redhat_")), (
                name,
                key,
            )
        assert os_vars["kicad_os_source"] in ("kicad", "distribution"), name
    assert not (ROLE / "vars/redhat.yml").exists()
    assert load("vars/ubuntu.yml")["kicad_os_source"] == "kicad"
    assert load("vars/fedora.yml")["kicad_os_source"] == "kicad"
    assert load("vars/debian.yml")["kicad_os_source"] == "distribution"
    assert load("vars/archlinux.yml")["kicad_os_source"] == "distribution"


def test_a_distribution_without_vars_is_skipped_up_front() -> None:
    main = load("tasks/main.yml")
    loader = main[0]["with_first_found"][0]
    assert loader["skip"] is True
    assert loader["files"] == [
        "{{ ansible_facts['distribution'] | lower }}.yml",
        "{{ ansible_facts['os_family'] | lower }}.yml",
    ]
    assert main[1]["when"] == "kicad_os_source is not defined"
    assert main[1]["block"][-1]["ansible.builtin.meta"] == "end_role"
    assert load("meta/main.yml")["galaxy_info"]["min_ansible_version"] == ">=2.18"


@pytest.mark.parametrize(
    ("vars_file", "overrides", "packages"),
    [
        (
            "ubuntu",
            {},
            ["kicad", "kicad-symbols", "kicad-footprints", "kicad-templates"],
        ),
        (
            "ubuntu",
            {"kicad_libraries": False, "kicad_packages3d": True},
            ["kicad", "kicad-packages3d"],
        ),
        ("fedora", {"kicad_packages3d": True}, ["kicad", "kicad-packages3d"]),
        (
            "debian",
            {},
            ["kicad", "kicad-symbols", "kicad-footprints", "kicad-templates"],
        ),
        (
            "archlinux",
            {"kicad_packages3d": True},
            ["kicad", "kicad-library", "kicad-library-3d"],
        ),
    ],
)
def test_packages_per_distribution(
    vars_file: str, overrides: dict[str, Any], packages: list[str]
) -> None:
    assert (
        render("{{ kicad_wanted_pkgs }}", role_variables(vars_file, **overrides))
        == packages
    )


def test_ubuntu_ppa_and_fedora_copr_settings_for_repo_add() -> None:
    ubuntu = role_variables("ubuntu", kicad_series="9.0")
    assert (
        render("{{ kicad_debian_uris }}", ubuntu).strip()
        == "https://ppa.launchpadcontent.net/kicad/kicad-9.0-releases/ubuntu"
    )
    assert render("{{ kicad_debian_suites }}", ubuntu) == "jammy"
    assert "0xFDA854F61C4D0D9572BB95E5245D5502FAD7A805" in render(
        "{{ kicad_debian_signed_by }}", ubuntu
    )
    fedora = role_variables("fedora")
    copr = "https://download.copr.fedorainfracloud.org/results/@kicad/kicad-stable"
    assert (
        render("{{ kicad_redhat_baseurl }}", fedora)
        == copr + "/fedora-$releasever-$basearch/"
    )
    assert render("{{ kicad_redhat_gpgkey }}", fedora) == copr + "/pubkey.gpg"
    assert fedora["kicad_redhat_repo_gpgcheck"] is False
    assert render("{{ kicad_repo_id }}", role_variables("debian")) == ""


def test_repositories_go_through_repo_add_and_packages_through_pkg_manager() -> None:
    for path in sorted((ROLE / "tasks").rglob("*.yml")):
        for task in tasks_of(str(path.relative_to(ROLE))):
            for module in (
                "apt",
                "dnf",
                "yum",
                "pacman",
                "package",
                "apt_repository",
                "apt_key",
                "yum_repository",
            ):
                assert (
                    f"ansible.builtin.{module}" not in task
                ), f"{path}: {task.get('name')}"
                assert (
                    f"community.general.{module}" not in task
                ), f"{path}: {task.get('name')}"
    install = tasks_of("tasks/state/install.yml")
    setup = next(
        t for t in install if t.get("name") == "Setup KiCad Package Repository"
    )
    assert (
        setup["ansible.builtin.include_role"]["name"] == "cookscodeinc.utils.repo_add"
    )
    assert setup["when"] == "kicad_repo_id | length > 0"
    for key in ("uris", "suites", "components", "signed_by"):
        assert f"repo_add_debian_{key}" in setup["vars"], key
    for key in ("baseurl", "gpgkey", "repo_gpgcheck"):
        assert f"repo_add_redhat_{key}" in setup["vars"], key
    packages = next(t for t in install if t.get("name") == "Installing KiCad")
    assert (
        packages["ansible.builtin.include_role"]["name"]
        == "cookscodeinc.utils.pkg_manager"
    )
    # Recommends (kicad-libraries with the 3D models) stay out unless kicad_install_recommends is on.
    assert (
        packages["vars"]["pkg_manager_install_recommends"]
        == "{{ kicad_install_recommends | bool }}"
    )
    assert load("defaults/main.yml")["kicad_install_recommends"] is False


@pytest.mark.parametrize(
    ("vars_file", "installed", "other_series"),
    [
        ("ubuntu", None, False),
        ("ubuntu", "6.0.2+dfsg-1", True),
        ("ubuntu", "10.0.9~ubuntu22.04.1", False),
        ("ubuntu", "1:10.0.9-1", False),
        ("ubuntu", "10.01.1", True),
        ("fedora", "9.0.4-1.fc44", True),
        ("debian", "6.0.11+dfsg-1", False),
    ],
)
def test_another_series_is_upgraded_only_with_kicads_repository(
    vars_file: str, installed: str | None, other_series: bool
) -> None:
    packages = {"kicad": [{"version": installed}]} if installed else {}
    variables = role_variables(vars_file, ansible_facts={"packages": packages})
    assert render("{{ kicad_other_series_installed }}", variables) is other_series


@pytest.mark.parametrize(
    ("vars_file", "recommended"),
    [
        ("ubuntu", ["kicad-libraries", "kicad-demos", "kicad-doc-en"]),
        ("debian", ["kicad-libraries", "kicad-demos"]),
        ("fedora", []),
        ("archlinux", []),
    ],
)
def test_removal_covers_what_apt_installs_as_recommends(
    vars_file: str, recommended: list[str]
) -> None:
    all_pkgs = render("{{ kicad_all_pkgs }}", role_variables(vars_file))
    wanted = render(
        "{{ kicad_wanted_pkgs }}", role_variables(vars_file, kicad_packages3d=True)
    )
    assert all_pkgs == wanted + recommended


def test_removal_uses_repo_add_and_pkg_manager() -> None:
    uninstall = tasks_of("tasks/state/uninstall.yml")
    purge = next(t for t in uninstall if t.get("name") == "Purge KiCad packages")
    assert (
        purge["ansible.builtin.include_role"]["name"]
        == "cookscodeinc.utils.pkg_manager"
    )
    assert purge["vars"]["pkg_manager_remove_level"] == "purge"
    assert "kicad_all_pkgs" in purge["vars"]["pkg_manager_pkgs"]
    repo = next(
        t
        for t in uninstall
        if "repo_add" in str(t.get("ansible.builtin.include_role", ""))
    )
    assert repo["vars"]["repo_add_state"] == "absent"
    assert (
        load("tasks/state/teardown.yml")[0]["ansible.builtin.include_tasks"]
        == "uninstall.yml"
    )


def test_every_loop_names_its_variable() -> None:
    for path in sorted((ROLE / "tasks").rglob("*.yml")) + sorted(
        (ROLE / "molecule").rglob("*.yml")
    ):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        stack = list(data) if isinstance(data, list) else []
        while stack:
            item = stack.pop()
            if not isinstance(item, dict):
                continue
            for key in ("block", "rescue", "always", "tasks"):
                stack.extend(item.get(key) or [])
            if "loop" in item or any(key.startswith("with_") for key in item):
                control = item.get("loop_control") or {}
                assert control.get("loop_var") and control.get(
                    "label"
                ), f"{path}: {item.get('name')}"
