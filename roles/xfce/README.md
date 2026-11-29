# Xfce

[Xfce](https://www.xfce.org/) is a lightweight desktop environment for UNIX-like operating systems. It aims to be fast and low on system resources, while still being visually appealing and user friendly.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `xfce_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `xfce_user` | str | Account or application user name. | `"{{ sudo_user \| default(ansible_env.SUDO_USER \| default(ansible_user_id, true)) }}"` |
| `xfce_theme` | str | Desktop theme. | `"Arc-Dark"` |
| `xfce_icon_theme` | str | Desktop icon theme. | `"Papirus-Dark"` |
| `xfce_button_layout` | str | Window button layout. | `"O\|SHMC"` |
| `xfce_interface_font` | str | Desktop interface font. | `"Noto Sans 10"` |
| `xfce_mono_font` | str | Monospace font. | `"JetBrains Mono 10"` |
| `xfce_autostart_apps` | list | Desktop autostart application mappings. | `[{"name": "ctrl:nocaps", "exec": "/usr/bin/setxkbmap -option ctrl:nocaps"}]` |
| `xfce_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |
