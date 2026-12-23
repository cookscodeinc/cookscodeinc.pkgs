# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The nginx role run with real Ansible in a scratch folder that stands for /etc/nginx.

Every file and link is really written and removed. Stand-ins: the shared package role, the service and package_facts
modules and the `nginx` program (they record what was asked of them); files are not given to root.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/nginx"
MARKER = "# Managed by cookscodeinc.pkgs.nginx"
STANDIN = """#!/usr/bin/python3
# WANT_JSON
import json, os, sys
from pathlib import Path
name = %r
args = {k: v for k, v in json.load(open(sys.argv[1])).items() if not k.startswith("_ansible")}
etc, package = Path(os.environ["ETC"]), Path(os.environ["ETC"] + ".installed")
answer = {"changed": False}
if name == "package_facts":
    answer["ansible_facts"] = {"packages": {"nginx": [{}]} if package.exists() else {}}
else:
    with open(os.environ["RECORD"], "a") as record:
        record.write(json.dumps([name, args]) + "\\n")
if name == "packages":
    answer["changed"] = package.exists() != (args["state"] == "present")
    if args["state"] == "present" and not package.exists():
        for folder in ("sites-available", "sites-enabled"):
            (etc / folder).mkdir(parents=True, exist_ok=True)
        (etc / "sites-available/default").write_text("the package's example site")
        (etc / "sites-enabled/default").symlink_to(etc / "sites-available/default")
        package.touch()
    elif args["state"] == "absent" and package.exists():
        package.unlink()
print(json.dumps(answer))
"""
NGINX = """#!/bin/sh
echo "[\\"nginx\\", \\"$*\\"]" >> "$RECORD"
if [ -e "$ETC.refuse" ]; then echo "nginx: [emerg] unknown directive" >&2; exit 1; fi
"""
SITES = [
    {"name": "files", "server_name": "_", "root": "/srv/files"},
    {"name": "panel", "server_name": "panel", "proxy_pass": "https://127.0.0.1:9090", "is_websocket": True},
]


class Host:
    def __init__(self, tmp: Path) -> None:
        self.tmp, self.etc, self.record = tmp, tmp / "nginx", tmp / "record"
        company = tmp / "coll/ansible_collections/cookscodeinc"
        role = company / "pkgs/roles/nginx"
        shutil.copytree(ROLE, role, ignore=shutil.ignore_patterns("molecule"))
        for path in [p for p in role.rglob("*") if p.suffix in (".yml", ".j2")]:
            text = path.read_text(encoding="utf-8").replace("/etc/nginx", str(self.etc))
            for module in ("service", "package_facts"):
                text = text.replace(f"ansible.builtin.{module}:\n", f"ansible.legacy.standin_{module}:\n")
            path.write_text(re.sub(r'^ +(owner|group): "root"\n', "", text, flags=re.M), encoding="utf-8")
        packages = company / "utils/roles/pkg_manager/tasks/main.yml"
        packages.parent.mkdir(parents=True)
        asked = {
            "names": "{{ pkg_manager_pkgs }}",
            "state": "{{ pkg_manager_state }}",
            "level": "{{ pkg_manager_remove_level | default('standard') }}",
        }
        packages.write_text(yaml.safe_dump([{"name": "Packages", "ansible.legacy.standin_packages": asked}]))
        for folder in ("bin", "library"):
            (tmp / folder).mkdir()
        for name in ("service", "package_facts", "packages"):
            (tmp / f"library/standin_{name}.py").write_text(STANDIN % name)
        (tmp / "bin/nginx").write_text(NGINX)
        (tmp / "bin/nginx").chmod(0o755)

    def run(self, state: str, sites: list[dict[str, Any]] | None = None, *, fails: bool = False) -> list[Any]:
        """Run the role; returns what the stand-ins were asked, in order."""
        self.record.write_text("")
        values = {
            "ansible_become": False,
            "ansible_python_interpreter": sys.executable,
            "nginx_state": state,
            "nginx_sites": sites or [],
        }
        tasks = [{"ansible.builtin.include_role": {"name": "cookscodeinc.pkgs.nginx"}}]
        play = [{"hosts": "localhost", "gather_facts": True, "gather_subset": ["!all"], "vars": values, "tasks": tasks}]
        (self.tmp / "play.yml").write_text(yaml.safe_dump(play))
        env = {
            **os.environ,
            "PATH": f"{self.tmp}/bin:{os.environ['PATH']}",
            "ANSIBLE_COLLECTIONS_PATH": str(self.tmp / "coll"),
            "ANSIBLE_LIBRARY": str(self.tmp / "library"),
            "ANSIBLE_LOCALHOST_WARNING": "False",
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_NOCOWS": "1",
            "ETC": str(self.etc),
            "RECORD": str(self.record),
        }
        playbook = str(Path(sys.executable).parent / "ansible-playbook")
        command = [playbook, "-i", "localhost,", "-c", "local", str(self.tmp / "play.yml")]
        result = subprocess.run(command, capture_output=True, text=True, check=False, env=env)
        self.output = result.stdout + result.stderr
        assert (result.returncode != 0) is fails, self.output
        self.changed = int(re.search(r"changed=(\d+)", result.stdout).group(1))
        return [json.loads(line) for line in self.record.read_text().splitlines()]

    def files(self) -> set[str]:
        return {str(p.relative_to(self.etc)) for p in self.etc.rglob("*") if not p.is_dir()}


