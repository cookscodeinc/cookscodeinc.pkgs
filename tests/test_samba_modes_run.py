# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Samba role's file server modes run with real Ansible in a scratch folder that stands for the machine's root.

Every file is really written. Stand-ins: the package, service, user, group and mount modules and the Samba programs
(they record how they were called and keep a little state, such as "this host has joined"); files are not given to root,
and the step that makes a share's folder knows only the accounts the role made.
The programs read passwords as the real ones do: from the terminal or standard input (samba-tool user, smbpasswd), or from
the open file PASSWD_FD names (net ads join, samba-tool domain join). Each looks for passwords in the list of running
processes, where every user of a host can read them.
"""

import hashlib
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
MODULES = ("package", "package_facts", "service_facts", "service", "systemd", "group", "user", "apt")
MODULE = """#!/usr/bin/python3
# WANT_JSON
import json, os, sys
name = %r
args = {k: v for k, v in json.load(open(sys.argv[1])).items() if not k.startswith("_ansible")}
answer = {"changed": False}
if name == "package_facts":
    answer["ansible_facts"] = {"packages": {"sssd": [{}], "samba": [{}]}, **json.loads(os.environ["FACTS"])}
elif name == "service_facts":
    answer["ansible_facts"] = {"services": {}}
else:
    with open(os.environ["RECORD"], "a") as record:
        record.write(json.dumps([name, args]) + "\\n")
account = os.path.join(os.environ["ROOT"], "state", "account-" + str(args.get("owner", args.get("name"))))
if name == "user":
    open(account, "w").close()
elif name == "share_folder":
    if not os.path.exists(account):
        answer = {"failed": True, "msg": "chown failed: failed to look up user " + args["owner"]}
    elif not os.path.isdir(args["path"]):
        os.makedirs(args["path"])
        answer["changed"] = True
if name == "apt" and args.get("purge") and args.get("autoremove"):  # krb5-config goes too, and deletes its file
    krb5 = os.path.join(os.environ["ROOT"], "etc/krb5.conf")
    if os.path.lexists(krb5):
        os.remove(krb5)
if name == "systemd":  # keeps masks as systemd does, and refuses to start a masked service
    state = os.path.join(os.environ["ROOT"], "state")
    os.makedirs(state, exist_ok=True)
    mask = os.path.join(state, "masked-" + args["name"])
    if args.get("masked") is True:
        open(mask, "w").close()
    elif args.get("masked") is False and os.path.exists(mask):
        os.remove(mask)
        answer["changed"] = True
    if args.get("state") in ("started", "restarted") and os.path.exists(mask):
        answer = {"failed": True, "msg": "Unit " + args["name"] + ".service is masked."}
    if "state" in args and os.path.exists(os.path.join(state, "missing-" + args["name"])):
        answer = {"failed": True, "msg": "Could not find the requested service " + args["name"] + ": host"}
print(json.dumps(answer))
"""
PROGRAM = """#!%s
import json, os, sys
from getpass import getpass
from pathlib import Path
name, args, root = Path(sys.argv[0]).name, sys.argv[1:], Path(os.environ["ROOT"])
call = " ".join(args)
given, lost = "", None
if name == "samba-tool" and args[0] == "user" and args[1] in ("create", "setpassword"):
    given = getpass("New Password: ") + "\\n" + getpass("Retype Password: ") + "\\n"
elif call.startswith(("ads join", "domain join")):
    lost = None if "PASSWD_FD" in os.environ else "no password"
    given = "" if lost else os.read(int(os.environ["PASSWD_FD"]), 127).decode()
elif not sys.stdin.isatty():
    given = sys.stdin.read()
shown = []
for process in Path("/proc").glob("[0-9]*/cmdline"):
    try:
        shown += [word for word in json.loads(os.environ["PASSWORDS"]) if word.encode() in process.read_bytes()]
    except OSError:
        pass
with open(os.environ["RECORD"], "a") as record:
    record.write(json.dumps([name, args, given] if given else [name, args]) + "\\n")
    if shown:
        record.write(json.dumps(["SHOWN", name, args[:3]]) + "\\n")
