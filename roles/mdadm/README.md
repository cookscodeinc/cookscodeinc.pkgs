# Madam

Manager of Linux Software RAID implemented through Multiple Devices driver.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `mdadm_state` | str | `present` installs; `absent` and `teardown` uninstall the packages. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `mdadm_mount_directory` | str | RAID mount directory. | `"/media/raid"` |
| `mdadm_configuration_directory` | str | RAID configuration directory. | `"/etc/mdadm"` |
| `mdadm_fstab_configuration_directory` | str | Directory containing fstab. | `"/etc"` |
| `mdadm_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
