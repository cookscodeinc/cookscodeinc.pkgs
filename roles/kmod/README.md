# Kmod

[kmod](https://github.com/kmod-project/kmod) kmod is a set of tools to handle common tasks with Linux kernel modules like insert, remove, list, check properties, resolve dependencies and aliases.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `kmod_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `kmod_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