conf, state = root / "etc/samba/smb.conf", root / "state"
state.mkdir(exist_ok=True)
breaks = state / ("breaks-" + "-".join([name, *args[:2]]))
if lost or breaks.exists():
    sys.exit(lost or "broke off")
if name == "testparm":
    text = conf.read_text()
    print("ACTIVE DIRECTORY DOMAIN CONTROLLER" if "active directory domain controller" in text else "STANDALONE")
elif name == "samba-tool" and args[0] == "domain":
    if conf.exists():
        sys.exit("ERROR: smb.conf already exists")
    conf.write_text("server role = active directory domain controller\\n")
    (root / "var/lib/samba/private").mkdir(parents=True, exist_ok=True)
    (root / "var/lib/samba/private/sam.ldb").write_text("accounts")
    (root / "var/lib/samba/private/krb5.conf").write_text("written by samba-tool\\n")
elif name == "samba-tool" and args[:2] == ["user", "create"]:
    if (state / ("domain-user-" + args[2])).exists():
        sys.exit("ERROR(ldb): Failed to add user: already exists")
    (state / ("domain-user-" + args[2])).touch()
    print("User '" + args[2] + "' created successfully")
elif name == "net" and call == "ads testjoin":
    sys.exit(0 if (state / "joined").exists() else 255)
elif name == "net" and call.startswith("ads join"):
    (state / "joined").touch()
elif name == "net" and call == "ads keytab create" and not (state / "writes-no-keytab").exists():
    (root / "etc/samba.keytab").write_text("keys")
elif name == "adcli":
    if args[0] == "testjoin":
        sys.exit(0 if (state / "joined").exists() else 1)
    (state / "joined").touch()
elif name == "pdbedit":
    sys.exit(0 if (state / "samba-user").exists() else 1)
elif name == "smbpasswd" and "-a" in args:
    (state / "samba-user").touch()
