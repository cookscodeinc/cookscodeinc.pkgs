# K3s

A small Kubernetes on one machine, installed in one of two ways:

- **From your OS package repository** (`k3s_pkg_names`). The repository has to be there already.
- **The program as K3s releases it** (`k3s_version` and `k3s_sha256`), for x86_64 Linux with systemd. The file is only installed
  when it has the checksum you give. Upstream's install script is not run.

```yaml
- hosts: "k3s_servers"
  become: true
  roles:
    - role: "cookscodeinc.pkgs.k3s"
      vars:
        k3s_version: "v1.37.4+k3s1"
        # The line "k3s" of sha256sum-amd64.txt of that release.
        k3s_sha256: "ad6b0a993104a25431e33689048daa021c446e0dbe084da22ab3efe4cea65107"
        k3s_config:
          disable: ["traefik", "servicelb", "metrics-server"]
```

To update, write another version with its checksum: K3s restarts, the containers go on. Go up one minor version at a time.

| State | Package | Released program |
| :--- | :--- | :--- |
| `absent` | The package goes | Its containers end, program and unit go; the data stays in `/var/lib/rancher/k3s` |
| `teardown` | And the managed config file; the cluster's data stays | And the config file; with `k3s_delete_data_on_teardown: true` **all data of the cluster** too |

Firewall rules K3s made in the kernel stay until the machine restarts.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `k3s_state` | str | `present`, `absent`, `teardown`. | `"present"` |
| `k3s_debug` | bool | Display non-sensitive settings. | `false` |
| `k3s_pkg_names` | list | Explicit packages from a trusted configured repository. | `[]` |
| `k3s_version` | str | Release to install as a program. Not together with `k3s_pkg_names`. | `""` |
| `k3s_sha256` | str | Checksum of that release's file `k3s`. | `""` |
| `k3s_download_url` | str | Where the releases are; a mirror needs the same folders. | `"https://github.com/k3s-io/k3s/releases/download"` |
| `k3s_wait_seconds` | int | How long a released K3s gets until its node is ready. | `300` |
| `k3s_delete_data_on_teardown` | bool | `teardown` of the released program also deletes all data of the cluster. | `false` |
| `k3s_service` | str | Package-provided systemd unit name. | `"k3s"` |
| `k3s_service_enabled` | bool | Enable the service. | `true` |
| `k3s_service_state` | str | Desired service state. | `"started"` |
| `k3s_manage_config` | bool | Manage the role-owned config.yaml. | `true` |
| `k3s_config_dir` | path | Configuration directory. | `"/etc/rancher/k3s"` |
| `k3s_config` | dict | K3s YAML configuration; may include secrets. | `{}` |
