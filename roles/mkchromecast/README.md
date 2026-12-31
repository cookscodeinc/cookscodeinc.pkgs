# Mkchromecast

[Mkchromecast](https://mkchromecast.com/) is an open-source, Python-based application that allows you to stream system audio and video from your macOS or Linux desktop directly to Google Cast devices and Sonos speakers. It features a system tray menu, supports high-resolution audio (up to 24-bit/96kHz), and can transcode files in real-time using node.js or ffmpeg.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `mkchromecast_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `mkchromecast_manage_firewall` | bool | Manage firewall rules. | `true` |
| `mkchromecast_firewall_backend` | str | Firewall backend. | `"ufw"` |
| `mkchromecast_firewall_rules` | list | Firewall rule mappings. | `[{"port": 5000, "proto": "tcp", "comment": "Mkchromecast HTTP server stream"}]` |
| `mkchromecast_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

| State | What it does |
| :--- | :--- |
| `present` | Installs Mkchromecast and the Xfce panel plugin (xfce4-genmon-plugin). A repeat run changes nothing. |
| `absent` | Removes Mkchromecast. The panel plugin stays, since other roles (uxplay) use it. |
| `teardown` | `absent`, then purges Mkchromecast's package configuration (Debian). |

Package names per OS family are the `mkchromecast_os_*` names in `vars/<os_family>.yml` (Debian only today);
`tasks/preflight/` checks the state and the package names before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--

# Authors Notes:

-->