"""
PROGRAMS = ("testparm", "samba-tool", "net", "adcli", "pdbedit", "smbpasswd")
SECRET, USER_SECRET = "Example-Secret-1", "Example-Secret-2"
# Stands for a password the collection once shipped: the machine's copy of the role gets its fingerprint too.
PUBLISHED = "Example-Published-1"
FILE_SERVICES = ("smbd", "nmbd", "winbind")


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
            folder = '    path: "{{ share.path }}"\n'
            text = text.replace(f"ansible.builtin.file:\n{folder}", f"ansible.legacy.standin_share_folder:\n{folder}")
            text = re.sub(r'^ +(owner|group): (?!"{{ share\.).*\n', "", text, flags=re.M)
            path.write_text(text.replace('mode: "0600" }', 'mode: "0700" }'), encoding="utf-8")  # only root opens those
        names, listed = company / "pkgs/roles/samba/vars/main.yml", "samba_published_passwords:\n"
        text = names.read_text(encoding="utf-8")
        assert text.count(listed) == 1
        mark = hashlib.sha256(PUBLISHED.encode()).hexdigest()
        names.write_text(text.replace(listed, f'{listed}  - "{mark}"\n'), encoding="utf-8")
        packages = company / "utils/roles/pkg_manager/tasks/main.yml"
        packages.parent.mkdir(parents=True)
        packages.write_text('- name: "Stand-in"\n  ansible.builtin.debug:\n    msg: "ok"\n')
        for folder in ("bin", "library", "root/etc/samba", "root/etc/default", "root/etc/systemd"):
            (tmp / folder).mkdir(parents=True)
        for module in (*MODULES, "share_folder"):
            (tmp / f"library/standin_{module}.py").write_text(MODULE % module)
        for program in PROGRAMS:
            (tmp / "bin" / program).write_text(PROGRAM % sys.executable)
            (tmp / "bin" / program).chmod(0o755)
        mount = tmp / "coll/ansible_collections/ansible/posix/plugins/modules/mount.py"
        mount.parent.mkdir(parents=True)
        mount.write_text(MODULE % "mount")
        self.conf, self.state = self.root / "etc/samba/smb.conf", self.root / "state"
        self.state.mkdir()
        self.facts: dict[str, str] = {}

    def masked(self) -> set[str]:
        return {path.name.removeprefix("masked-") for path in self.state.glob("masked-*")}

    def play(self, role: str, **variables: Any) -> subprocess.CompletedProcess[str]:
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
            "PASSWORDS": json.dumps([SECRET, USER_SECRET]),
            "FACTS": json.dumps(self.facts),
        }
        playbook = str(Path(sys.executable).parent / "ansible-playbook")
        command = [playbook, "-i", "files.example.com,", "-c", "local", str(self.tmp / "play.yml")]
        result = subprocess.run(command, capture_output=True, text=True, check=False, env=env)
        assert not {word for word in (SECRET, USER_SECRET) if word in result.stdout + result.stderr}
        assert not [entry for entry in self.done() if entry[0] == "SHOWN"], "a password is in the process list"
        return result

    def done(self) -> list[Any]:
        """The programs and services the last run called, in order."""
        entries = [json.loads(line) for line in self.record.read_text().splitlines()]
        return [
            entry for entry in entries if entry[0] not in ("package", "apt", "group", "user", "mount", "share_folder")
        ]

    def packages(self) -> list[str]:
        """The packages the last run asked for."""
        entries = [json.loads(line) for line in self.record.read_text().splitlines()]
        return [name for module, args, *_ in entries if module == "package" for name in args["name"]]

    def run(self, role: str, **variables: Any) -> list[Any]:
        """Run the role to its end; returns what it called."""
        result = self.play(role, **variables)
        assert result.returncode == 0, result.stdout + result.stderr
        self.changed = int(re.search(r"changed=(\d+)", result.stdout).group(1))
        return self.done()

    def stops(self, role: str, **variables: Any) -> str:
        """Run the role, which has to stop; returns what it said."""
        result = self.play(role, **variables)
        assert result.returncode != 0, result.stdout
        return " ".join((result.stdout + result.stderr).split())


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


def services(done: list[Any]) -> list[tuple[str, str]]:
    return [(args["name"], args["state"]) for name, args, *_ in done if name == "systemd" and "state" in args]


def calls(done: list[Any], program: str) -> list[list[str]]:
    return [args for name, args, *_ in done if name == program]


def test_standalone_server_with_its_own_password_database(machine: Machine) -> None:
    mode = {"samba_deployment_mode": "standalone", "samba_admin_password": SECRET}
    machine.conf.write_text("the package's smb.conf\n")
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


def test_the_owner_of_a_share_folder_is_there_before_the_folder(machine: Machine) -> None:
    share = {"name": "media", "path": f"{machine.root}/srv/media"}
    mode = {"samba_deployment_mode": "standalone", "samba_admin_password": SECRET, "samba_is_file_server": True}
    machine.conf.write_text("the package's smb.conf\n")
    machine.run("samba", **mode, samba_shares=[share])
    assert (machine.root / "srv/media").is_dir() and "[media]" in machine.conf.read_text()
    machine.run("samba", **mode, samba_shares=[share])
    assert machine.changed == 0


def test_standalone_server_keeps_the_first_smb_conf(machine: Machine) -> None:
    mode = {"samba_deployment_mode": "standalone", "samba_admin_password": SECRET}
    machine.conf.write_text("# written by hand\n")
    machine.run("samba", **mode)
    kept = machine.root / "etc/samba/smb.conf.pre-standalone"
    assert kept.read_text() == "# written by hand\n" and "standalone server" in machine.conf.read_text()
    machine.run("samba", **mode)
    assert machine.changed == 0
    machine.run("samba", **mode, samba_port="1445")
    assert kept.read_text() == "# written by hand\n"


def test_standalone_server_with_openldap_and_kerberos(machine: Machine) -> None:
    mode = {
        "samba_deployment_mode": "standalone",
        "samba_standalone_passdb": "ldapsam",
        "samba_standalone_kerberos": True,
        "samba_ldap_host": "ldap.example.com",
        "samba_ldap_secret": SECRET,
    }
    done = machine.run("samba", **mode)
    assert ["smbpasswd", ["-s", "-W"], f"{SECRET}\n{SECRET}\n"] in done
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


MEMBER = {
    "samba_deployment_mode": "ads_member",
    "samba_ads_member_join": True,
    "samba_admin_user": "Administrator",
    "samba_admin_password": SECRET,
}


def test_member_server_joins_the_domain_once(machine: Machine) -> None:
    done = machine.run("samba", **MEMBER)
    assert calls(done, "net") == [
        ["ads", "testjoin"],
        ["ads", "join", "-U", "Administrator"],
        ["ads", "keytab", "create"],
    ]
    assert ["net", ["ads", "join", "-U", "Administrator"], SECRET + "\n"] in done
    assert (machine.root / "etc/samba.keytab").exists()
    assert services(done) == [(name, "restarted") for name in FILE_SERVICES]
    assert calls(machine.run("samba", **MEMBER), "net") == [["ads", "testjoin"]]
    assert machine.changed == 0


def test_member_server_does_not_join_unless_asked(machine: Machine) -> None:
    done = machine.run("samba", samba_deployment_mode="ads_member")
    assert not calls(done, "net")


def test_a_join_that_broke_off_is_finished_by_the_next_run(machine: Machine) -> None:
    breaks = machine.state / "breaks-net-ads-keytab"
    breaks.touch()
    machine.stops("samba", **MEMBER)
    assert not services(machine.done())
    breaks.unlink()
    done = machine.run("samba", **MEMBER)
    assert calls(done, "net") == [["ads", "testjoin"], ["ads", "keytab", "create"]]
    assert (machine.root / "etc/samba.keytab").exists() and services(done)


def test_a_joined_member_without_a_keytab_stops(machine: Machine) -> None:
    (machine.state / "writes-no-keytab").touch()
    for _ in range(2):
        assert "wrote no" in machine.stops("samba", **MEMBER)
        assert not services(machine.done())


ADDC = {
    "samba_deployment_mode": "addc",
    "samba_primary_dc": "files.example.com",
    "samba_admin_password": SECRET,
}
SET_PASSWORD = ["samba-tool", ["user", "setpassword", "Administrator"], f"{SECRET}\n{SECRET}\n"]


def test_first_domain_controller_is_provisioned_once(machine: Machine) -> None:
    machine.conf.write_text("the package's smb.conf\n")
    done = machine.run("samba", **ADDC)
    provision, set_password = [entry for entry in done if entry[0] == "samba-tool"]
    assert provision[1][:3] == ["domain", "provision", "--use-rfc2307"]
    assert not [arg for arg in provision[1] if "pass" in arg]
    assert set_password == SET_PASSWORD
    assert (machine.root / "etc/samba/smb.conf.pre-addc").read_text() == "the package's smb.conf\n"
    assert (machine.root / "etc/krb5.conf").read_text() == "written by samba-tool\n"
    assert services(done)[:3] == [(name, "stopped") for name in FILE_SERVICES]
    assert services(done)[3] == ("samba-ad-dc", "started")
    assert "realm = EXAMPLE.COM" in machine.conf.read_text()
    assert "search example.com" in (machine.root / "etc/resolv.conf").read_text()
    assert not calls(machine.run("samba", **ADDC), "samba-tool")
    assert machine.changed == 0


def test_further_domain_controller_joins_once(machine: Machine) -> None:
    mode = {
        **ADDC,
        "samba_primary_dc": "dc1.example.com",
        "samba_additional_dcs": ["files.example.com"],
        "samba_admin_user": "Administrator",
    }
    done = machine.run("samba", **mode)
    join = ["domain", "join", "example.com", "DC", "-U", "Administrator", "--dns-backend=SAMBA_INTERNAL"]
    assert [entry for entry in done if entry[0] == "samba-tool"] == [["samba-tool", join, SECRET + "\n"]]
    assert not calls(machine.run("samba", **mode), "samba-tool")
    assert machine.changed == 0


def test_a_domain_controller_setup_that_broke_off_starts_again(machine: Machine) -> None:
    """Otherwise the domain's Administrator keeps the random password of the first attempt, which nobody knows."""
    machine.conf.write_text("the package's smb.conf\n")
    breaks = machine.state / "breaks-samba-tool-user-setpassword"
    breaks.touch()
    machine.stops("samba", **ADDC)
    assert ("samba-ad-dc", "started") not in services(machine.done())
    breaks.unlink()
    done = machine.run("samba", **ADDC)
    assert [args[:2] for args in calls(done, "samba-tool")] == [["domain", "provision"], ["user", "setpassword"]]
    assert (machine.root / "etc/samba/smb.conf.pre-addc").read_text() == "the package's smb.conf\n"
    assert not calls(machine.run("samba", **ADDC), "samba-tool")
    assert machine.changed == 0


