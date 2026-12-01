# Libvirt

Install Libvirt, QEMU, cloud image verification and initialization utilities
from the operating system package repositories, including the nftables
command for scoped network guards. This role does not explicitly enable
or start the nftables service. This role uses the shared
`cookscodeinc.utils.pkg_manager` role and OS-specific package variables.
Supported hosts are Ubuntu 22.04 and 24.04 on amd64. Packages are installed
with state present; no explicit upgrade, repository replacement, group
membership changes, network configuration or VM creation is requested.
Package maintainer scripts may start services or create a default network
on fresh hosts. Existing host service configuration is not managed here.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `libvirt_state` | str | Install or retain host packages; present only. | `"present"` |
| `libvirt_debug` | bool | Display non-sensitive package installation details. | `false` |

Use `cookscodeinc.utils.libvirt_guest` separately for reviewed guest
provisioning. Hardware virtualization and guest OS support are checked
during guest preflight. The package role does not remove or purge shared
hypervisor dependencies, modify firewall policy, grant agent access to
Libvirt or configure existing guests. Removal needs a separate reviewed
host retirement procedure because other guests may depend on the packages.

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.
