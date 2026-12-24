# Samba

[Samba](https://www.samba.org/) is the most feature-rich Open Source implementation of the SMB and Active Directory protocols for Linux and UNIX-like systems. This role installs it, writes `smb.conf` for one of six deployment modes, provisions the matching accounts and shares, and removes it again (`samba_state`: `present`, `absent`, `teardown`).

## Deployment modes

`samba_deployment_mode` picks one. The role sets the server role, security mode and password backend for each mode (`vars/member_group.yml`).

| Mode | What the server is | Users and passwords | Kerberos |
| --- | --- | --- | --- |
| `addc` | Active Directory domain controller | Samba's own directory | Built in |
| `ads_member` | File server in an Active Directory domain | The domain, through SSSD | Dedicated keytab |
| `nt4_pdc` (default) | Classic (NT4-style) primary domain controller | OpenLDAP (`ldapsam`) | Optional: `samba_nt4_kerberos` |
| `nt4_member` | File server in a classic domain | The classic domain controller | No |
| `standalone` | File server with no domain | Local `tdbsam` or OpenLDAP `ldapsam`: `samba_standalone_passdb` | Optional: `samba_standalone_kerberos` |
| `client` | Client tools and mounts only | — | — |

Samba's own documentation recommends against new classic (NT4) domains; modern Windows joins them only with SMB 1. For a Linux single sign-on setup (OpenLDAP and an MIT or Heimdal KDC) with shares that Windows opens by name and password, `standalone` with `ldapsam` and Kerberos is the supported fit.

## Passwords

- The role has no default password. `standalone`, `addc` and a joining `ads_member` stop before they change anything while a password they need is empty or blank, or is one an older version of this role printed as a default or an example, also with blanks or a line end around it (`tasks/preflight/02_inputs.yml`). Set them from an encrypted inventory.
- In those modes no password is on a command line, where every user of the host could read it: the programs get it on standard input. (The classic NT4 modes still pass `samba_ldap_secret` as an argument.)

| Mode | Passwords it needs |
| --- | --- |
| `standalone` with `tdbsam` | `samba_admin_password` |
| `standalone` with `ldapsam` | `samba_ldap_secret` |
| `addc` | `samba_admin_password`, and `password` of every entry in `samba_addc_provision_users` |
| `ads_member` with `samba_ads_member_join` | `samba_admin_password` |

## Standalone file server

```yaml
samba_deployment_mode: "standalone"
samba_standalone_passdb: "ldapsam"   # "tdbsam" (default) keeps users in a local database on this server
samba_ldap_secret: "{{ vault_samba_ldap_secret }}"   # with tdbsam: samba_admin_password
samba_standalone_kerberos: true      # take Kerberos tickets from the realm's KDC (sec=krb5 mounts)
```

- `samba_standalone_passdb: tdbsam` (default) is the quick setup: users and Samba passwords live in a local database, and the role adds `samba_admin_user` there.
- `samba_standalone_passdb: ldapsam` reads users and Samba passwords from OpenLDAP with the same `samba_ldap_*` settings as `nt4_pdc`; the role stores `samba_ldap_secret` in Samba's secrets database on every run (`smbpasswd -W`).
- `samba_standalone_kerberos: true` writes `realm`, `kerberos method = dedicated keytab` and `dedicated keytab file` (`/etc/samba.keytab`, filled with the `cifs/` key by the kerberos role). A user who opens a share with a ticket is the Unix account of the same name (SSSD or local). Clients without a ticket, such as Windows or WinPE, still open shares with a name and password.
- Guests are refused (`map to guest = never`), and there are no domain logons, logon scripts or profiles.
- The `smb.conf` found on the first run is kept as `smb.conf.pre-standalone`.
- Shares for accounts named in `valid_users` are proven on a real server; a share for a group (`type: group`) and the home shares do not work in this mode yet, because the role writes a domain's group and Samba then refuses everyone.

## Active Directory domain

A Samba AD domain brings its own directory and Kerberos KDC. The usual layout is two or more domain controllers that replicate each other, file shares on a separate member server, and Linux clients joined with SSSD.

### Domain controllers (`addc`)

```yaml
samba_deployment_mode: "addc"
samba_primary_dc: "dc1.example.com"           # provisions the domain (samba-tool domain provision --use-rfc2307)
samba_additional_dcs: ["dc2.example.com"]     # join as replicating DCs (samba-tool domain join ... DC)
samba_admin_user: "Administrator"             # the account the additional controllers join with
samba_admin_password: "{{ vault_samba_admin_password }}"   # becomes the password of the domain's Administrator
```

- Before provisioning or joining, the role moves any existing `smb.conf` to `smb.conf.pre-addc`, stops, disables and masks the file-server services (`samba_addc_mask_file_services`), and unmasks the AD DC service (`samba-ad-dc`, `samba` on RHEL).
- The domain is provisioned with a random password, and the next step gives the Administrator `samba_admin_password`. It must meet Samba's own rules (at least 7 characters of three kinds). A setup that breaks off starts again from the beginning on the next run; until it is done, `smb.conf.addc-unfinished` marks it.
- The role refuses to set up a domain over the directory of an earlier one (`private/sam.ldb`).
- `samba_addc_manage_krb5_conf` (default `true`) installs samba-tool's `private/krb5.conf` as `/etc/krb5.conf`. Set it `false` if another role manages that file on the same host.
- The host asks itself for names from then on: systemd-resolved gives up its local listener and `/etc/resolv.conf` names the host's own address.
- `samba_addc_provision_groups` and `samba_addc_provision_users` (both empty) list groups and accounts to make on the first controller; `defaults/main.yml` shows an example of each.
- `samba_addc_dns_backend` is passed to samba-tool; the built-in DNS server forwards to `samba_dns_forwarders`.
- Samba advises against serving file shares from a domain controller; use a member server for them.

**Taking it off again.** `samba_state: absent` and `teardown` unmask the services and put `/etc/krb5.conf` and `/etc/resolv.conf` back from the copies the role kept (`.pre-addc`), so the host can become a file server. `absent` keeps `/etc/samba` and the domain's directory, and `addc` picks that domain up again; `teardown` deletes both.

**Another mode for this host.** Run `teardown` first, with `samba_deployment_mode` still `addc`. The role refuses every other mode, before it changes anything, while the host's `smb.conf` is a domain controller's (also after `absent`, which keeps that file) or a domain controller's setup broke off there.

### Member file server (`ads_member`)

```yaml
samba_deployment_mode: "ads_member"
samba_ads_member_join: true              # net ads join, then the machine keys go to /etc/samba.keytab
samba_admin_user: "Administrator"
samba_admin_password: "{{ vault_samba_admin_password }}"
samba_ads_member_idmap_backend: "sss"    # or "ad" (rfc2307 uidNumber/gidNumber) or "rid"
samba_idmap_range_low: "10000"           # the domain's IDs
samba_idmap_range_high: "999999"
```

- `samba_ads_member_join` (default `false`) joins with `samba_admin_user` / `samba_admin_password`, skipped when `net ads testjoin` passes. A joined host without `/etc/samba.keytab` gets its keys on the next run, and the run stops when there are still none. (Samba 4.21 and later writes that file only as its setting `sync machine password to keytab` says, which this role does not write.)
- `samba_ads_member_idmap_backend` (default empty, none written) maps the domain's users and groups: `sss` asks SSSD (needs the `sssd-winbind-idmap` package), `ad` reads rfc2307 IDs, `rid` derives them from SIDs. It needs a range of its own: `samba_idmap_range_low` to `samba_idmap_range_high` may not overlap 3000 to 7999, which `smb.conf` gives to all other domains, so the role's default range is refused.
- The host needs SSSD running with the AD provider (the sssd role: `sssd_id_provider: ad`).
- The join is proven on a real domain; the sign-in of domain users is not: with `rid` they were refused, and `sss` and `ad` were not run.

Linux clients join with the sssd role (`sssd_id_provider: ad`, `sssd_ad_join: true`, `sssd_ad_ldap_id_mapping: false` for an rfc2307 domain).

## Kerberos in NT4 domain controller mode

`samba_nt4_kerberos` (default `false`) adds `realm`, `kerberos method = dedicated keytab` and `dedicated keytab file` (`/etc/samba.keytab`, filled with the `cifs/` key by the kerberos role) to the NT4 settings, so smbd can take Kerberos tickets from `sec=krb5` mounts.

## Requirements

- Ansible 2.10 or later.
- For Kerberos with your own KDC (`samba_standalone_kerberos`, `samba_nt4_kerberos`): a `cifs/<host>` key in `/etc/samba.keytab`, made by the kerberos role. In `ads_member` the domain join writes the keys there instead (`samba_ads_member_join`).
- For `addc` and `ads_member`: DNS that resolves the domain (the domain controllers' built-in DNS or your own) and time in sync.
- For `ldapsam`: an OpenLDAP directory with the Samba schema (the openldap role) and its manager password in `samba_ldap_secret`.

## Testing

- `tests/test_sso_share_mount_options.py` renders the `standalone`, `nt4_pdc`, `addc` and `ads_member` settings with the defaults and with the options on, and checks the domain controller preparation order.
- `tests/test_samba_modes_run.py` runs the `standalone`, `ads_member` and `addc` modes with real Ansible and stand-ins for the Samba programs and the services: what is written, what is called, that a repeat changes nothing, which passwords are refused, that no password is in the list of running processes, a domain controller that is refused another mode until it is taken off, and then becomes a file server, and a setup and a join that broke off.
- `tests/test_role_pattern.py` and `tests/test_role_interfaces.py` check the collection's role standards.
- `testparm /etc/samba/smb.conf` checks a written configuration on the server.

Never run on real machines: a second domain controller, and any of these modes on Red Hat systems.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--
# Authors Notes:

sudo tail -n 50 /var/log/samba/log.localhost
sudo journalctl -u smbd --no-pager -n 50

**Helpful commands** for testing **samba** configuration files.

``` shell
$ testparm /etc/samba/smb.conf
```

``` shell
$ smbclient -L <hostname> -k
```
```
wbinfo --name-to-sid "EXAMPLE\Domain Users"
```

``` shell
wbinfo --sid-to-gid $(wbinfo --name-to-sid "EXAMPLE\Domain Users"
```

``` shell
sudo net sam show "EXAMPLE\example-user"
```


TODO:
If you need multiple Active Directory servers for redundancy or scale, you use one of these two standard configurations:

    * Additional/Secondary Domain Controller: You provision a second Samba machine using samba_deployment_mode: "addc", but instead of provisioning a fresh domain, you join it to your existing domain as an Additional DC. Both machines will replicate the database, and if one dies, the other keeps the network alive.  
    * Domain Member File/Print Server: You provision a machine using samba_deployment_mode: "member_sssd". It joins the AD domain managed by your addc and acts as a dedicated file share worker, offloading resource traffic from your domain controllers.  

TODO: Test Samba Client code.  Using autofs for samba mounts so it's on the back burner.

    Planning for the future now by locking down a clean, modern SSSD + Kerberos Member Server.

    Since there are no Windows clients yet, setting this up as a flexible third option gives full architecture options later. If future Windows clients use tools like MIT Kerberos for Windows or we set up a Cross-Forest Trust down the road, they will get seamless Single Sign-On (SSO) directly through this pipeline

    # 1. Establish Server Role (Not a DC)
    server role = member server
    security = user

    # 2. Bind to external Kerberos Realm
    realm = YOUR-KERBEROS-REALM.COM
    kerberos method = system keytab

    # 3. Connect to your OpenLDAP Server
    passdb backend = ldapsam:ldap://://yourdomain.com
    ldap suffix = dc=yourdomain,dc=com
    ldap user suffix = ou=People
    ldap group suffix = ou=Groups
    ldap admin dn = cn=admin,dc=yourdomain,dc=com

    # 4. ID Mapping for Linux/Windows compatibility
    idmap config * : backend = tdb
    idmap config * : range = 3000-7999
    idmap config YOURDOMAIN : backend = ldap
    idmap config YOURDOMAIN : range = 10000-99999

    {% if share.comment is defined %}comment = {{ share.comment }}{% endif %}
    path = {{ share.path }}
    {% if share.public is defined %}public = {{ share.public }}{% endif %}
    {% if share.valid_users is defined %}valid users = {{ share.valid_users }}{% endif %}
    {% if share.force_user is defined %}force user = {{ share.force_user }}{% endif %}
    {% if share.force_group is defined %}force group = {{ share.force_group }}{% endif %}
    {% if share.read_only is defined %}read only = {{ share.read_only }}{% endif %}
    {% if share.writable is defined %}writable = {{ share.writable }}{% endif %}
    {% if share.browsable is defined %}browseable = {{ share.browsable }}{% endif %}
    {% if share.guest_ok is defined %}guest ok = {{ share.guest_ok }}{% endif %}
    {% if share.create_mask is defined %}create mask = {{ share.create_mask }}{% endif %}
    {% if share.force_create_mode is defined %}force create mode = {{ share.force_create_mode }}{% endif %}
    {% if share.directory_mask is defined %}directory mask = {{ share.directory_mask }}{% endif %}
    {% if share.force_directory_mode is defined %}force directory mode = {{ share.force_directory_mode }}{% endif %}

    old smb cfg settings for nt4_pdc:

    winbind max domain connections = 10
    winbind enum users = yes
    winbind enum groups = yes
    winbind use default domain = yes
    winbind nested groups = yes
-->