def test_domain_accounts_get_their_own_passwords(machine: Machine) -> None:
    user = {"username": "example-user", "uid": 5001, "gid": 5100, "password": USER_SECRET, "description": "Two words"}
    mode = {**ADDC, "samba_addc_provision_users": [user]}
    done = machine.run("samba", **mode)
    (create,) = [entry for entry in done if entry[0] == "samba-tool" and entry[1][:2] == ["user", "create"]]
    assert create[1][2] == "example-user" and {"--description=Two words", "--uid-number=5001"} <= set(create[1])
    assert create[2] == f"{USER_SECRET}\n{USER_SECRET}\n"
    machine.run("samba", **mode)
    assert machine.changed == 0


def test_a_former_domain_controller_becomes_a_file_server(machine: Machine) -> None:
    krb5, resolv, stub = machine.root / "etc/krb5.conf", machine.root / "etc/resolv.conf", "../run/resolve/stub.conf"
    krb5.write_text("the kerberos role's own file\n")
    resolv.symlink_to(stub)
    listener = machine.root / "etc/systemd/resolved.conf.d/00-samba-dff.conf"
    machine.run("samba", **ADDC)
    assert machine.masked() == set(FILE_SERVICES) and listener.exists() and not resolv.is_symlink()
    assert krb5.read_text() == "written by samba-tool\n"

    def undone() -> bool:
        kept = list((machine.root / "etc").glob("*.pre-addc"))
        same = krb5.read_text() == "the kerberos role's own file\n" and os.readlink(resolv) == stub
        return same and not machine.masked() and not listener.exists() and not kept

    (machine.state / "missing-winbind").touch()  # a service the packages did not bring
    done = machine.run("samba", **ADDC, samba_state="absent")
    assert undone() and ("samba-ad-dc", "stopped") in services(done)
    (machine.state / "missing-winbind").unlink()
    assert not calls(machine.run("samba", **ADDC), "samba-tool"), "addc after absent picks the domain up again"
    assert not undone()
    for _ in range(2):
        machine.run("samba", **ADDC, samba_state="teardown")
        assert '["apt", ' in machine.record.read_text()  # the purge ran
        assert undone() and not machine.conf.parent.exists() and not (machine.root / "var/lib/samba").exists()
    assert machine.changed == 0
    for mode in ("standalone", "nt4_pdc"):
        done = machine.run("samba", samba_deployment_mode=mode, samba_admin_password=SECRET)
        assert services(done) == [(name, "restarted") for name in FILE_SERVICES]


