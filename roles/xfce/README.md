# Xfce

[Xfce](https://www.xfce.org/) is a lightweight desktop environment for UNIX-like operating systems. It aims to be fast and low on system resources, while still being visually appealing and user friendly.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `xfce_state` | str | `present`, `absent` or `teardown` (also removes the settings and autostart files the role deployed). | `"present"` |
| `xfce_user` | str | Account or application user name. | `"{{ sudo_user \| default(ansible_env.SUDO_USER \| default(ansible_user_id, true)) }}"` |
| `xfce_theme` | str | Desktop theme. | `"Arc-Dark"` |
| `xfce_icon_theme` | str | Desktop icon theme. | `"Papirus-Dark"` |
| `xfce_button_layout` | str | Window button layout. | `"O\|SHMC"` |
| `xfce_interface_font` | str | Desktop interface font. | `"Noto Sans 10"` |
| `xfce_mono_font` | str | Monospace font. | `"JetBrains Mono 10"` |
| `xfce_autostart_apps` | list | Desktop autostart application mappings. | `[{"name": "ctrl:nocaps", "exec": "/usr/bin/setxkbmap -option ctrl:nocaps"}]` |
| `xfce_screen_locker` | str | `""` leaves the installed locker alone; `xfce4-screensaver` installs Xfce's in-session locker and removes light-locker. | `""` |
| `xfce_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Screen locker

light-locker, the locker many Xfce installs start with, locks by switching to a lightdm login screen on a separate
display (VT). On a machine with the NVIDIA proprietary driver the switch back to the desktop after unlocking can leave
a black screen, which only `systemctl restart lightdm` clears, and that ends the desktop session.
`xfce_screen_locker: xfce4-screensaver` installs Xfce's own locker, which locks inside the running session, and
removes light-locker. Xfce's lock command (`xflock4`), the idle lock and the lock before sleep then use it. It starts
at the next login, so log out and back in once.

Run only this part, without touching the theme, fonts, autostart entries or the running window manager:

```sh
ansible-playbook site.yml --tags=xfce_screen_locker --limit HOST
```

## Layout

The role follows the collection's role pattern (see `kerberos` and `openldap`): `tasks/main.yml` loads
`vars/<os_family>.yml`, runs `tasks/preflight/` (`01_state.yml`, `02_screen_locker.yml`, `03_user.yml`) so wrong
inputs stop every state before anything changes, and dispatches to `tasks/state/install.yml`, `uninstall.yml` or
`teardown.yml`; `state/install.yml` runs `tasks/configure/main.yml`, whose phases are `01_xfconf.yml` (settings channels),
`02_autostart.yml`, `03_screen_locker.yml` and `04_session_reload.yml`.
