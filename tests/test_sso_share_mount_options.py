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
    {"name": "install", "src": "files.example.com", "client_mount_parent": "/mnt/shares"},
    {
        "name": "media",
        "src": "files.example.com",
        "fstype": "nfs",
        "client_mount_parent": "/mnt/shares",
    },
]


def map_lines(**extra: object) -> list[str]:
    lines = render(
        "openldap",
        "features/autofs.ldif.j2",
        "autofs_ldif",
        openldap_autofs_mounts=extra.pop("shares", SHARES),
        openldap_second_level_domain="example",
        openldap_top_level_domain="com",
        **extra,
    )
    return [line for line in lines if line.startswith("automountInformation: -fstype")]


def test_automount_entries_are_unchanged_by_default() -> None:
    assert map_lines() == [
        "automountInformation: -fstype=cifs,sec=krb5,multiuser,vers=3.11 //files.example.com/install",
        "automountInformation: -fstype=nfs,sync,sec=krb5p,noatime //files.example.com/media",
    ]


def test_automount_options_and_nfs_export_can_be_set() -> None:
    shares = [dict(SHARES[0]), dict(SHARES[1], export="/srv/media", options="sec={sec},vers=4.2,noatime")]
    assert map_lines(shares=shares, openldap_autofs_cifs_options="sec={sec},multiuser,cruid=0,noperm,vers=3.11") == [
        "automountInformation: -fstype=cifs,sec=krb5,multiuser,cruid=0,noperm,vers=3.11 //files.example.com/install",
        "automountInformation: -fstype=nfs,sec=krb5p,vers=4.2,noatime files.example.com:/srv/media",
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
        samba_realm="EXAMPLE.COM",
        samba_file={"keytab": "/etc/samba.keytab"},
    )
    for expected in (
        "realm = EXAMPLE.COM",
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
        samba_realm="EXAMPLE.COM",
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
        "realm = EXAMPLE.COM",
        "kerberos method = dedicated keytab",
        "dedicated keytab file = /etc/samba.keytab",
    ):
        assert expected in lines


def member_group(name: str, **context: object) -> str:
    text = yaml.safe_load((ROLES / "samba/vars/member_group.yml").read_text())[name]
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["bool"] = to_bool
    return env.from_string(text).render(**context).strip()


def test_samba_standalone_mode_picks_its_passdb() -> None:
    base = {"samba_deployment_mode": "standalone", "samba_ldap_passdb_backend": "ldapsam:ldaps://ldap:636"}
    assert member_group("samba_server_role", **base) == "standalone server"
    assert member_group("samba_security_mode", **base) == "user"
    assert member_group("samba_passdb_backend", samba_standalone_passdb="tdbsam", **base) == "tdbsam"
    assert member_group("samba_passdb_backend", samba_standalone_passdb="ldapsam", **base) == "ldapsam:ldaps://ldap:636"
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


def tasks_of(path: str) -> list[dict]:
    return yaml.safe_load((ROLES / path).read_text())


def test_samba_addc_template_writes_only_smb_conf_settings() -> None:
    """dns backend is a samba-tool provision option, not an smb.conf setting (testparm: unknown parameter)."""
    lines = render(
        "samba",
        "global.addc.j2",
        "global_addc_settings",
        samba_server_role="active directory domain controller",
        samba_realm="EXAMPLE.COM",
        samba_dns_forwarders=["192.0.2.1"],
    )
    assert "realm = EXAMPLE.COM" in lines
    assert "dns forwarder = 192.0.2.1" in lines
    assert "idmap_ldb:use rfc2307 = yes" in lines
    assert not [line for line in lines if line.startswith("dns backend")]


def test_samba_addc_writes_smb_conf_to_the_defined_path_and_restarts_through_the_handler() -> None:
    deploy = next(t for t in tasks_of("samba/tasks/configure/server/addc/main.yml") if "ansible.builtin.template" in t)
    assert deploy["ansible.builtin.template"]["dest"] == "{{ samba_file.samba_conf }}"
    (handler,) = tasks_of("samba/handlers/main.yml")
    assert deploy["notify"] in (handler["name"], handler["listen"])
    assert handler["loop"] == "{{ samba_service }}"
    assert handler["ansible.builtin.service"]["name"] == "{{ service }}"


def test_samba_addc_prepares_the_host_before_provision_or_join() -> None:
    steps = {t["name"]: t for t in tasks_of("samba/tasks/configure/server/addc/provision.yml")}
    names = list(steps)
    aside = steps["Keep the packaged or previous smb.conf aside before provisioning"]
    assert aside["ansible.builtin.command"]["creates"].endswith(".pre-addc")
    mask = steps["Stop, disable and mask the file-server services on a domain controller"]
    assert mask["loop"] == "{{ samba_os_service_nt4 }}" and mask["ansible.builtin.systemd"]["masked"] is True
    assert mask["when"] == "samba_addc_mask_file_services | bool"
    provision = names.index("Provision Active Directory Domain Controller via samba-tool")
    join = names.index("Join Replica Nodes into existing Active Directory Domain Cluster")
    for step in (aside["name"], mask["name"], "Unmask the Active Directory domain controller service"):
        assert names.index(step) < min(provision, join)
    krb5 = steps["Install the domain controller's krb5.conf"]
    assert "samba_addc_manage_krb5_conf | bool" in krb5["when"] and names.index(krb5["name"]) > join
    started = steps["Enforce operational state loop across system systemd services"]
    assert started["loop"] == "{{ samba_service }}"
    assert steps["Provision Active Directory Domain Controller via samba-tool"]["no_log"] is True


def test_samba_service_lists_name_each_service() -> None:
    for family in ("debian", "redhat"):
        values = yaml.safe_load((ROLES / f"samba/vars/{family}.yml").read_text())
        for name in values["samba_os_service_nt4"] + values["samba_os_service_addc"]:
            assert "," not in name and " " not in name, (family, name)


def test_samba_ads_member_idmap_is_opt_in() -> None:
    base = {"samba_server_role": "member server", "samba_realm": "EXAMPLE.COM", "samba_workgroup": "EXAMPLE"}
    assert defaults("samba")["samba_ads_member_idmap_backend"] == ""
    lines = render("samba", "global.ads_member.j2", "global_ads_member_settings", **base)
    assert not [line for line in lines if line.startswith("idmap config EXAMPLE")]
    lines = render(
        "samba",
        "global.ads_member.j2",
        "global_ads_member_settings",
        samba_ads_member_idmap_backend="ad",
        samba_idmap_range_low="10000",
        samba_idmap_range_high="999999",
        **base,
    )
    for expected in (
        "idmap config EXAMPLE : backend = ad",
        "idmap config EXAMPLE : range = 10000-999999",
        "idmap config EXAMPLE : schema_mode = rfc2307",
    ):
        assert expected in lines
    lines = render(
        "samba",
        "global.ads_member.j2",
        "global_ads_member_settings",
        samba_ads_member_idmap_backend="sss",
        **base,
    )
    assert "idmap config EXAMPLE : backend = sss" in lines
    assert not [line for line in lines if "schema_mode" in line]


def test_samba_ads_member_join_is_opt_in_and_idempotent() -> None:
    assert defaults("samba")["samba_ads_member_join"] is False
    steps = {t["name"]: t for t in tasks_of("samba/tasks/configure/server/ads_member/main.yml")}
    names = list(steps)
    join = steps["Join this file server to the Active Directory domain"]
    assert join["no_log"] is True
    assert join["when"] == ["samba_ads_member_join | bool", "_samba_ads_testjoin.rc != 0"]
    assert join["ansible.builtin.command"]["argv"][:3] == ["net", "ads", "join"]
    keytab = steps["Write the machine account keys to the dedicated keytab"]
    assert keytab["ansible.builtin.command"]["argv"] == ["net", "ads", "keytab", "create"]
    assert names.index("Deploy Samba server configuration (SSSD Engine Profile)") < names.index(join["name"])


def test_sssd_ad_id_mapping_is_opt_in() -> None:
    base = {"sssd_krb5_realm": "EXAMPLE.COM", "sssd_krb5_server": "dc1.example.com"}
    assert defaults("sssd")["sssd_ad_ldap_id_mapping"] == ""
    lines = render("sssd", "provider.ad.j2", "create", **base)
    assert "id_provider = ad" in lines and "" not in lines, "an empty line would restart SSSD on every host"
    assert not [line for line in lines if line.startswith("ldap_id_mapping")]
    assert "ldap_id_mapping = false" in render(
        "sssd", "provider.ad.j2", "create", sssd_ad_ldap_id_mapping=False, **base
    )
    assert "ldap_id_mapping = false" in render(
        "sssd", "provider.ad.j2", "create", sssd_ad_ldap_id_mapping="false", **base
    )


