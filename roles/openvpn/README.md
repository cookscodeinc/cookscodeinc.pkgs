# OpenVPN

[OpenVPN](https://github.com/OpenVPN/openvpn) is an open source VPN daemon

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `openvpn_state` | str | `present` installs; `absent` and `teardown` uninstall the packages (no-op until package names are set). Choices: `present`, `absent`, `teardown`. | `"present"` |
| `openvpn_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
