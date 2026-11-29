# DHCPD

[dhcpd](https://linux.die.net/man/8/dhcpd) (DHCP daemon) is a server-side application, primarily the Internet Systems Consortium (ISC) DHCP server, that runs on Linux/Unix systems to dynamically assign IP addresses and network configuration (subnet mask, gateway, DNS) to client devices. It manages "leases" for IP addresses and is commonly used to automate network configuration in enterprise and home environments.  

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `dhcpd_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `dhcpd_is_primary` | bool | Select the primary server configuration. | `true` |
| `dhcpd_peer_server_ip` | str | Peer DHCP server address. | `"192.168.0.3"` |
| `dhcpd_domain_name` | str | DNS domain used by the service. | `"example.com"` |
| `dhcpd_dns_servers` | list | DNS server addresses advertised to clients. | `["192.168.0.2", "192.168.0.4"]` |
| `dhcpd_enable_dydns` | bool | Enable dynamic DNS updates. | `false` |
| `dhcpd_dydns_update_style` | str | Dynamic DNS update style. | `"interim"` |
| `dhcpd_dydns_zones` | list | Dynamic DNS zone configuration mappings. | See `defaults/main.yml` |
| `dhcpd_tsig_algorithm` | str | TSIG signing algorithm. | `"hmac-sha256"` |
| `dhcpd_tsig_secret` | str | TSIG shared secret; supply through encrypted inventory. | Existing example; override |
| `dhcpd_ip_address_space` | str | DHCP subnet address prefix. | `"192.168.0"` |
| `dhcpd_prefix_length` | int | Network prefix length used by the netmask translation (8, 16, or 24). | `24` |
| `dhcpd_netmask` | str | DHCP subnet mask. | `"255.255.255.0"` |
| `dhcpd_router_ip_address` | str | Default router address advertised to clients. | `"192.168.0.1"` |
| `dhcpd_pool_start` | str | First address in the DHCP lease pool. | `"192.168.0.100"` |
| `dhcpd_pool_end` | str | Last address in the DHCP lease pool. | `"192.168.0.200"` |
| `dhcpd_default_lease_time` | int | Default DHCP lease duration in seconds. | `600` |
| `dhcpd_max_lease_time` | int | Maximum DHCP lease duration in seconds. | `7200` |
| `dhcpd_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
