# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for the vagrant role after the role pattern cleanup."""

import getpass
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "vagrant"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8")) or []


def test_preflight_runs_before_every_state() -> None:
    main = load("tasks/main.yml")
    names = [
        t.get("ansible.builtin.import_tasks")
        or t.get("ansible.builtin.include_tasks")
        or ""
        for t in main
    ]
    for state in ("install", "uninstall", "teardown"):
        assert names.index("preflight/main.yml") < names.index(f"state/{state}.yml")
    spec = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert spec["vagrant_state"]["choices"] == ["present", "absent", "teardown"]


def test_only_teardown_destroys_vms_and_before_vagrant_goes() -> None:
    """The decided: teardown removes the machines the role made; absent leaves them."""
    uninstall = (ROLE / "tasks/state/uninstall.yml").read_text(encoding="utf-8")
    assert "destroy" not in uninstall
    teardown = load("tasks/state/teardown.yml")
    included = [t.get("ansible.builtin.include_tasks") for t in teardown]
    assert included[:2] == ["../configure/vms/destroy.yml", "uninstall.yml"]
    assert teardown[0]["loop"] == "{{ vagrant_vms }}"
    assert "{{ sudo_user_home }}/.vagrant.d" in yaml.safe_dump(teardown)


def test_every_enabled_box_must_exist() -> None:
    checks = load("tasks/preflight/02_packages.yml")
    boxes = next(
        t
        for t in checks
        if t["name"] == "Require every enabled box to be one the role knows"
    )
    assert boxes["ansible.builtin.assert"]["that"] == [
        "vagrant_unknown_boxes | length == 0"
    ]
    known = {
        machine["vagrant_vm_name"]
        for machine in load("defaults/main.yml")["vagrant_vms"]
    }
    chosen = set()
    for path in (ROLE.parents[1] / "playbooks/vars/vagrant").glob("*.yml"):
        chosen |= set(
            yaml.safe_load(path.read_text(encoding="utf-8")).get("my_vagrant_boxes", [])
        )
    assert chosen and chosen <= known


def test_defaults_and_specification_agree() -> None:
    spec = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"][
        "vagrant_vms"
    ]
    assert spec["default"] == load("defaults/main.yml")["vagrant_vms"]
    for machine in spec["default"]:
        assert set(machine) <= set(spec["options"])


def test_each_enabled_machine_gets_its_own_folder_and_only_its_own_settings(
    tmp_path: Path,
) -> None:
    """The whole role in real Ansible, with stand-ins for the program vagrant and for installing packages."""
    program = tmp_path / "bin/vagrant"
    program.parent.mkdir()
    program.write_text(
        "#!/bin/sh\n"
        'echo "$PWD $*" >> "$VAGRANT_CALLS"\n'
        "printf 'HostName 127.0.0.1\\nPort 2222\\nUser vagrant\\nIdentityFile /dev/null\\n'\n"
        '[ "$1" != destroy ] || echo "==> Destroying VM and associated drives..."\n'
    )
    program.chmod(0o755)
    packages = (
        tmp_path
        / "ansible_collections/cookscodeinc/utils/roles/pkg_manager/tasks/main.yml"
    )
    packages.parent.mkdir(parents=True)
    packages.write_text("[]\n")
    machines = [
        {k: v for k, v in m.items() if k != "vagrant_admin_user"}
        for m in load("defaults/main.yml")["vagrant_vms"]
    ]
    bridged = {
        "vagrant_vm_name": "bridged",
        "vagrant_build_dir": "/vagrant_builds/bridged",
        "vagrant_network_type": "public_network",
        "vagrant_ip": "192.0.2.25",
        "vagrant_bridge": "eth0",
        "vagrant_forwarded_ports": [{"guest": 80, "host": 8080}],
        "vagrant_roles": [{"role": "example.app"}],
    }
    # Between the two others, so that nothing of it may reach the machine after it.
    machines = [
        machines[0],
        machines[0] | bridged,
        machines[1],
        machines[0] | {"vagrant_vm_name": "not-chosen"},
    ]
    settings = {
        "vagrant_vms": machines,
        "vagrant_enabled_boxes": ["default-server", "bridged", "default-workstation"],
        "sudo_user": getpass.getuser(),
        "sudo_user_home": str(tmp_path),
        "ansible_become": False,
        # Fedora ships Vagrant itself, so the role adds no repository there.
        "ansible_facts": {"os_family": "RedHat", "distribution": "Fedora"},
        "ansible_date_time": {"iso8601": "2026-01-01T00:00:00Z"},
    }
    tasks = [{"ansible.builtin.include_role": {"name": str(ROLE)}}]
    play = tmp_path / "play.yml"
    play.write_text(
        yaml.safe_dump([{"hosts": "localhost", "gather_facts": False, "tasks": tasks}])
    )
    calls = tmp_path / "calls"

    def role(state: str) -> str:
        run = subprocess.run(
            [
                str(Path(sys.executable).with_name("ansible-playbook")),
                "-i",
                "localhost,",
                "-c",
                "local",
                str(play),
                "-e",
                json.dumps(settings | {"vagrant_state": state}),
            ],
            capture_output=True,
            check=False,
            text=True,
            env=dict(
                os.environ,
                PATH=f"{program.parent}:{os.environ['PATH']}",
                VAGRANT_CALLS=str(calls),
                ANSIBLE_COLLECTIONS_PATH=str(tmp_path),
                ANSIBLE_POLL_INTERVAL="1",
                ANSIBLE_ASYNC_DIR=str(tmp_path / "async"),
                ANSIBLE_LOCAL_TEMP=str(tmp_path / "local"),
                ANSIBLE_REMOTE_TEMP=str(tmp_path / "remote"),
                ANSIBLE_NOCOLOR="1",
            ),
        )
        assert run.returncode == 0, run.stdout + run.stderr
        return run.stdout

    role("present")
    builds = tmp_path / "vagrant_builds"
    names = settings["vagrant_enabled_boxes"]
    assert sorted(p.name for p in builds.iterdir()) == sorted(names)
    made = [line for line in calls.read_text().splitlines() if " plugin " not in line]
    assert made == [
        f"{builds}/{name} {what}"
        for name in names
        for what in ("up --provider virtualbox", "ssh-config")
    ]
    files = {
        name: (builds / name / "Vagrantfile").read_text(encoding="utf-8")
        for name in names
    }
    for name, text in files.items():
        assert f'vb.name = "{name}"' in text
        assert ("vm.network" in text) is (name == "bridged")
        assert (builds / name / "provision.yml").exists() is (name == "bridged")
    assert (
        'node.vm.network "public_network", ip: "192.0.2.25", netmask: "255.255.255.0", bridge: "eth0"'
        in files["bridged"]
    )
    assert 'node.vm.network "forwarded_port", guest: 80, host: 8080' in files["bridged"]

    # The way back. A folder with a file of somebody else and a Vagrantfile the role did not write both stay.
    (builds / "bridged/notes.txt").write_text("mine")
    foreign = builds / "not-chosen"
    foreign.mkdir()
    (foreign / "Vagrantfile").write_text('vb.name = "not-chosen"\n')
    (builds / names[0] / ".vagrant/machines").mkdir(parents=True)
    calls.write_text("")
    role("absent")
    assert calls.read_text() == ""
    assert all((builds / name / "Vagrantfile").exists() for name in names)
    role("teardown")
    destroyed = ["default-server", "bridged", "default-workstation"]
    assert calls.read_text().splitlines() == [
        f"{builds}/{name} destroy -f" for name in destroyed
    ]
    left = sorted(str(p.relative_to(builds)) for p in builds.rglob("*") if p.is_file())
    assert left == ["bridged/notes.txt", "not-chosen/Vagrantfile"]
    assert sorted(p.name for p in builds.iterdir()) == ["bridged", "not-chosen"]
    calls.write_text("")
    assert "changed=0" in role("teardown")
    assert calls.read_text() == ""


