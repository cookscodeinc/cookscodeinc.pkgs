# [i3 Window Manager](https://i3wm.org/)

i3 is a tiling window manager, completely written from scratch. The target platforms are GNU/Linux and BSD operating systems, our code is Free and Open Source Software (FOSS) under the BSD license. i3 is primarily targeted at advanced users and developers.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `i3_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `i3_users` | list | Accounts for which to configure the desktop. | `["{{ sudo_user \| default(ansible_env.SUDO_USER \| default(ansible_user_id, true)) }}"]` |
| `i3_video_ports` | list | Display output names. | `["DP-1"]` |
| `i3_application_launcher` | str | Desktop application launcher. | `"rofi"` |
| `i3_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
