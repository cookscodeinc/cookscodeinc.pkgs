# OpenLDAP

OpenLDAP Software is an open source implementation of the Lightweight Directory Access Protocol.

## Acronyms

* Online Configuration (OLC)

## Authors Notes

### Roadmap

Look into updating project to utilize **slapd-smbk5pwd** as an option for system password management.
Currently kerberos is completely separate from ldap server and utilizes its own principal (database)
to store user keys.

``` shell
[ User ] ---> ( Changes Password via LDAP )
                     |
                     v
             [ OpenLDAP Server ]
                     |
         ( smbk5pwd Overlay Intercepts )
          /          |          \
         v           v           v
  [ Linux Hash ]  [ Samba Hash ]  [ Kerberos Keys ]
  (SSHA/Argon2)   (NTLM Hash)    (AES/DES Keys)
```

ldif schemas:

1. PKINIT (Public Key Cryptography for Initial Authentication in Kerberos)

2. l

## Passwords

None of these has a default. The install state stops before it changes anything while one is empty or still has a value
this collection used to ship: set your own in your inventory or vault. Uninstall and teardown ask for none.

| Variable | Description | Default |
| --- | --- | --- |
| `openldap_admin_password` | Password of the main administrative user. Required on a master and a slave. | `""` |
| `openldap_replication_password` | Password of the replication account. Required on a master and a slave. | `""` |
| `password` of each entry in `openldap_bootstrap_users` | Password of that account. Required on a master. | `""` |

## Automount entry options

| Variable | Description | Default |
| --- | --- | --- |
| `openldap_autofs_cifs_options` | Options after `-fstype=cifs,` in each SMB map entry. `{sec}` becomes the share's `auth_mode`. | `"sec={sec},multiuser,vers=3.11"` |
| `openldap_autofs_nfs_options` | Options after `-fstype=nfs,` in each NFS map entry. | `"sync,sec={sec},noatime"` |

A share in `openldap_autofs_mounts` can set its own `options`. An NFS share with `export` is written as `host:/export`. For user mounts on a multiuser SMB share, `sec={sec},multiuser,cruid=0,noperm,vers=3.11` lets the server decide permissions.

**Entries that are in the directory already do not change.** The role adds the automount entries and accepts "already exists", so new options reach new entries only, and the run reports no error. To give an existing share new options, delete its entry and run the role again, which then writes it with the new options:

```shell
ldapdelete -x -W -D "cn=admin,dc=example,dc=com" "automountKey=media,automountMapName=auto.shares,ou=AutoMount,dc=example,dc=com"
```

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--

Authors Notes:

Phase 1: Server and Engine Configuration (The Settings Tier)01_config_bootstrap.ldif.j2 (Old: bootstrap_config.ldif.j2)Instantiates the blank cn=config offline engine schema skeleton.01_config_database.ldif.j2 (Old: db_config.ldif.j2)Provisions the active backend data store engine layout, root passwords, indices, and ACL rules.Phase 2: Directory Directory Initialization (The Core Data Tier)02_data_structure.ldif.j2 (Old: base_structure.ldif.j2)Deploys the static parent organizational containers (ou=Users, ou=Groups, ou=Computers).02_data_seed.ldif.j2 (Old: bootstrap_data.ldif.j2)Seeds the active structural network objects (bootstrap groups and human user profiles).Phase 3: Ecosystem Extensions and Node Integration (The Active Features Tier)03_feature_replication.ldif.j2 (Old: replication.ldif.j2)Sets node IDs and establishes consumer syncrepl sync pipelines.features/Holds the runtime plugin modules (sudo, ppolicy, samba) processed sequentially by your dynamic loop engine.ldap.conf.j2Kept exactly as it is. It maps cleanly as a standard client-side configuration file wrapper, separating itself from database manipulation actions.

Helpful commands:

``` shell
sudo sssctl domain-status example.com
```
-->
