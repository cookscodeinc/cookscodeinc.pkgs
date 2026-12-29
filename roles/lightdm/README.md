# LightDM

LightDM is a lightweight, cross-desktop display manager (login screen) for Linux that manages X and Wayland servers, user logins, and graphical greeters. Known for being fast and highly customizable, it is used by default in various Linux distributions like Xubuntu and Mint. It supports multiple desktop environments and provides a simple, efficient interface for starting user sessions.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `lightdm_state` | str | `present` installs and configures; `absent` stops the service and uninstalls; `teardown` also removes LightDM's settings, state, cache and logs. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `lightdm_desktop_envs` | list | Available desktop environments. | `["xfce", "gnome", "kde"]` |
| `lightdm_window_manager` | str | Window manager. | `"xfce4"` |
| `lightdm_session_manager` | str | Desktop session manager. | `"xfce4-session"` |
| `lightdm_greeter` | str | Display-manager greeter. | `"lightdm-gtk-greeter"` |
| `lightdm_greeter_show_manual_login` | bool | Allow manual login in the greeter. | `true` |
| `lightdm_greeter_hide_users` | bool | Hide the user list in the greeter. | `false` |
| `lightdm_directory` | dict | Role directory mapping. | `{"config": "/etc/lightdm/"}` |
| `lightdm_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
