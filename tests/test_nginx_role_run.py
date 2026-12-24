# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The nginx role run with real Ansible in a scratch folder that stands for /etc/nginx.

Every file and link is really written and removed. Stand-ins: the shared package role, the service and package_facts
modules and the `nginx` program (they record what was asked of them), and `sudo`: the play itself does not ask for root,
and the service and nginx answer only to a task that does. Files are not given to root.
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
AS_ROOT = Path(__file__).resolve().parent / "data/bin/python-as-root"
MARKER = "# Managed by cookscodeinc.pkgs.nginx"
STANDIN = """#!/usr/bin/python3
# WANT_JSON
import json, os, sys
from pathlib import Path
name = %r
args = {k: v for k, v in json.load(open(sys.argv[1])).items() if not k.startswith("_ansible")}
etc, package = Path(os.environ["ETC"]), Path(os.environ["ETC"] + ".installed")
installed = package.read_text().split() if package.exists() else []
answer = {"changed": False}
if name == "service" and "AS_ROOT" not in os.environ:
    print(json.dumps({"failed": True, "msg": "Interactive authentication required"}))
    sys.exit()
if name == "package_facts":
    answer["ansible_facts"] = {"packages": {name: [{}] for name in installed}}
else:
    with open(os.environ["RECORD"], "a") as record:
        record.write(json.dumps([name, args]) + "\\n")
if name == "packages":
    # Like Ubuntu 22.04: nginx pulls in nginx-core (the program) and nginx-common (the service, /etc/nginx).
    left = [name for name in installed if name not in args["names"]]
    if args["state"] == "present":
        left = ["nginx", "nginx-common", "nginx-core"]
    answer["changed"] = left != installed
    package.write_text(" ".join(left))
    if args["state"] == "present" and not (etc / "sites-available/default").exists():
        for folder in ("sites-available", "sites-enabled"):
            (etc / folder).mkdir(parents=True, exist_ok=True)
        (etc / "sites-available/default").write_text("the package's example site")
        (etc / "sites-enabled/default").symlink_to(etc / "sites-available/default")
print(json.dumps(answer))
"""
SUDO = """#!/bin/sh
# sudo OPTIONS /bin/sh -c COMMAND
while [ "$1" != /bin/sh ]; do shift; done
AS_ROOT=yes exec "$@"
"""
NGINX = """#!/bin/sh
if [ -z "$AS_ROOT" ]; then echo "nginx: [emerg] permission denied" >&2; exit 1; fi
echo "[\\"nginx\\", \\"$*\\"]" >> "$RECORD"
if [ -e "$ETC.kill" ]; then kill -9 "$(cat "$ETC.pid")"; fi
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
        for name, text in (("nginx", NGINX), ("sudo", SUDO)):
            (tmp / "bin" / name).write_text(text)
            (tmp / "bin" / name).chmod(0o755)

    def keep(self) -> None:
        """Remember this host as it is now: every file and link with its times."""
        shutil.copytree(self.tmp, self.tmp.with_name("kept"), symlinks=True)

    def back(self) -> None:
        """The host of keep() again, in the same place, whatever a test did to it since."""
        shutil.rmtree(self.tmp)
        shutil.copytree(self.tmp.with_name("kept"), self.tmp, symlinks=True)

    def run(self, state: str, sites: list[dict[str, Any]] | None = None, *, fails: bool = False) -> list[Any]:
        """Run the role; returns what the stand-ins were asked, in order."""
        return self.run_machines(state, {"localhost": sites or []}, fails=fails)

    def run_machines(self, state: str, machines: dict[str, list[dict[str, Any]]], *, fails: bool = False) -> list[Any]:
        """One run of the role for several machines, each with its own sites. They all have this one host's files, so this
        is for runs that must change nothing."""
        self.record.write_text("")
        values = {"ansible_python_interpreter": str(AS_ROOT), "nginx_state": state}
        hosts = {name: {"nginx_sites": sites} for name, sites in machines.items()}
        (self.tmp / "inventory.json").write_text(json.dumps({"all": {"hosts": hosts}}, sort_keys=True))
        tasks = [{"ansible.builtin.include_role": {"name": "cookscodeinc.pkgs.nginx"}}]
        play = [{"hosts": "all", "gather_facts": True, "gather_subset": ["!all"], "vars": values, "tasks": tasks}]
        (self.tmp / "play.yml").write_text(yaml.safe_dump(play))
        env = {
            **os.environ,
            # The interpreter's python3 is the one of the Ansible that runs here.
            "PATH": f"{self.tmp}/bin:{Path(sys.executable).parent}:{os.environ['PATH']}",
            "ANSIBLE_BECOME_ALLOW_SAME_USER": "True",
            "ANSIBLE_COLLECTIONS_PATH": str(self.tmp / "coll"),
            "ANSIBLE_LIBRARY": str(self.tmp / "library"),
            "ANSIBLE_LOCALHOST_WARNING": "False",
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_NOCOWS": "1",
            "ANSIBLE_PIPELINING": "True",
            "ETC": str(self.etc),
            "RECORD": str(self.record),
        }
        playbook = str(Path(sys.executable).parent / "ansible-playbook")
        command = [playbook, "-i", str(self.tmp / "inventory.json"), "-c", "local", str(self.tmp / "play.yml")]
        pipes = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
        with subprocess.Popen(command, text=True, env=env, **pipes) as process:
            Path(f"{self.etc}.pid").write_text(str(process.pid))
            self.output = process.communicate()[0]
        assert (process.returncode != 0) is fails, self.output
        self.changed = sum(map(int, re.findall(r"changed=(\d+)", self.output)))
        return [json.loads(line) for line in self.record.read_text().splitlines()]

    def packages(self) -> list[str]:
        return Path(f"{self.etc}.installed").read_text().split()

    def site(self, name: str) -> str:
        """A written site without its two comment lines, every run of white space as one blank."""
        lines = (self.etc / f"sites-available/{name}.conf").read_text().splitlines()
        assert lines[0] == MARKER
        return " ".join(" ".join(lines[2:]).split())

    def files(self) -> set[str]:
        return {str(p.relative_to(self.etc)) for p in self.etc.rglob("*") if not p.is_dir()}


INSTALL = ["packages", {"names": ["nginx"], "state": "present", "level": "standard"}]
REMOVE = ["packages", {"names": ["nginx", "nginx-core", "nginx-common"], "state": "absent", "level": "standard"}]
CHECK = ["nginx", "-t"]
START = ["service", {"name": "nginx", "state": "started", "enabled": True}]
STOP = ["service", {"name": "nginx", "state": "stopped", "enabled": False}]
RELOAD = ["service", {"name": "nginx", "state": "reloaded"}]
FILES = {"sites-available/files.conf", "sites-enabled/files.conf"}
PANEL = {"sites-available/panel.conf", "sites-enabled/panel.conf"}
FOREIGN = "sites-available/foreign.conf"


def installed(folder: Path) -> Host:
    """A host where the role put two sites, beside a site file somebody else wrote."""
    host = Host(folder)
    (host.etc / "sites-available").mkdir(parents=True)
    (host.etc / FOREIGN).write_text("server { listen 81; }\n")
    assert host.run("present", SITES) == [INSTALL, CHECK, START, RELOAD]
    return host


@pytest.fixture(scope="module")
def after_the_role(tmp_path_factory: pytest.TempPathFactory) -> Host:
    folder = tmp_path_factory.mktemp("installed") / "host"
    folder.mkdir()
    made = installed(folder)
    made.keep()
    return made


@pytest.fixture
def host(after_the_role: Host) -> Host:
    """Every test begins with the same first run of the role. They share that run: this is the host as it left it,
    whatever the test before did."""
    after_the_role.back()
    return after_the_role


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


def test_the_nginx_conf_that_is_replaced_is_kept(host: Host) -> None:
    """Once for each change, beside the new one, and through teardown."""
    conf = host.etc / "nginx.conf"
    conf.write_text("# changed by hand\n")
    assert host.run("present", SITES) == [INSTALL, CHECK, START, RELOAD]
    assert conf.read_text().startswith(MARKER + "\n")
    (copy,) = host.etc.glob("nginx.conf?*")
    assert re.fullmatch(r"nginx\.conf\.\d+\.[\d-]+@[\d:]+~", copy.name)
    assert copy.read_text() == "# changed by hand\n"
    assert host.run("present", SITES) == [INSTALL, CHECK, START]
    host.run("teardown")
    assert host.files() == {"nginx.conf", copy.name, "sites-available/default", FOREIGN}


CLIENTS = {"restricted": True, "allowed_ips": ["192.0.2.0/24"]}
OTHERS = {"restricted": True, "allowed_ips": ["198.51.100.7"], "allowed_subnet": "203.0.113.0/24"}
PHP = {"fastcgi_pass": "unix:/run/php/php-fpm.sock"}
LIMIT = "allow 192.0.2.0/24; deny all; "
PHP_LINES = (
    "include fastcgi_params; fastcgi_split_path_info ^(.+\\.php)(/.+)$; fastcgi_pass unix:/run/php/php-fpm.sock; "
    "fastcgi_index index.php; fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name; "
)
FILE_LINES = "autoindex on; autoindex_exact_size off; autoindex_localtime on; "


def test_client_limits_reach_everything_a_site_answers(host: Host) -> None:
    """On the site the limit stands before the first location, where nginx hands it down to all of them."""
    host.run(
        "present",
        [
            {"name": "php", "root": "/srv/app", **CLIENTS, **PHP},
            {
                "name": "places",
                **CLIENTS,
                "locations": [{"location_path": "/"}, {"location_path": "/admin/", **OTHERS}],
            },
            {"name": "folder", **CLIENTS, "location_path": "/private/"},
            {"name": "proxy", **CLIENTS, "proxy_pass": "http://127.0.0.1:9090"},
        ],
    )
    head = "server { listen 80; server_name _; " + LIMIT
    assert host.site("php") == f"{head}root /srv/app; location ~ \\.php$ {{ {PHP_LINES}}} }}"
    assert host.site("places") == (
        f"{head}root /var/www/html; location / {{ {FILE_LINES}}} "
        f"location /admin/ {{ allow 198.51.100.7; allow 203.0.113.0/24; deny all; {FILE_LINES}}} }}"
    )
    assert host.site("folder") == f"{head}root /var/www/html; location /private/ {{ {FILE_LINES}}} }}"
    assert host.site("proxy").startswith(f"{head}location / {{ proxy_pass http://127.0.0.1:9090; ")


def test_php_and_limits_inside_locations(host: Host) -> None:
    """PHP in an entry of locations runs; it is not a folder that hands out the programs' text."""
    places = [
        {"location_path": "/", "autoindex": "off"},
        {"location_path": "~ ^/admin/.*\\.php$", **PHP, **CLIENTS},
        {"location_path": "~ ^/admin/", **CLIENTS},
        {"location_path": "~ \\.php$", **PHP},
        {"location_path": "/api/", "proxy_pass": "http://127.0.0.1:9090"},
        {"location_path": "= /old", "redirect_target": "/new"},
    ]
    host.run("present", [{"name": "app", "root": "/srv/app", "locations": places}])
    text = host.site("app")
    assert text.startswith("server { listen 80; server_name _; root /srv/app; location / { autoindex off; ")
    assert f"location ~ ^/admin/.*\\.php$ {{ {LIMIT}{PHP_LINES}}} " in text
    assert f"location ~ ^/admin/ {{ {LIMIT}{FILE_LINES}}} " in text
    assert f"location ~ \\.php$ {{ {PHP_LINES}}} " in text
    assert "location /api/ { proxy_pass http://127.0.0.1:9090; " in text
    assert text.endswith("location = /old { return 301 /new; } }")


