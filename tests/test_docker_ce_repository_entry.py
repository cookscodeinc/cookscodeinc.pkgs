# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""docker_ce on a machine that already has another Docker, or Docker's repository, or both; the plugins; Red Hat; and a
run that goes on where an earlier one broke off.

The role runs with real Ansible in a scratch folder that stands for the machine's root: its own tasks, handler, template
and filter run, and every file is really written. Stand-ins (STANDIN below): the modules for packages, services
and accounts, apt-get, dpkg, dpkg-query, rpm and systemctl. They keep a list of installed packages, read the sources as apt does (two entries of
one repository with different keys, and nothing that uses apt works) and treat the engine as systemd does (one whose
removed predecessor left its socket open does not start). cookscodeinc.utils.repo_add is one too: it writes the same file
and refreshes the same way.
"""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import jinja2
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
AS_ROOT = ROOT / "tests/data/bin/python-as-root"  # files owned by root are owned by the account running the tests
MODULES = ("package_facts", "package", "apt", "dnf", "service_facts", "systemd", "service", "group", "user")
STANDIN = r'''
import json, os, re, sys
from pathlib import Path

root, state = Path(os.environ["ROOT"]), Path(os.environ["STATE"])
engine, socket = state / "engine", state / "socket-without-a-file"
installed = set(json.loads((state / "installed").read_text()))
CONFLICTS = {"podman-docker", "moby-engine", "containerd", "runc"}  # what a package of Docker CE says it cannot be beside


def engine_starts():
    """What keeps an engine down: the old socket, a configuration it cannot read, failed starts nobody reset."""
    config = root / "etc/docker/daemon.json"
    bad = (state / "engine-is-broken").exists() or config.exists() and "no-such-driver" in config.read_text()
    engine.write_text("failed" if bad or socket.exists() or engine.read_text() == "failed" else "active")
    return engine.read_text() == "active"


def packages(after):
    global installed
    changed, before = after != installed, installed
    if "containerd.io" in after:
        after = after - {"containerd"}  # apt takes off what conflicts with it
    installed = after
    (state / "installed").write_text(json.dumps(sorted(after)))
    if "docker.io" in before - after:
        if engine.read_text() == "active":
            socket.touch()
        engine.write_text("inactive")
    if "docker-ce" in after - before and not (state / "nothing-is-started").exists():
        engine_starts()
    return changed


def apt_says():
    keys = set()
    files = [path for path in (root / "etc/apt/sources.list.d").iterdir() if path.suffix in (".list", ".sources")]
    for path in [root / "etc/apt/sources.list", *sorted(files)]:
        text = "\n".join(line for line in path.read_text().splitlines() if not line.startswith("#"))
        for entry in text.split("\n\n") if path.suffix == ".sources" else text.splitlines():
            if "download.docker.com" in entry and "Enabled: no" not in entry:
                keys.add(re.search(r"(?i)signed-by[=:]\s*([^\s\]]+)", entry).group(1))
    if len(keys) > 1:
        return "E:Conflicting values set for option Signed-By, E:The list of sources could not be read."
    return "Failed to update apt cache" if (state / "unreachable").exists() else ""


def module(name):
    args = json.load(open(sys.argv[1]))
    answer, broken = {"changed": False}, ""
    breaks = (state / "breaks-at").read_text() if (state / "breaks-at").exists() else "nothing"
    if name in ("package_facts", "package", "apt"):
        broken = apt_says()
        broken = broken if name == "apt" or "Conflicting" in broken else ""
    if name in ("package", "dnf") and args["name"]:
        with open(state / "order", "a") as order:
            verb = "remove" if args["state"] == "absent" else "dnf" if name == "dnf" else "install"
            order.write(" ".join([verb, *args["name"]]) + "\n")
    if breaks in (args.get("name") or []):
        broken = "The run broke off here"
    if broken:
        pass
    elif name in ("group", "user"):
        pass
    elif name == "dnf":
        in_the_way = installed & CONFLICTS
        if (state / "unreachable").exists():
            broken = "No package docker-ce available."
        elif in_the_way and not args.get("allowerasing"):
            broken = "docker-ce conflicts with " + min(in_the_way)
        elif not args.get("download_only"):
            answer["changed"] = packages(installed - in_the_way | set(args["name"]))
        (state / "refreshed").touch()
    elif name == "package" and args["state"] != "absent" and (state / "cut-off").exists():
        broken = "E: dpkg was interrupted"
    elif name == "package" and "docker-ce" in args["name"] and installed & CONFLICTS and "docker.io" not in installed:
        broken = "docker-ce conflicts with " + min(installed & CONFLICTS)
    elif name == "package_facts":
        answer["ansible_facts"] = {"packages": {package: [{}] for package in installed}}
    elif name == "apt":
        (state / "refreshed").touch()
    elif name == "package" and "docker-ce" in args["name"] and not (state / "refreshed").exists():
        broken = "No package matching 'docker-ce' is available"
    elif name == "package":
        names = set(args["name"])
        if args["state"] == "absent" and "runc" in names - installed:
            names.add("containerd.io")  # it provides runc, and dnf removes what provides the name
        answer["changed"] = packages(installed - names if args["state"] == "absent" else installed | names)
    elif name == "service_facts":
        there = {"docker.service": {}} if installed & {"docker-ce", "docker.io"} else {}
        answer["ansible_facts"] = {"services": there}
    elif args["state"] == "stopped":
        answer["changed"] = engine.read_text() == "active"
        engine.write_text("inactive")
    elif args["state"] == "restarted" or engine.read_text() != "active":
        answer["changed"] = True
        broken = "" if engine_starts() else "Unable to start service docker"
    print(json.dumps({"failed": True, "msg": broken} if broken else answer))
    sys.exit(1 if broken else 0)


def dpkg_query():
    names = sys.argv[3:]
    if sys.argv[1:3] != ["--show", "--showformat=${db:Status-Status}:${Package} "]:
        sys.exit(2)
    print("config-files:docker-buildx not-installed:podman-docker", end=" ")
    print(*("config-files:" + name for name in names if (state / "removed").exists() and name == "containerd.io"
            and name not in installed), end=" ")
    print(*("installed:" + name for name in names if name in installed), end=" ")
    sys.exit(0 if set(names) <= installed else 1)


def dpkg():
    if sys.argv[1:] != ["--force-confdef", "--force-confold", "--configure", "--pending"]:
        sys.exit(2)
    with open(state / "order", "a") as order:
        order.write("dpkg goes on\n")
    if (state / "cut-off").exists():
        (state / "cut-off").unlink()
        print("Setting up docker-ce ...")


def docker():
    """The engine's answer. A question wakes one that somebody stopped, as docker.socket does."""
    with open(state / "asked", "a") as asked:
        asked.write(" ".join(sys.argv[1:]) + "\n")
    if engine.read_text() != "active":
        engine.write_text("active")
    held = json.loads((state / "holds").read_text()) if (state / "holds").exists() else {}
    if held.get("silent") or sys.argv[1] != "--host=unix:///var/run/docker.sock":
        sys.exit("Cannot connect to the Docker daemon")
    if sys.argv[2:] == ["volume", "ls", "--quiet"]:
        print(*(f"volume{n}" for n in range(held.get("volumes", 0))), sep="\n")
    elif sys.argv[3:] == ["--format=[{{json .Driver}},{{json .DockerRootDir}},{{.Containers}},{{.Images}}]"]:
        where = [held.get("driver", "overlay2"), held.get("folder", "/var/lib/docker")]
        print(json.dumps([*where, held.get("containers", 0), held.get("images", 0)]))
    else:
        sys.exit("wrong question")


