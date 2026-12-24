# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""docker_ce on a machine that already has another Docker, or Docker's repository, or both.

The role runs with real Ansible in a scratch folder that stands for the machine's root: its own tasks and filter run, and
every file is really written. Stand-ins: the package modules, apt-get and dpkg-query, which keep a list of installed
packages and read the sources as apt does (two entries of one repository with different keys, and nothing that uses apt
works), cookscodeinc.utils.repo_add, which writes the same file and refreshes the same way, and the steps after the
installation.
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

ROOT = Path(__file__).resolve().parents[1]
MODULE = """#!/usr/bin/python3
# WANT_JSON
import json, os, re, sys
from pathlib import Path
name, root, state = %r, Path(os.environ["ROOT"]), Path(os.environ["STATE"])
args = {k: v for k, v in json.load(open(sys.argv[1])).items() if not k.startswith("_ansible")}
installed = set(json.loads((state / "installed").read_text()))
keys = set()
files = [path for path in (root / "etc/apt/sources.list.d").iterdir() if path.suffix in (".list", ".sources")]
for path in [root / "etc/apt/sources.list", *sorted(files)]:
    text = "\\n".join(line for line in path.read_text().splitlines() if not line.startswith("#"))
    for entry in text.split("\\n\\n") if path.suffix == ".sources" else text.splitlines():
        if "download.docker.com" in entry and "Enabled: no" not in entry:
            keys.add(re.search(r"(?i)signed-by[=:]\\s*([^\\s\\]]+)", entry).group(1))
answer, broken = {"changed": False}, None
if len(keys) > 1:
    broken = "E:Conflicting values set for option Signed-By, E:The list of sources could not be read."
elif name == "apt" and (state / "unreachable").exists():
    broken = "Failed to update apt cache"
if not broken and name == "package_facts":
    answer["ansible_facts"] = {"packages": {package: [{}] for package in installed}}
elif not broken and name == "apt":
    (state / "refreshed").touch()
elif not broken and name == "package" and "docker-ce" in args["name"] and not (state / "refreshed").exists():
    broken = "No package matching 'docker-ce' is available"
elif not broken and name == "package":
    wanted = set(args["name"])
    after = installed - wanted if args["state"] == "absent" else installed | wanted
    answer["changed"] = after != installed
    (state / "installed").write_text(json.dumps(sorted(after)))
print(json.dumps({"failed": True, "msg": broken} if broken else answer))
sys.exit(1 if broken else 0)
"""
DPKG_QUERY = """#!%s
import json, os, sys
installed = json.load(open(os.environ["STATE"] + "/installed"))
names = sys.argv[3:]
if sys.argv[1:3] != ["--show", "--showformat=${db:Status-Status}:${Package} "]:
    sys.exit(2)
print("config-files:docker-buildx", *("installed:" + name for name in names if name in installed), end=" ")
sys.exit(0 if set(names) <= set(installed) else 1)
"""
APT_GET = """#!%s
import json, os, sys
from pathlib import Path
state, names = Path(os.environ["STATE"]), [name for name in sys.argv[2:] if not name.startswith("--")]
installed = set(json.loads((state / "installed").read_text()))
(state / "exchange").write_text(json.dumps(names))
if sys.argv[1] != "install" or (state / "download-fails").exists():
    sys.exit("E: Failed to fetch the packages")
gone = {name[:-1] for name in names if name.endswith("-")}
(state / "installed").write_text(json.dumps(sorted(installed - gone | {n for n in names if not n.endswith("-")})))
"""
SYSTEMCTL = """#!%s
import os, sys
from pathlib import Path
engine = Path(os.environ["STATE"]) / "engine"
if sys.argv[1] == "is-active":
    print(engine.read_text(), end="")
    sys.exit(0 if engine.read_text() == "active" else 3)
with open(engine.with_name("steps"), "a") as steps:
    steps.write(" ".join(sys.argv[1:]) + "\\n")
engine.write_text("active")
"""
REPO_ADD = """- name: Write the entry
  ansible.builtin.copy:
    dest: "{{ repo_directory }}/{{ repo_add_id }}.sources"
    content: |
      Types: deb
      URIs: {{ repo_add_debian_uris }}
      Suites: {{ repo_add_debian_suites }}
      Components: {{ repo_add_debian_components }}
      Signed-By: /etc/apt/keyrings/docker-ce.asc
      Enabled: yes
  notify: Refresh
- name: Refresh now
  ansible.builtin.meta: flush_handlers
"""
URI = "https://download.docker.com/linux/debian"
ONE_LINE = f"deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] {URI} bookworm stable\n"
DEB822 = f"Types: deb\nURIs: {URI}/\nSuites: bookworm\nComponents: stable\nSigned-By: /etc/apt/keyrings/docker.asc\n"
OTHER = "deb https://packages.example.com/debian bookworm main\n"
OWN = "docker-ce.sources"
DOCUMENTATION = ["docker-doc"]
ENGINE = ["docker-compose", "docker-doc", "docker.io"]
REPLACE = {"docker_ce_replace_other_docker": True}