def in_locations(*places: dict[str, Any]) -> dict[str, Any]:
    return {"locations": list(places)}


# The settings of a site named "leaky", and what the refusal says.
MORE_OPEN: dict[str, tuple[dict[str, Any], str]] = {
    "unknown-keys": (
        {"restrict": True, "allowed_ip": ["192.0.2.0/24"], "root": "/srv/app"},
        "Site leaky: the role does not know allowed_ip, restrict here.",
    ),
    "unknown-key-in-a-location": (
        in_locations({"location_path": "/"}, {"location_path": "/a/", "restrict": True}),
        "Site leaky /a/: the role does not know restrict here.",
    ),
    "site-key-in-a-location": (
        in_locations({"location_path": "/a/", "root": "/srv/private"}),
        "Site leaky /a/: the role does not know root here.",
    ),
    "no-clients": ({"restricted": True}, "clients go together"),
    "empty-list": ({"restricted": True, "allowed_ips": []}, "clients go together"),
    "clients-without-restricted": ({"allowed_subnet": "192.0.2.0/24"}, "clients go together"),
    "clients-not-a-list": ({"restricted": True, "allowed_ips": "192.0.2.1"}, "clients go together"),
    "location-no-clients": (in_locations({"location_path": "/a/", "restricted": True}), "clients go together"),
    "limited-redirect": ({**CLIENTS, "redirect_target": "/new"}, "redirect every client"),
    "redirect-in-a-limited-site": (
        {**CLIENTS, **in_locations({"location_path": "/a/", "redirect_target": "/new"})},
        "redirect every client",
    ),
    "php-beside-locations": ({**PHP, **in_locations({"location_path": "/a/", **CLIENTS})}, "has fastcgi_pass"),
    "two-at-once": ({**PHP, "proxy_pass": "http://127.0.0.1:1"}, "has proxy_pass, fastcgi_pass"),
    "no-path": (in_locations(CLIENTS), "needs a location_path"),
    "open-pattern-beside-limited-path": (
        in_locations({"location_path": "/admin/", **CLIENTS}, {"location_path": "~ \\.php$", **PHP}),
        "answers from the open one",
    ),
    "open-pattern-first": (
        in_locations({"location_path": "~ \\.php$", **PHP}, {"location_path": "~ ^/admin/", **CLIENTS}),
        "answers from the open one",
    ),
    "open-final-path": (
        in_locations({"location_path": "~ ^/pub/private/", **CLIENTS}, {"location_path": "^~ /pub/"}),
        "answers from the open one",
    ),
}


