# pxelinux

[pxelinux](https://ltsp.org/guides/pxelinux/) is a bootloader from the Syslinux project used to boot operating systems like Linux over a network using the Preboot Execution Environment (PXE). It downloads the core pxelinux.0 file via TFTP, reads configuration files, and loads kernels or installers.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `pxelinux_state` | str | `present` installs; `absent` and `teardown` uninstall the packages. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `pxelinux_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
