# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The repository step comes before anything that asks apt.

apt reads no sources at all while two entries of one repository name different keys. cookscodeinc.utils.repo_add repairs
such a machine, so a role that asks apt for something before it calls repo_add stops in front of the repair, in every run.

The roles run with real Ansible on made-up machines, all of them in one run, and then once more. Stand-ins: the modules
that ask apt (they answer as apt does while two entries contradict each other), gpg, and the two roles of
cookscodeinc.utils. What the roles do after the installation is left out.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
# Files owned by root are owned by the account running the tests.
AS_ROOT = ROOT / "tests/data/bin/python-as-root"
SERVER = "https://packages.example.com"
FINGERPRINT = "0123456789ABCDEF0123456789ABCDEF01234567"
MODULES = ("package_facts", "package", "apt")
STANDIN = r"""
import json, os, re, sys
from pathlib import Path

root = Path(os.environ["MACHINE_ROOT"])


def module(name):
    args = json.load(open(sys.argv[1]))
    installed = set(json.loads((root / "installed").read_text()))
    keys = set()
    for path in (root / "sources.list.d").iterdir():
        if path.suffix in (".list", ".sources"):
            keys |= set(re.findall(r"(?i)signed-by[=:]\s*([^\s\]]+)", path.read_text()))
    answer = {"changed": False}
    if len(keys) > 1:
        answer = {"failed": True, "msg": "E:Conflicting values set for option Signed-By"}
    elif name == "package_facts":
        answer["ansible_facts"] = {"packages": {package: [{}] for package in installed}}
    elif args.get("name"):
        names = {args["name"]} if isinstance(args["name"], str) else set(args["name"])
        after = installed - names if args["state"] == "absent" else installed | names
        (root / "installed").write_text(json.dumps(sorted(after)))
        answer["changed"] = after != installed
    print(json.dumps(answer))
    sys.exit(1 if answer.get("failed") else 0)
"""
MODULE = "#!/usr/bin/python3\n# WANT_JSON\nimport standin\nstandin.module(%r)\n"
# A machine without the program answers 127, as a shell does.
GPG = f"""#!/bin/sh
grep -q '"gnupg"' "$MACHINE_ROOT/installed" || exit 127
echo "fpr:::::::::{FINGERPRINT}:"
"""
REPO_ADD = """- name: Put the other entry aside
  ansible.builtin.command:
    argv: ["mv", "{{ machine_root }}/sources.list.d/other.list", "{{ machine_root }}/sources.list.d/other.list.save"]
    removes: "{{ machine_root }}/sources.list.d/other.list"
- name: Write the entry
  ansible.builtin.copy:
    dest: "{{ machine_root }}/sources.list.d/{{ repo_add_id }}.sources"
    content: |
      URIs: {{ repo_add_debian_uris }}
      Signed-By: /etc/apt/keyrings/{{ repo_add_id }}.asc
- name: Let apt read its sources
  ansible.legacy.standin_apt:
    update_cache: true
"""
PKG_MANAGER = """- name: Install or remove
  ansible.legacy.standin_package:
    name: "{{ pkg_manager_pkgs }}"
    state: "{{ pkg_manager_state }}"
"""


class Role(NamedTuple):
    package: str
    repository: str
    settings: dict[str, Any]


ROLES = {
    "virtualbox": Role(
        "virtualbox-7.1",
        f"{SERVER}/virtualbox/debian",
        {"virtualbox_download_url": SERVER},
    ),
    "naps": Role("naps2", SERVER, {"naps_download_url": SERVER}),
    "flatpak": Role(
        "flatpak", f"{SERVER}/flatpak/stable/ubuntu", {"flatpak_download_url": SERVER}
    ),
    "claude_desktop": Role(
        "claude-desktop",
        f"{SERVER}/apt/stable",
        {
            "claude_desktop_download_url": SERVER,
            "claude_desktop_key_url": "file://{{ machine_root }}/key.asc",
            "claude_desktop_key_fingerprint": FINGERPRINT,
            "claude_desktop_record_file": "{{ machine_root }}/record.json",
        },
    ),
}


class Start(NamedTuple):
    """A machine before the run."""

    role: str
    entries: tuple[str, ...]
    installed: tuple[str, ...] = ("gnupg",)
    state: str = "present"