@pytest.fixture(scope="module")
def refused(after_the_role: Host) -> tuple[bool, dict[str, str]]:
    """All of them in one run, each on a machine of its own, beside a site that is in order. Whether the host is as it was
    and nothing was asked of the stand-ins; what Ansible said about each machine, with its line of the recap."""
    host = after_the_role
    host.back()
    before = host.files()
    machines = {case: [SITES[0], {"name": "leaky", **settings}] for case, (settings, _) in MORE_OPEN.items()}
    asked = host.run_machines("present", machines, fails=True)
    # What Ansible says about a machine starts with "failed: [its name]" or another word for the result.
    parts = re.split(r"\n(?=\w+: \[|\[|\n)", host.output)
    recap = dict(re.findall(r"^(\S+) +: (ok=.*)$", host.output, re.MULTILINE))
    said = {case: "\n".join(p for p in parts if re.match(rf"\w+: \[{case}\]", p)) for case in MORE_OPEN}
    return asked == [] and host.files() == before, {case: f"{said[case]}\n{recap[case]}" for case in MORE_OPEN}


@pytest.mark.parametrize("case", MORE_OPEN)
def test_a_site_more_open_than_its_settings_is_refused(refused: tuple[bool, dict[str, str]], case: str) -> None:
    untouched, said = refused
    message = " ".join(said[case].split())
    assert "Site leaky" in message and MORE_OPEN[case][1] in message
    assert " changed=0 " in message and " failed=1 " in message
    assert untouched


