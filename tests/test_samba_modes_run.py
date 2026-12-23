# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Samba role's file server modes run with real Ansible in a scratch folder that stands for the machine's root.

Every file is really written. Stand-ins: the package, service, user and group modules and the Samba programs (they
record how they were called and keep a little state, such as "this host has joined"); files are not given to root.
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

ROLES = Path(__file__).resolve().parents[1] / "roles"
MODULES = ("package", "package_facts", "service_facts", "service", "systemd", "group", "user")
MODULE = """#!/usr/bin/python3
# WANT_JSON
import json, os, sys
name = %r
args = {k: v for k, v in json.load(open(sys.argv[1])).items() if not k.startswith("_ansible")}
answer = {"changed": False}
if name == "package_facts":
    answer["ansible_facts"] = {"packages": {"sssd": [{}]}}
elif name == "service_facts":
    answer["ansible_facts"] = {"services": {}}
else:
    with open(os.environ["RECORD"], "a") as record:
        record.write(json.dumps([name, args]) + "\\n")
print(json.dumps(answer))
"""
PROGRAM = """#!%s
import json, os, sys
from pathlib import Path
name, args, root = Path(sys.argv[0]).name, sys.argv[1:], Path(os.environ["ROOT"])
given = "" if sys.stdin.isatty() else sys.stdin.read()
with open(os.environ["RECORD"], "a") as record:
    record.write(json.dumps([name, args, given] if given else [name, args]) + "\\n")
conf, state = root / "etc/samba/smb.conf", root / "state"
state.mkdir(exist_ok=True)
call = " ".join(args)
if name == "testparm":
    text = conf.read_text()
    print("ACTIVE DIRECTORY DOMAIN CONTROLLER" if "active directory domain controller" in text else "STANDALONE")
elif name == "samba-tool" and args[0] == "domain":
    if conf.exists():
        sys.exit("ERROR: smb.conf already exists")
    conf.write_text("server role = active directory domain controller\\n")
    (root / "var/lib/samba/private").mkdir(parents=True, exist_ok=True)
    (root / "var/lib/samba/private/krb5.conf").write_text("written by samba-tool\\n")
elif name == "net" and call == "ads testjoin":
    sys.exit(0 if (state / "joined").exists() else 255)
elif name == "net" and call.startswith("ads join"):
    (state / "joined").touch()
elif name == "net" and call == "ads keytab create":
    (root / "etc/samba.keytab").write_text("keys")
elif name == "adcli":
    if args[0] == "testjoin":
        sys.exit(0 if (state / "joined").exists() else 1)
    (state / "joined").touch()
elif name == "pdbedit":
    sys.exit(0 if (state / "samba-user").exists() else 1)
elif name == "smbpasswd" and "-a" in args:
    (state / "samba-user").touch()
elif name == "smbpasswd" and "-w" in args:
    print("Setting stored password for the directory's manager")
"""
PROGRAMS = ("testparm", "samba-tool", "net", "adcli", "pdbedit", "smbpasswd")
SECRET = "Example-Secret-1"


