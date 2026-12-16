# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for roles/thunderbird: interface, vars per OS family, repo_add and pkg_manager use, pin, removal."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/thunderbird"
FAMILIES = {"Debian": "debian", "RedHat": "redhat", "Archlinux": "archlinux"}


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


def role_variables(family: str = "Debian", **overrides: Any) -> dict[str, Any]:
    variables: dict[str, Any] = {
        "ansible_facts": {"architecture": "x86_64", "os_family": family}
    }
    for relative in (
        "defaults/main.yml",
        "vars/main.yml",
        f"vars/{FAMILIES[family]}.yml",
    ):
        variables.update(trusted(load(relative)))
    variables.update(overrides)
    return variables


def test_every_input_has_a_default_and_a_specification() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert set(defaults) == set(options)
    for name, value in defaults.items():
        assert options[name]["default"] == value, name
    assert options["thunderbird_state"]["choices"] == ["present", "absent", "teardown"]
    assert options["thunderbird_channel"]["choices"] == list(
        load("vars/debian.yml")["thunderbird_os_channels"]
    )
    assert defaults["thunderbird_apt_url"] == "https://packages.mozilla.org/apt"
    assert defaults["thunderbird_remove_snap"] is False
    assert defaults["thunderbird_unattended_upgrades"] is False


def test_the_readme_lists_every_input() -> None:
    readme = (ROLE / "README.md").read_text(encoding="utf-8")
    for name in load("defaults/main.yml"):
        assert f"**`{name}`**" in readme, name


def test_every_os_family_has_its_vars_file_like_docker_ce() -> None:
    main = load("vars/main.yml")
    for name in FAMILIES.values():
        os_vars = load(f"vars/{name}.yml")
        # vars/<family>.yml holds only thunderbird_os_* names and the repo_add overrides of that family.
        for key in os_vars:
            assert key.startswith(("thunderbird_os_", "thunderbird_debian_")), (
                name,
                key,
            )
        assert os_vars["thunderbird_os_source"] in ("mozilla", "distribution"), name
        assert "release" in os_vars["thunderbird_os_channels"], name
    for key in (
        "thunderbird_source",
        "thunderbird_channels",
        "thunderbird_package_pattern",
        "thunderbird_repo_id",
    ):
        assert "thunderbird_os_" in main[key], key
    assert load("vars/debian.yml")["thunderbird_os_source"] == "mozilla"
    assert load("vars/redhat.yml")["thunderbird_os_source"] == "distribution"
    assert load("vars/archlinux.yml")["thunderbird_os_source"] == "distribution"


@pytest.mark.parametrize(
    ("family", "overrides", "packages", "command"),
    [
        ("Debian", {}, ["thunderbird"], "/usr/bin/thunderbird"),
        (
            "Debian",
            {"thunderbird_language_packs": ["de", "EN-GB"]},
            ["thunderbird", "thunderbird-l10n-de", "thunderbird-l10n-en-gb"],
            "/usr/bin/thunderbird",
        ),
        (
            "Debian",
            {"thunderbird_channel": "esr", "thunderbird_language_packs": ["fr"]},
            ["thunderbird-esr", "thunderbird-esr-l10n-fr"],
            "/usr/bin/thunderbird-esr",
        ),
        (
            "Debian",
            {"thunderbird_channel": "nightly"},
            ["thunderbird-nightly"],
            "/usr/bin/thunderbird-nightly",
        ),
        # Fedora and RHEL build every language into the thunderbird package.
        (
            "RedHat",
            {"thunderbird_language_packs": ["de"]},
            ["thunderbird"],
            "/usr/bin/thunderbird",
        ),
        (
            "Archlinux",
            {"thunderbird_language_packs": ["de", "pt-BR"]},
            ["thunderbird", "thunderbird-i18n-de", "thunderbird-i18n-pt-br"],
            "/usr/bin/thunderbird",
        ),
    ],
)
def test_packages_and_command_per_family(
    family: str, overrides: dict[str, Any], packages: list[str], command: str
) -> None:
    variables = role_variables(family, **overrides)
    assert render("{{ thunderbird_pkg_names }}", variables) == packages
    assert render("{{ thunderbird_command }}", variables) == command
    pattern = re.compile(render("{{ thunderbird_package_pattern }}", variables))
    assert all(pattern.match(name) for name in packages)


def test_debian_package_pattern_matches_only_mozilla_names() -> None:
    pattern = re.compile(load("vars/debian.yml")["thunderbird_os_package_pattern"])
    for name in (
        "thunderbird",
        "thunderbird-esr",
        "thunderbird-l10n-pt-br",
        "thunderbird-beta-l10n-de",
    ):
        assert pattern.match(name), name
    for name in (
        "thunderbird-gnome-support",
        "thunderbird-dbg",
        "thunderbird-locale-de",
        "xul-ext-lightning",
    ):
        assert not pattern.match(name), name


def test_the_repository_goes_through_repo_add_with_the_debian_overrides() -> None:
    variables = role_variables()
    assert (
        render("{{ thunderbird_debian_uris }}", variables)
        == "https://packages.mozilla.org/apt"
    )
    assert render("{{ thunderbird_debian_suites }}", variables) == "thunderbird-deb"
    assert render("{{ thunderbird_debian_component }}", variables) == "main"
    assert (
        render("{{ thunderbird_debian_signed_by }}", variables)
        == "https://packages.mozilla.org/apt/repo-signing-key.gpg"
    )
    repository = tasks_of("tasks/configure/repository.yml")
    names = [task.get("name") for task in repository]
    assert names.index("Pin Thunderbird to Mozilla's repository") < names.index(
        "Setup Mozilla's Thunderbird Package Repository"
    )
    setup = next(
        t
        for t in repository
        if t.get("name") == "Setup Mozilla's Thunderbird Package Repository"
    )
    assert (
        setup["ansible.builtin.include_role"]["name"] == "cookscodeinc.utils.repo_add"
    )
    assert (
        setup["vars"]["repo_add_debian_uris"]
        == "{{ thunderbird_debian_uris | default(omit) }}"
    )
    assert (
        setup["vars"]["repo_add_debian_signed_by"]
        == "{{ thunderbird_debian_signed_by | default(omit) }}"
    )


