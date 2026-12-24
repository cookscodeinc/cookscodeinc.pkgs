# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""cookscodeinc.pkgs.nginx follows the role standards and takes its sites from the inventory (decided)."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROLE = Path(__file__).resolve().parents[1] / "roles/nginx"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def render(template: str, family: str = "debian", **values: Any) -> str:
    env = Environment(loader=FileSystemLoader(ROLE / "templates"), undefined=StrictUndefined, trim_blocks=True)
    context = {**load("defaults/main.yml"), **load(f"vars/{family}.yml")}
    context.update(
        nginx_domain_name="example.test",
        nginx_marker="# Managed by cookscodeinc.pkgs.nginx",
        nginx_user=context["nginx_os_user"],
        nginx_sites_include=context["nginx_os_sites_include"],
        nginx_modules_include=context["nginx_os_modules_include"],
    )
    context.update(values)
    return env.get_template(template).render(**context)


def site(**entry: Any) -> str:
    return render("nginx_site.j2", nginx_site={"name": "s", **entry})


def test_sites_come_from_the_inventory_not_the_role() -> None:
    assert load("defaults/main.yml")["nginx_sites"] == []
    assert not (ROLE / "vars/sites").exists()
    assert "nginx_sites" not in load("vars/main.yml")


@pytest.mark.parametrize("family", ["debian", "redhat", "archlinux"])
def test_os_family_names(family: str) -> None:
    names = load(f"vars/{family}.yml")
    assert all(name.startswith("nginx_os_") for name in names)
    combined = (ROLE / "vars/main.yml").read_text(encoding="utf-8")
    assert all(name in combined for name in names)
    conf = render("nginx.conf.j2", family)
    assert f"user {names['nginx_os_user']};" in conf
    assert conf.startswith("# Managed by cookscodeinc.pkgs.nginx")
    if names["nginx_os_sites_include"]:
        assert f"include {names['nginx_os_sites_include']};" in conf
    else:
        assert "sites-enabled" not in conf


@pytest.mark.parametrize(
    ("family", "removed"),
    [
        ("debian", ["nginx", "nginx-core", "nginx-common"]),
        ("redhat", ["nginx", "nginx-core"]),
        ("archlinux", ["nginx"]),
    ],
)
def test_the_packages_that_hold_the_program_are_removed(family: str, removed: list[str]) -> None:
    names = load(f"vars/{family}.yml")
    assert names.get("nginx_os_removal_pkg_names", names["nginx_os_pkg_names"]) == removed


def test_packages_go_through_pkg_manager() -> None:
    for state in ("install", "uninstall", "teardown"):
        text = (ROLE / f"tasks/state/{state}.yml").read_text(encoding="utf-8")
        assert "cookscodeinc.utils.pkg_manager" in text
        assert "ansible.builtin.package:" not in text
        assert "pkg_manager_remove_level" not in text  # a purge may delete all of /etc/nginx


def test_configure_is_numbered_like_kerberos() -> None:
    """Owner review 2026-12-16: configure/main.yml includes numbered steps."""
    steps = [t["ansible.builtin.include_tasks"] for t in load("tasks/configure/main.yml")]
    assert steps == ["01_main_config.yml", "02_sites.yml", "03_check.yml"]
    assert all((ROLE / "tasks/configure" / step).is_file() for step in steps)


def test_validation_runs_before_every_state() -> None:
    """Owner review 2026-12-16: tasks/preflight guards install, uninstall and teardown; it is not a configure step."""
    names = [t.get("ansible.builtin.include_tasks") for t in load("tasks/main.yml")]
    preflight = names.index("preflight/main.yml")
    assert preflight < min(names.index(f"state/{state}.yml") for state in ("install", "uninstall", "teardown"))
    assert "when" not in load("tasks/main.yml")[preflight]
    steps = [t["ansible.builtin.include_tasks"] for t in load("tasks/preflight/main.yml")]
    assert steps == ["01_state.yml", "02_inputs.yml", "03_site_files.yml"]
    assert "when" not in load("tasks/preflight/01_state.yml")[0]  # state and folders: every state
    (sites,) = load("tasks/preflight/02_inputs.yml")
    assert sites["when"] == "nginx_state | default('present') == 'present'"  # the sites: only when writing them
    (files,) = load("tasks/preflight/03_site_files.yml")
    assert files["when"] == "nginx_state | default('present') in ['present', 'teardown']"  # absent touches no file


def test_configuration_is_checked_before_nginx_starts() -> None:
    tasks = [t["name"] for t in load("tasks/state/install.yml")]
    assert tasks.index("Configure nginx") < tasks.index("Ensure nginx is started and enabled at boot")
    check = load("tasks/configure/03_check.yml")[0]["block"][0]
    assert check["ansible.builtin.command"]["argv"] == ["nginx", "-t"]


