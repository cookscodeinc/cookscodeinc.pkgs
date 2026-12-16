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

## Standalone file server

```yaml
samba_deployment_mode: "standalone"
samba_standalone_passdb: "ldapsam"   # "tdbsam" (default) keeps users in a local database on this server
samba_standalone_kerberos: true      # take Kerberos tickets from the realm's KDC (sec=krb5 mounts)
```

- `samba_standalone_passdb: tdbsam` (default) is the quick setup: users and Samba passwords live in a local database, and the role adds `samba_admin_user` there.
- `samba_standalone_passdb: ldapsam` reads users and Samba passwords from OpenLDAP with the same `samba_ldap_*` settings as `nt4_pdc`; the role stores `samba_ldap_secret` (from Vault) with `smbpasswd -w`.
- `samba_standalone_kerberos: true` writes `realm`, `kerberos method = dedicated keytab` and `dedicated keytab file` (`/etc/samba.keytab`, filled with the `cifs/` key by the kerberos role). A user who opens a share with a ticket is the Unix account of the same name (SSSD or local). Clients without a ticket, such as Windows or WinPE, still open shares with a name and password.
- Guests are refused (`map to guest = never`), and there are no domain logons, logon scripts or profiles.

## Kerberos in NT4 domain controller mode

`samba_nt4_kerberos` (default `false`) adds `realm`, `kerberos method = dedicated keytab` and `dedicated keytab file` (`/etc/samba.keytab`, filled with the `cifs/` key by the kerberos role) to the NT4 settings, so smbd can take Kerberos tickets from `sec=krb5` mounts.

## Requirements

- Ansible 2.10 or later.
- For Kerberos (`samba_standalone_kerberos`, `samba_nt4_kerberos`, `ads_member`): a `cifs/<host>` key in `/etc/samba.keytab`, made by the kerberos role.
- For `ldapsam`: an OpenLDAP directory with the Samba schema (the openldap role) and its manager password in `samba_ldap_secret`.

## Testing

- `tests/test_sso_share_mount_options.py` renders the `standalone` and `nt4_pdc` settings with the defaults and with the options on.
- `tests/test_role_pattern.py` and `tests/test_role_interfaces.py` check the collection's role standards.
- `testparm /etc/samba/smb.conf` checks a written configuration on the server.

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
wbinfo --name-to-sid "JCOOK3701\Domain Users"
```

``` shell
wbinfo --sid-to-gid $(wbinfo --name-to-sid "JCOOK3701\Domain Users"
```

``` shell
sudo net sam show "jcook3701\pxeuser"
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