class Machine:
    def __init__(self, tmp: Path) -> None:
        self.tmp, self.root, self.state = tmp, tmp / "root", tmp / "state"
        self.main = self.root / "etc/apt/sources.list"
        self.directory = self.root / "etc/apt/sources.list.d"
        for folder in (self.directory, self.root / "etc/apt/keyrings", self.state, tmp / "library", tmp / "bin"):
            folder.mkdir(parents=True)
        self.main.write_text("deb https://deb.example.com/debian bookworm main\n")
        (self.root / "etc/apt/keyrings/docker.asc").write_text("the key of the other entry\n")
        self.install(*DOCUMENTATION)
        (self.state / "engine").write_text("active")
        company = tmp / "coll/ansible_collections/cookscodeinc"
        role = company / "pkgs/roles/docker_ce"
        shutil.copytree(ROOT / "roles/docker_ce", role, ignore=shutil.ignore_patterns("molecule"))
        shutil.copytree(ROOT / "plugins", company / "pkgs/plugins")
        for path in role.rglob("*.yml"):
            text = path.read_text(encoding="utf-8").replace('"/etc/apt/', f'"{self.root}/etc/apt/')
            text = text.replace("'/etc/apt/", f"'{self.root}/etc/apt/")
            for module in ("package_facts", "package", "apt"):
                text = text.replace(f"ansible.builtin.{module}:\n", f"ansible.legacy.standin_{module}:\n")
            path.write_text(text, encoding="utf-8")
        for later in ("tasks/configure/main.yml", "tasks/configure/04_cleanup.yml"):
            (role / later).write_text("[]\n")
        repo_add, manager = company / "utils/roles/repo_add", company / "utils/roles/pkg_manager"
        for folder in (repo_add / "tasks", repo_add / "handlers", manager / "tasks"):
            folder.mkdir(parents=True)
        (repo_add / "tasks/main.yml").write_text(REPO_ADD)
        refresh = {"name": "Refresh", "ansible.legacy.standin_apt": {"update_cache": True}}
        (repo_add / "handlers/main.yml").write_text(yaml.safe_dump([refresh]))
        packages = {"name": "{{ pkg_manager_pkgs }}", "state": "{{ pkg_manager_state }}"}
        install = {"name": "Install", "ansible.legacy.standin_package": packages}
        (manager / "tasks/main.yml").write_text(yaml.safe_dump([install]))
        for module in ("package_facts", "package", "apt"):
            (tmp / f"library/standin_{module}.py").write_text(MODULE % module)
        for name, program in (("dpkg-query", DPKG_QUERY), ("apt-get", APT_GET), ("systemctl", SYSTEMCTL)):
            (tmp / "bin" / name).write_text(program.replace("%s", sys.executable, 1))
            (tmp / "bin" / name).chmod(0o755)

    def install(self, *names: str) -> None:
        (self.state / "installed").write_text(json.dumps(sorted(names)))

    def installed(self) -> list[str]:
        return json.loads((self.state / "installed").read_text())

    def files(self) -> dict[str, str]:
        return {path.name: path.read_text() for path in sorted(self.root.rglob("*")) if path.is_file()}

    def sources(self) -> list[str]:
        return sorted(path.name for path in self.directory.iterdir())

    def play(self, *, release: str = "12", **settings: Any) -> tuple[bool, int, str]:
        """Run the role: did it come through, how many steps changed something, what it said."""
        system = {
            "os_family": "Debian",
            "distribution": "Debian",
            "distribution_major_version": release,
            "distribution_release": "bookworm",
        }
        values: dict[str, Any] = {"ansible_become": False, "repo_directory": str(self.directory), "docker_ce_users": []}
        values |= settings
        values |= {f"ansible_{name}": value for name, value in system.items()}
        tasks = [
            {"ansible.builtin.set_fact": {**system, "cacheable": True}},
            {"ansible.builtin.include_role": {"name": "cookscodeinc.pkgs.docker_ce"}},
        ]
        play = [{"hosts": "all", "gather_facts": False, "vars": values, "tasks": tasks}]
        (self.tmp / "play.yml").write_text(yaml.safe_dump(play))
        env = {
            **os.environ,
            "PATH": f"{self.tmp}/bin:{os.environ['PATH']}",
            "ANSIBLE_COLLECTIONS_PATH": str(self.tmp / "coll"),
            "ANSIBLE_LIBRARY": str(self.tmp / "library"),
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_NOCOWS": "1",
            "ROOT": str(self.root),
            "STATE": str(self.state),
        }
        command = [str(Path(sys.executable).parent / "ansible-playbook"), "-i", "host.example.com,", "-c", "local"]
        command += ["-e", f"ansible_python_interpreter={sys.executable}", str(self.tmp / "play.yml")]
        result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
        said = " ".join((result.stdout + result.stderr).split())
        return result.returncode == 0, int(re.search(r"changed=(\d+)", said).group(1)), said

    def comes_through(self, **settings: Any) -> None:
        """Docker CE is there, the role's entry is the only one, and a repeat changes nothing."""
        done, _, said = self.play(**settings)
        assert done, said
        assert {"containerd.io", "docker-ce", "docker-ce-cli"} <= set(self.installed())
        assert [name for name, text in self.files().items() if URI in text] == [OWN]
        assert (self.root / "etc/apt/keyrings/docker.asc").exists()
        before = self.files()
        assert self.play(**settings)[:2] == (True, 0) and self.files() == before


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