def rpm():
    if sys.argv[1:4] != ["--query", "--queryformat", "%{NAME}\\n"]:
        sys.exit("wrong question")
    names = sys.argv[4:]
    print(*(name if name in installed else f"package {name} is not installed" for name in names), sep="\n")
    sys.exit(len(set(names) - installed))


def apt_get():
    names = [name for name in sys.argv[2:] if not name.startswith("--")]
    (state / "exchange").write_text(json.dumps(names))
    if (state / "cut-off").exists():
        sys.exit("E: dpkg was interrupted")
    if sys.argv[1] != "install" or apt_says() or (state / "download-fails").exists():
        sys.exit("E: Failed to fetch the packages")
    gone = {name[:-1] for name in names if name.endswith("-")}
    packages(installed - gone | {name for name in names if not name.endswith("-")})


def systemctl():
    verb = sys.argv[1]
    if verb == "is-active":
        print(engine.read_text())
        sys.exit(0 if engine.read_text() == "active" else 3)
    with open(state / "steps", "a") as steps:
        steps.write(" ".join(sys.argv[1:]) + "\n")
    if verb == "stop":
        socket.unlink(missing_ok=True)
        engine.write_text("failed" if engine.read_text() == "failed" else "inactive")
    elif verb == "reset-failed" and engine.read_text() == "failed":
        engine.write_text("inactive")
    else:
        sys.exit("Failed to reset failed state of unit docker.service: Unit docker.service not loaded.")
