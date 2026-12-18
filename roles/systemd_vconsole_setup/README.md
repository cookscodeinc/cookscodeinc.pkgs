# systemd-vconsole-setup

[systemd-vconsole-setup](https://www.freedesktop.org/software/systemd/man/latest/systemd-vconsole-setup.service.html) is a systemd service and backend tool responsible for configuring and setting up the Linux virtual consoles (TTYs) during boot. It reads from the /etc/vconsole.conf file and applies your keyboard layouts (keymaps) and screen fonts by invoking loadkeys and setfont

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `systemd_vconsole_setup_state` | str | Role lifecycle state.; choices: present, absent, teardown | `"present"` |
| `systemd_vconsole_setup_debug` | bool | Display non-sensitive role settings. | `false` |
| `systemd_vconsole_setup_pkg_names` | list | OS packages providing console keyboard and font tools. | `["kbd"]` |
| `systemd_vconsole_setup_manage_config` | bool | Manage only a marked block in /etc/vconsole.conf. | `false` |
| `systemd_vconsole_setup_keymap` | str | Console keymap; required when configuration is managed. | `""` |
| `systemd_vconsole_setup_font` | str | Optional console font. | `""` |
| `systemd_vconsole_setup_apply_config` | bool | Restart the package-provided one-shot service after a configuration change. | `false` |

Never removes the shared systemd or kbd packages, disables the static one-shot unit, or replaces the entire console configuration. Configuration and applying it to a running console are separately opt-in. Absent/teardown remove only the marked block and succeed when /etc/vconsole.conf does not exist. When the role created the file (its first line is the role's marker), teardown also removes the file once nothing else is in it.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