BOTH = ("other.list", "own.sources")
MACHINES = {
    **{f"{role}-broken": Start(role, BOTH) for role in ROLES},
    **{f"{role}-sound": Start(role, ("other.list",)) for role in ROLES},
    "virtualbox-remove": Start(
        "virtualbox", ("own.sources",), ("gnupg", "virtualbox-7.1"), "absent"
    ),
    "naps-remove": Start("naps", ("own.sources",), ("gnupg", "naps2"), "absent"),
    "virtualbox-remove-nothing": Start("virtualbox", (), state="absent"),
    "naps-remove-nothing": Start("naps", (), state="absent"),
    "claude_desktop-without-gpg": Start("claude_desktop", (), ()),
    "claude_desktop-broken-without-gpg": Start("claude_desktop", BOTH, ()),
}


class Seen(NamedTuple):
    failed: bool
    changed: int
    said: str
    installed: list[str]
    entries: dict[str, str]


def machine(root: Path, start: Start) -> dict[str, Any]:
    """Make a machine; what Ansible has to know about it."""
    role = ROLES[start.role]
    (root / "sources.list.d").mkdir(parents=True)
    (root / "installed").write_text(json.dumps(sorted(start.installed)))
    (root / "key.asc").write_text("the key\n")
    name = yaml.safe_load(
        (ROOT / f"roles/{start.role}/vars/main.yml").read_text(encoding="utf-8")
    )[f"{start.role}_repo_id"]
    own = re.search(r"default\('([^']+)'\)", name).group(1)
    texts = {
        "other.list": f"deb [signed-by=/etc/apt/keyrings/other.asc] {role.repository} x main\n",
        "own.sources": f"URIs: {role.repository}\nSigned-By: /etc/apt/keyrings/{own}.asc\n",
    }
    for entry in start.entries:
        path = root / "sources.list.d" / entry.replace("own.", f"{own}.")
        path.write_text(texts[entry])
    settings = {f"{start.role}_state": start.state, **role.settings}
    return {"its_role": start.role, "machine_root": str(root), **settings}


def collections(base: Path) -> None:
    """The roles as they are, but for the modules that ask apt and for what comes after the installation."""
    company = base / "coll/ansible_collections/cookscodeinc"
    for role in ROLES:
        copy = company / "pkgs/roles" / role
        shutil.copytree(
            ROOT / "roles" / role, copy, ignore=shutil.ignore_patterns("molecule")
        )
        for path in copy.rglob("*.yml"):
            text = path.read_text(encoding="utf-8")
            for module in MODULES:
                text = text.replace(
                    f"ansible.builtin.{module}:\n",
                    f"ansible.legacy.standin_{module}:\n",
                )
            path.write_text(text, encoding="utf-8")
        for after in ("configure/main.yml", "verify.yml"):
            if (copy / "tasks" / after).exists():
                (copy / "tasks" / after).write_text("[]\n")
    for role, tasks in (("repo_add", REPO_ADD), ("pkg_manager", PKG_MANAGER)):
        (company / "utils/roles" / role / "tasks").mkdir(parents=True)
        (company / "utils/roles" / role / "tasks/main.yml").write_text(tasks)
    for folder in ("library", "bin"):
        (base / folder).mkdir()
    (base / "library/standin.py").write_text(STANDIN)
    for module in MODULES:
        (base / f"library/standin_{module}.py").write_text(MODULE % module)
    (base / "bin/gpg").write_text(GPG)
    (base / "bin/gpg").chmod(0o755)


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> list[dict[str, Seen]]:
    """Every machine before the roles, after one run of them, and after the next one."""
    base = tmp_path_factory.mktemp("before_apt")
    collections(base)
    hosts = {
        name: machine(base / "machines" / name, start)
        for name, start in MACHINES.items()
    }
    system = {
        "os_family": "Debian",
        "distribution": "Ubuntu",
        "distribution_version": "22.04",
        "distribution_major_version": "22",
        "distribution_release": "jammy",
        "architecture": "x86_64",
        "kernel": "6.1.0",
        "user_id": "somebody",
    }
    settings = {f"ansible_{name}": value for name, value in system.items()} | {
        "ansible_become": False,
        "ansible_connection": "local",
        "ansible_python_interpreter": str(AS_ROOT),
    }
    role = {"name": "cookscodeinc.pkgs.{{ its_role }}"}
    play = {
        "hosts": "all",
        "gather_facts": False,
        "environment": {"MACHINE_ROOT": "{{ machine_root }}"},
        "tasks": [
            {"ansible.builtin.set_fact": {**system, "cacheable": True}},
            {"ansible.builtin.include_role": role},
        ],
    }
    (base / "play.yml").write_text(yaml.safe_dump([play]))
    (base / "inventory.yml").write_text(
        yaml.safe_dump({"all": {"hosts": hosts, "vars": settings}})
    )
    programs = Path(sys.executable).parent
    env = {
        **os.environ,
        "PATH": f"{base}/bin:{programs}:{os.environ['PATH']}",
        "PYTHONPATH": str(base / "library"),
        "ANSIBLE_COLLECTIONS_PATH": str(base / "coll"),
        "ANSIBLE_LIBRARY": str(base / "library"),
        "ANSIBLE_FORKS": "2",
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_NOCOWS": "1",
        "ANSIBLE_PIPELINING": "1",
    }

    def seen(name: str, output: str) -> Seen:
        root = base / "machines" / name
        recap = re.search(
            rf"^{name} +: .*changed=(\d+).* failed=(\d+)", output, re.MULTILINE
        )
        said = [line for line in output.splitlines() if f"[{name}]: FAILED" in line]
        return Seen(
            bool(recap and recap[2] != "0"),
            int(recap[1]) if recap else 0,
            " ".join(said),
            json.loads((root / "installed").read_text()),
            {
                path.name: path.read_text()
                for path in (root / "sources.list.d").iterdir()
            },
        )

    states = [{name: seen(name, "") for name in MACHINES}]
    ansible = programs / "ansible-playbook"
    command = [str(ansible if ansible.exists() else "ansible-playbook")]
    command += ["-i", str(base / "inventory.yml"), str(base / "play.yml")]
    for _ in range(2):
        done = subprocess.run(
            command, env=env, capture_output=True, text=True, check=False
        )
        assert "PLAY RECAP" in done.stdout, done.stdout + done.stderr
        states.append({name: seen(name, done.stdout) for name in MACHINES})
    return states


