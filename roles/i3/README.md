# [i3 Window Manager](https://i3wm.org/)

i3 is a tiling window manager, completely written from scratch. The target platforms are GNU/Linux and BSD operating systems, our code is Free and Open Source Software (FOSS) under the BSD license. i3 is primarily targeted at advanced users and developers.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `i3_state` | str | `present` installs and writes each account's `~/.config/i3/config`; `absent` uninstalls; `teardown` also deletes each account's `~/.config/i3`. Both leave the dependencies (`i3_dep_pkg_names`) installed. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `i3_users` | list of dicts | Existing local accounts that get a generated `~/.config/i3/config`. Each entry needs `name`; root is skipped. | `[{"name": "{{ ansible_user \| default(ansible_user_id) }}"}]` |
| `i3_video_ports` | list | Display output names. | `["DP-1"]` |
| `i3_application_launcher` | str | Desktop application launcher. | `"rofi"` |
| `i3_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Accounts

The role manages files and groups for the accounts in `i3_users`, not only the user running Ansible. Accounts must already exist; root is skipped. The role does not use `cookscodeinc.utils` `sudo_user` facts. Each account gets `~/.config/i3/config` from the role template; an existing file is backed up first.

```yaml
i3_users:
  - name: alice
```

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
