# K3s

Package-managed lifecycle only. K3s upstream normally uses its installer or binary; this role requires a trusted, preconfigured OS package source. No upstream installer is run. Set the service name for agent packages as appropriate. Teardown removes only the managed config file, not cluster data.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `k3s_state` | str | Package lifecycle state. | `"present"` |
| `k3s_debug` | bool | Display non-sensitive settings. | `false` |
| `k3s_pkg_names` | list | Explicit packages from a trusted configured repository. | `[]` |
| `k3s_service` | str | Package-provided systemd unit name. | `"k3s"` |
| `k3s_service_enabled` | bool | Enable the package-provided service. | `true` |
| `k3s_service_state` | str | Desired service state. | `"started"` |
| `k3s_manage_config` | bool | Manage the role-owned config.yaml. | `true` |
| `k3s_config_dir` | path | Configuration directory. | `"/etc/rancher/k3s"` |
| `k3s_config` | dict | K3s YAML configuration; may include secrets. | `{}` |
