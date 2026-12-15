# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for roles/thunderbird: interface, Mozilla's repository and key, pin, package sorting, removal."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/thunderbird"
# Fingerprint Mozilla publishes for https://packages.mozilla.org/apt/repo-signing-key.gpg
# (https://support.mozilla.org/kb/installing-thunderbird-ubuntu-linux; checked against the key on 2026-12-14).
MOZILLA_FINGERPRINT = "35BAA0B33E9EB396F59CA838C0BA5CE6DC6315A3"
# gpg 2.2.40 --with-colons --show-keys output for that key (2026-12-14).
GPG_SHOW_KEYS = (
    "pub:-:2048:1:C0BA5CE6DC6315A3:1620162483:::-:::scSC::::::23::0:\n"
    "fpr:::::::::35BAA0B33E9EB396F59CA838C0BA5CE6DC6315A3:\n"
    "uid:-::::1620162483::1167EEEFB0BC0EEC74EF2C37D303E184B9EB70F7::Artifact Registry Repository Signer"
    " <artifact-registry-repository-signer@google.com>::::::::::0:\n"
)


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


def role_variables(**overrides: Any) -> dict[str, Any]:
    variables: dict[str, Any] = {
        "ansible_facts": {"architecture": "x86_64", "os_family": "Debian"}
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
    assert options["thunderbird_state"]["choices"] == ["present", "absent", "teardown"]
    assert options["thunderbird_channel"]["choices"] == list(
        load("vars/main.yml")["thunderbird_channels"]
    )
    assert defaults["thunderbird_apt_url"] == "https://packages.mozilla.org/apt"
    assert defaults["thunderbird_apt_key_fingerprint"] == MOZILLA_FINGERPRINT
    assert defaults["thunderbird_remove_snap"] is False
    assert defaults["thunderbird_unattended_upgrades"] is False


def test_the_readme_lists_every_input() -> None:
    readme = (ROLE / "README.md").read_text(encoding="utf-8")
    for name in load("defaults/main.yml"):
        assert f"**`{name}`**" in readme, name


@pytest.mark.parametrize(
    ("overrides", "packages", "command"),
    [
        ({}, ["thunderbird"], "/usr/bin/thunderbird"),
        (
            {"thunderbird_language_packs": ["de", "EN-GB"]},
            ["thunderbird", "thunderbird-l10n-de", "thunderbird-l10n-en-gb"],
            "/usr/bin/thunderbird",
        ),
        (
            {"thunderbird_channel": "esr", "thunderbird_language_packs": ["fr"]},
            ["thunderbird-esr", "thunderbird-esr-l10n-fr"],
            "/usr/bin/thunderbird-esr",
        ),
        (
            {"thunderbird_channel": "nightly"},
            ["thunderbird-nightly"],
            "/usr/bin/thunderbird-nightly",
        ),
    ],
)
def test_channel_packages_and_command(
    overrides: dict[str, Any], packages: list[str], command: str
) -> None:
    variables = role_variables(**overrides)
    assert render("{{ thunderbird_packages }}", variables) == packages
    assert render("{{ thunderbird_command }}", variables) == command
    pattern = re.compile(variables["thunderbird_package_pattern"])
    assert all(pattern.match(name) for name in packages)


def test_package_pattern_matches_only_mozilla_names() -> None:
    pattern = re.compile(load("vars/main.yml")["thunderbird_package_pattern"])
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


def test_the_key_check_reads_the_primary_fingerprint() -> None:
    check = next(
        t for t in tasks_of("tasks/configure/key.yml") if "ansible.builtin.assert" in t
    )
    for fingerprint, ok in (
        (MOZILLA_FINGERPRINT, True),
        ("35ba a0b3 3e9e b396 f59c  a838 c0ba 5ce6 dc63 15a3", True),
        ("0" * 40, False),
    ):
        variables = role_variables(
            thunderbird_apt_key_fingerprint=fingerprint,
            thunderbird_key_show={"stdout": GPG_SHOW_KEYS},
        )
        variables.update(trusted(check["vars"]))
        assert (
            render(
                check["ansible.builtin.assert"]["that"][0].join(["{{ ", " }}"]),
                variables,
            )
            is ok
        )


def test_key_is_checked_before_anything_is_written() -> None:
    repository = tasks_of("tasks/configure/repository.yml")
    names = [task.get("name") for task in repository]
    assert names.index("Check the repository signing key") < names.index(
        "Pin Thunderbird to Mozilla's repository"
    )
    assert names.index("Pin Thunderbird to Mozilla's repository") < names.index(
        "Setup Mozilla's Thunderbird Package Repository"
    )
    setup = next(
        task
        for task in repository
        if task.get("name") == "Setup Mozilla's Thunderbird Package Repository"
    )
    assert (
        setup["ansible.builtin.include_role"]["name"] == "cookscodeinc.utils.repo_add"
    )
    assert (
        setup["vars"]["repo_add_debian_signed_by"]
        == "{{ thunderbird_key_dir.path }}/key.asc"
    )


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


def test_candidates_are_read_from_apt_cache_policy() -> None:
    install = next(
        t
        for t in tasks_of("tasks/configure/packages.yml")
        if t.get("name") == "Install Mozilla's versions over the distribution's"
    )
    policy = (
        "thunderbird:\n  Installed: 2:1snap1-0ubuntu3\n  Candidate: 1:162.0~build1\n  Version table:\n"
        "     1:162.0~build1 1001\n        1001 file:/opt/m thunderbird-deb/main amd64 Packages\n"
        " *** 2:1snap1-0ubuntu3 -1\n        100 /var/lib/dpkg/status\n"
        "thunderbird-l10n-de:\n  Installed: 1:140.7.1+build1\n  Candidate: 1:162.0~build1\n"
    )
    variables = role_variables(
        thunderbird_replace=["thunderbird", "thunderbird-l10n-de"],
        thunderbird_policy={"stdout": policy},
    )
    variables.update(trusted(install["vars"]))
    assert render(install["ansible.builtin.apt"]["name"], variables) == [
        "thunderbird=1:162.0~build1",
        "thunderbird-l10n-de=1:162.0~build1",
    ]
    assert install["ansible.builtin.apt"]["allow_downgrade"] is True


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
    assert files["loop"] == "{{ thunderbird_owned_paths }}"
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
