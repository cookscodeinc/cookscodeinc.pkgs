# UxPlay

[UxPlay](https://github.com/fdh2/uxplay) is a free, open-source AirPlay server that lets you mirror your iPhone, iPad, or Mac screen (with audio) directly to your PC. It turns your computer into an Apple TV-like receiver, making it ideal for presentations, streaming, or watching videos on a larger screen.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `uxplay_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `uxplay_desktop_icon` | bool | Deploy the application menu entry for the toggle script. | `true` |
| `uxplay_desktop_gui` | str | Desktop environment for the launcher. | `"xfce"` |
| `uxplay_firewall_backend` | str | Firewall backend. | `"ufw"` |
| `uxplay_firewall_rules` | list | Firewall rule mappings. | See `defaults/main.yml` |
| `uxplay_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

| State | What it does |
| :--- | :--- |
| `present` | Installs UxPlay, the GStreamer plugins it needs and the Xfce panel plugin, then deploys the toggle script (`~/.local/bin/uxplay-toggle.sh`) and, with `uxplay_desktop_icon`, its menu entry for the desktop user. The files are kept up to date on every run, also when UxPlay was already installed. |
| `absent` | Removes UxPlay. The GStreamer plugins and the panel plugin stay, since other software uses them. |
| `teardown` | `absent`, then removes the toggle script and the menu entry. |

Package names per OS family are the `uxplay_os_*` names in `vars/<os_family>.yml` (Debian only today);
`tasks/preflight/` checks the state and the package names before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--
Authors Notes:
TODO: Firewall needs to be figured out in future for this and other apps.

Checkout: doubletake
AirPlay screen mirroring sender for Linux. Streams your desktop to an Apple TV using the AirPlay 2 mirroring protocol.

Idea for firewall tasks ->

# UFW Task Block
- name: Configure UFW rules for UxPlay
  community.general.ufw:
    rule: allow
    port: "{{ item.port | string }}"
    proto: "{{ item.proto }}"
    comment: "{{ item.comment }}"
  loop: "{{ uxplay_firewall_rules }}"
  when:
    - uxplay_manage_firewall | bool
    - uxplay_firewall_backend == 'ufw'

# Firewalld Task Block (Example of swapping backends easily)
- name: Configure Firewalld rules for UxPlay
  ansible.posix.firewalld:
    port: "{{ item.port }}/{{ item.proto }}"
    zone: public
    state: enabled
    permanent: true
    immediate: true
  loop: "{{ uxplay_firewall_rules }}"
  when:
    - uxplay_manage_firewall | bool
    - uxplay_firewall_backend == 'firewalld'

-->
