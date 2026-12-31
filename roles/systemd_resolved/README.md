# systemd-resolved

systemd-resolved is a system service in Linux that provides network name resolution (DNS, mDNS, and LLMNR) to local applications. It acts as a local stub resolver, handling DNS caching, encryption via DNS-over-TLS (DoT), and routing specific domain queries to specific network interfaces (Split DNS)

## Lifecycle

`systemd_resolved_state` is `present`, `absent` or `teardown`. `absent` stops the service and uninstalls the package (on
Ubuntu the service is part of the package `systemd`, which stays). `teardown` also removes what the role wrote: its
drop-in, its link at `/etc/resolv.conf` and its line in `/etc/hosts`; give the machine another way to look names up
afterwards. Both leave the dependencies
(`systemd_resolved_dep_pkg_names`) installed. Both removals carry the tag `never`: add `--tags all,never`.

## Routing your domain and reverse zones to your DNS server

`systemd_resolved_routing_domains` adds routing-only domains (`~name`) after the search domain. Lookups for them, and
for names under them, go only to `systemd_resolved_dns_servers`, never to DNS servers a network link gets from DHCP.
Kerberos looks names up in both directions, so list your domain and its reverse zones:

```yaml
systemd_resolved_routing_domains: ["example.com", "0.168.192.in-addr.arpa"]
```

## The host's own name in /etc/hosts

Debian writes the host's name on `127.0.1.1` in `/etc/hosts`, and systemd-resolved answers the host's own name from
there, so the host resolves itself to loopback. Set `systemd_resolved_manage_host_entry: true` to replace that line
with `systemd_resolved_host_entry_address` (default: the address of the default route) and
`systemd_resolved_host_entry_names` (default: the fully qualified name, then the short name). The role refuses a
loopback address.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
