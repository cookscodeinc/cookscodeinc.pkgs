# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Single sign-on share mounts: new options render today's output by default and the fix when turned on."""

import os
from pathlib import Path

import jinja2
import yaml

ROLES = Path(__file__).resolve().parents[1] / "roles"


def to_bool(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on", "y"}
    return bool(value)


def defaults(role: str) -> dict:
    return yaml.safe_load((ROLES / role / "defaults/main.yml").read_text()) or {}


def render(role: str, template: str, macro: str, **extra: object) -> list[str]:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str((ROLES / role / "templates" / template).parent)),
        trim_blocks=True,
        undefined=jinja2.ChainableUndefined,
    )
    env.filters["bool"] = to_bool
    env.filters["basename"] = os.path.basename
    context = {key: value for key, value in defaults(role).items() if "{{" not in str(value)}
    context.update(extra)
    module = env.get_template(Path(template).name).make_module(context)
    return [line.strip() for line in str(getattr(module, macro)()).splitlines()]


def test_krb5_default_ccache_name_is_opt_in() -> None:
    assert defaults("kerberos")["kerberos_default_ccache_name"] == ""
    assert not [line for line in render("kerberos", "krb5.conf.j2", "krb5_conf") if "default_ccache_name" in line]
    lines = render("kerberos", "krb5.conf.j2", "krb5_conf", kerberos_default_ccache_name="KCM:")
    assert "default_ccache_name = KCM:" in lines


def test_sssd_ticket_location_and_kcm_storage_default_to_todays_values() -> None:
    values = defaults("sssd")
    assert values["sssd_krb5_ccname_template"] == "KCM:%U:0"
    assert values["sssd_kcm_ccache_storage"] == "memory"
    assert (
        "krb5_ccname_template = {{ sssd_krb5_ccname_template }}"
        in (ROLES / "sssd/templates/provider.mixed.j2").read_text()
    )
    lines = render("sssd", "provider.mixed.j2", "create", sssd_krb5_ccname_template="KCM:")
    assert "krb5_ccname_template = KCM:" in lines
    kcm = (ROLES / "sssd/templates/sssd.conf.j2").read_text()
    assert "ccache_storage = {{ sssd_kcm_ccache_storage }}" in kcm
    assert "ccache_storage = memory" not in kcm


def test_autofs_leaves_the_sssd_cache_folder_when_asked() -> None:
    assert defaults("autofs")["autofs_manage_sss_db_dir"] is True
    tasks = yaml.safe_load((ROLES / "autofs/tasks/configure/01_system_prep.yml").read_text())
    db_task = next(task for task in tasks if task["ansible.builtin.file"]["path"] == "{{ autofs_directory.db }}")
    assert db_task["when"] == "autofs_manage_sss_db_dir | bool"
    conf_task = next(task for task in tasks if task["ansible.builtin.file"]["path"] == "{{ autofs_directory.conf }}")
    assert "when" not in conf_task


SHARES = [
    {"name": "install", "src": "server2.example.com", "client_mount_parent": "/media/network_share"},
    {
        "name": "media",
        "src": "server2.example.com",
        "fstype": "nfs",
        "client_mount_parent": "/media/network_share",
    },
]


def map_lines(**extra: object) -> list[str]:
    lines = render(
        "openldap",
        "features/autofs.ldif.j2",
        "autofs_ldif",
        openldap_autofs_mounts=extra.pop("shares", SHARES),
        openldap_second_level_domain="jcook3701",
        openldap_top_level_domain="com",
        **extra,
    )
    return [line for line in lines if line.startswith("automountInformation: -fstype")]


def test_automount_entries_are_unchanged_by_default() -> None:
    assert map_lines() == [
        "automountInformation: -fstype=cifs,sec=krb5,multiuser,vers=3.11 //server2.example.com/install",
        "automountInformation: -fstype=nfs,sync,sec=krb5p,noatime //server2.example.com/media",
    ]


def test_automount_options_and_nfs_export_can_be_set() -> None:
    shares = [dict(SHARES[0]), dict(SHARES[1], export="/srv/media", options="sec={sec},vers=4.2,noatime")]
    assert map_lines(shares=shares, openldap_autofs_cifs_options="sec={sec},multiuser,cruid=0,noperm,vers=3.11") == [
        "automountInformation: -fstype=cifs,sec=krb5,multiuser,cruid=0,noperm,vers=3.11"
        " //server2.example.com/install",
        "automountInformation: -fstype=nfs,sec=krb5p,vers=4.2,noatime server2.example.com:/srv/media",
    ]


def test_samba_nt4_kerberos_is_opt_in() -> None:
    assert defaults("samba")["samba_nt4_kerberos"] is False
    base = render("samba", "global.nt4_pdc.j2", "global_nt4_pdc_settings", samba_security_mode="user")
    assert not [line for line in base if line.startswith(("realm", "kerberos method", "dedicated keytab"))]
    lines = render(
        "samba",
        "global.nt4_pdc.j2",
        "global_nt4_pdc_settings",
        samba_security_mode="user",
        samba_nt4_kerberos=True,
        samba_realm="example.com",
        samba_file={"keytab": "/etc/samba.keytab"},
    )
    for expected in (
        "realm = example.com",
        "kerberos method = dedicated keytab",
        "dedicated keytab file = /etc/samba.keytab",
    ):
        assert expected in lines