'''
MODULE = "#!/usr/bin/python3\n# WANT_JSON\nimport standin\nstandin.module(%r)\n"
PROGRAMS = {
    "dpkg-query": "dpkg_query",
    "dpkg": "dpkg",
    "rpm": "rpm",
    "docker": "docker",
    "apt-get": "apt_get",
    "systemctl": "systemctl",
}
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
  when: ansible_facts['os_family'] == 'Debian'
- name: Write the entry of Red Hat
  ansible.builtin.copy:
    dest: "{{ repo_directory }}/{{ repo_add_id }}.repo"
    content: |
      baseurl={{ repo_add_redhat_baseurl }}
      gpgkey={{ repo_add_redhat_gpgkey | default('https://example.com') }}
  when: ansible_facts['os_family'] == 'RedHat'
- name: Refresh now
  ansible.builtin.meta: flush_handlers
"""
URI = "https://download.docker.com/linux/debian"
ONE_LINE = f"deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] {URI} bookworm stable\n"
DEB822 = f"Types: deb\nURIs: {URI}/\nSuites: bookworm\nComponents: stable\nSigned-By: /etc/apt/keyrings/docker.asc\n"
OTHER = "deb https://packages.example.com/debian bookworm main\n"
OWN = "docker-ce.sources"
OWN_TEXT = DEB822.replace("docker.asc", "docker-ce.asc").replace("debian/", "debian") + "Enabled: yes\n"
DOCUMENTATION = ["docker-doc"]
ENGINE = ["docker-compose", "docker-doc", "docker.io"]
DOCKER_CE = ["containerd.io", "docker-ce", "docker-ce-cli"]
PLUGINS = ["docker-buildx-plugin", "docker-compose-plugin"]
RESTART = "HANDLER [cookscodeinc.pkgs.docker_ce : Restart docker service]"
REPLACE = {"docker_ce_replace_other_docker": True}
PUT_AWAY = [f"{step} docker.socket docker.service" for step in ("stop", "reset-failed")]


class Machine:
    def __init__(self, tmp: Path) -> None:
        self.tmp, self.root, self.state = tmp, tmp / "root", tmp / "state"
        self.main = self.root / "etc/apt/sources.list"
        self.directory = self.root / "etc/apt/sources.list.d"
        self.keys = self.root / "etc/apt/keyrings"
        self.config = self.root / "etc/docker/daemon.json"
        self.unfinished = self.root / "etc/docker/.installation-unfinished"
        data = self.root / "var/lib/docker/containers"
        for folder in (self.directory, self.keys, self.config.parent, data, self.state, tmp / "library", tmp / "bin"):
            folder.mkdir(parents=True)
        self.main.write_text("deb https://deb.example.com/debian bookworm main\n")
        (self.keys / "docker.asc").write_text("the key of the other entry\n")
        (data / "old").write_text("a container of the old engine\n")
        self.install(*DOCUMENTATION)
        company = tmp / "coll/ansible_collections/cookscodeinc"
        role = company / "pkgs/roles/docker_ce"
        shutil.copytree(ROOT / "roles/docker_ce", role, ignore=shutil.ignore_patterns("molecule"))
        shutil.copytree(ROOT / "plugins", company / "pkgs/plugins")
        for path in role.rglob("*.yml"):
            text = path.read_text(encoding="utf-8").replace('"/etc/docker"', f'"{self.root}/etc/docker"')
            text = text.replace('"/etc/apt/', f'"{self.root}/etc/apt/').replace("'/etc/apt/", f"'{self.root}/etc/apt/")
            for module in MODULES:
                text = text.replace(f"ansible.builtin.{module}:\n", f"ansible.legacy.standin_{module}:\n")
            path.write_text(text, encoding="utf-8")
        (role / "tasks/configure/04_cleanup.yml").write_text("[]\n")
        repo_add, manager = company / "utils/roles/repo_add", company / "utils/roles/pkg_manager"
        for folder in (repo_add / "tasks", repo_add / "handlers", manager / "tasks"):
            folder.mkdir(parents=True)
        (repo_add / "tasks/main.yml").write_text(REPO_ADD)
        refresh = {"name": "Refresh", "ansible.legacy.standin_apt": {"update_cache": True}}
        (repo_add / "handlers/main.yml").write_text(yaml.safe_dump([refresh]))
        packages = {"name": "{{ pkg_manager_pkgs }}", "state": "{{ pkg_manager_state }}"}
        install = {"name": "Install", "ansible.legacy.standin_package": packages}
        (manager / "tasks/main.yml").write_text(yaml.safe_dump([install]))
        (tmp / "library/standin.py").write_text(STANDIN)
        for module in MODULES:
            (tmp / f"library/standin_{module}.py").write_text(MODULE % module)
        for name, function in PROGRAMS.items():
            (tmp / "bin" / name).write_text(f"#!{sys.executable}\nimport standin\nstandin.{function}()\n")
            (tmp / "bin" / name).chmod(0o755)

    def install(self, *names: str) -> None:
        (self.state / "installed").write_text(json.dumps(sorted(names)))
        runs = {"docker.io", "docker-ce"} & set(names)
        (self.state / "engine").write_text("active" if runs else "inactive")

    def holds(self, **held: Any) -> None:
        """What the running engine answers when it is asked for its storage; without this: the role's own, and nothing."""
        (self.state / "holds").write_text(json.dumps(held))

    def installed(self) -> list[str]:
        return json.loads((self.state / "installed").read_text())

    def engine(self) -> str:
        return (self.state / "engine").read_text()

    def steps(self) -> list[str]:
        """What the role itself did to the engine with systemctl."""
        path = self.state / "steps"
        return path.read_text().splitlines() if path.exists() else []

    def files(self) -> dict[str, str]:
        return {path.name: path.read_text() for path in sorted(self.root.rglob("*")) if path.is_file()}

    def sources(self) -> list[str]:
        return sorted(path.name for path in self.directory.iterdir())

    def order(self) -> list[str]:
        """What was asked of the package tools, one line for each time."""
        return (self.state / "order").read_text().splitlines()

    def play(
        self, *options: str, distribution: str = "Debian", release: str = "12", **settings: Any
    ) -> tuple[bool, int, str]:
        """Run the role: did it come through, how many steps changed something, what it said."""
        system = {
            "os_family": "Debian" if distribution == "Debian" else "RedHat",
            "distribution": distribution,
            "distribution_major_version": release,
            "distribution_release": "bookworm",
        }
        values: dict[str, Any] = {"ansible_become": False, "repo_directory": str(self.directory)}
        values |= {"docker_ce_users": [], "docker_ce_manage_group": False} | settings
        values |= {f"ansible_{name}": value for name, value in system.items()}
        tasks = [
            {"ansible.builtin.set_fact": {**system, "cacheable": True}},
            {"ansible.builtin.include_role": {"name": "cookscodeinc.pkgs.docker_ce"}},
        ]
        play = [{"hosts": "all", "gather_facts": False, "vars": values, "tasks": tasks}]
        (self.tmp / "play.yml").write_text(yaml.safe_dump(play))
        programs = Path(sys.executable).parent
        env = {
            **os.environ,
            "PATH": f"{self.tmp}/bin:{programs}:{os.environ['PATH']}",
            "PYTHONPATH": str(self.tmp / "library"),
            "ANSIBLE_COLLECTIONS_PATH": str(self.tmp / "coll"),
            "ANSIBLE_LIBRARY": str(self.tmp / "library"),
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_PIPELINING": "1",
            "ANSIBLE_NOCOWS": "1",
            "ROOT": str(self.root),
            "STATE": str(self.state),
        }
        command = [str(programs / "ansible-playbook"), "-i", "host.example.com,", "-c", "local", *options]
        command += ["-e", f"ansible_python_interpreter={AS_ROOT}", str(self.tmp / "play.yml")]
        result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
        said = " ".join((result.stdout + result.stderr).split())
        return result.returncode == 0, int(re.search(r"changed=(\d+)", said).group(1)), said

    def comes_through(self, **settings: Any) -> str:
        """Docker CE is there and runs, the role's entry is the only one, and a repeat changes nothing."""
        keys, data = sorted(path.name for path in self.keys.iterdir()), self.files()["old"]
        done, _, said = self.play(**settings)
        assert done, said
        assert set(DOCKER_CE) <= set(self.installed()) and self.engine() == "active"
        assert [name for name, text in self.files().items() if URI in text] == [OWN]
        assert sorted(path.name for path in self.keys.iterdir()) == keys and self.files()["old"] == data
        config = json.loads(self.config.read_text())
        assert (config["data-root"], config["storage-driver"]) == ("/var/lib/docker", "overlay2")
        before, steps = self.files(), self.steps()
        assert self.play(**settings)[:2] == (True, 0)
        assert self.files() == before and self.steps() == steps and self.engine() == "active"
        return said

    def refuses(self, *words: str, **settings: Any) -> None:
        """Twice: nothing is changed, and it says why in one sentence."""
        files, installed, engine = self.files(), self.installed(), self.engine()
        for _ in range(2):
            done, changed, said = self.play(**settings)
            assert not done and changed == 0
            assert (self.files(), self.installed(), self.engine(), self.steps()) == (files, installed, engine, [])
            for part in words:
                assert part in said, said
            for text in files.values():
                assert base64.b64encode(text.encode()).decode()[:40] not in said, "the whole file, passwords and all"


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


@pytest.mark.parametrize("installed", [[], DOCUMENTATION], ids=["no Docker", "only its documentation"])
def test_a_machine_without_docker(machine: Machine, installed: list[str]) -> None:
    machine.install(*installed)
    (machine.directory / "other.list").write_text(OTHER)
    said = machine.comes_through()
    restart, look = "HANDLER [cookscodeinc.pkgs.docker_ce : Restart docker service]", "Look whether the engine runs"
    assert said.index(restart) < said.index(look), "not at the end of the play, when others use Docker already"
    assert set(installed) <= set(machine.installed()) and machine.steps() == []
    assert machine.sources() == [OWN, "other.list"] and (machine.directory / "other.list").read_text() == OTHER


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
def test_an_entry_of_its_own_file_is_taken_over(machine: Machine, name: str, text: str) -> None:
    (machine.directory / name).write_text(text)
    (machine.directory / "other.list").write_text(OTHER)
    machine.comes_through()
    assert machine.sources() == [OWN, "other.list"]


OFF_TEXT = OWN_TEXT.replace("Enabled: yes", "Enabled: no")
ONE_KEY = ONE_LINE.replace("docker.asc", "docker-ce.asc")


@pytest.mark.parametrize(
    ("entries", "since"),
    [
        ({"docker.list": ONE_LINE, OWN: OWN_TEXT}, False),
        ({"docker.list": ONE_LINE}, False),
        ({OWN: OWN_TEXT}, False),
        ({"docker.list": ONE_LINE}, True),
        ({OWN: OWN_TEXT}, True),
        ({"docker.list": ONE_KEY, OWN: OWN_TEXT}, True),
        ({"docker.list": ONE_LINE, OWN: OFF_TEXT}, True),
        ({}, True),
    ],
    ids=[
        "both entries",
        "the old entry",
        "the role's entry, the lists never read",
        "restarted, apt works: the old entry",
        "restarted, apt works: the role's entry",
        "restarted, apt works: both name one key file",
        "restarted, apt works: the role's entry is off",
        "restarted, apt works: no entry",
    ],
)
def test_the_states_a_failed_run_of_the_older_role_can_have_left(
    machine: Machine, entries: dict[str, str], since: bool
) -> None:
    """No engine, both keys, the old engine's data and configuration. "since": somebody made apt work and restarted the
    machine, so that the lists are there and the old socket is gone."""
    for name, text in entries.items():
        (machine.directory / name).write_text(text)
    (machine.keys / "docker-ce.asc").write_text("the role's key\n")
    machine.config.write_text('{"log-driver": "journald"}\n')
    machine.install()
    (machine.state / ("refreshed" if since else "socket-without-a-file")).touch()
    machine.comes_through()  # and a second run changes nothing
    assert machine.sources() == [OWN] and (machine.directory / OWN).read_text() == OWN_TEXT
    assert (machine.state / "refreshed").exists()
    assert machine.steps() == ([] if since else PUT_AWAY)


@pytest.mark.parametrize(
    ("name", "text", "line", "own"),
    [
        ("sources.list.d/all.list", f"{OTHER}\n{ONE_LINE}", 3, True),
        (
            "sources.list.d/all.sources",
            f"Types: deb\nURIs: https://packages.example.com/\nSuites: x\n\n{DEB822}",
            6,
            False,
        ),
        ("sources.list.d/all.sources", DEB822.replace("/\n", "\n https://packages.example.com/\n", 1), 2, False),
        ("sources.list.d/all.sources", f"{DEB822}\nURIs: https://packages.example.com/\nEnabled: no\n", 2, False),
        ("sources.list", ONE_LINE, 1, True),
    ],
    ids=["one line", "deb822", "two addresses in one entry", "beside one that is off", "the main file"],
)
def test_an_entry_beside_others_stops_the_run(machine: Machine, name: str, text: str, line: int, own: bool) -> None:
    (machine.root / "etc/apt" / name).write_text(text)
    (machine.directory / "docker.list").write_text(ONE_LINE)  # would be taken over, but not before the stop
    if own:  # the state after a run of the older role that failed
        (machine.directory / OWN).write_text(OWN_TEXT)
    place = f"{machine.root}/etc/apt/{name}, line {line}, has an entry for {URI}, the repository"
    machine.refuses(place, "so nothing was changed: remove that entry from the file")


@pytest.mark.parametrize(
    "package", ["docker.io", "docker-compose", "docker-compose-v2", "docker-buildx", "podman-docker"]
)
def test_another_docker_is_not_replaced_unasked(machine: Machine, package: str) -> None:
    machine.install("docker-doc", package)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    machine.refuses(
        f"This machine has another Docker installed ({package}) and nothing was changed",
        "set docker_ce_replace_other_docker to true; the containers it runs then stop, and start again",
    )


def test_an_engine_that_was_put_in_the_place_of_docker_ce(machine: Machine) -> None:
    """Docker CE was taken off once and left its configuration, its plugins and its entry; the distribution's engine runs
    in its place. A run of the older role that failed left its key file."""
    plugins, others = ["docker-buildx-plugin", "docker-compose-plugin"], ["python3-docker", "python3-dockerpty"]
    machine.install("containerd", "docker-compose", "docker.io", *plugins, *others)
    (machine.state / "removed").touch()
    (machine.state / "refreshed").touch()
    (machine.directory / "docker.list").write_text(ONE_LINE)
    (machine.keys / "docker-ce.asc").write_text("the role's key\n")
    machine.config.write_text("{}\n")
    machine.refuses("This machine has another Docker installed (docker.io, docker-compose) and nothing was changed")
    machine.comes_through(**REPLACE)
    assert machine.installed() == sorted([*DOCKER_CE, *plugins, *others])
    assert json.loads((machine.state / "exchange").read_text()) == [*DOCKER_CE, "docker.io-", "docker-compose-"]
    assert machine.play()[:2] == (True, 0), "and the setting can go again"


def test_another_docker_is_replaced_in_one_call_when_asked(machine: Machine) -> None:
    machine.install(*ENGINE)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    machine.comes_through(**REPLACE)
    assert not set(ENGINE) & set(machine.installed())
    exchange = json.loads((machine.state / "exchange").read_text())
    assert sorted(exchange) == sorted([*DOCKER_CE, *(f"{name}-" for name in ENGINE)])
    assert machine.steps() == PUT_AWAY, "the old engine left its socket behind"


@pytest.mark.parametrize(
    ("fails", "words"),
    [("unreachable", "Failed to update apt cache"), ("download-fails", "Failed to fetch the packages")],
)
def test_the_other_docker_runs_on_when_docker_ce_cannot_be_had(machine: Machine, fails: str, words: str) -> None:
    machine.install(*ENGINE)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    machine.config.write_text("{}\n")
    (machine.state / fails).touch()
    for _ in range(2):  # the second run writes nothing new, and still asks
        done, _, said = machine.play(**REPLACE)
        assert not done and words in said
        assert machine.installed() == ENGINE and machine.engine() == "active" and machine.steps() == []
        assert machine.config.read_text() == "{}\n"
    (machine.state / fails).unlink()
    machine.comes_through(**REPLACE)
    assert not set(ENGINE) & set(machine.installed())


def test_an_engine_that_the_old_configuration_keeps_down(machine: Machine) -> None:
    """The first start still reads the old engine's daemon.json; the role's own is there for the next one."""
    machine.config.write_text('{"storage-driver": "no-such-driver"}\n')
    machine.comes_through()
    assert machine.steps() == PUT_AWAY


def test_an_engine_that_nothing_started_is_started(machine: Machine) -> None:
    (machine.state / "nothing-is-started").touch()
    machine.comes_through()


def test_an_engine_that_does_not_run_is_an_error_in_every_run(machine: Machine) -> None:
    (machine.state / "engine-is-broken").touch()
    done, _, said = machine.play()
    assert not done and "Unable to start service docker" in said
    done, changed, said = machine.play()
    assert not done and changed == 0
    assert 'its engine does not run: docker.service is "failed"' in said.replace("\\", "")
    assert "journalctl -u docker" in said


def test_other_repositories_and_entries_that_are_off_stay(machine: Machine) -> None:
    """Another path of the same server is another repository, and what apt does not read cannot contradict anything."""
    texts = {
        "docker.list.save": ONE_LINE,
        "off.sources": f"{DEB822}Enabled: no\n",
        "remark.list": f"# {ONE_LINE}",
        "raspbian.list": ONE_KEY.replace("linux/debian", "linux/raspbian"),
    }
    for name, text in texts.items():
        (machine.directory / name).write_text(text)
    done, _, said = machine.play()
    assert done, said
    assert texts.items() <= machine.files().items() and OWN in machine.sources()


def test_a_machine_that_has_docker_ce_keeps_its_entry(machine: Machine) -> None:
    """Also an engine that somebody stopped, and with --check."""
    machine.install(*DOCKER_CE)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    before = machine.files()
    assert machine.play()[:2] == (True, 0) and machine.files() == before
    (machine.state / "engine").write_text("inactive")
    assert machine.play()[:2] == (True, 0) and machine.files() == before
    assert machine.play("--check")[:2] == (True, 0) and machine.files() == before
    assert machine.engine() == "inactive" and machine.steps() == []


def test_two_entries_are_one_too_many_on_a_machine_that_has_docker_ce(machine: Machine) -> None:
    machine.install(*DOCKER_CE)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    (machine.directory / OWN).write_text(OWN_TEXT)
    done, changed, said = machine.play()
    assert done and changed == 1, said
    assert machine.sources() == [OWN] and (machine.directory / OWN).read_text() == OWN_TEXT
    assert machine.play()[:2] == (True, 0)


def test_an_old_release_writes_one_line_and_keeps_it(machine: Machine) -> None:
    """repo_add writes docker-ce.list there: that file is the role's own and docker-ce.sources is not."""
    (machine.directory / "docker-ce.list").write_text(ONE_KEY)
    (machine.directory / "docker.list").write_text(ONE_LINE)
    done, _, said = machine.play(release="10")
    assert done, said
    assert "docker-ce.list" in machine.sources() and "docker.list" not in machine.sources()


def test_the_role_installs_the_plugins_it_is_asked_for(machine: Machine) -> None:
    """The package manager here brings no recommended packages along."""
    machine.comes_through()
    assert set(PLUGINS) <= set(machine.installed())
    done, _, said = machine.play(docker_ce_state="absent")
    assert done and machine.installed() == DOCUMENTATION, said


@pytest.mark.parametrize(
    ("setting", "left"), [("docker_ce_install_compose", PLUGINS[0]), ("docker_ce_install_buildx", PLUGINS[1])]
)
def test_a_plugin_nobody_wants_is_not_installed(machine: Machine, setting: str, left: str) -> None:
    machine.comes_through(**{setting: False})
    assert set(PLUGINS) & set(machine.installed()) == {left}


def test_every_name_the_role_reads_is_set_somewhere() -> None:
    """A name that nothing sets is an empty list behind its default, and the step that reads it does nothing."""
    role = ROOT / "roles/docker_ce"
    variables = [role / "defaults/main.yml", *(role / "vars").glob("*.yml")]
    known = {name for path in variables for name in yaml.safe_load(path.read_text(encoding="utf-8"))}
    texts = [
        re.sub(r"(?m)(^|\s)#.*$", "", path.read_text(encoding="utf-8"))
        for folder in ("vars", "tasks", "handlers", "templates")
        for path in (role / folder).rglob("*.*")
    ]
    for text in texts:
        known |= set(re.findall(r"(?:register|loop_var): \"?(\w+)", text))
    read = {name for text in texts for name in re.findall(r"(?<![\w.])docker_ce_\w+", text)}
    assert read <= known, sorted(read - known)


@pytest.mark.parametrize(
    "starts", [{}, {"config": "{}\n"}, {"engine": "nothing-is-started"}], ids=["none", "an old one", "no start"]
)
def test_a_run_that_broke_off_after_the_installation_is_finished(machine: Machine, starts: dict[str, str]) -> None:
    """The packages are there and the engine may run, but not with the role's configuration."""
    machine.config.parent.chmod(0o700)
    if "config" in starts:
        machine.config.write_text(starts["config"])
    if "engine" in starts:
        (machine.state / starts["engine"]).touch()
    breaks = machine.state / "breaks-at"
    breaks.write_text("docker-buildx-plugin")
    for _ in range(2):  # as long as the reason is there, no run looks well
        done, _, said = machine.play()
        assert not done and "The run broke off here" in said
        assert set(DOCKER_CE) <= set(machine.installed())
        assert (machine.config.read_text() if machine.config.exists() else None) == starts.get("config")
    breaks.unlink()
    assert RESTART in machine.comes_through()  # and a second run changes nothing
    assert set(PLUGINS) <= set(machine.installed()) and not machine.unfinished.exists()
    assert machine.config.parent.stat().st_mode & 0o777 == 0o700, "the folder was there and stays as it was"


def test_a_user_that_cannot_be_added_does_not_cost_the_engine_its_restart(machine: Machine) -> None:
    users = {"docker_ce_manage_group": True, "docker_ce_users": [{"name": "deploy"}]}
    breaks = machine.state / "breaks-at"
    breaks.write_text("deploy")
    done, _, said = machine.play(**users)
    assert not done and "The run broke off here" in said and not machine.config.exists()
    breaks.unlink()
    assert RESTART in machine.comes_through(**users)


def test_a_run_that_goes_on_restarts_no_engine_that_has_its_configuration(machine: Machine) -> None:
    machine.comes_through()
    machine.unfinished.touch()
    done, _, said = machine.play()
    assert done and RESTART not in said and machine.steps() == [], said
    assert not machine.unfinished.exists() and machine.engine() == "active"


def test_an_unfinished_installation_that_is_removed_is_forgotten(machine: Machine) -> None:
    """Somebody else's Docker CE, installed after it, must not be taken for the role's own."""
    (machine.state / "breaks-at").write_text("docker-buildx-plugin")
    assert not machine.play()[0] and machine.unfinished.exists()
    (machine.state / "breaks-at").unlink()
    assert machine.play(docker_ce_state="absent")[0] and not machine.unfinished.exists()
    machine.install(*DOCKER_CE)
    assert machine.play()[:2] == (True, 0) and not machine.config.exists()


OWN_STORE = {"driver": "overlayfs", "containers": 2, "images": 3, "volumes": 1}  # as Docker 29 begins
GO_ON = {"docker_ce_replace_other_storage": True}


@pytest.fixture(params=["a run that broke off", "docker.io of version 29"])
def due(request: pytest.FixtureRequest, machine: Machine) -> tuple[Machine, dict[str, Any]]:
    """An engine runs, and the role is about to write its configuration."""
    if request.param == "docker.io of version 29":
        machine.install("docker.io")
        return machine, REPLACE
    (machine.state / "breaks-at").write_text("docker-buildx-plugin")
    assert not machine.play()[0] and machine.unfinished.exists() and machine.engine() == "active"
    (machine.state / "breaks-at").unlink()
    return machine, {}


def test_containers_do_not_go_out_of_sight_without_a_word(due: tuple[Machine, dict[str, Any]]) -> None:
    machine, settings = due
    machine.holds(**OWN_STORE)
    machine.refuses(
        "holds 2 containers, 3 images in /var/lib/docker with the storage driver overlayfs. This role would set "
        "/var/lib/docker and overlay2, and Docker would not show them any more (hidden, not deleted), so nothing was changed",
        "set docker_ce_replace_other_storage to true",
        **settings,
    )
    done, changed, said = machine.play("--check", **settings)
    assert not done and changed == 0 and "holds 2 containers" in said
    feature = {"features": {"containerd-snapshotter": True}}
    advice = "set docker_ce_storage_driver to overlayfs, docker_ce_data_root to /var/lib/docker, and features: "
    assert f"{advice}{{containerd-snapshotter: true}} in docker_ce_config_custom. To go on without them" in said
    done, _, said = machine.play(**settings, docker_ce_storage_driver="overlayfs", docker_ce_config_custom=feature)
    assert done, said
    written = json.loads(machine.config.read_text())
    assert written["storage-driver"] == "overlayfs" and written["features"] == feature["features"]


@pytest.mark.parametrize(
    ("held", "more"),
    [
        (OWN_STORE, GO_ON),
        (OWN_STORE, {"docker_ce_manage_config": False}),
        (OWN_STORE, {"docker_ce_storage_driver": ""}),
        (OWN_STORE, {"docker_ce_config_custom": {"storage-driver": "overlayfs"}}),
        ({"driver": "overlayfs", "volumes": 1}, {}),
        ({"containers": 2, "images": 3, "volumes": 1}, {}),
        ({**OWN_STORE, "silent": True}, {}),
    ],
    ids=[
        "asked for",
        "not written",
        "the engine's choice",
        "by the free settings",
        "holds nothing",
        "the same",
        "silent",
    ],
)
def test_nothing_goes_out_of_sight_or_somebody_said_so(
    due: tuple[Machine, dict[str, Any]], held: dict[str, Any], more: dict[str, Any]
) -> None:
    machine, settings = due
    machine.holds(**held)
    done, _, said = machine.play(**settings, **more)
    assert done and set(DOCKER_CE) <= set(machine.installed()) and machine.engine() == "active", said
    asked = machine.state / "asked"
    asked.unlink(missing_ok=True)
    assert (
        machine.play()[:2] == (True, 0) and not asked.exists()
    ), "a finished machine is not asked, and the setting can go"


@pytest.mark.parametrize(
    ("held", "words"),
    [
        ({"volumes": 4}, "holds 0 containers, 0 images and 4 volumes in {folder} with the storage driver overlay2"),
        ({"images": 1}, "holds 0 containers, 1 images and 0 volumes in {folder} with the storage driver overlay2"),
    ],
    ids=["a volume", "an image"],
)
def test_another_folder(machine: Machine, held: dict[str, Any], words: str) -> None:
    folder = machine.tmp / "engine"
    folder.mkdir()
    (machine.tmp / "link").symlink_to(folder)
    machine.install("docker.io")
    machine.holds(folder=str(folder), **held)
    machine.refuses(words.format(folder=folder), **REPLACE)
    for name in ("engine", "link"):
        machine.install("docker.io")  # a finished machine would not be asked
        asked = (machine.state / "asked").read_text()
        done, _, said = machine.play(**REPLACE, docker_ce_data_root=str(machine.tmp / name))
        assert done and (machine.state / "asked").read_text() != asked, f"{name}: {said}"


def test_a_storage_driver_that_was_never_tried_is_not_advised(machine: Machine) -> None:
    machine.install("docker.io")
    machine.holds(driver="devicemapper", containers=1)
    done, changed, said = machine.play(**REPLACE)
    assert not done and changed == 0 and "Save what you need first" in said and "To keep them" not in said


def test_an_engine_somebody_stopped_is_not_started_to_look(machine: Machine) -> None:
    machine.install("docker.io")
    machine.holds(**OWN_STORE)
    (machine.state / "engine").write_text("inactive")
    (machine.state / "unreachable").touch()  # the run ends right after the look
    assert not machine.play(**REPLACE)[0]
    assert machine.engine() == "inactive" and not (machine.state / "asked").exists()


def test_containerd_alone_is_not_docker_ce(machine: Machine) -> None:
    machine.install("containerd.io")
    machine.comes_through()


def test_another_docker_beside_containerd_of_docker_is_not_replaced_unasked(machine: Machine) -> None:
    machine.install("containerd.io", "docker.io")
    machine.refuses("This machine has another Docker installed (docker.io) and nothing was changed")


@pytest.mark.parametrize("other", [[], ENGINE], ids=["no Docker before", "docker.io before"])
def test_a_run_that_was_cut_off_inside_dpkg_is_finished(machine: Machine, other: list[str]) -> None:
    machine.install(*other)
    (machine.state / "breaks-at").write_text("docker-buildx-plugin")
    done, _, said = machine.play(**REPLACE)
    assert not done and "dpkg goes on" not in machine.order(), said
    (machine.state / "breaks-at").unlink()
    machine.install(*other, "containerd.io", "docker-ce-cli")  # the engine itself is not there yet
    (machine.state / "cut-off").touch()
    machine.comes_through(**REPLACE)
    assert machine.order().count("dpkg goes on") == 1, "and not in the run after it"


def test_somebody_elses_dpkg_is_not_touched(machine: Machine) -> None:
    (machine.state / "cut-off").touch()
    done, _, said = machine.play()
    assert not done and "dpkg was interrupted" in said and (machine.state / "cut-off").exists()


RED_HAT = {"distribution": "RedHat", "release": "9"}
OLDER = ["docker-common", "podman-docker", "runc"]


def test_red_hat_gets_the_repository_and_docker_ce(machine: Machine) -> None:
    machine.install("podman")
    (machine.state / "nothing-is-started").touch()  # the packages start no engine there
    done, _, said = machine.play(**RED_HAT)
    assert done, said
    assert machine.sources() == ["docker-ce.repo"]
    url = "https://download.docker.com/linux/rhel"
    entry = f"baseurl={url}/$releasever/$basearch/stable\ngpgkey={url}/gpg\n"
    assert (machine.directory / "docker-ce.repo").read_text() == entry
    assert machine.order()[0] == f"dnf {' '.join(DOCKER_CE)}"
    assert machine.installed() == sorted([*DOCKER_CE, *PLUGINS, "podman"]) and machine.engine() == "active"
    assert json.loads(machine.config.read_text())["live-restore"] is True
    before = machine.files()
    assert machine.play(**RED_HAT)[:2] == (True, 0) and machine.files() == before


@pytest.mark.parametrize("package", ["docker-common", "moby-engine", "podman-docker"])
def test_red_hat_keeps_another_docker_nobody_asked_to_replace(machine: Machine, package: str) -> None:
    machine.install("podman", package)
    machine.refuses(f"This machine has another Docker installed ({package}) and nothing was changed", **RED_HAT)


@pytest.mark.parametrize("package", ["containerd", "runc"])
def test_red_hat_keeps_a_runtime_podman_can_be_using(machine: Machine, package: str) -> None:
    machine.install("podman", package)
    machine.refuses(f"This machine has {package} installed, which Podman or another program can be using", **RED_HAT)


@pytest.mark.parametrize("fails", ["unreachable", ""], ids=["not reachable at first", "at once"])
@pytest.mark.parametrize("older", [OLDER, ["podman-docker"], ["moby-engine", "runc"], ["docker-common"]], ids=" ".join)
def test_red_hat_replaces_in_one_transaction_or_changes_nothing(machine: Machine, older: list[str], fails: str) -> None:
    """A conflict that only an erasure solves is solved in the installation itself, not promised by a check before it."""
    machine.install("podman", *older)
    if fails:
        (machine.state / fails).touch()
        for _ in range(2):
            done, _, said = machine.play(**RED_HAT, **REPLACE)
            assert not done and "No package docker-ce available." in said
            assert machine.installed() == sorted(["podman", *older]) and not machine.config.exists()
        (machine.state / fails).unlink()
        (machine.state / "order").unlink()
    done, _, said = machine.play(**RED_HAT, **REPLACE)
    assert done, said
    left = ["remove docker-common"] if "docker-common" in older else []
    assert machine.order()[: 1 + len(left)] == [f"dnf {' '.join(DOCKER_CE)}", *left]
    assert machine.installed() == sorted([*DOCKER_CE, *PLUGINS, "podman"]) and machine.engine() == "active"
    assert machine.play(**RED_HAT, **REPLACE)[:2] == (True, 0)


@pytest.mark.parametrize(
    ("distribution", "folder"),
    [
        ("RedHat", "rhel"),
        ("CentOS", "centos"),
        ("Fedora", "fedora"),
        ("Rocky", "rocky"),
        ("AlmaLinux", "alma"),
        ("OracleLinux", "oracle"),
    ],
)
def test_the_folder_of_each_red_hat_system_on_dockers_server(distribution: str, folder: str) -> None:
    names = yaml.safe_load((ROOT / "roles/docker_ce/vars/redhat.yml").read_text(encoding="utf-8"))
    template = jinja2.Environment().from_string(names["docker_ce_os_redhat_url"])
    facts = {"distribution": distribution}
    url = template.render(ansible_facts=facts, docker_ce_download_url="https://download.docker.com")
    assert url == f"https://download.docker.com/linux/{folder}"
