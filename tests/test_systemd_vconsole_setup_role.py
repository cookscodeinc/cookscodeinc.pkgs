# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run roles/systemd_vconsole_setup against a temporary configuration file on localhost.

The package task is replaced by a fact and the configuration path points into a temporary folder, so the
lifecycle (present, absent, teardown) runs without root and without changing the host.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
MARKER = "# Created by the Ansible role systemd_vconsole_setup; removed with it."
BLOCK = "# BEGIN COOKSCODEINC VCONSOLE\nKEYMAP=us\n# END COOKSCODEINC VCONSOLE\n"


@pytest.fixture(name="fixture")
def fixture_role(tmp_path: Path) -> dict[str, Path]:
    cli = shutil.which("ansible-playbook")
    if cli is None:
        pytest.skip("Ansible CLI not installed")
    role = tmp_path / "roles/systemd_vconsole_setup"
    shutil.copytree(ROOT / "roles/systemd_vconsole_setup", role)
    install = role / "tasks/state/install.yml"
    tasks = yaml.safe_load(install.read_text())
    package = tasks[0].pop("ansible.builtin.package")
    tasks[0]["ansible.builtin.set_fact"] = {"fixture_packages": package["name"]}
    tasks[0].pop("become")
    install.write_text(yaml.safe_dump(tasks))
    conf = tmp_path / "etc/vconsole.conf"
    conf.parent.mkdir()
    variables = role / "vars/main.yml"
    data = yaml.safe_load(variables.read_text())
    data["systemd_vconsole_setup_file"]["conf"] = str(conf)
    variables.write_text(yaml.safe_dump(data))
    return {"cli": Path(cli), "root": tmp_path, "conf": conf}


def run(fixture: dict[str, Path], state: str) -> dict[str, int]:
    """Apply the role with one state; return the play recap counters for localhost."""
    play = fixture["root"] / "play.yml"
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "roles": [
                        {
                            "role": "systemd_vconsole_setup",
                            "vars": {
                                "systemd_vconsole_setup_state": state,
                                "systemd_vconsole_setup_manage_config": True,
                                "systemd_vconsole_setup_keymap": "us",
                            },
                        }
                    ],
                }
            ]
        )
    )
    env = {
        "ANSIBLE_ROLES_PATH": str(fixture["root"] / "roles"),
        "ANSIBLE_STDOUT_CALLBACK": "json",
        "ANSIBLE_LOCALHOST_WARNING": "False",
        "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False",
        "PATH": str(fixture["cli"].parent) + ":/usr/bin:/bin",
        "HOME": str(fixture["root"]),
    }
    result = subprocess.run(
        [
            str(fixture["cli"]),
            "-i",
            "localhost,",
            "-e",
            '{"ansible_become": false}',
            str(play),
        ],
        cwd=fixture["root"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    stats: dict[str, int] = json.loads(result.stdout)["stats"]["localhost"]
    return stats


@pytest.mark.parametrize("state", ["absent", "teardown"])
def test_removal_succeeds_without_the_file(
    fixture: dict[str, Path], state: str
) -> None:
    stats = run(fixture, state)
    assert stats["changed"] == 0
    assert not fixture["conf"].exists()


def test_created_file_is_marked_repeatable_and_removed_by_teardown(
    fixture: dict[str, Path],
) -> None:
    conf = fixture["conf"]
    assert run(fixture, "present")["changed"] > 0
    assert conf.read_text() == MARKER + "\n" + BLOCK
    assert run(fixture, "present")["changed"] == 0
    assert run(fixture, "absent")["changed"] > 0
    assert conf.read_text() == MARKER + "\n"
    assert run(fixture, "absent")["changed"] == 0
    run(fixture, "present")
    assert run(fixture, "teardown")["changed"] > 0
    assert not conf.exists()
    assert run(fixture, "teardown")["changed"] == 0


def test_existing_file_is_kept(fixture: dict[str, Path]) -> None:
    conf = fixture["conf"]
    conf.write_text("FONT=Lat2-Terminus16\n")
    run(fixture, "present")
    assert conf.read_text() == "FONT=Lat2-Terminus16\n" + BLOCK
    run(fixture, "teardown")
    assert conf.read_text() == "FONT=Lat2-Terminus16\n"


def test_created_file_with_other_content_is_kept(fixture: dict[str, Path]) -> None:
    conf = fixture["conf"]
    run(fixture, "present")
    conf.write_text(conf.read_text() + "FONT=Lat2-Terminus16\n")
    run(fixture, "teardown")
    assert conf.read_text() == MARKER + "\nFONT=Lat2-Terminus16\n"
