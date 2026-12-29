# Ansible

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `ansible_state` | str | `present` installs the packages; `absent` and `teardown` uninstall `ansible_pkg_names`, which is empty today. Both leave the dependencies (`ansible_dep_pkg_names`) installed. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `ansible_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