@pytest.mark.parametrize("mode", ["standalone", "nt4_pdc", "nt4_member", "ads_member", "client"])
def test_a_domain_controller_gets_another_mode_only_after_teardown(machine: Machine, mode: str) -> None:
    """Otherwise its service would go on beside the file services. absent keeps smb.conf and the accounts: the same."""
    other = {"samba_deployment_mode": mode, "samba_admin_password": SECRET}

    def refused() -> bool:
        before = {path: path.read_bytes() for path in machine.root.rglob("*") if path.is_file()}
        said = machine.stops("samba", **other)
        assert f"samba_deployment_mode is {mode}. Nothing was changed. Run teardown first" in said
        assert {path: path.read_bytes() for path in machine.root.rglob("*") if path.is_file()} == before
        return not machine.record.read_text()

    machine.run("samba", **ADDC)
    assert refused()
    machine.run("samba", **ADDC, samba_state="absent")
    assert refused()
    machine.run("samba", **ADDC, samba_state="teardown")
    machine.run("samba", **other)


def test_an_unfinished_domain_controller_gets_no_other_mode(machine: Machine) -> None:
    """It broke off before there was an smb.conf; the services are masked and the name resolution is changed already."""
    (machine.state / "breaks-samba-tool-domain-provision").touch()
    machine.stops("samba", **ADDC)
    assert not machine.conf.exists()
    said = machine.stops("samba", samba_deployment_mode="standalone", samba_admin_password=SECRET)
    assert "Run teardown first" in said and not machine.record.read_text()