@pytest.mark.parametrize("start", ["broken", "sound"])
@pytest.mark.parametrize("role", ROLES)
def test_the_role_comes_through_whether_apt_reads_its_sources_or_not(
    runs: list[dict[str, Seen]], role: str, start: str
) -> None:
    """The first run repairs the machine and installs the package; the second one changes nothing."""
    before, first, second = (state[f"{role}-{start}"] for state in runs)
    assert not first.failed, first.said
    assert ROLES[role].package not in before.installed
    assert ROLES[role].package in first.installed
    assert first.entries["other.list.save"] == before.entries["other.list"]
    assert "other.list" not in first.entries and len(first.entries) == 2
    assert not second.failed and second.changed == 0, second.said
    assert second.entries == first.entries


@pytest.mark.parametrize("role", ["virtualbox", "naps"])
def test_removing_still_looks_whether_the_package_is_installed(
    runs: list[dict[str, Seen]], role: str
) -> None:
    _, first, second = (state[f"{role}-remove"] for state in runs)
    assert not first.failed and first.installed == ["gnupg"], first.said
    assert not second.failed and second.changed == 0, second.said
    _, nothing, _ = (state[f"{role}-remove-nothing"] for state in runs)
    assert not nothing.failed and nothing.changed == 0, nothing.said


def test_gnupg_is_installed_where_it_is_missing(runs: list[dict[str, Seen]]) -> None:
    """claude_desktop reads the key's fingerprint before repo_add may trust the key."""
    _, first, second = (state["claude_desktop-without-gpg"] for state in runs)
    assert not first.failed, first.said
    assert first.installed == ["claude-desktop", "gnupg"]
    assert not second.failed and second.changed == 0, second.said


def test_without_gnupg_a_broken_machine_is_left_as_it_is(
    runs: list[dict[str, Seen]],
) -> None:
    """The one case left: no key can be checked, and apt cannot install what checks it."""
    before, first, second = (
        state["claude_desktop-broken-without-gpg"] for state in runs
    )
    for run in (first, second):
        assert run.failed and "Conflicting values set for option" in run.said
        assert run.entries == before.entries and run.installed == []