class Machine:
    def __init__(self, tmp: Path) -> None:
        self.tmp, self.root, self.record = tmp, tmp / "root", tmp / "record"
        company = tmp / "coll/ansible_collections/cookscodeinc"
        for role in ("samba", "sssd", "systemd_resolved"):
            shutil.copytree(ROLES / role, company / "pkgs/roles" / role, ignore=shutil.ignore_patterns("molecule"))
        for path in (company / "pkgs/roles").rglob("*.yml"):
            if path.parent.name == "meta":
                continue
            text = re.sub(r"(?<![\w/}])/(etc|var|run|srv)(?=/)", rf"{self.root}/\1", path.read_text(encoding="utf-8"))
            for module in MODULES:
                text = text.replace(f"ansible.builtin.{module}:\n", f"ansible.legacy.standin_{module}:\n")
            text = re.sub(r"^ +(owner|group): .*\n", "", text, flags=re.M)
            path.write_text(text.replace('mode: "0600" }', 'mode: "0700" }'), encoding="utf-8")  # only root opens those
        packages = company / "utils/roles/pkg_manager/tasks/main.yml"
        packages.parent.mkdir(parents=True)
        packages.write_text('- name: "Stand-in"\n  ansible.builtin.debug:\n    msg: "ok"\n')
        for folder in ("bin", "library", "root/etc/samba", "root/etc/default", "root/etc/systemd"):
            (tmp / folder).mkdir(parents=True)
        for module in MODULES:
            (tmp / f"library/standin_{module}.py").write_text(MODULE % module)
        for program in PROGRAMS:
            (tmp / "bin" / program).write_text(PROGRAM % sys.executable)
            (tmp / "bin" / program).chmod(0o755)
        self.conf = self.root / "etc/samba/smb.conf"

    def run(self, role: str, **variables: Any) -> list[Any]:
        """Run the role; returns the programs and services it called, in order."""
        self.record.write_text("")
        values = {
            "ansible_become": False,
            "ansible_python_interpreter": sys.executable,
            "ansible_hostname": "files",
            "ansible_fqdn": "files.example.com",
            "ansible_default_ipv4": {"interface": "eth0", "address": "192.0.2.10"},
            **variables,
        }
        tasks = [{"ansible.builtin.include_role": {"name": f"cookscodeinc.pkgs.{role}"}}]
        play = [{"hosts": "all", "gather_facts": True, "gather_subset": ["!all"], "vars": values, "tasks": tasks}]
        (self.tmp / "play.yml").write_text(yaml.safe_dump(play))
        env = {
            **os.environ,
            "PATH": f"{self.tmp}/bin:{os.environ['PATH']}",
            "ANSIBLE_COLLECTIONS_PATH": str(self.tmp / "coll"),
            "ANSIBLE_LIBRARY": str(self.tmp / "library"),
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_NOCOWS": "1",
            "ROOT": str(self.root),
            "RECORD": str(self.record),
        }
        playbook = str(Path(sys.executable).parent / "ansible-playbook")
        command = [playbook, "-i", "files.example.com,", "-c", "local", str(self.tmp / "play.yml")]
        result = subprocess.run(command, capture_output=True, text=True, check=False, env=env)
        assert result.returncode == 0, result.stdout + result.stderr
        assert SECRET not in result.stdout + result.stderr
        self.changed = int(re.search(r"changed=(\d+)", result.stdout).group(1))
        done = [json.loads(line) for line in self.record.read_text().splitlines()]
        return [entry for entry in done if entry[0] not in ("package", "group", "user")]


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


def services(done: list[Any]) -> list[tuple[str, str]]:
    return [(args["name"], args["state"]) for name, args, *_ in done if name == "systemd" and "state" in args]


FILE_SERVICES = ("smbd", "nmbd", "winbind")


def test_standalone_server_with_its_own_password_database(machine: Machine) -> None:
    mode = {"samba_deployment_mode": "standalone", "samba_admin_password": SECRET}
    done = machine.run("samba", **mode)
    assert ["smbpasswd", ["-s", "-a", "admin"], f"{SECRET}\n{SECRET}\n"] in done
    assert not [entry for entry in done if entry[0] == "smbpasswd" and "-w" in entry[1]]
    assert services(done) == [(name, "restarted") for name in FILE_SERVICES]
    conf = machine.conf.read_text()
    for line in ("server role = standalone server", "passdb backend = tdbsam", "map to guest = never"):
        assert line in conf
    assert "realm" not in conf and "keytab" not in conf and SECRET not in conf
    done = machine.run("samba", **mode)
    assert machine.changed == 0
    assert services(done) == [(name, "started") for name in FILE_SERVICES]
    assert not [entry for entry in done if entry[0] == "smbpasswd" and "-a" in entry[1]]


def test_standalone_server_with_openldap_and_kerberos(machine: Machine) -> None:
    done = machine.run(
        "samba",
        samba_deployment_mode="standalone",
        samba_standalone_passdb="ldapsam",
        samba_standalone_kerberos=True,
        samba_ldap_host="ldap.example.com",
        samba_ldap_secret=SECRET,
    )
    assert ["smbpasswd", ["-w", SECRET]] in done
    assert not [entry for entry in done if entry[0] == "pdbedit" or "-a" in entry[1]]
    conf = machine.conf.read_text()
    for line in (
        "passdb backend = ldapsam:ldaps://ldap.example.com:636",
        "ldap suffix = dc=example,dc=com",
        "realm = EXAMPLE.COM",
        "kerberos method = dedicated keytab",
        f"dedicated keytab file = {machine.root}/etc/samba.keytab",
    ):
        assert line in conf
    assert SECRET not in conf


