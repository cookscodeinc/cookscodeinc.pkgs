# rdiff-backup

[Rdiff-backup](https://rdiff-backup.net/) backs up one directory to another, possibly over a network. The target directory ends up a copy of the source directory, but extra reverse diffs are stored in a special subdirectory of that target directory, so you can still recover files lost some time ago. The idea is to combine the best features of a mirror and an incremental backup. Rdiff-backup also preserves subdirectories, hard links, dev files, permissions, uid/gid ownership (if it is running as root), modification times, acls, eas, resource forks, etc. Finally, rdiff-backup can operate in a bandwidth efficient manner over a pipe, like rsync. Thus you can use rdiff-backup and ssh to securely back a hard drive up to a remote location, and only the differences will be transmitted.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `rdiff_backup_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `rdiff_backup_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

| State | What it does |
| :--- | :--- |
| `present` | Installs rdiff-backup. |
| `absent` | Removes it. |
| `teardown` | `absent`, then purges the package configuration (Debian). Backups made with rdiff-backup are your data and are never removed by the role. |

Package names per OS family are the `rdiff_backup_os_*` names in `vars/<os_family>.yml` (RedHat needs EPEL);
`tasks/preflight/` checks the state and the package names before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
