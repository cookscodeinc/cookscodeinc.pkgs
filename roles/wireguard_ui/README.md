# Wireguard UI

[`WireGuard-UI`](https://github.com/ngoduykhanh/wireguard-ui) A web user interface to manage your WireGuard setup.

## Future Work

This should probably be run with docker-compose

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `wireguard_ui_state` | str | Role lifecycle state.; choices: present, absent, teardown | `"present"` |
| `wireguard_ui_debug` | bool | Display non-sensitive role settings. | `false` |
| `wireguard_ui_pkg_names` | list | Packages from trusted configured OS repositories. | `[]` |
| `wireguard_ui_dep_pkg_names` | list | Additional OS dependency packages. | Dynamic |

Requires an explicit trusted OS package supplying WireGuard UI. The role does not deploy containers, change WireGuard interfaces, or modify authentication. Dependency packages and configuration/data paths are preserved on removal.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
