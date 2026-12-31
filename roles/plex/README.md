# Plex

Plex offers a stable, resource-efficient, and ideal solution for self-hosted media streaming.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `plex_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `plex_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

| State | What it does |
| :--- | :--- |
| `present` | Adds the Plex repository (Debian, RedHat), installs Plex Media Server, adds the `plex` account to its hardware groups, and starts and enables the service. |
| `absent` | Stops the service and removes the package. The library database and settings in `/var/lib/plexmediaserver` stay. |
| `teardown` | `absent`, then removes the Plex repository and the library database and settings. Your media files are never touched. |

Package names, groups and repository settings per OS family are the `plex_os_*` names in `vars/<os_family>.yml`;
`tasks/preflight/` checks the state and the package names before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
