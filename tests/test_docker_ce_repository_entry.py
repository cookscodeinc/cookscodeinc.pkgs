# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""docker_ce on a machine that already has another Docker, or Docker's repository, or both.

The role runs with real Ansible in a scratch folder that stands for the machine's root: its own tasks, handler, template
and filter run, and every file is really written. Stand-ins (STANDIN below): the modules for packages and services,
apt-get, dpkg-query and systemctl. They keep a list of installed packages, read the sources as apt does (two entries of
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

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
AS_ROOT = ROOT / "tests/data/bin/python-as-root"  # files owned by root are owned by the account running the tests
MODULES = ("package_facts", "package", "apt", "service_facts", "systemd", "service")
STANDIN = r'''
import json, os, re, sys
from pathlib import Path

root, state = Path(os.environ["ROOT"]), Path(os.environ["STATE"])
engine, socket = state / "engine", state / "socket-without-a-file"
installed = set(json.loads((state / "installed").read_text()))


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
    if name in ("package_facts", "package", "apt"):
        broken = apt_says()
        broken = broken if name == "apt" or "Conflicting" in broken else ""
    if broken:
        pass
    elif name == "package_facts":
        answer["ansible_facts"] = {"packages": {package: [{}] for package in installed}}
    elif name == "apt":
        (state / "refreshed").touch()
    elif name == "package" and "docker-ce" in args["name"] and not (state / "refreshed").exists():
        broken = "No package matching 'docker-ce' is available"
    elif name == "package":
        names = set(args["name"])
        answer["changed"] = packages(installed - names if args["state"] == "absent" else installed | names)
    elif name == "service_facts":
        there = {"docker.service": {}} if installed & {"docker-ce", "docker.io"} else {}
        answer["ansible_facts"] = {"services": there}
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


def apt_get():
    names = [name for name in sys.argv[2:] if not name.startswith("--")]
    (state / "exchange").write_text(json.dumps(names))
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
PROGRAMS = {"dpkg-query": "dpkg_query", "apt-get": "apt_get", "systemctl": "systemctl"}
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
OWN_TEXT = DEB822.replace("docker.asc", "docker-ce.asc").replace("debian/", "debian") + "Enabled: yes\n"
DOCUMENTATION = ["docker-doc"]
ENGINE = ["docker-compose", "docker-doc", "docker.io"]
DOCKER_CE = ["containerd.io", "docker-ce", "docker-ce-cli"]
REPLACE = {"docker_ce_replace_other_docker": True}
PUT_AWAY = [f"{step} docker.socket docker.service" for step in ("stop", "reset-failed")]


class Machine:
    def __init__(self, tmp: Path) -> None:
        self.tmp, self.root, self.state = tmp, tmp / "root", tmp / "state"
        self.main = self.root / "etc/apt/sources.list"
        self.directory = self.root / "etc/apt/sources.list.d"
        self.keys = self.root / "etc/apt/keyrings"
        self.config = self.root / "etc/docker/daemon.json"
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

    def play(self, *options: str, release: str = "12", **settings: Any) -> tuple[bool, int, str]:
        """Run the role: did it come through, how many steps changed something, what it said."""
        system = {
            "os_family": "Debian",
            "distribution": "Debian",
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