@pytest.mark.parametrize(
    ("server_name", "expected"),
    [
        ("_", "server_name _;"),
        ("cockpit", "server_name cockpit.example.test;"),
        ("files.example.org", "server_name files.example.org;"),
    ],
)
def test_server_names(server_name: str, expected: str) -> None:
    assert expected in site(server_name=server_name)


def test_static_and_proxy_sites() -> None:
    static = site(root="/var/www/html/pxe", autoindex="on")
    assert "root /var/www/html/pxe;" in static and "autoindex on;" in static
    proxy = site(server_name="cockpit", proxy_pass="https://127.0.0.1:9090", is_websocket=True)
    assert "proxy_pass https://127.0.0.1:9090;" in proxy
    assert 'proxy_set_header Connection "upgrade";' in proxy
    assert "root " not in proxy


def test_restricted_location_inside_a_public_site() -> None:
    """The case pxe_windows needs: a public folder with a few files only the install subnet may read."""
    text = site(
        root="/var/www/html",
        locations=[
            {"location_path": "/pub/", "autoindex": "on"},
            {
                "location_path": "~ ^/pub/(start\\.cmd|autounattend.*\\.xml)$",
                "restricted": True,
                "allowed_ips": ["192.0.2.0/24"],
            },
        ],
    )
    assert "location /pub/ {" in text
    secret = text.split("location ~ ^/pub/", 1)[1]
    assert "allow 192.0.2.0/24;" in secret and "deny all;" in secret
    assert text.count("server {") == 1


def test_site_files_carry_the_marker() -> None:
    assert site(root="/srv").startswith("# Managed by cookscodeinc.pkgs.nginx")


def test_every_default_is_specified_and_documented() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    readme = (ROLE / "README.md").read_text(encoding="utf-8")
    assert set(defaults) == set(options)
    for name, value in defaults.items():
        assert options[name]["default"] == value, name
        assert f"`{name}`" in readme, name


def test_the_known_site_keys_are_the_documented_ones() -> None:
    """vars/main.yml has the one list; the README's table, the comment in the defaults and the template follow it."""
    keys = load("vars/main.yml")
    site_only = set(keys["nginx_site_only_keys"])
    known = site_only | set(keys["nginx_location_keys"])
    readme = (ROLE / "README.md").read_text(encoding="utf-8")
    table = readme.split("### Site keys\n", 1)[1].split("\n### ", 1)[0]
    rows = [line.split("|")[1:3] for line in table.splitlines() if line.startswith("| `")]
    assert {key for names, _ in rows for key in re.findall(r"`(\w+)`", names)} == known
    (locations,) = [meaning for names, meaning in rows if "`locations`" in names]
    assert set(re.findall(r"`(\w+)`", locations.split(" except ", 1)[1])) == site_only
    comment = (ROLE / "defaults/main.yml").read_text(encoding="utf-8").split("Keys of an entry", 1)[1]
    assert known <= set(re.findall(r"\w+", comment.split("# Example:", 1)[0]))
    template = (ROLE / "templates/nginx_site.j2").read_text(encoding="utf-8")
    read = set(re.findall(r"\b(?:site|place|location)\.(\w+)", template))
    assert read - {"acme_root"} == known - {"name"}  # acme_root: only in a macro that nothing calls


@pytest.mark.parametrize(
    ("machine", "server_name", "root", "location"),
    [
        ("mixxx-server", "mixxx.example.test", "/var/www/mixxx", "/stream/"),
        ("plex-server", "plex.example.test", "/var/lib/plexmediaserver", "/"),
        ("pxeboot-server", "pxeboot.example.test", "/var/www/html/pxe", "/"),
        ("web-server", "_", "/var/www/html", "/"),
    ],
)
def test_vm_definitions_keep_their_sites(machine: str, server_name: str, root: str, location: str) -> None:
    """The VM definitions named a built-in site file before; now each passes that site itself, with the same values."""
    text = (ROLE.parent / f"vagrant/vars/vms/{machine}.yml").read_text(encoding="utf-8")
    (role,) = yaml.safe_load(text)["vagrant_roles"]
    (entry,) = role["vars"]["nginx_sites"]
    keys = load("vars/main.yml")
    assert set(entry) <= {*keys["nginx_site_only_keys"], *keys["nginx_location_keys"]}
    conf = render("nginx_site.j2", nginx_site=entry)
    for line in ("listen 80;", f"server_name {server_name};", f"root {root};", f"location {location} {{"):
        assert line in conf
    for line in ("autoindex on;", "autoindex_exact_size off;", "autoindex_localtime on;"):
        assert line in conf


def test_every_loop_names_its_variable_and_has_a_label() -> None:
    for path in sorted((ROLE / "tasks").rglob("*.yml")):
        tasks = yaml.safe_load(path.read_text(encoding="utf-8"))
        for task in tasks + [inner for outer in tasks for inner in outer.get("block", [])]:
            if any(key == "loop" or key.startswith("with_") for key in task):
                control = task.get("loop_control", {})
                assert control.get("loop_var", "").startswith("nginx_"), (path.name, task["name"])
                assert control.get("label"), (path.name, task["name"])
