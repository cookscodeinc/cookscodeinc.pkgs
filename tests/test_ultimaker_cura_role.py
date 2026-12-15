# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for roles/ultimaker_cura: interface, version per release, checksums, glibc, launchers, removal."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/ultimaker_cura"
# SHA-256 of the Linux AppImages as listed on https://github.com/Ultimaker/Cura/releases/tag/<version>
# (both also checked against a download on 2026-12-14), and the newest GLIBC symbol version their Python and
# CuraEngine need (objdump -T on the unpacked AppImages).
RELEASES = {
    "5.14.1": {
        "checksum": "sha256:fd0979f43ae902caad727b39bd774d478138cb9aed95a8f2f011766d1daf94d8",
        "glibc": "2.38",
    },
    "5.13.0": {
        "checksum": "sha256:100f068127b2598167f00ba4db0e0699ded45adf97bbab2d22ff171a1e1ecc40",
        "glibc": "2.35",
    },
}
# glibc of each release codename in the map.
RELEASE_GLIBC = {"jammy": "2.35", "noble": "2.39", "bookworm": "2.36", "trixie": "2.41"}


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


def role_variables(release: str = "jammy", **overrides: Any) -> dict[str, Any]:
    variables: dict[str, Any] = {
        "ansible_facts": {"architecture": "x86_64", "distribution_release": release}
    }
    for relative in ("defaults/main.yml", "vars/main.yml", "vars/debian.yml"):
        variables.update(trusted(load(relative)))
    variables.update(overrides)
    return variables


def test_every_input_has_a_default_and_a_specification() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert set(defaults) == set(options)
    for name, value in defaults.items():
        assert options[name]["default"] == value, name
    assert options["ultimaker_cura_state"]["choices"] == [
        "present",
        "absent",
        "teardown",
    ]
    assert defaults["ultimaker_cura_version"] == ""
    assert defaults["ultimaker_cura_remove_distro_package"] is False
    assert defaults["ultimaker_cura_bin_dir"] == "/usr/local/bin"


def test_the_readme_lists_every_input() -> None:
    readme = (ROLE / "README.md").read_text(encoding="utf-8")
    for name in load("defaults/main.yml"):
        assert f"**`{name}`**" in readme, name


def test_known_releases_have_pinned_checksums_and_glibc() -> None:
    variables = load("vars/main.yml")
    assert variables["ultimaker_cura_known_releases"] == RELEASES
    for version, release in variables["ultimaker_cura_known_releases"].items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", version)
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", release["checksum"])
        assert re.fullmatch(r"\d+\.\d+", release["glibc"])


def test_the_map_gives_each_release_the_newest_version_that_runs_there() -> None:
    version_map = load("vars/main.yml")["ultimaker_cura_version_map"]
    assert set(version_map) == set(RELEASE_GLIBC)

    def as_tuple(value: str) -> tuple[int, ...]:
        return tuple(int(part) for part in value.split("."))

    for release, glibc in RELEASE_GLIBC.items():
        runnable = [
            v for v, r in RELEASES.items() if as_tuple(r["glibc"]) <= as_tuple(glibc)
        ]
        assert version_map[release] == max(runnable, key=as_tuple), release


@pytest.mark.parametrize(
    ("release", "overrides", "version", "url", "checksum"),
    [
        (
            "jammy",
            {},
            "5.13.0",
            "https://github.com/Ultimaker/Cura/releases/download/5.13.0/UltiMaker-Cura-5.13.0-linux-X64.AppImage",
            RELEASES["5.13.0"]["checksum"],
        ),
        (
            "noble",
            {"ultimaker_cura_download_url": "file:///srv/mirror/"},
            "5.14.1",
            "file:///srv/mirror/5.14.1/UltiMaker-Cura-5.14.1-linux-X64.AppImage",
            RELEASES["5.14.1"]["checksum"],
        ),
        (  # an explicit version wins over the map
            "noble",
            {"ultimaker_cura_version": "5.13.0"},
            "5.13.0",
            "https://github.com/Ultimaker/Cura/releases/download/5.13.0/UltiMaker-Cura-5.13.0-linux-X64.AppImage",
            RELEASES["5.13.0"]["checksum"],
        ),
        (  # a release not in the map needs an explicit version
            "plucky",
            {},
            "",
            "https://github.com/Ultimaker/Cura/releases/download//UltiMaker-Cura--linux-X64.AppImage",
            "",
        ),
        (  # a version the role does not list needs an explicit checksum
            "noble",
            {
                "ultimaker_cura_version": "5.15.0",
                "ultimaker_cura_appimage_checksum": "sha256:" + "a" * 64,
            },
            "5.15.0",
            "https://github.com/Ultimaker/Cura/releases/download/5.15.0/UltiMaker-Cura-5.15.0-linux-X64.AppImage",
            "sha256:" + "a" * 64,
        ),
    ],
)
def test_version_url_and_checksum(
    release: str, overrides: dict[str, Any], version: str, url: str, checksum: str
) -> None:
    variables = role_variables(release, **overrides)
    assert render("{{ ultimaker_cura_selected_version }}", variables).strip() == version
    assert render("{{ ultimaker_cura_appimage_url }}", variables).strip() == url
    assert render("{{ ultimaker_cura_checksum }}", variables).strip() == checksum