def standalone_lines(**extra: object) -> list[str]:
    return render(
        "samba",
        "global.standalone.j2",
        "global_standalone_settings",
        samba_server_role="standalone server",
        samba_security_mode="user",
        samba_realm="example.com",
        samba_file={"keytab": "/etc/samba.keytab"},
        samba_ldap_suffix="dc=example,dc=com",
        samba_ldap_proto="ldaps",
        **extra,
    )


def test_samba_standalone_defaults_to_a_local_password_database() -> None:
    """decided: standalone is the SSO file-server mode; tdbsam stays the quick default."""
    values = defaults("samba")
    assert values["samba_standalone_passdb"] == "tdbsam"
    assert values["samba_standalone_kerberos"] is False
    lines = standalone_lines(samba_passdb_backend="tdbsam")
    assert "server role = standalone server" in lines
    assert "security = user" in lines
    assert "passdb backend = tdbsam" in lines
    assert "map to guest = never" in lines
    assert not [line for line in lines if line.startswith(("realm", "kerberos method", "dedicated keytab", "ldap "))]
    assert not [line for line in lines if line.startswith(("domain master", "logon ", "add user script"))]


def test_samba_standalone_ldapsam_and_kerberos() -> None:
    lines = standalone_lines(
        samba_standalone_passdb="ldapsam",
        samba_passdb_backend="ldapsam:ldaps://ldap.example.com:636",
        samba_standalone_kerberos=True,
    )
    for expected in (
        "passdb backend = ldapsam:ldaps://ldap.example.com:636",
        "ldap suffix = dc=example,dc=com",
        "ldap ssl = off",
        "realm = example.com",
        "kerberos method = dedicated keytab",
        "dedicated keytab file = /etc/samba.keytab",
    ):
        assert expected in lines


def member_group(name: str, **context: object) -> str:
    text = yaml.safe_load((ROLES / "samba/vars/member_group.yml").read_text())[name]
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["bool"] = to_bool
    return env.from_string(text).render(**context).strip()


def test_samba_standalone_mode_picks_its_passdb_and_kerberos_method() -> None:
    base = {"samba_deployment_mode": "standalone", "samba_ldap_passdb_backend": "ldapsam:ldaps://ldap:636"}
    assert member_group("samba_server_role", **base) == "standalone server"
    assert member_group("samba_security_mode", **base) == "user"
    assert member_group("samba_passdb_backend", samba_standalone_passdb="tdbsam", **base) == "tdbsam"
    assert member_group("samba_passdb_backend", samba_standalone_passdb="ldapsam", **base) == "ldapsam:ldaps://ldap:636"
    kerberos = {"samba_deployment_mode": "standalone"}
    assert member_group("samba_kerberos_method", samba_standalone_kerberos=True, **kerberos) == "dedicated keytab"
    assert member_group("samba_kerberos_method", samba_standalone_kerberos=False, **kerberos) == "none"
    nt4 = {
        "samba_deployment_mode": "nt4_pdc",
        "samba_ldap_passdb_backend": "ldapsam:x",
        "samba_standalone_passdb": "tdbsam",
    }
    assert member_group("samba_passdb_backend", **nt4) == "ldapsam:x"  # other modes unchanged


def test_samba_standalone_branch_is_wired() -> None:
    tasks = yaml.safe_load((ROLES / "samba/tasks/configure/server/main.yml").read_text())
    branch = next(t for t in tasks if t.get("ansible.builtin.include_tasks") == "standalone/main.yml")
    assert branch["when"] == 'samba_deployment_mode == "standalone"'
    steps = {
        t["name"]: t for t in yaml.safe_load((ROLES / "samba/tasks/configure/server/standalone/main.yml").read_text())
    }
    secret = steps["Store the OpenLDAP passdb manager secret in Samba's secrets database"]
    assert secret["no_log"] is True and secret["when"] == "samba_standalone_passdb == 'ldapsam'"
    assert steps["Execute Samba user provisioning engine (local tdbsam database)"]["when"] == (
        "samba_standalone_passdb == 'tdbsam'"
    )


def test_nfs_conf_writes_manage_gids_as_its_own_key() -> None:
    values = defaults("nfs_utils")
    assert values["nfs_utils_mountd_manage_gids"] is True
    assert values["nfs_utils_mountd_options"] == ""
    lines = render("nfs_utils", "nfs.conf.j2", "nfs_conf")
    mountd = lines[lines.index("[mountd]") :]
    assert "manage-gids = y" in mountd
    assert not [line for line in mountd if line.startswith("options =")]


def test_argument_specs_list_every_new_option() -> None:
    expected = {
        "kerberos": ["kerberos_default_ccache_name"],
        "sssd": ["sssd_krb5_ccname_template", "sssd_kcm_ccache_storage"],
        "autofs": ["autofs_manage_sss_db_dir"],
        "openldap": ["openldap_autofs_cifs_options", "openldap_autofs_nfs_options"],
        "samba": ["samba_nt4_kerberos", "samba_standalone_passdb", "samba_standalone_kerberos"],
        "nfs_utils": ["nfs_utils_mountd_manage_gids", "nfs_utils_mountd_options"],
    }
    for role, names in expected.items():
        spec = yaml.safe_load((ROLES / role / "meta/argument_specs.yml").read_text())["argument_specs"]["main"]
        role_defaults = defaults(role)
        for name in names:
            assert name in spec["options"], (role, name)
            assert spec["options"][name]["default"] == role_defaults[name], (role, name)
