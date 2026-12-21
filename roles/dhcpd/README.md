# dhcpd (ISC Kea)

DHCP for the network with [ISC Kea](https://www.isc.org/kea/). The role used to install ISC DHCP (`isc-dhcp-server`),
which ISC stopped maintaining in 2022 and replaced with Kea (owner decision 2026-12-11). The role keeps its name and
its `dhcpd_` variables; it removes the old `isc-dhcp-server` package when it finds it.

## What it sets up

| Part | Kea daemon | When |
| :--- | :--- | :--- |
| Address server: pool, router, DNS servers, domain and search domains, NTP servers, extra options, fixed addresses | `kea-dhcp4` | always |
| Dynamic DNS: each lease gets forward and reverse records on the BIND primary, signed with a TSIG key | `kea-dhcp-ddns` | `dhcpd_enable_dydns` |
| Two servers in hot standby (the standby takes over when the primary stops answering) | `kea-dhcp4` HA hook + `kea-ctrl-agent` | `dhcpd_peer_server_ip` set |

Every configuration file is checked by Kea itself (`kea-dhcp4 -t`, `kea-dhcp-ddns -t`, `kea-ctrl-agent -t`) before it
replaces the live one, so a bad file never reaches the service. Files that hold the TSIG secret or the HA password are
readable only by root and Kea's user, and are never shown in Ansible's output. Leases are kept in Kea's memfile
database (`/var/lib/kea/kea-leases4.csv`).

**Only one DHCP server per network.** Turning this role on next to another DHCP server (for example a router's) gives
clients two answers. Switch the other one off at the same time.

## Variables

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `dhcpd_state` | `present` | `present`, `absent` (remove packages) or `teardown` (also configuration and leases). |
| `dhcpd_interfaces` | `[]` | Interfaces to serve. Empty: the default interface. |
| `dhcpd_ip_address_space` / `dhcpd_prefix_length` / `dhcpd_subnet` | `192.168.0` / `24` / `""` | The network. `dhcpd_subnet` (CIDR) overrides the other two. |
| `dhcpd_router_ip_address` | `192.168.0.1` | Default gateway. |
| `dhcpd_pool_start` / `dhcpd_pool_end` | `192.168.0.100` / `.200` | Pool for machines without a fixed address. |
| `dhcpd_default_lease_time` / `dhcpd_max_lease_time` | `600` / `7200` | Lease lengths in seconds. |
| `dhcpd_domain_name` | `example.com` | Domain name; also the suffix of dynamic DNS names. |
| `dhcpd_domain_search` | `[]` | Search domains. Empty: the domain name. |
| `dhcpd_dns_servers` | two examples | DNS servers handed to clients. |
| `dhcpd_ntp_servers` | `[]` | NTP servers handed to clients. |
| `dhcpd_extra_options` | `[]` | Anything else, in Kea option-data form: `{name: "tftp-server-name", data: "192.0.2.25"}` or `{code: 43, data: "..."}`. |
| `dhcpd_reservations` | `[]` | Fixed addresses: `{hostname, mac, ip}` per machine. |
| `dhcpd_enable_dydns` | `false` | Dynamic DNS updates to BIND. |
| `dhcpd_dydns_server_ip` | first DNS server | BIND primary that takes the updates. |
| `dhcpd_tsig_key_name` / `dhcpd_tsig_algorithm` / `dhcpd_tsig_secret` | `dhcpd-update-key` / `hmac-sha256` / `""` | The TSIG key BIND accepts; the secret comes from encrypted inventory and is required with dynamic DNS. |
| `dhcpd_dydns_zones` | `[]` | Zones to update. Empty: the forward zone and the reverse zone of the address space. |
| `dhcpd_is_primary` / `dhcpd_peer_server_ip` | `true` / `""` | The pair: this server's role and the other server's address. Empty peer: one server. |
| `dhcpd_ha_this_name` / `dhcpd_ha_peer_name` | short host name / `peer` | Names in the pair (each server lists both; they must match across the two). |
| `dhcpd_ha_listen_ip` / `dhcpd_ha_port` | default address / `8000` | Where each control agent listens for its peer. |
| `dhcpd_ha_auth_user` / `dhcpd_ha_auth_password` | `kea-ha` / `""` | Optional basic authentication between the control agents (password from encrypted inventory). |
| `dhcpd_debug` | `false` | Show the settings and fixed addresses after writing the files. |

## Example: the home network, primary on one host

```yaml
dhcpd_ip_address_space: "192.0.2"
dhcpd_router_ip_address: "192.0.2.1"
dhcpd_pool_start: "192.0.2.100"
dhcpd_pool_end: "192.0.2.199"
dhcpd_domain_name: "example.com"
dhcpd_dns_servers: ["192.0.2.2", "192.0.2.24"]
dhcpd_ntp_servers: ["192.0.2.2"]
dhcpd_reservations:
  - {hostname: "host-a", mac: "aa:bb:cc:dd:ee:01", ip: "192.0.2.25"}
dhcpd_enable_dydns: true
dhcpd_tsig_key_name: "192.0.2.25"
dhcpd_tsig_secret: "{{ vault_dhcpd_tsig_secret }}"
dhcpd_is_primary: true
dhcpd_peer_server_ip: "192.0.2.24"
dhcpd_ha_this_name: "dhcp-a"
dhcpd_ha_peer_name: "dhcp-b"
```

The bind9 role accepts updates signed with a key named after each entry of `bind9_dydns_update_servers`
(`bind9_enable_dydns`); use that name and its secret here.

## Debugging

```shell
sudo kea-dhcp4 -t /etc/kea/kea-dhcp4.conf
journalctl -u kea-dhcp4-server -u kea-dhcp-ddns-server -u kea-ctrl-agent
```

## Role layout

The role follows the collection's role pattern: `tasks/preflight/` checks the state (every run) and the pool,
reservations and dynamic DNS key (to install) before any change; `tasks/state/install.yml`, `uninstall.yml` and
`teardown.yml` hold the lifecycle; `tasks/configure/` writes the Kea files (01), runs the services this host needs (02)
and shows the settings with `dhcpd_debug` (03). Package and service names per OS family are the `dhcpd_os_*` names in
`vars/<os_family>.yml`.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