def test_install_refuses_before_downloading() -> None:
    install = tasks_of("tasks/state/install.yml")
    first = install[0]["ansible.builtin.assert"]["that"]
    assert "ultimaker_cura_selected_version | length > 0" in first
    assert any(
        "ultimaker_cura_checksum is match('^sha256:[0-9a-f]{64}$')" in check
        for check in first
    )
    names = [task.get("name") for task in install]
    assert names.index(
        "Refuse a version this host's C library cannot run"
    ) < names.index("Install the UltiMaker Cura release")
    download = next(
        t
        for t in tasks_of("tasks/configure/appimage.yml")
        if "ansible.builtin.get_url" in t
    )
    assert (
        download["ansible.builtin.get_url"]["checksum"]
        == "{{ ultimaker_cura_checksum }}"
    )


@pytest.mark.parametrize(
    ("version", "host_glibc", "ok"),
    [
        ("5.14.1", "2.35", False),
        ("5.14.1", "2.39", True),
        ("5.13.0", "2.35", True),
        ("5.13.0", "2.31", False),
    ],
)
def test_the_glibc_check(version: str, host_glibc: str, ok: bool) -> None:
    check = next(
        t
        for t in tasks_of("tasks/state/install.yml")
        if t.get("name") == "Refuse a version this host's C library cannot run"
    )
    variables = role_variables(
        "noble",
        ultimaker_cura_version=version,
        ultimaker_cura_glibc={"stdout": f"glibc {host_glibc}"},
    )
    variables.update(trusted(check["vars"]))
    assert (
        render("{{ " + check["ansible.builtin.assert"]["that"][0] + " }}", variables)
        is ok
    )
    if not ok and version == "5.14.1":
        assert "5.13.0" in render(
            check["ansible.builtin.assert"]["fail_msg"], variables
        )


def test_launchers_carry_the_marker_and_paths_cover_every_command() -> None:
    variables = role_variables()
    marker = variables["ultimaker_cura_marker"]
    assert marker == "Managed by cookscodeinc.pkgs.ultimaker_cura"
    template = (ROLE / "templates/launcher.sh.j2").read_text(encoding="utf-8")
    assert template.count("{{ ultimaker_cura_marker }}") == 2
    assert "{{ ultimaker_cura_marker }}" in (
        ROLE / "templates/ultimaker_cura.desktop.j2"
    ).read_text(encoding="utf-8")
    assert render("{{ ultimaker_cura_managed_paths }}", variables) == [
        "/usr/local/bin/cura",
        "/usr/local/bin/ultimaker-cura",
        "/usr/local/bin/CuraEngine",
        "/usr/local/share/applications/com.ultimaker.cura.desktop",
    ]
    for launcher, expected in (
        (
            {"name": "cura", "kind": "gui"},
            'exec "/opt/ultimaker-cura/5.13.0/AppRun" "$@"',
        ),
        (
            {"name": "CuraEngine", "kind": "engine"},
            'exec "/lib64/ld-linux-x86-64.so.2" --library-path "/opt/ultimaker-cura/5.13.0:'
            "/opt/ultimaker-cura/5.13.0/runtime/compat:/opt/ultimaker-cura/5.13.0/usr/lib/x86_64-linux-gnu:"
            '/opt/ultimaker-cura/5.13.0/lib/x86_64-linux-gnu:/opt/ultimaker-cura/5.13.0/usr/lib" '
            '"/opt/ultimaker-cura/5.13.0/CuraEngine" "$@"',
        ),
    ):
        script = render(template, {**variables, "ultimaker_cura_launcher": launcher})
        assert script.startswith("#!/bin/sh\n")
        assert marker in script
        assert expected in script


def test_removal_only_touches_what_the_role_owns() -> None:
    uninstall = tasks_of("tasks/state/uninstall.yml")
    removals = [t for t in uninstall if "ansible.builtin.file" in t]
    assert removals[0]["loop"] == "{{ ultimaker_cura_owned_paths }}"
    assert removals[1]["when"] == "ultimaker_cura_record_stat.stat.exists"
    assert "selectattr('matched', 'equalto', 0)" in removals[2]["loop"]
    assert not any(
        "ansible.builtin.apt" in t or "ansible.builtin.package" in t for t in uninstall
    )
    teardown = load("tasks/state/teardown.yml")
    assert teardown[0]["ansible.builtin.include_tasks"] == "uninstall.yml"


def test_distro_package_patterns_match_the_ubuntu_packages_only() -> None:
    patterns = load("vars/debian.yml")["ultimaker_cura_os_distro_pkg_patterns"]
    combined = re.compile("(" + ")|(".join(patterns) + ")")
    for name in (
        "cura",
        "cura-engine",
        "python3-uranium",
        "uranium-plugins",
        "uranium-tools",
    ):
        assert combined.match(name), name
    for name in (
        "cura-doc",
        "curaengine-extra",
        "python3-cura",
        "libarcus3",
        "uranium",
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
    assert skip["when"] == "ultimaker_cura_os_distro_pkg_patterns is not defined"
    assert skip["block"][-1]["ansible.builtin.meta"] == "end_role"
    for name in ("debian", "redhat", "archlinux"):
        assert "ultimaker_cura_os_distro_pkg_patterns" in load(f"vars/{name}.yml"), name
    assert load("meta/main.yml")["galaxy_info"]["min_ansible_version"] == ">=2.18"
