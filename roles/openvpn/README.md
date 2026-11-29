# OpenVPN

[OpenVPN](https://github.com/OpenVPN/openvpn) is an open source VPN daemon

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `openvpn_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `openvpn_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