def test_the_directory_of_an_earlier_domain_does_not_stop_a_file_server(machine: Machine) -> None:
    """Only smb.conf says what the host is now; accounts that were left behind do not stop a server that works."""
    directory = machine.root / "var/lib/samba/private/sam.ldb"
    directory.parent.mkdir(parents=True)
    directory.write_text("accounts")
    machine.conf.write_text("# not a server role = active directory domain controller\nserver role = auto\n")
    machine.run("samba", samba_deployment_mode="nt4_pdc")


@pytest.mark.parametrize("mode", ["standalone", "nt4_pdc", "ads_member"])
def test_file_server_modes_unmask_what_they_start(machine: Machine, mode: str) -> None:
    """Samba's Debian package masks the file services itself while smb.conf is a domain controller's."""
    for name in FILE_SERVICES:
        (machine.state / f"masked-{name}").touch()
    machine.run("samba", samba_deployment_mode=mode, samba_admin_password=SECRET)
    assert not machine.masked()


@pytest.mark.parametrize("state", ["absent", "teardown"])
def test_a_krb5_conf_somebody_else_wrote_since_is_left_alone(machine: Machine, state: str) -> None:
    krb5 = machine.root / "etc/krb5.conf"
    krb5.write_text("before\n")
    machine.run("samba", **ADDC)
    krb5.write_text("another role's, written since\n")
    machine.run("samba", **ADDC, samba_state=state)
    assert krb5.read_text() == "another role's, written since\n"


def test_no_domain_is_set_up_over_the_directory_of_an_earlier_one(machine: Machine) -> None:
    machine.run("samba", **ADDC)
    machine.conf.write_text("server role = standalone server\n")
    assert "sam.ldb holds the accounts of a domain" in machine.stops("samba", **ADDC)
    assert not calls(machine.done(), "samba-tool")
    assert machine.conf.read_text() == "server role = standalone server\n"


STANDALONE = {"samba_deployment_mode": "standalone"}
LDAPSAM = {**STANDALONE, "samba_standalone_passdb": "ldapsam"}
USER = {"username": "example-user", "uid": 5001, "gid": 5100}


