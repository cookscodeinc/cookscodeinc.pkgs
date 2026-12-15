# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for roles/freecad: interface, pinned checksums, URLs, ownership marker and removal."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/freecad"
# SHA-256 of the FreeCAD 26.3 Linux AppImages as listed on https://github.com/FreeCAD/FreeCAD/releases/tag/26.3
# (the x86_64 one was also checked against a download on 2026-12-14).
CHECKSUMS_26_3 = {
    "x86_64": "sha256:e2028091b1e4168ce75f62f49e9a6694932f7865911a712efed1368ee96c39b2",
    "aarch64": "sha256:6615a77b55c613bb5b9faeff87c37ef74cd6c67458b3c2af619fa1ebdfe8c181",
}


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


def render(expression: str, variables: dict[str, Any]) -> Any:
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


def role_variables(**overrides: Any) -> dict[str, Any]:
    variables: dict[str, Any] = {"ansible_facts": {"architecture": "x86_64"}}
    for relative in ("defaults/main.yml", "vars/main.yml", "vars/debian.yml"):
        variables.update(trusted(load(relative)))
    variables.update(overrides)
    return variables


def test_every_input_has_a_default_and_a_specification() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert set(defaults) == set(options)
    assert options["freecad_state"]["choices"] == ["present", "absent", "teardown"]
    assert defaults["freecad_version"] == "26.3"
    assert defaults["freecad_remove_distro_package"] is False
    assert defaults["freecad_bin_dir"] == "/usr/local/bin"


def test_the_default_version_has_pinned_checksums_for_every_architecture() -> None:
    variables = load("vars/main.yml")
    assert variables["freecad_known_checksums"]["26.3"] == CHECKSUMS_26_3
    for version, checksums in variables["freecad_known_checksums"].items():
        assert isinstance(version, str)
        assert set(checksums) == set(variables["freecad_supported_architectures"])
        for value in checksums.values():
            assert re.fullmatch(r"sha256:[0-9a-f]{64}", value)


@pytest.mark.parametrize(
    ("overrides", "url", "checksum"),
    [
        (
            {},
            "https://github.com/FreeCAD/FreeCAD/releases/download/26.3/FreeCAD_26.3-Linux-x86_64.AppImage",
            CHECKSUMS_26_3["x86_64"],
        ),
        (
            {
                "ansible_facts": {"architecture": "aarch64"},
                "freecad_download_url": "file:///srv/mirror/",
            },
            "file:///srv/mirror/26.3/FreeCAD_26.3-Linux-aarch64.AppImage",
            CHECKSUMS_26_3["aarch64"],
        ),
        (  # a version the role does not list needs an explicit checksum
            {"freecad_version": "27.1"},
            "https://github.com/FreeCAD/FreeCAD/releases/download/27.1/FreeCAD_27.1-Linux-x86_64.AppImage",
            "",
        ),
        (
            {
                "freecad_version": "27.1",
                "freecad_appimage_checksum": "sha256:" + "a" * 64,
            },
            "https://github.com/FreeCAD/FreeCAD/releases/download/27.1/FreeCAD_27.1-Linux-x86_64.AppImage",
            "sha256:" + "a" * 64,
        ),
    ],
)
def test_url_and_checksum(overrides: dict[str, Any], url: str, checksum: str) -> None:
    variables = role_variables(**overrides)
    assert render("{{ freecad_appimage_url }}", variables) == url
    assert render("{{ freecad_checksum }}", variables).strip() == checksum


def test_install_refuses_unknown_checksums_before_downloading() -> None:
    install = tasks_of("tasks/state/install.yml")
    first = install[0]["ansible.builtin.assert"]["that"]
    assert any(
        "freecad_checksum is match('^sha256:[0-9a-f]{64}$')" in check for check in first
    )
    download = next(
        t
        for t in tasks_of("tasks/configure/appimage.yml")
        if "ansible.builtin.get_url" in t
    )
    assert download["ansible.builtin.get_url"]["checksum"] == "{{ freecad_checksum }}"


