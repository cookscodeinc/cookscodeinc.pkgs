# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""ssh: the installed server itself says that every account of ssh_deny_users is refused. Run by Ansible.

A stand-in for sshd answers `sshd -T` as the real one does: one line for each setting, one denyusers line per name.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SSHD = """#!/bin/sh
echo "$@" >> "{folder}/asked"
printf 'port 22\\n{lines}usepam yes\\n'
"""


def run(
    place: Path, denied_by_the_server: list[str], asked_for: list[str]
) -> subprocess.CompletedProcess[str]:
    role = place / "roles/ssh"
    shutil.copytree(ROOT / "roles/ssh", role)
    steps = role / "tasks/configure/02_verify.yml"
    text = steps.read_text(encoding="utf-8")
    assert text.count('"/usr/sbin/sshd"') == 1
    text = text.replace('"/usr/sbin/sshd"', f'"{place}/sshd"')
    steps.write_text(text.replace("become: true", "become: false"), encoding="utf-8")
    lines = "".join(f"denyusers {name}\\n" for name in denied_by_the_server)
    (place / "sshd").write_text(
        SSHD.format(folder=place, lines=lines), encoding="utf-8"
    )
    (place / "sshd").chmod(0o755)
    play = [
        {
            "hosts": "localhost",
            "connection": "local",
            "gather_facts": False,
            "vars": {"ssh_deny_users": asked_for},
            "tasks": [
                {
                    "ansible.builtin.include_role": {
                        "name": "ssh",
                        "tasks_from": "configure/02_verify.yml",
                    }
                }
            ],
        }
    ]
    (place / "play.yml").write_text(json.dumps(play), encoding="utf-8")
    return subprocess.run(
        [
            str(Path(sys.executable).parent / "ansible-playbook"),
            "-i",
            "localhost,",
            str(place / "play.yml"),
        ],
        env={
            **os.environ,
            "ANSIBLE_ROLES_PATH": str(place / "roles"),
            "ANSIBLE_LOCAL_TEMP": str(place / "local"),
            "ANSIBLE_REMOTE_TEMP": str(place / "remote"),
            "ANSIBLE_NOCOLOR": "1",
        },
        cwd=place,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )


def test_every_name_is_asked_and_refused(tmp_path: Path) -> None:
    done = run(tmp_path, ["robot", "backup"], ["robot", "backup"])
    assert done.returncode == 0 and "changed=0" in done.stdout, done.stdout
    asked = (tmp_path / "asked").read_text(encoding="utf-8").splitlines()
    assert [line.split("user=")[1].split(",")[0] for line in asked] == [
        "robot",
        "backup",
    ]
    assert all(line.startswith("-T -f /etc/ssh/sshd_config -C ") for line in asked)


@pytest.mark.parametrize("server", [[], ["robot"], ["robot", "backup2"]])
def test_a_name_the_server_does_not_refuse_stops_the_run(
    tmp_path: Path, server: list[str]
) -> None:
    done = run(tmp_path, server, ["robot", "backup"])
    assert done.returncode != 0
    assert "does not refuse backup" in done.stdout


def test_the_proof_comes_after_the_service_and_only_with_names() -> None:
    steps = yaml.safe_load(
        (ROOT / "roles/ssh/tasks/configure/main.yml").read_text(encoding="utf-8")
    )
    assert [step["ansible.builtin.include_tasks"] for step in steps] == [
        "01_seed.yml",
        "02_verify.yml",
    ]
    assert "ssh_deny_users | length > 0" in steps[1]["when"]
    assert "not ansible_check_mode" in steps[1]["when"]
