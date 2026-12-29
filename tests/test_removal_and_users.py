# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Guard the lifecycle and per-account fixes from audit batch 1.

Covers removal that relied on package facts nothing gathered, teardown that passed its state to package
modules, and roles that managed only the sudo user's home directory instead of a list of accounts.
"""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = ROOT / "roles"

REMOVAL_ROLES = (
    "i3",
    "lutris",
    "mdadm",
    "mutt",
    "nano",
    "nginx",
    "openvpn",
    "postgres",
    "rollo",
    "ruby",
    "rust",
    "tftpd_hpa",
    "vsftpd",
    "webmin",
)
TEARDOWN_ROLES = ("lutris", "mixxx", "ros2")
USER_ROLES = ("i3", "mutt", "rollo", "ruby", "rust")
ALL_ROLES = sorted(set(REMOVAL_ROLES + TEARDOWN_ROLES))


def role_text(role: str) -> str:
    """Return all task, handler and template text of a role."""
    parts = []
    for sub in ("tasks", "handlers", "templates"):
        for path in sorted((ROLES / role / sub).rglob("*")):
            if path.is_file():
                parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


def load(path: Path) -> object:
    """Load one YAML file."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("role", ALL_ROLES)
def test_package_facts_are_gathered_before_use(role: str) -> None:
    """A role may read ansible_facts.packages only if it gathers package facts itself."""
    text = role_text(role)
    if "ansible_facts.packages" in text or "ansible_facts['packages']" in text:
        assert "package_facts" in text


@pytest.mark.parametrize("role", ALL_ROLES)
def test_state_choices_and_dispatch(role: str) -> None:
    """Every role accepts present, absent and teardown, and main.yml routes absent and teardown to removal."""
    spec = load(ROLES / role / "meta/argument_specs.yml")
    option = spec["argument_specs"]["main"]["options"][f"{role}_state"]
    assert option["choices"] == ["present", "absent", "teardown"]
    assert option["default"] == "present"
    main = (ROLES / role / "tasks/main.yml").read_text(encoding="utf-8")
    state = f"{role}_state | default('present')"
    assert f"{state} in ['absent', 'teardown']" in main or (
        f"{state} == 'absent'" in main and f"{state} == 'teardown'" in main
    )
    readme = (ROLES / role / "README.md").read_text(encoding="utf-8")
    assert "`teardown`" in readme


@pytest.mark.parametrize("role", ALL_ROLES)
def test_state_never_reaches_a_module(role: str) -> None:
    """teardown is not a module state, so no task may pass the role state straight to a module."""
    # Module arguments sit four spaces in; debug messages that show the state are nested deeper.
    assert not re.search(rf"^    state: \"\{{\{{ {role}_state", role_text(role), re.M)


@pytest.mark.parametrize("role", TEARDOWN_ROLES)
def test_repository_setup_only_for_present(role: str) -> None:
    """Repository preparation must not run while removing."""
    tasks = load(ROLES / role / "tasks/main.yml")
    repo = [
        task
        for task in tasks
        if "repositor" in task["name"] and "Prepare" in task["name"]
    ]
    assert repo
    for task in repo:
        assert f"{role}_state | default('present') == 'present'" in task["when"]
    assert (ROLES / role / "tasks/teardown.yml").is_file()


def test_ros2_removal_keeps_shared_dependencies() -> None:
    """ros2 removal targets only ros2_pkgs; the dependency step always ensures presence."""
    uninstall = (ROLES / "ros2/tasks/uninstall.yml").read_text(encoding="utf-8")
    assert "ros2_pkg_deps" not in uninstall
    assert "ros2_pkgs" in uninstall
    repo = load(ROLES / "ros2/tasks/repo-ubuntu.yml")
    deps = next(task for task in repo if "dependencies" in task["name"])
    assert deps["ansible.builtin.apt"]["state"] == "present"


def test_lutris_debian_repository_variables_exist() -> None:
    """Every variable the Debian repository step uses is defined in the Debian vars."""
    repo = (ROLES / "lutris/tasks/repo-debian.yml").read_text(encoding="utf-8")
    variables = (ROLES / "lutris/vars/debian.yml").read_text(encoding="utf-8")
    for name in set(re.findall(r"\{\{ (lutris_[a-z_]+)", repo)):
        assert re.search(rf"^{name}:", variables, re.M), name


def test_i3_template_exists() -> None:
    """The i3 template task points at a file the role ships."""
    install = load(ROLES / "i3/tasks/install.yml")
    for task in install:
        template = task.get("ansible.builtin.template")
        if template:
            assert (ROLES / "i3/templates" / template["src"]).is_file()


@pytest.mark.parametrize("role", USER_ROLES)
def test_users_list_replaces_sudo_user(role: str) -> None:
    """Per-account roles take a list of account dictionaries and do not use the sudo_user facts."""
    text = role_text(role)
    assert "sudo_user" not in text
    assert "cookscodeinc.utils.general" not in text
    defaults = load(ROLES / role / "defaults/main.yml")
    users = defaults[f"{role}_users"]
    assert isinstance(users, list)
    assert all(isinstance(entry, dict) and "name" in entry for entry in users)
    option = load(ROLES / role / "meta/argument_specs.yml")["argument_specs"]["main"][
        "options"
    ][f"{role}_users"]
    assert option["type"] == "list"
    assert option["elements"] == "dict"
    assert option["options"]["name"]["required"] is True
    readme = (ROLES / role / "README.md").read_text(encoding="utf-8")
    assert f"`{role}_users`" in readme
    assert "## Accounts" in readme


@pytest.mark.parametrize("role", USER_ROLES)
def test_users_are_validated_and_root_is_skipped(role: str) -> None:
    """Accounts are resolved from passwd, checked, and root is never managed."""
    users = (ROLES / role / "tasks/users.yml").read_text(encoding="utf-8")
    assert "ansible.builtin.getent" in users
    assert "ansible.builtin.assert" in users
    assert "rejectattr('name', 'equalto', 'root')" in users
    main = (ROLES / role / "tasks/main.yml").read_text(encoding="utf-8")
    assert "include_tasks: users.yml" in main


def test_mutt_secrets_stay_out_of_logs() -> None:
    """The mutt template step hides its output and the validation loops over names only."""
    install = load(ROLES / "mutt/tasks/install.yml")
    deploy = next(task for task in install if "ansible.builtin.template" in task)
    assert deploy["no_log"] is True
    assert deploy["ansible.builtin.template"]["mode"] == "0600"
    check = next(task for task in install if "ansible.builtin.assert" in task)
    assert "map(attribute='name')" in check["loop"]
    spec = load(ROLES / "mutt/meta/argument_specs.yml")["argument_specs"]["main"][
        "options"
    ]["mutt_users"]
    assert spec["options"]["password"]["no_log"] is True


def test_rollo_removal_is_idempotent() -> None:
    """The printer queue is removed only when it exists, so a repeat run changes nothing."""
    uninstall = load(ROLES / "rollo/tasks/uninstall.yml")
    remove = next(
        task
        for task in uninstall
        if "lpadmin -x" in str(task.get("ansible.builtin.command", ""))
    )
    assert remove["when"] == "rollo_existing_device_map.rc == 0"
    names = [task["name"] for task in uninstall]
    assert names.index(remove["name"]) < next(
        i for i, n in enumerate(names) if "Uninstall" in n
    )