def test_sssd_joins_ad_before_the_services_start() -> None:
    values = defaults("sssd")
    assert values["sssd_ad_join"] is False and values["sssd_ad_join_password"] == ""
    steps = tasks_of("sssd/tasks/configure/main.yml")
    files = [t["ansible.builtin.include_tasks"] for t in steps]
    assert files == ["01_seed.yml", "02_keys.yml", "03_ad_join.yml", "04_service.yml", "05_pam.yml"]
    assert all((ROLES / "sssd/tasks/configure" / name).is_file() for name in files)
    assert steps[2]["when"] == ["sssd_id_provider == 'ad'", "sssd_ad_join | bool"]
    join = next(t for t in tasks_of("sssd/tasks/configure/03_ad_join.yml") if t.get("no_log"))
    assert join["ansible.builtin.command"]["argv"][:2] == ["adcli", "join"]
    assert "--stdin-password" in join["ansible.builtin.command"]["argv"]
    assert join["ansible.builtin.command"]["stdin"] == "{{ sssd_ad_join_password }}"
    assert join["when"] == "_sssd_ad_testjoin.rc != 0"


def test_sssd_installs_adcli_only_for_an_ad_join() -> None:
    text = yaml.safe_load((ROLES / "sssd/vars/main.yml").read_text())["sssd_dep_pkg_names"]
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["bool"] = to_bool
    env.filters["ternary"] = lambda condition, yes, no: yes if condition else no

    def packages(**context: object) -> str:
        return env.from_string(text).render(sssd_os_dep_pkg_names=["libpam-sss"], **context)

    assert "adcli" not in packages(sssd_id_provider="ldap", sssd_ad_join=False)
    assert "adcli" not in packages(sssd_id_provider="ad", sssd_ad_join=False)
    assert "adcli" in packages(sssd_id_provider="ad", sssd_ad_join=True)


def test_nfs_conf_writes_manage_gids_as_its_own_key() -> None:
    values = defaults("nfs_utils")
    assert values["nfs_utils_mountd_manage_gids"] is True
    assert values["nfs_utils_mountd_options"] == ""
    lines = render("nfs_utils", "nfs.conf.j2", "nfs_conf")
    mountd = lines[lines.index("[mountd]") :]
    assert "manage-gids = y" in mountd
    assert not [line for line in mountd if line.startswith("options =")]


def test_the_older_mountd_options_go_into_two_files() -> None:
    """The README says so: a change of the setting changes nfs.conf and the server's defaults file."""
    for value, conf, defaults_file in (("", [], ""), ("--port 892", ["options = --port 892"], "--port 892")):
        lines = render("nfs_utils", "nfs.conf.j2", "nfs_conf", nfs_utils_mountd_options=value)
        assert [line for line in lines if line.startswith("options =")] == conf
        server = render("nfs_utils", "nfs-kernel-server.j2", "nfs_kernel_server", nfs_utils_mountd_options=value)
        assert f'RPCMOUNTDOPTS="{defaults_file}"' in server


def test_argument_specs_list_every_new_option() -> None:
    expected = {
        "kerberos": ["kerberos_default_ccache_name"],
        "sssd": [
            "sssd_krb5_ccname_template",
            "sssd_kcm_ccache_storage",
            "sssd_ad_ldap_id_mapping",
            "sssd_ad_join",
            "sssd_ad_join_user",
            "sssd_ad_join_password",
        ],
        "autofs": ["autofs_manage_sss_db_dir"],
        "openldap": ["openldap_autofs_cifs_options", "openldap_autofs_nfs_options"],
        "samba": [
            "samba_nt4_kerberos",
            "samba_standalone_passdb",
            "samba_standalone_kerberos",
            "samba_addc_mask_file_services",
            "samba_addc_manage_krb5_conf",
            "samba_ads_member_join",
            "samba_ads_member_idmap_backend",
        ],
        "nfs_utils": ["nfs_utils_mountd_manage_gids", "nfs_utils_mountd_options"],
    }
    for role, names in expected.items():
        spec = yaml.safe_load((ROLES / role / "meta/argument_specs.yml").read_text())["argument_specs"]["main"]
        role_defaults = defaults(role)
        for name in names:
            assert name in spec["options"], (role, name)
            assert spec["options"][name]["default"] == role_defaults[name], (role, name)