@pytest.mark.parametrize("installed", [[], DOCUMENTATION], ids=["no Docker", "only its documentation"])
def test_a_machine_without_docker(machine: Machine, installed: list[str]) -> None:
    machine.install(*installed)
    (machine.directory / "other.list").write_text(OTHER)
    machine.comes_through()
    assert set(installed) <= set(machine.installed())
    assert machine.sources() == [OWN, "other.list"] and (machine.directory / "other.list").read_text() == OTHER


@pytest.mark.parametrize("both", [False, True], ids=["before the first run", "after a run that failed"])
@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("docker.list", ONE_LINE),
        ("docker.list", f"# Docker\n{ONE_LINE}# {ONE_LINE}deb-src {URI} bookworm stable\n"),
        ("docker.sources", DEB822),
        ("docker.sources", f"# Docker\n{DEB822}\n\n{DEB822.replace('bookworm', 'bullseye')}"),
        ("docker-ce.list", ONE_LINE),
    ],
    ids=["one line", "comments and sources", "deb822", "two deb822 entries", "the role's name, the old ending"],
)
def test_an_entry_of_its_own_file_is_taken_over(machine: Machine, name: str, text: str, both: bool) -> None:
    (machine.directory / name).write_text(text)
    (machine.directory / "other.list").write_text(OTHER)
    if both:
        entry = DEB822.replace("docker.asc", "docker-ce.asc").replace("debian/", "debian")
        (machine.directory / OWN).write_text(entry)
    machine.comes_through()
    assert machine.sources() == [OWN, "other.list"]


@pytest.mark.parametrize("both", [False, True], ids=["before the first run", "after a run that failed"])
@pytest.mark.parametrize(
    ("name", "text", "line"),
    [
        ("sources.list.d/all.list", f"{OTHER}\n{ONE_LINE}", 3),
        ("sources.list.d/all.sources", f"Types: deb\nURIs: https://packages.example.com/\nSuites: x\n\n{DEB822}", 6),
        ("sources.list.d/all.sources", DEB822.replace("/\n", "\n https://packages.example.com/\n", 1), 2),
        ("sources.list.d/all.sources", f"{DEB822}\nURIs: https://packages.example.com/\nEnabled: no\n", 2),
        ("sources.list", ONE_LINE, 1),
    ],
    ids=["one line", "deb822", "two addresses in one entry", "beside one that is off", "the main file"],
)
def test_an_entry_beside_others_stops_the_run(machine: Machine, name: str, text: str, line: int, both: bool) -> None:
    (machine.root / "etc/apt" / name).write_text(text)
    (machine.directory / "docker.list").write_text(ONE_LINE)  # would be taken over, but not before the stop
    if both:
        (machine.directory / OWN).write_text(DEB822.replace("docker.asc", "docker-ce.asc"))
    before = machine.files()
    done, changed, said = machine.play()
    assert not done and changed == 0 and machine.files() == before and machine.installed() == DOCUMENTATION
    assert f"{machine.root}/etc/apt/{name}, line {line}, has an entry for {URI}" in said
    assert "Nothing was changed. Remove that entry from the file" in said


