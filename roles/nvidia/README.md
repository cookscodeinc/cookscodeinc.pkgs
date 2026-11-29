# Nvidia Drivers

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `nvidia_state` | str | Role lifecycle state.; choices: present, absent, teardown | `"present"` |
| `nvidia_debug` | bool | Display non-sensitive role settings. | `false` |
| `nvidia_pkg_names` | list | Packages from trusted configured OS repositories. | `[]` |

Choose the exact driver packages compatible with your GPU, kernel, distribution and configured repositories. No driver branch, third-party repository, kernel module change, or reboot is assumed. Teardown preserves configuration.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