INSTALL = ["packages", {"names": ["nginx"], "state": "present", "level": "standard"}]
CHECK = ["nginx", "-t"]
START = ["service", {"name": "nginx", "state": "started", "enabled": True}]
STOP = ["service", {"name": "nginx", "state": "stopped", "enabled": False}]
RELOAD = ["service", {"name": "nginx", "state": "reloaded"}]
FILES = {"sites-available/files.conf", "sites-enabled/files.conf"}
PANEL = {"sites-available/panel.conf", "sites-enabled/panel.conf"}
FOREIGN = "sites-available/foreign.conf"


@pytest.fixture
def host(tmp_path: Path) -> Host:
    """A host where the role put two sites, beside a site file somebody else wrote."""
    host = Host(tmp_path)
    (host.etc / "sites-available").mkdir(parents=True)
    (host.etc / FOREIGN).write_text("server { listen 81; }\n")
    assert host.run("present", SITES) == [INSTALL, CHECK, START, RELOAD]
    return host


def test_present_writes_the_sites_and_a_repeat_changes_nothing(host: Host) -> None:
    assert host.files() == {"nginx.conf", "sites-available/default", FOREIGN, *FILES, *PANEL}
    for name in ("nginx.conf", "sites-enabled/files.conf", "sites-enabled/panel.conf"):
        assert (host.etc / name).read_text().startswith(MARKER + "\n")
    assert "server_name panel.example.com;" in (host.etc / "sites-enabled/panel.conf").read_text()
    assert host.run("present", SITES) == [INSTALL, CHECK, START]
    assert host.changed == 0


def test_a_site_taken_off_the_list_goes_and_a_foreign_file_stays(host: Host) -> None:
    assert host.run("present", SITES[:1]) == [INSTALL, CHECK, START, RELOAD]
    assert host.files() == {"nginx.conf", "sites-available/default", FOREIGN, *FILES}
    assert host.run("present", SITES[:1])[-1] == START
    assert host.changed == 0


def test_a_refused_configuration_is_never_loaded(host: Host) -> None:
    Path(f"{host.etc}.refuse").touch()
    assert host.run("present", SITES[:1], fails=True) == [INSTALL, CHECK]
    assert "nginx refused this configuration" in host.output


def test_nginx_reloads_once_the_refused_configuration_is_put_right(host: Host) -> None:
    """The refused run already wrote the site, so the next run changes no file. It must reload nginx all the same,
    once, or nginx goes on with the older configuration."""
    Path(f"{host.etc}.refuse").touch()
    host.run("present", SITES[:1], fails=True)
    host.run("present", SITES[:1], fails=True)
    Path(f"{host.etc}.refuse").unlink()
    assert host.run("present", SITES[:1]) == [INSTALL, CHECK, START, RELOAD]
    assert host.run("present", SITES[:1]) == [INSTALL, CHECK, START]
    assert host.changed == 0


def test_teardown_forgets_a_refused_configuration(host: Host) -> None:
    Path(f"{host.etc}.refuse").touch()
    host.run("present", SITES, fails=True)
    host.run("teardown")
    assert host.files() == {"nginx.conf", "sites-available/default", FOREIGN}


def test_absent_keeps_the_configuration(host: Host) -> None:
    before = host.files()
    gone = ["packages", {"names": ["nginx"], "state": "absent", "level": "standard"}]
    assert host.run("absent") == [STOP, gone]
    assert host.files() == before
    assert host.run("absent") == []
    assert host.changed == 0


def test_teardown_removes_what_the_role_wrote(host: Host) -> None:
    purge = ["packages", {"names": ["nginx"], "state": "absent", "level": "purge"}]
    assert host.run("teardown") == [STOP, purge]
    assert not host.files() & (FILES | PANEL)
    assert FOREIGN in host.files()
    host.run("teardown")
    assert host.changed == 0
