# UxPlay

[UxPlay](https://github.com/fdh2/uxplay) is a free, open-source AirPlay server that lets you mirror your iPhone, iPad, or Mac screen (with audio) directly to your PC. It turns your computer into an Apple TV-like receiver, making it ideal for presentations, streaming, or watching videos on a larger screen.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `uxplay_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `uxplay_desktop_icon` | bool | Create a desktop launcher. | `true` |
| `uxplay_desktop_gui` | str | Desktop environment for the launcher. | `"xfce"` |
| `uxplay_firewall_backend` | str | Firewall backend. | `"ufw"` |
| `uxplay_firewall_rules` | list | Firewall rule mappings. | See `defaults/main.yml` |
| `uxplay_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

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
