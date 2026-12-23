# [Bind9](https://wiki.debian.org/Bind9) DNS (Domain Name System)

BIND (Berkeley Internet Name Domain) is a complete, highly portable implementation of the Domain Name System (DNS) protocol.

## Generated files and backups

The role writes `named.conf`, `named.conf.local`, `named.conf.options`, `named.conf.controls`, `named.conf.log` and,
on the primary, the forward and reverse zone files. It keeps no backup copies: the files come from Ansible, so the
repository is their history. With `bind9_remove_old_backups` (default `true`) it also removes the dated copies earlier
versions left behind (`<file>.<pid>.<YYYY-MM-DD@HH:MM:SS>~`, only for the files above).

## Debugging

Set `bind9_debug_mode: true` (for example on the command line, `-e bind9_debug_mode=true`) to have the role show, after
it writes the files: its settings (domain, primary and secondary, allowed clients, forwarders, DNSSEC, dynamic DNS),
each zone and its file, the zone records it built (host, address, aliases; on the primary), and the results of
`named-checkconf` and `named-checkzone`. It changes nothing.

By hand:

Test main bind9 configuration file with the following command.  

``` shell
$ sudo named-checkconf
```

Testing **zone** files with the following:  

``` shell
$ sudo named-checkzone example.com /etc/bind/zones/db.example.zone
```

## Subdomains and more reverse zones

A zone record can set `subdomain`: `{hostname: "agent-ci", ip: "192.168.100.66", subdomain: "agents"}` becomes
`agent-ci.agents.example.com` in the forward zone, with a matching PTR record. The main reverse zone
(`bind9_reverse_ip_address_space`) only takes records whose address is in `bind9_ip_address_space`. For other /24
networks, list their first three octets in `bind9_extra_reverse_networks` (for example `["192.168.100"]`): each gets
its own `<c>.<b>.<a>.in-addr.arpa` zone and file, signed like the main zones, and removed by teardown.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
