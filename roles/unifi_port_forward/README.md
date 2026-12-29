# unifi_port_forward

Keeps named port-forward rules on a UniFi OS gateway (UCG, UDM, UXG) through the gateway's local Network API. It runs
from the control machine: nothing is installed on the gateway. Rules are matched by **name**; a rule changes only when
one of its managed fields differs, and the play always signs out, even after a failure.

Used to forward only TCP 443 to the public Headscale listener (`192.0.2.25:443`).

## Security

- Use a **local-only** UniFi admin (Restrict to local access, Network role Site Admin), not a UI.com account. Give
  the username and password from encrypted inventory; every call that carries them or the session is `no_log`.
- `unifi_port_forward_validate_certs` is `true` by default. UniFi gateways ship a self-signed certificate; set it
  to `false` only on a LAN you trust, because the admin password crosses this connection.
- `src` can limit who may reach the forward (`any`, an address, or a CIDR).

## Role Variables

| Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| **`unifi_port_forward_state`** | `string` | `"present"` | `present` creates or updates the rules; `absent` and `teardown` delete them by name. |
| **`unifi_port_forward_controller`** | `string` | `""` | Gateway base URL, e.g. `https://192.0.2.1`. |
| **`unifi_port_forward_site`** | `string` | `"default"` | UniFi site name. |
| **`unifi_port_forward_username`** | `string` | `""` | Local-only admin user. |
| **`unifi_port_forward_password`** | `string` | `""` | That admin's password (no_log). |
| **`unifi_port_forward_validate_certs`** | `bool` | `true` | Verify the gateway's TLS certificate. |
| **`unifi_port_forward_rules`** | `list` | `[]` | Rules: `name`, `dst_port`, `fwd`, `fwd_port` (default `dst_port`), `proto` (`tcp`), `src` (`any`), `enabled` (`true`), `log` (`false`), `interface` (`wan`). |

## Example

```yaml
- name: Forward only the public Headscale listener
  hosts: localhost
  gather_facts: false
  roles:
    - role: cookscodeinc.pkgs.unifi_port_forward
      vars:
        unifi_port_forward_controller: "https://192.0.2.1"
        unifi_port_forward_username: "{{ vault_unifi_api_username }}"
        unifi_port_forward_password: "{{ vault_unifi_api_password }}"
        unifi_port_forward_rules:
          - name: "headscale-public"
            dst_port: 443
            fwd: "192.0.2.25"
            proto: "tcp"
```

## Author Information

Jared W. Cook, Cook's Code, Inc.