@pytest.mark.parametrize(
    ("settings", "named"),
    [
        (STANDALONE, "samba_admin_password"),
        ({**STANDALONE, "samba_admin_password": PUBLISHED}, "samba_admin_password"),
        (LDAPSAM, "samba_ldap_secret"),
        ({**LDAPSAM, "samba_ldap_secret": PUBLISHED}, "samba_ldap_secret"),
        ({**ADDC, "samba_admin_password": ""}, "samba_admin_password"),
        ({**ADDC, "samba_admin_password": PUBLISHED}, "samba_admin_password"),
        (
            {**ADDC, "samba_addc_provision_users": [{**USER, "password": PUBLISHED}]},
            "samba_addc_provision_users: example-user",
        ),
        (
            {**ADDC, "samba_addc_provision_users": [{**USER, "password": ""}]},
            "samba_addc_provision_users: example-user",
        ),
        ({**MEMBER, "samba_admin_password": ""}, "samba_admin_password"),
        ({**STANDALONE, "samba_admin_password": f"{PUBLISHED}\n"}, "samba_admin_password"),
        ({**STANDALONE, "samba_admin_password": "  "}, "samba_admin_password"),
        ({**LDAPSAM, "samba_ldap_secret": f" {PUBLISHED}"}, "samba_ldap_secret"),
        ({**MEMBER, "samba_admin_password": "\n"}, "samba_admin_password"),
        (
            {
                **ADDC,
                "samba_admin_password": f"{PUBLISHED} ",
                "samba_addc_provision_users": [
                    {**USER, "password": f"{PUBLISHED}\n"},
                    {**USER, "username": "second-user", "password": USER_SECRET},
                    {**USER, "username": "third-user", "password": "\t"},
                ],
            },
            "samba_admin_password, samba_addc_provision_users: example-user, samba_addc_provision_users: third-user",
        ),
    ],
)
def test_an_empty_or_published_password_is_refused(machine: Machine, settings: dict[str, Any], named: str) -> None:
    said = machine.stops("samba", **settings)
    assert f"needs your own password in {named} (from an encrypted inventory)" in said
    assert not machine.record.read_text() and not machine.conf.exists(), "something was changed before the check"


def test_the_role_has_no_password_of_its_own() -> None:
    values = yaml.safe_load((ROLES / "samba/defaults/main.yml").read_text(encoding="utf-8"))
    assert values["samba_admin_password"] == values["samba_ldap_secret"] == ""
    assert values["samba_addc_provision_users"] == values["samba_addc_provision_groups"] == []
    published = yaml.safe_load((ROLES / "samba/vars/main.yml").read_text(encoding="utf-8"))["samba_published_passwords"]
    for path in ("defaults/main.yml", "meta/argument_specs.yml", "README.md"):
        text = (ROLES / "samba" / path).read_text(encoding="utf-8")
        words = re.findall(r"[^\s\"'`|]+", text)
        assert not [word for word in words if hashlib.sha256(word.encode()).hexdigest() in published], path


@pytest.mark.parametrize(
    ("distribution", "major", "own_package"),
    [("Ubuntu", "22", False), ("Ubuntu", "24", True), ("Debian", "11", False), ("Debian", "12", True)],
)
def test_packages_the_release_has(machine: Machine, distribution: str, major: str, own_package: bool) -> None:
    """Ubuntu 22.04 has no package samba-ad-dc, and no other package brings winbind, which both kinds of server start."""
    machine.facts = {"os_family": "Debian", "distribution": distribution, "distribution_major_version": major}
    machine.run("samba", **ADDC)
    assert ("samba-ad-dc" in machine.packages()) is own_package and "winbind" in machine.packages()
    machine.run("samba", **ADDC, samba_state="teardown")
    machine.run("samba", samba_deployment_mode="standalone", samba_admin_password=SECRET)
    assert "samba-ad-dc" not in machine.packages() and "winbind" in machine.packages()


@pytest.mark.parametrize("mode", ["client", "nt4_pdc", "nt4_member", "ads_member"])
def test_modes_that_set_no_password_ask_for_none(machine: Machine, mode: str) -> None:
    machine.run("samba", samba_deployment_mode=mode)


def test_member_id_range_apart_from_all_other_domains(machine: Machine) -> None:
    mode = {"samba_deployment_mode": "ads_member", "samba_ads_member_idmap_backend": "rid"}
    for low, high in ((2000, 300000), (7999, 9000), (2000, 3000), (20000, 10000)):
        said = machine.stops("samba", **mode, samba_idmap_range_low=str(low), samba_idmap_range_high=str(high))
        assert f"({low} to {high}) may not overlap 3000 to 7999" in said and not machine.conf.exists()
    machine.run("samba", **mode, samba_idmap_range_low="10000", samba_idmap_range_high="999999")
    assert "idmap config EXAMPLE : range = 10000-999999" in machine.conf.read_text()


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
