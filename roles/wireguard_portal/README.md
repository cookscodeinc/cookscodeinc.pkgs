# Wireguard Portal

[`WireGuard Portal`](https://wgportal.org/latest/) (wg-portal): An enterprise-ready, self-hosted web application built to manage traditional hub-and-spoke WireGuard servers with advanced user management (LDAP, OAuth, Passkeys).

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `wireguard_portal_state` | str | Role lifecycle state.; choices: present, absent, teardown | `"present"` |
| `wireguard_portal_debug` | bool | Display non-sensitive role settings. | `false` |
| `wireguard_portal_pkg_names` | list | Packages from trusted configured OS repositories. | `[]` |

Requires an explicit trusted OS package supplying WireGuard Portal. This role does not download release binaries, install containers, change WireGuard interfaces or configure web authentication. Supply and manage service configuration separately.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
