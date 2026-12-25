# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""naps and jellyfin: teardown takes the vendor's repository away, and nobody's data unless it is asked to.

The roles run with real Ansible, each machine in a folder of its own. Stand-ins: the two roles of cookscodeinc.utils,
which write down what they are asked, and the look at the machine's services."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ASKED = """- name: Write down what is asked
  ansible.builtin.lineinfile:
    path: "{{ machine_root }}/asked"
    line: "%s"
    create: true
    mode: "0644"
"""
STAND_INS = {
    "repo_add": "repository {{ repo_add_id }} {{ repo_add_state }}",
    "pkg_manager": "packages {{ pkg_manager_pkgs | join(' ') }} {{ pkg_manager_state }}",
}
FILM = "var/lib/jellyfin/media/movies/film.mkv"
DATA = [
    "etc/default/jellyfin",
    "etc/jellyfin/system.xml",
    "var/cache/jellyfin/image",
    FILM,
    "var/lib/jellyfin/plugins/one.dll",
    "var/log/jellyfin/log",
]
REMOVE = {"jellyfin_teardown_remove_data": True}
MACHINES: dict[str, tuple[str, dict[str, Any]]] = {
    "naps-absent": ("naps", {"naps_state": "absent"}),
    "naps-teardown": ("naps", {"naps_state": "teardown"}),
    "jellyfin-absent": ("jellyfin", {"jellyfin_state": "absent", **REMOVE}),
    "jellyfin-teardown": ("jellyfin", {"jellyfin_state": "teardown"}),
    "jellyfin-with-data": ("jellyfin", {"jellyfin_state": "teardown", **REMOVE}),
}


@pytest.fixture(scope="module")
def after(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Each machine's folder after one run."""
    base = tmp_path_factory.mktemp("teardown")
    company = base / "coll/ansible_collections/cookscodeinc"
    for role in ("naps", "jellyfin"):
        copy = company / "pkgs/roles" / role
        shutil.copytree(
            ROOT / "roles" / role, copy, ignore=shutil.ignore_patterns("molecule")
        )
        for path in copy.rglob("*.yml"):
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"(['\"])/(etc|var)/", r"\1{{ machine_root }}/\2/", text)
            text = text.replace(
                "ansible.builtin.service_facts:\n",
                "ansible.builtin.set_fact:\n    cacheable: true\n    services: {}\n",
            )
            text = text.replace(
                "ansible.builtin.package_facts:\n    manager: auto\n",
                "ansible.builtin.set_fact:\n    cacheable: true\n    packages: {naps2: []}\n",
            )
            path.write_text(text, encoding="utf-8")
    for role, line in STAND_INS.items():
        (company / "utils/roles" / role / "tasks").mkdir(parents=True)
        (company / "utils/roles" / role / "tasks/main.yml").write_text(ASKED % line)
    hosts = {}
    for name, (role, settings) in MACHINES.items():
        root = base / name
        for file in DATA:
            (root / file).parent.mkdir(parents=True, exist_ok=True)
            (root / file).write_text("x")
        hosts[name] = {"machine_root": str(root), "its_role": role, **settings}
    facts = {
        "os_family": "Debian",
        "distribution": "Debian",
        "distribution_release": "bookworm",
        "user_id": "somebody",
    }
    settings = {f"ansible_{name}": value for name, value in facts.items()} | {
        "ansible_become": False,
        "ansible_connection": "local",
        "ansible_python_interpreter": sys.executable,
    }
    role = {"name": "cookscodeinc.pkgs.{{ its_role }}"}
    play = {
        "hosts": "all",
        "gather_facts": False,
        "tasks": [
            {"ansible.builtin.set_fact": {**facts, "cacheable": True}},
            {"ansible.builtin.include_role": role},
        ],
    }
    (base / "play.yml").write_text(yaml.safe_dump([play]))
    (base / "inventory.yml").write_text(
        yaml.safe_dump({"all": {"hosts": hosts, "vars": settings}})
    )
    done = subprocess.run(
        [
            str(Path(sys.executable).parent / "ansible-playbook"),
            *("-i", str(base / "inventory.yml"), str(base / "play.yml")),
        ],
        env={
            **os.environ,
            "ANSIBLE_COLLECTIONS_PATH": str(base / "coll"),
            "ANSIBLE_FORKS": "2",
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_NOCOWS": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return {name: base / name for name in MACHINES}


def files(root: Path) -> list[str]:
    found = (path for path in root.rglob("*") if path.is_file())
    return sorted(str(path.relative_to(root)) for path in found if path.name != "asked")


@pytest.mark.parametrize(
    ("role", "packages", "repository"),
    [("naps", "naps2", "naps2"), ("jellyfin", "jellyfin", "jellyfin")],
)
def test_teardown_takes_the_repository_away_and_absent_leaves_it(
    after: dict[str, Path], role: str, packages: str, repository: str
) -> None:
    asked = [
        (after[f"{role}-{state}"] / "asked").read_text().splitlines()
        for state in ("absent", "teardown")
    ]
    gone = f"packages {packages} absent"
    assert asked == [[gone], [gone, f"repository {repository} absent"]]


def test_jellyfins_data_goes_only_with_a_teardown_that_is_asked_to(
    after: dict[str, Path],
) -> None:
    assert files(after["jellyfin-teardown"]) == sorted(DATA)
    assert files(after["jellyfin-absent"]) == sorted(DATA)
    assert files(after["jellyfin-with-data"]) == []
