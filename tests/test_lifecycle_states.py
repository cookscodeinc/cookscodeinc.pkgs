# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every role has install, uninstall and teardown. There is no list of exceptions.

The three files lie in tasks/state/ (the role pattern, tests/test_role_pattern.py) or, in roles older than that pattern,
beside tasks/main.yml. Each holds tasks, tasks/main.yml includes each for its own state, and the role's argument
specification refuses none of the three states."""

import getpass
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = sorted(p.name for p in (ROOT / "roles").iterdir() if p.is_dir())
STATES = {"install": "present", "uninstall": "absent", "teardown": "teardown"}
INCLUDES = ("ansible.builtin.include_tasks", "ansible.builtin.import_tasks")


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None


def included(tasks: list[dict[str, Any]]) -> dict[str, str]:
    """Each task file that these tasks and their blocks include, with the condition of the include.

    containerd picks the file by its state out of a mapping in the task's vars: {"absent": "state/uninstall.yml"}.
    """
    found: dict[str, str] = {}
    for task in tasks:
        for part in ("block", "rescue", "always"):
            found |= included(task.get(part) or [])
        for key in INCLUDES:
            file = task.get(key)
            file = file.get("file") if isinstance(file, dict) else file
            if isinstance(file, str) and "{{" in file:
                pairs = re.findall(
                    r'"(\w+)":\s*"([\w/]+\.yml)"',
                    " ".join(map(str, task.get("vars", {}).values())),
                )
                found |= {path: state for state, path in pairs}
            elif isinstance(file, str):
                found[file] = found.get(file, "") + " " + str(task.get("when", ""))
    return found


def problems(role: Path) -> list[str]:
    reached = included(load(role / "tasks/main.yml") or [])
    found = []
    for name, state in STATES.items():
        files = [
            f for f in (f"state/{name}.yml", f"{name}.yml") if load(role / "tasks" / f)
        ]
        if not files:
            found.append(f"no {name}.yml with tasks")
        elif not any(state in reached.get(file, "") for file in files):
            found.append(
                f"tasks/main.yml does not include {name}.yml for the state {state}"
            )
    spec = (load(role / "meta/argument_specs.yml") or {}).get("argument_specs", {})
    option = spec.get("main", {}).get("options", {}).get(f"{role.name}_state", {})
    refused = set(STATES.values()) - set(option.get("choices", STATES.values()))
    return found + [f"argument_specs.yml refuses {state}" for state in sorted(refused)]


@pytest.mark.parametrize("name", ROLES)
def test_every_role_has_install_uninstall_and_teardown(name: str) -> None:
    assert problems(ROOT / "roles" / name) == []


DEPENDENCIES = re.compile(r"\w*(?:_dep_pkg_names|_pkg_deps|_pkgs_deps)\b")


def dependencies_removed(tasks: list[dict[str, Any]]) -> list[str]:
    """The dependency lists that these tasks work on; a condition may read one."""
    found: list[str] = []
    for task in tasks:
        for part in ("block", "rescue", "always"):
            found += dependencies_removed(task.get(part) or [])
        steps = {
            k: v
            for k, v in task.items()
            if k not in ("name", "when", "block", "rescue", "always")
        }
        found += DEPENDENCIES.findall(yaml.safe_dump(steps))
    return found


@pytest.mark.parametrize("name", ROLES)
def test_uninstall_and_teardown_leave_the_dependencies(name: str) -> None:
    """Decided: removing a role never takes packages that other software uses."""
    for state in ("uninstall", "teardown"):
        for file in (f"tasks/state/{state}.yml", f"tasks/{state}.yml"):
            tasks = load(ROOT / "roles" / name / file) or []
            assert dependencies_removed(tasks) == [], file


def test_a_removed_dependency_list_is_found() -> None:
    lists = "{{ example_pkg_names + example_dep_pkg_names }}"
    task = {"ansible.builtin.package": {"name": lists, "state": "absent"}}
    assert dependencies_removed([{"block": [task]}]) == ["example_dep_pkg_names"]
    task = {"ansible.builtin.package": {"name": "{{ example_pkg_names }}"}}
    assert dependencies_removed([task | {"when": "example_dep_pkg_names"}]) == []


def test_the_check_finds_what_is_missing(tmp_path: Path) -> None:
    role = tmp_path / "example"
    (role / "tasks/state").mkdir(parents=True)
    (role / "meta").mkdir()
    main = [
        {INCLUDES[0]: "state/install.yml", "when": "example_state == 'present'"},
        {
            "block": [
                {
                    INCLUDES[0]: {"file": "uninstall.yml"},
                    "when": ["example_state == 'absent'"],
                }
            ]
        },
        {INCLUDES[1]: "state/teardown.yml", "when": "example_state == 'teardown'"},
    ]
    files = ("state/install.yml", "uninstall.yml", "state/teardown.yml")
    (role / "tasks/main.yml").write_text(yaml.safe_dump(main))
    for file in files:
        (role / "tasks" / file).write_text("- debug:\n")
    assert problems(role) == []
    (role / "tasks/state/teardown.yml").write_text("---\n# later\n")
    assert problems(role) == ["no teardown.yml with tasks"]
    (role / "tasks/state/teardown.yml").write_text("- debug:\n")
    (role / "tasks/main.yml").write_text(yaml.safe_dump(main[:2]))
    assert problems(role) == [
        "tasks/main.yml does not include teardown.yml for the state teardown"
    ]
    (role / "tasks/main.yml").write_text(yaml.safe_dump(main))
    options = {"example_state": {"choices": ["present", "absent"]}}
    (role / "meta/argument_specs.yml").write_text(
        yaml.safe_dump({"argument_specs": {"main": {"options": options}}})
    )
    assert problems(role) == ["argument_specs.yml refuses teardown"]


def test_bash_takes_back_only_what_it_wrote(tmp_path: Path) -> None:
    """The whole role in real Ansible on a home folder of its own."""
    home = tmp_path / "home"
    home.mkdir()
    (home / ".bashrc").write_text("# mine\n")
    (home / ".profile").write_text("# mine too\n")
    settings = {
        "sudo_user": getpass.getuser(),
        "sudo_user_home": str(home),
        "bash_user_home": str(home),
        "bash_user_name": os.getuid(),
        "bash_user_group": os.getgid(),
        "editor_bashrc": "nano",
    }
    role = {"ansible.builtin.include_role": {"name": str(ROOT / "roles/bash")}}
    play = tmp_path / "play.yml"
    play.write_text(
        yaml.safe_dump([{"hosts": "localhost", "gather_facts": False, "tasks": [role]}])
    )

    def run(state: str) -> str:
        done = subprocess.run(
            [
                str(Path(sys.executable).with_name("ansible-playbook")),
                *("-i", "localhost,", "-c", "local", str(play)),
                *("-e", json.dumps(settings | {"bash_state": state})),
            ],
            env={
                **os.environ,
                "ANSIBLE_LOCAL_TEMP": str(tmp_path / "local"),
                "ANSIBLE_REMOTE_TEMP": str(tmp_path / "remote"),
                "ANSIBLE_NOCOLOR": "1",
            },
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    run("present")
    assert 'export EDITOR="nano"' in (home / ".bashrc").read_text()
    assert (home / ".bash_aliases").exists()
    run("absent")
    assert "EDITOR" not in (home / ".bashrc").read_text()
    assert "HISTSIZE" in (home / ".bashrc").read_text()
    assert (home / ".bash_aliases").exists()
    run("teardown")
    assert (home / ".bashrc").read_text() == "# mine\n"
    assert not (home / ".bash_aliases").exists()
    assert (home / ".profile").read_text() == "# mine too\n"
    assert "changed=0" in run("teardown")