@pytest.mark.parametrize(
    "package", ["docker.io", "docker-compose", "docker-compose-v2", "docker-buildx", "podman-docker"]
)
def test_another_docker_is_not_replaced_unasked(machine: Machine, package: str) -> None:
    machine.install("docker-doc", package)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    before = machine.files()
    done, changed, said = machine.play()
    assert not done and changed == 0
    assert machine.files() == before and machine.installed() == sorted(["docker-doc", package])
    assert f"This machine has another Docker installed: {package}. Nothing was changed." in said
    assert "docker_ce_replace_other_docker to true" in said


def test_another_docker_is_replaced_in_one_call_when_asked(machine: Machine) -> None:
    machine.install(*ENGINE)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    machine.comes_through(**REPLACE)
    assert not set(ENGINE) & set(machine.installed())
    exchange = json.loads((machine.state / "exchange").read_text())
    assert sorted(exchange) == sorted(["containerd.io", "docker-ce", "docker-ce-cli", *(f"{name}-" for name in ENGINE)])


@pytest.mark.parametrize(
    ("fails", "words"),
    [("unreachable", "Failed to update apt cache"), ("download-fails", "Failed to fetch the packages")],
)
def test_the_other_docker_stays_when_docker_ce_cannot_be_had(machine: Machine, fails: str, words: str) -> None:
    machine.install(*ENGINE)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    (machine.state / fails).touch()
    for _ in range(2):  # the second run writes nothing new, and still asks
        done, _, said = machine.play(**REPLACE)
        assert not done and words in said and machine.installed() == ENGINE
    (machine.state / fails).unlink()
    machine.comes_through(**REPLACE)
    assert not set(ENGINE) & set(machine.installed())


def test_the_state_a_failed_run_of_the_older_role_left(machine: Machine) -> None:
    """Both entries and both keys, the older packages removed, a cache that was never refreshed, the old socket left."""
    own = "Types: deb\nURIs: {}\nSuites: bookworm\nComponents: stable\nSigned-By: {}\nEnabled: yes\n"
    (machine.directory / "docker.list").write_text(ONE_LINE)
    (machine.directory / OWN).write_text(own.format(URI, "/etc/apt/keyrings/docker-ce.asc"))
    (machine.root / "etc/apt/keyrings/docker-ce.asc").write_text("the role's key\n")
    machine.install()
    (machine.state / "engine").write_text("failed")
    entry = machine.files()[OWN]
    machine.comes_through()  # and a second run changes nothing
    assert machine.files()[OWN] == entry, "repo_add had nothing to write, so its handler did not refresh"
    assert (machine.state / "refreshed").exists() and machine.sources() == [OWN]
    assert (machine.state / "engine").read_text() == "active"


@pytest.mark.parametrize("engine", ["failed", "activating", "active", "inactive"])
def test_an_engine_that_did_not_come_up_gets_a_fresh_socket(machine: Machine, engine: str) -> None:
    """A removed Docker leaves its socket active without an open file; "inactive" is a host where nothing is started."""
    (machine.state / "engine").write_text(engine)
    machine.comes_through()
    steps = machine.state / "steps"
    wanted = [f"{step} docker.socket docker.service" for step in ("stop", "reset-failed", "start")]
    assert (steps.read_text().splitlines() if steps.exists() else []) == (
        wanted if engine in ("failed", "activating") else []
    )


def test_other_repositories_and_entries_that_are_off_stay(machine: Machine) -> None:
    """Another path of the same server is another repository, and what apt does not read cannot contradict anything."""
    texts = {
        "docker.list.save": ONE_LINE,
        "off.sources": f"{DEB822}Enabled: no\n",
        "remark.list": f"# {ONE_LINE}",
        "raspbian.list": ONE_LINE.replace("linux/debian", "linux/raspbian").replace("docker.asc", "docker-ce.asc"),
    }
    for name, text in texts.items():
        (machine.directory / name).write_text(text)
    done, _, said = machine.play()
    assert done, said
    assert texts.items() <= machine.files().items() and OWN in machine.sources()


def test_a_machine_that_has_docker_ce_keeps_its_entry(machine: Machine) -> None:
    machine.install("containerd.io", "docker-ce", "docker-ce-cli")
    (machine.directory / "docker.list").write_text(ONE_LINE)
    before = machine.files()
    assert machine.play()[:2] == (True, 0) and machine.files() == before


def test_an_old_release_writes_one_line_and_keeps_it(machine: Machine) -> None:
    """repo_add writes docker-ce.list there: that file is the role's own and docker-ce.sources is not."""
    (machine.directory / "docker-ce.list").write_text(ONE_LINE.replace("docker.asc", "docker-ce.asc"))
    (machine.directory / "docker.list").write_text(ONE_LINE)
    done, _, said = machine.play(release="10")
    assert done, said
    assert "docker-ce.list" in machine.sources() and "docker.list" not in machine.sources()