@pytest.mark.parametrize("place", ["sites-available", "sites-enabled", "link"])
def test_somebody_elses_file_with_the_name_of_a_site_stops_the_run(host: Host, place: str) -> None:
    """Nothing is changed, not even the site beside it; once the file is moved away the run goes through."""
    path = host.etc / ("sites-enabled" if place == "link" else place) / "shop.conf"
    if place == "link":
        path.symlink_to(host.etc / FOREIGN)
    else:
        path.write_text("server { listen 82; }\n")
    before = {name: (host.etc / name).read_text() for name in host.files()}
    sites = [{**SITES[0], "root": "/srv/new"}, {"name": "shop", "server_name": "shop"}]
    assert host.run("present", sites, fails=True) == []
    assert f"{path}: a site in nginx_sites has this name" in " ".join(host.output.split())
    assert {name: (host.etc / name).read_text() for name in host.files()} == before
    path.rename(host.tmp / "shop.conf")
    if place == "sites-available":  # its link still names the place the role now writes to
        (host.etc / "sites-enabled/shop.conf").symlink_to("../sites-available/shop.conf")
    assert host.run("present", sites) == [INSTALL, CHECK, START, RELOAD]
    assert "root /srv/new;" in host.site("files")
    assert (host.etc / "sites-enabled/shop.conf").read_text().startswith(MARKER)