def test_member_server_joins_the_domain_once(machine: Machine) -> None:
    mode = {
        "samba_deployment_mode": "ads_member",
        "samba_ads_member_join": True,
        "samba_admin_user": "Administrator",
        "samba_admin_password": SECRET,
    }
    done = machine.run("samba", **mode)
    calls = [args for name, args, *_ in done if name == "net"]
    assert calls == [["ads", "testjoin"], ["ads", "join", "-U", f"Administrator%{SECRET}"], ["ads", "keytab", "create"]]
    assert (machine.root / "etc/samba.keytab").exists()
    assert services(done) == [(name, "restarted") for name in FILE_SERVICES]
    assert [args for name, args, *_ in machine.run("samba", **mode) if name == "net"] == [["ads", "testjoin"]]
    assert machine.changed == 0


def test_member_server_does_not_join_unless_asked(machine: Machine) -> None:
    done = machine.run("samba", samba_deployment_mode="ads_member")
    assert not [entry for entry in done if entry[0] == "net"]


def test_first_domain_controller_is_provisioned_once(machine: Machine) -> None:
    mode = {
        "samba_deployment_mode": "addc",
        "samba_primary_dc": "files.example.com",
        "samba_admin_password": SECRET,
        "samba_addc_provision_groups": [],
        "samba_addc_provision_users": [],
    }
    machine.conf.write_text("the package's smb.conf\n")
    done = machine.run("samba", **mode)
    provision = [args for name, args, *_ in done if name == "samba-tool"]
    assert len(provision) == 1 and provision[0][:3] == ["domain", "provision", "--use-rfc2307"]
    assert (machine.root / "etc/samba/smb.conf.pre-addc").read_text() == "the package's smb.conf\n"
    assert (machine.root / "etc/krb5.conf").read_text() == "written by samba-tool\n"
    assert services(done)[:3] == [(name, "stopped") for name in FILE_SERVICES]
    assert services(done)[3] == ("samba-ad-dc", "started")
    assert "realm = EXAMPLE.COM" in machine.conf.read_text()
    assert "search example.com" in (machine.root / "etc/resolv.conf").read_text()
    assert not [entry for entry in machine.run("samba", **mode) if entry[0] == "samba-tool"]
    assert machine.changed == 0


SSSD_AD = {
    "sssd_id_provider": "ad",
    "sssd_auth_provider": "ad",
    "sssd_ad_ldap_id_mapping": False,
    "sssd_manage_ldap_keys": False,
    "sssd_enable_pam": False,
}


def sssd_steps(done: list[Any]) -> list[str]:
    """The join and every start of an SSSD service, in order."""
    steps = []
    for name, args, *_ in done:
        if name == "adcli":
            steps.append(args[0])
        elif name in ("service", "systemd") and args.get("state") == "started":
            steps.append(f"start {args['name']}")
    return steps


def test_client_joins_the_domain_before_sssd_starts(machine: Machine) -> None:
    """SSSD's AD provider needs the machine key the join writes."""
    mode = {**SSSD_AD, "sssd_ad_join": True, "sssd_ad_join_password": SECRET}
    done = machine.run("sssd", **mode)
    assert sssd_steps(done)[:3] == ["testjoin", "join", "start sssd"]
    (join,) = [entry for entry in done if entry[0] == "adcli" and entry[1][0] == "join"]
    assert join[2] == SECRET + "\n" and SECRET not in " ".join(join[1])
    assert "ldap_id_mapping = false" in (machine.root / "etc/sssd/sssd.conf").read_text()
    assert sssd_steps(machine.run("sssd", **mode))[:2] == ["testjoin", "start sssd"]
    assert machine.changed == 0


def test_client_that_does_not_join_starts_sssd_as_before(machine: Machine) -> None:
    for provider in (
        SSSD_AD,
        {**SSSD_AD, "sssd_id_provider": "ldap", "sssd_auth_provider": "krb5", "sssd_ad_join": True},
    ):
        steps = sssd_steps(machine.run("sssd", **provider))
        assert steps[0] == "start sssd" and steps.count("start sssd") == 1
        assert not {"testjoin", "join"} & set(steps)