def test_plugin_diagnostics_only_with_debug() -> None:
    """The diagnostic dump ran on every install and failed as root (no plugin list registered)."""
    plugins = load("tasks/configure/02_plugins.yml")
    show = next(
        t for t in plugins if t["name"] == "Show the installed and requested plugins"
    )
    assert show["when"] == ["vagrant_debug | bool", 'sudo_user != "root"']


def test_vm_steps_keep_their_includes() -> None:
    create = (ROLE / "tasks/configure/vms/create.yml").read_text(encoding="utf-8")
    assert (
        "include_tasks: directory.yml" in create
        and "include_tasks: files.yml" in create
    )
    vms = load("tasks/configure/vms/main.yml")
    assert [t["ansible.builtin.include_tasks"] for t in vms] == [
        "create.yml",
        "admin_user.yml",
    ]


def test_enterprise_linux_gets_hashicorps_repository_and_teardown_takes_it_away() -> (
    None
):
    """The package is not in the distribution there, so without the repository the role cannot install."""
    on_el = [
        "ansible_facts['os_family'] == 'RedHat'",
        "ansible_facts['distribution'] != 'Fedora'",
    ]
    found = {}
    for state in ("install", "teardown"):
        task = next(
            t
            for t in load(f"tasks/state/{state}.yml")
            if "ansible.builtin.include_role" in t
        )
        assert (
            task["ansible.builtin.include_role"]["name"]
            == "cookscodeinc.utils.repo_add"
        )
        assert task["when"] == on_el
        found[state] = task["vars"]
    assert (
        found["install"]["repo_add_id"]
        == found["teardown"]["repo_add_id"]
        == "hashicorp"
    )
    assert found["teardown"]["repo_add_state"] == "absent"
    names = load("vars/main.yml")
    assert found["install"]["repo_add_redhat_baseurl"] == "{{ vagrant_rpm_repo_url }}"
    assert names["vagrant_rpm_repo_url"].startswith(
        "https://rpm.releases.hashicorp.com/RHEL/$releasever/"
    )
    assert (
        found["install"]["repo_add_redhat_gpgkey"] == "{{ vagrant_rpm_repo_key_url }}"
    )
    assert names["vagrant_rpm_repo_key_url"] == "https://rpm.releases.hashicorp.com/gpg"


def test_every_package_step_goes_through_pkg_manager() -> None:
    steps = {}
    for path in sorted((ROLE / "tasks").rglob("*.yml")):
        for task in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
            assert not {
                "ansible.builtin.apt",
                "ansible.builtin.dnf",
                "ansible.builtin.package",
            } & set(task), path.name
            role = task.get("ansible.builtin.include_role", {}).get("name")
            if role == "cookscodeinc.utils.pkg_manager":
                wanted = task["vars"]
                steps[path.name] = (
                    wanted["pkg_manager_pkgs"],
                    wanted["pkg_manager_state"],
                )
    assert steps == {
        "01_repository.yml": (["gnupg"], "present"),
        "install.yml": ("{{ vagrant_pkg_names }}", "present"),
        "uninstall.yml": ("{{ vagrant_pkg_names }}", "absent"),
    }
