# Podman

[`Podman`](https://podman.io/) is an open-source, daemonless container engine used to develop, manage, and run Open Containers Initiative (OCI) containers and pods.

## Role Variables

| Variable | Type | Description | Default |
| :--- | :--- | :--- | :--- |
| `podman_state` | str | Package lifecycle: present, absent, or teardown. | `"present"` |
| `podman_debug` | bool | Enable diagnostic output. | `false` |
| `podman_manage_compose` | bool | Manage the OS-packaged Compose provider together with Podman. | `false` |

Enable `podman_manage_compose: true` when the host will run Podman Compose
projects using `cookscodeinc.utils.container_engine`. This uses the target
OS package manager, not a Python package installer. The target repositories
must provide the package (normally `podman-compose`). When enabled, absent
and teardown remove the provider package along with Podman; when disabled,
the role does not manage the provider. Persistent container storage is
preserved in both states.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