def test_managed_files_carry_the_marker_and_paths_cover_every_command() -> None:
    variables = role_variables()
    marker = variables["freecad_marker"]
    for template in ("launcher.sh.j2", "freecad.desktop.j2"):
        assert "{{ freecad_marker }}" in (ROLE / "templates" / template).read_text(
            encoding="utf-8"
        )
    launcher = (ROLE / "templates/launcher.sh.j2").read_text(encoding="utf-8")
    assert '{{ freecad_launcher.program }} "$@"' in launcher
    # A user's LD_LIBRARY_PATH (e.g. a Qt built into /usr/local) must not reach the AppImage.
    unset = next(line for line in launcher.splitlines() if line.startswith("unset "))
    assert set(unset.split()[1:]) == {
        "LD_LIBRARY_PATH",
        "QT_PLUGIN_PATH",
        "QT_QPA_PLATFORM_PLUGIN_PATH",
    }
    assert launcher.index(unset) < launcher.index("exec ")
    assert marker == "Managed by cookscodeinc.pkgs.freecad"
    paths = render("{{ freecad_managed_paths }}", variables)
    assert paths == [
        "/usr/local/bin/freecad",
        "/usr/local/bin/FreeCAD",
        "/usr/local/bin/freecadcmd",
        "/usr/local/bin/FreeCADCmd",
        "/usr/local/share/applications/org.freecad.FreeCAD.desktop",
    ]
    programs = {
        entry["name"]: entry["program"] for entry in variables["freecad_launchers"]
    }
    assert programs["freecadcmd"] == programs["FreeCADCmd"] == "freecadcmd"


def test_removal_only_touches_what_the_role_owns() -> None:
    uninstall = tasks_of("tasks/state/uninstall.yml")
    removals = [t for t in uninstall if "ansible.builtin.file" in t]
    assert removals[0]["loop"] == "{{ freecad_owned_paths }}"
    assert removals[1]["when"] == "freecad_record_stat.stat.exists"
    assert "selectattr('matched', 'equalto', 0)" in removals[2]["loop"]
    assert not any(
        "ansible.builtin.apt" in t or "ansible.builtin.package" in t for t in uninstall
    )
    teardown = load("tasks/state/teardown.yml")
    assert teardown[0]["ansible.builtin.include_tasks"] == "uninstall.yml"


@pytest.mark.parametrize(
    ("results", "owned", "foreign"),
    [
        ([0, 0, 2, 2, 2], ["a", "b"], []),
        ([1, 2, 0, 2, 1], ["c"], ["a", "e"]),
    ],
)
def test_owned_paths_are_sorted_by_grep_status(
    results: list[int], owned: list[str], foreign: list[str]
) -> None:
    sort = next(
        t
        for t in tasks_of("tasks/configure/owned.yml")
        if "ansible.builtin.set_fact" in t
    )
    facts = sort["ansible.builtin.set_fact"]
    variables = {
        "freecad_owned_check": {
            "results": [
                {"rc": rc, "freecad_managed_path": path}
                for rc, path in zip(results, "abcde", strict=True)
            ]
        }
    }
    assert render(facts["freecad_owned_paths"], variables) == owned
    assert render(facts["freecad_foreign_paths"], variables) == foreign


def test_distro_package_patterns_match_the_ubuntu_packages_only() -> None:
    patterns = load("vars/debian.yml")["freecad_os_distro_pkg_patterns"]
    combined = re.compile("(" + ")|(".join(patterns) + ")")
    for name in (
        "freecad",
        "freecad-python3",
        "freecad-common",
        "freecad-runtime",
        "libfreecad-python3-0.19",
    ):
        assert combined.match(name), name
    for name in (
        "freecad-doc-en",
        "python3-freecad-extra",
        "freecadweb",
        "libfreecad-other",
    ):
        assert not combined.match(name), name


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


def test_packages_only_go_through_pkg_manager() -> None:
    for path in sorted((ROLE / "tasks").rglob("*.yml")):
        for task in tasks_of(str(path.relative_to(ROLE))):
            for module in ("apt", "dnf", "yum", "pacman", "package"):
                assert (
                    f"ansible.builtin.{module}" not in task
                ), f"{path}: {task.get('name')}"
                assert (
                    f"community.general.{module}" not in task
                ), f"{path}: {task.get('name')}"
    purge = next(
        t
        for t in tasks_of("tasks/configure/distro_package.yml")
        if "ansible.builtin.include_role" in t
    )
    assert (
        purge["ansible.builtin.include_role"]["name"]
        == "cookscodeinc.utils.pkg_manager"
    )
    assert purge["vars"]["pkg_manager_remove_level"] == "purge"


def test_an_os_family_without_vars_is_skipped_up_front() -> None:
    main = load("tasks/main.yml")
    loader = main[0]["with_first_found"][0]
    assert loader["skip"] is True
    skip = main[1]
    assert skip["when"] == "freecad_os_distro_pkg_patterns is not defined"
    assert skip["block"][-1]["ansible.builtin.meta"] == "end_role"
    for name in ("debian", "redhat", "archlinux"):
        assert "freecad_os_distro_pkg_patterns" in load(f"vars/{name}.yml"), name
    assert load("meta/main.yml")["galaxy_info"]["min_ansible_version"] == ">=2.18"
