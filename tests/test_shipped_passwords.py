# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""No role ships a password that works: the install state asks for your own, uninstall and teardown ask for none.

kerberos, openldap, jellyfin and dhcpd run their preflight checks with real Ansible, one host for each case (samba:
tests/test_samba_modes_run.py). The values the collection once shipped are known only by their fingerprints, so a made-up
one is added to the copy of each role that runs."""

import hashlib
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
OWN, SHIPPED = "Example-Own-Secret-1", "Example-Shipped-Secret-1"
LISTS = {
    "dhcpd": "dhcpd_published_secrets",
    "jellyfin": "jellyfin_published_passwords",
    "kerberos": "kerberos_published_passwords",
    "openldap": "openldap_published_passwords",
    "samba": "samba_published_passwords",
}
SETTINGS = {
    "dhcpd": ("dhcpd_tsig_secret", "dhcpd_ha_auth_password"),
    "jellyfin": ("jellyfin_admin_password",),
    "kerberos": ("kerberos_admin_password",),
    "openldap": ("openldap_admin_password", "openldap_replication_password"),
    "samba": ("samba_admin_password", "samba_ldap_secret"),
}
KERBEROS = {
    "kerberos_node_type": "master",
    "kerberos_admin_password": OWN,
    "kerberos_bootstrap_users": [],
}
OPENLDAP = {
    "openldap_admin_password": OWN,
    "openldap_replication_password": OWN,
    "openldap_bootstrap_users": [],
}
DHCPD = {
    "dhcpd_enable_dydns": True,
    "dhcpd_tsig_secret": OWN,
    "dhcpd_pool_start": "192.0.2.10",
    "dhcpd_pool_end": "192.0.2.20",
}


def user(password: str) -> list[dict[str, Any]]:
    return [{"username": "somebody", "uid": 5001, "gid": 5001, "password": password}]


# role, settings, what the message names; None: the checks pass.
CASES: list[tuple[str, dict[str, Any], str | None]] = [
    ("kerberos", KERBEROS, None),
    ("kerberos", KERBEROS | {"kerberos_admin_password": ""}, "kerberos_admin_password"),
    (
        "kerberos",
        KERBEROS | {"kerberos_admin_password": SHIPPED},
        "kerberos_admin_password",
    ),
    ("kerberos", KERBEROS | {"kerberos_bootstrap_users": user(OWN)}, None),
    (
        "kerberos",
        KERBEROS | {"kerberos_bootstrap_users": user("")},
        "kerberos_bootstrap_users: somebody",
    ),
    (
        "kerberos",
        KERBEROS | {"kerberos_bootstrap_users": user(SHIPPED)},
        "kerberos_bootstrap_users: somebody",
    ),
    (
        "kerberos",
        {"kerberos_node_type": "master"},
        "kerberos_admin_password, kerberos_bootstrap_users: example-admin",
    ),
    (
        "kerberos",
        {
            "kerberos_node_type": "master",
            "database": True,
            "kerberos_bootstrap_users": [],
        },
        None,
    ),
    ("kerberos", {"kerberos_node_type": "client"}, None),
    ("kerberos", {"kerberos_node_type": "replica"}, None),
    ("openldap", OPENLDAP, None),
    ("openldap", OPENLDAP | {"openldap_admin_password": ""}, "openldap_admin_password"),
    (
        "openldap",
        OPENLDAP | {"openldap_admin_password": f" {SHIPPED}"},
        "openldap_admin_password",
    ),
    (
        "openldap",
        OPENLDAP | {"openldap_replication_password": " "},
        "openldap_replication_password",
    ),
    (
        "openldap",
        OPENLDAP | {"openldap_replication_password": SHIPPED},
        "openldap_replication_password",
    ),
    (
        "openldap",
        OPENLDAP | {"openldap_bootstrap_users": user(SHIPPED)},
        "openldap_bootstrap_users: somebody",
    ),
    (
        "openldap",
        OPENLDAP
        | {"openldap_bootstrap_users": user(""), "openldap_node_type": "slave"},
        None,
    ),
    ("openldap", {"openldap_node_type": "client"}, None),
    ("jellyfin", {"jellyfin_admin_password": OWN}, None),
    ("jellyfin", {}, "jellyfin_admin_password"),
    ("jellyfin", {"jellyfin_admin_password": SHIPPED}, "jellyfin_admin_password"),
    ("jellyfin", {"jellyfin_manage_bootstrap": False}, None),
    ("dhcpd", DHCPD, None),
    ("dhcpd", DHCPD | {"dhcpd_tsig_secret": ""}, "dhcpd_tsig_secret"),
    ("dhcpd", DHCPD | {"dhcpd_tsig_secret": SHIPPED}, "dhcpd_tsig_secret"),
    ("dhcpd", DHCPD | {"dhcpd_tsig_secret": "", "dhcpd_enable_dydns": False}, None),
]
CASES += [
    (role, settings | {f"{role}_state": state}, None)
    for role, settings in (
        ("kerberos", {"kerberos_node_type": "master"}),
        ("openldap", {}),
        ("jellyfin", {}),
        ("dhcpd", {}),
    )
    for state in ("absent", "teardown")
]


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def load(path: str) -> Any:
    return yaml.safe_load((ROOT / "roles" / path).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def said(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """What each host's run ended with: the message of the check that stopped it, or nothing."""
    base = tmp_path_factory.mktemp("passwords")
    for role in ("kerberos", "openldap", "jellyfin", "dhcpd"):
        copy = base / "roles" / role
        shutil.copytree(
            ROOT / "roles" / role, copy, ignore=shutil.ignore_patterns("molecule")
        )
        (copy / "tasks/main.yml").write_text(
            "- ansible.builtin.include_tasks: preflight/main.yml\n"
        )
        names = copy / "vars/main.yml"
        text = names.read_text(encoding="utf-8")
        assert text.count(f"{LISTS[role]}:\n") == 1
        names.write_text(
            text.replace(
                f"{LISTS[role]}:\n", f'{LISTS[role]}:\n  - "{fingerprint(SHIPPED)}"\n'
            ),
            encoding="utf-8",
        )
    (base / "database").write_text("x")
    inputs = base / "roles/kerberos/tasks/preflight/02_inputs.yml"
    place = '"{{ kerberos_file.principal }}"'
    text = inputs.read_text(encoding="utf-8")
    assert text.count(place) == 1
    there = f"\"{base}/{{{{ 'database' if database | default(false) else 'none' }}}}\""
    inputs.write_text(text.replace(place, there), encoding="utf-8")
    hosts = {
        f"case{i}": {"its_role": role, "openldap_autofs_mounts": [], **settings}
        for i, (role, settings, _) in enumerate(CASES)
    }
    settings = {
        "ansible_become": False,
        "ansible_connection": "local",
        "ansible_python_interpreter": sys.executable,
    }
    facts = {
        "os_family": "Debian",
        "distribution": "Debian",
        "distribution_release": "bookworm",
    }
    play = {
        "hosts": "all",
        "gather_facts": False,
        "tasks": [
            {"ansible.builtin.set_fact": facts | {"cacheable": True}},
            {"ansible.builtin.include_role": {"name": "{{ its_role }}"}},
        ],
    }
    (base / "play.yml").write_text(yaml.safe_dump([play]))
    (base / "inventory.yml").write_text(
        yaml.safe_dump({"all": {"hosts": hosts, "vars": settings}})
    )
    done = subprocess.run(
        [
            str(Path(sys.executable).with_name("ansible-playbook")),
            *("-vvv", "-i", str(base / "inventory.yml"), str(base / "play.yml")),
        ],
        env={
            **os.environ,
            "ANSIBLE_ROLES_PATH": str(base / "roles"),
            "ANSIBLE_FORKS": "2",
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_NOCOWS": "1",
            "ANSIBLE_LOCAL_TEMP": str(base / "local"),
            "ANSIBLE_REMOTE_TEMP": str(base / "remote"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert "PLAY RECAP" in done.stdout, done.stdout + done.stderr
    assert not [
        word for word in (OWN, SHIPPED) if word in done.stdout + done.stderr
    ], "a password is in the output"
    ended = {}
    for host in hosts:
        recap = re.search(rf"^{host} .*failed=(\d+)", done.stdout, re.M)
        assert recap, host
        fatal = re.search(
            rf"^fatal: \[{host}\].*?(?=^\S*(?:fatal|ok|TASK|PLAY)\b)",
            done.stdout,
            re.M | re.S,
        )
        assert bool(fatal) is (recap.group(1) != "0"), host
        ended[host] = " ".join(fatal.group(0).split()) if fatal else ""
    return ended


@pytest.mark.parametrize(
    "number", range(len(CASES)), ids=lambda n: f"{CASES[n][0]}-{n}"
)
def test_the_install_state_asks_for_your_own_password(
    said: dict[str, str], number: int
) -> None:
    named = CASES[number][2]
    if named is None:
        assert said[f"case{number}"] == ""
    else:
        sentence = f"{named} is not set, or still has a default this collection used to ship. Set your own value in your"
        assert sentence in said[f"case{number}"]


@pytest.mark.parametrize("role", sorted(LISTS))
def test_no_default_holds_a_password_and_the_old_ones_are_fingerprints(
    role: str,
) -> None:
    defaults, spec = load(f"{role}/defaults/main.yml"), load(
        f"{role}/meta/argument_specs.yml"
    )
    options = spec["argument_specs"]["main"]["options"]
    for name in SETTINGS[role]:
        assert defaults[name] == "", name
        assert options[name]["default"] == "" and options[name]["no_log"] is True, name
    assert all(
        entry["password"] == "" for entry in defaults.get(f"{role}_bootstrap_users", [])
    )
    old = load(f"{role}/vars/main.yml")[LISTS[role]]
    assert old and all(re.fullmatch(r"[0-9a-f]{64}", mark) for mark in old)
    # "admin" was once a password here and is also an account's name.
    old = set(old) - {fingerprint("admin")}
    for path in sorted((ROOT / "roles" / role).rglob("*")):
        if path.suffix in {".yml", ".md", ".j2"}:
            words = re.findall(r"[^\s\"'`|]+", path.read_text(encoding="utf-8"))
            assert not [path for word in words if fingerprint(word) in old], path