def test_a_file_that_quotes_the_roles_line_is_somebody_elses(host: Host) -> None:
    """The role's line counts only as the first one, and there it counts in every text encoding."""
    path = host.etc / "sites-available/quote.conf"
    text = f"# f\u00fcr sp\u00e4ter\nserver {{ listen 82; }}\n{MARKER}\n".encode("latin-1")
    path.write_bytes(text)
    assert host.run("present", [*SITES, {"name": "quote"}], fails=True) == []
    assert f"{path}: a site in nginx_sites has this name" in " ".join(host.output.split())
    own = host.etc / "sites-available/panel.conf"
    own.write_bytes(own.read_bytes() + b"# f\xfcr\n")
    assert host.run("present", SITES) == [INSTALL, CHECK, START, RELOAD]
    assert b"\xfc" not in own.read_bytes()
    host.run("teardown")
    assert host.files() == {"nginx.conf", "sites-available/default", FOREIGN, "sites-available/quote.conf"}
    assert path.read_bytes() == text


@pytest.mark.parametrize(
    ("link", "target"),
    [
        ("sites-enabled/alias", "../sites-available/panel.conf"),
        ("sites-enabled/alias.conf", "panel.conf"),
        ("conf.d/alias.conf", "../sites-available/panel.conf"),
    ],
)
def test_a_site_file_that_somebody_elses_link_needs_is_not_removed(host: Host, link: str, target: str) -> None:
    """nginx refuses everything when a link it includes points at nothing, so the run stops before it removes the file."""
    path = host.etc / link
    path.parent.mkdir(exist_ok=True)
    path.symlink_to(target)
    before = host.files()
    for state, sites in (("present", SITES[:1]), ("teardown", None)):
        assert host.run(state, sites, fails=True) == []
        message = " ".join(host.output.split())
        assert f"{path}: the role did not make this link" in message
        assert f"this run removes ({host.etc}/sites-available/panel.conf)" in message
        assert host.files() == before and host.changed == 0
    assert host.run("present", SITES) == [INSTALL, CHECK, START]  # nothing goes, nothing breaks
    path.rename(path.with_name(".alias.off"))  # nginx does not read this one
    (host.etc / "sites-enabled/second-name").symlink_to("../sites-available/files.conf")  # that file stays
    assert host.run("present", SITES[:1]) == [INSTALL, CHECK, START, RELOAD]
    assert not (host.etc / "sites-available/panel.conf").exists()
    assert (host.etc / "sites-enabled/second-name").exists()


@pytest.mark.parametrize("state", ["present", "teardown"])
def test_a_link_somebody_pointed_at_another_file_stays(host: Host, state: str) -> None:
    link = host.etc / "sites-enabled/panel.conf"
    link.unlink()
    link.symlink_to(host.etc / FOREIGN)
    host.run(state, SITES[:1])
    assert link.resolve() == (host.etc / FOREIGN).resolve()
    assert not (host.etc / "sites-available/panel.conf").exists()
    assert (host.etc / "sites-enabled/files.conf").exists() is (state == "present")


def test_a_plain_file_in_the_place_of_the_example_site_stays(host: Host) -> None:
    default = host.etc / "sites-enabled/default"
    default.write_text("server { listen 83; }\n")
    assert host.run("present", SITES) == [INSTALL, CHECK, START]
    assert default.read_text() == "server { listen 83; }\n" and host.changed == 0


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


def test_nginx_reloads_after_a_run_that_was_killed_before_the_check(host: Host) -> None:
    """The killed run wrote the site and got no further, so the next one changes no file."""
    Path(f"{host.etc}.kill").touch()
    host.run("present", SITES[:1], fails=True)
    Path(f"{host.etc}.kill").unlink()
    assert host.files() == {"nginx.conf", "sites-available/default", ".cookscodeinc-reload-pending", FOREIGN, *FILES}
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
    assert host.run("absent") == [STOP, REMOVE]
    assert host.packages() == []
    assert host.files() == before
    assert host.run("absent") == []
    assert host.changed == 0


def test_absent_finishes_a_removal_that_left_the_program(host: Host) -> None:
    """The role once removed the package nginx alone, which leaves the program on Ubuntu 22.04."""
    Path(f"{host.etc}.installed").write_text("nginx-common nginx-core")
    assert host.run("absent") == [STOP, REMOVE]
    assert host.packages() == []


def test_teardown_removes_what_the_role_wrote(host: Host) -> None:
    """Never a purge: on Debian and Ubuntu that may take all of /etc/nginx, and with it somebody else's site."""
    assert host.run("teardown") == [STOP, REMOVE]
    assert host.packages() == []
    assert host.files() == {"nginx.conf", "sites-available/default", FOREIGN}
    host.run("teardown")
    assert host.changed == 0