def test_packages_only_go_through_pkg_manager_and_repositories_through_repo_add() -> (
    None
):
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
                "get_url",
            ):
                assert (
                    f"ansible.builtin.{module}" not in task
                ), f"{path}: {task.get('name')}"
                assert (
                    f"community.general.{module}" not in task
                ), f"{path}: {task.get('name')}"
    roles = {
        task["ansible.builtin.include_role"]["name"]
        for path in (ROLE / "tasks").rglob("*.yml")
        for task in tasks_of(str(path.relative_to(ROLE)))
        if "ansible.builtin.include_role" in task
    }
    assert roles == {"cookscodeinc.utils.repo_add", "cookscodeinc.utils.pkg_manager"}


def test_a_distribution_build_is_removed_then_mozillas_installed() -> None:
    packages = tasks_of("tasks/configure/packages.yml")
    steps = [t for t in packages if "ansible.builtin.include_role" in t]
    assert [s["vars"]["pkg_manager_state"] for s in steps] == ["absent", "present"]
    assert "thunderbird_foreign_installed" in steps[0]["vars"]["pkg_manager_pkgs"]
    assert "thunderbird_mozilla_installed" in steps[1]["vars"]["pkg_manager_pkgs"]


def test_installed_packages_are_sorted_by_maintainer() -> None:
    sort = next(
        t
        for t in tasks_of("tasks/configure/installed.yml")
        if "ansible.builtin.set_fact" in t
    )
    stdout = "\n".join(
        [
            "ii |thunderbird|1:162.0~build1|Thunderbird Build & Release Team <tb-builds@thunderbird.net>",
            "ii |thunderbird-l10n-de|2:1snap1-0ubuntu3|Ubuntu Developers <ubuntu-devel@lists.ubuntu.com>",
            "un |thunderbird-esr||",
            "rc |thunderbird-l10n-fr|1:161.0~build1|Thunderbird Build & Release Team <tb-builds@thunderbird.net>",
            "ii |thunderbird-gnome-support|1:115|Ubuntu Mozilla Team <ubuntu-mozillateam@lists.ubuntu.com>",
        ]
    )
    variables = role_variables(
        thunderbird_dpkg_query={"stdout_lines": stdout.splitlines()}
    )
    variables.update(trusted(sort.get("vars", {})))
    facts = sort["ansible.builtin.set_fact"]
    assert render(facts["thunderbird_mozilla_installed"], variables) == ["thunderbird"]
    assert render(facts["thunderbird_foreign_installed"], variables) == [
        "thunderbird-l10n-de"
    ]


def test_pin_prefers_mozilla_and_blocks_the_distribution() -> None:
    variables = role_variables()
    template = (ROLE / "templates/preferences.j2").read_text(encoding="utf-8")
    pin = render(template, variables)
    assert variables["thunderbird_marker"] in pin
    assert "Pin: release o=thunderbird-deb\nPin-Priority: 1001" in pin
    for origin in ("Ubuntu", "Debian"):
        assert f"Pin: release o={origin}\nPin-Priority: -1" in pin
    # Ubuntu's snap transitional package is 2:1snap1; Mozilla's versions start with epoch 1.
    assert variables["thunderbird_pin_priority"] > 1000
    unattended = render(
        (ROLE / "templates/unattended-upgrades.j2").read_text(encoding="utf-8"),
        variables,
    )
    assert variables["thunderbird_marker"] in unattended
    assert '"origin=thunderbird-deb";' in unattended


def test_removal_only_touches_what_the_role_owns() -> None:
    uninstall = tasks_of("tasks/state/uninstall.yml")
    purge = next(
        t for t in uninstall if t.get("name") == "Purge Mozilla's Thunderbird packages"
    )
    assert purge["vars"]["pkg_manager_pkgs"] == "{{ thunderbird_mozilla_installed }}"
    assert purge["vars"]["pkg_manager_remove_level"] == "purge"
    repo = next(
        t
        for t in uninstall
        if "repo_add" in str(t.get("ansible.builtin.include_role", ""))
    )
    assert repo["vars"]["repo_add_state"] == "absent"
    files = next(t for t in uninstall if "ansible.builtin.file" in t)
    assert files["loop"] == "{{ thunderbird_owned_paths | default([]) }}"
    distribution = next(
        t
        for t in uninstall
        if t.get("name") == "Remove the distribution's Thunderbird packages"
    )
    assert distribution["when"] == "thunderbird_source == 'distribution'"
    assert not any("snap" in str(task).lower() for task in uninstall)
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


def test_an_os_family_without_vars_is_skipped_up_front() -> None:
    main = load("tasks/main.yml")
    loader = main[0]["with_first_found"][0]
    assert loader["skip"] is True
    skip = main[1]
    assert skip["when"] == "thunderbird_os_source is not defined"
    assert skip["block"][-1]["ansible.builtin.meta"] == "end_role"
    for name in FAMILIES.values():
        assert "thunderbird_os_source" in load(f"vars/{name}.yml"), name
    assert load("meta/main.yml")["galaxy_info"]["min_ansible_version"] == ">=2.18"
