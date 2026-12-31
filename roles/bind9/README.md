# [Bind9](https://wiki.debian.org/Bind9) DNS (Domain Name System)

BIND (Berkeley Internet Name Domain) is a complete, highly portable implementation of the Domain Name System (DNS) protocol.

## A change arrives, or the run fails

A run that ends without an error has loaded the zones on every name server. One that cannot do that fails and says why.

1. **Names first.** Host names and aliases in `bind9_zone_records` are checked before anything is written, and the message
   names the wrong entry. One wrong name (`code_review`, a space) makes named refuse the whole zone.
2. **A new serial for a changed zone, and only for that.** The primary compares each zone with its file. When they differ,
   the new serial is the highest of today's date with `01`, the serial in the file plus one, and one more than any name
   server of the zone serves. So a second change on one day arrives too, and a new day alone changes nothing. A zone file
   that an earlier version of this role wrote gets a new serial once, whether or not its records differ.
3. **BIND checks the new files before one of them replaces the old one.** They are written into a private temporary folder
   first: `named-checkzone -k fail` for each zone, `named-checkconf` for the whole configuration. When BIND refuses
   something, the run fails with BIND's own words, and every server keeps the files and the zones it has.
4. **One name server after the other, the primary first.** Each one gets its files, reloads named, and has to have loaded
   every zone before the next one is touched. When one does not come through, or fails a check before its turn, the ones
   after it stay as they are.
5. **A reload, not a restart.** named goes on answering meanwhile. It is only restarted when it does not answer `rndc` at
   all, because `bind9_rndc_port` or the key has changed. When it answers and refuses, the run fails and named goes on
   with what it has.
6. **Every name server is asked at the end.** The primary asks itself and each of `bind9_secondary_servers` for the serial
   of every zone, also those that are not part of the run, until all of them serve the same one. They get
   `bind9_zone_timeout` seconds (default 60) for each zone, one zone after the other: with four zones and one server down
   a run took five and a half minutes to fail. A machine that does not answer at all takes longer still. The message names
   the server and the zone. The role asks on every run, so a run that changes nothing does not hide what an earlier one
   left behind.

If a run still fails there although the server is back, run it again after ten minutes. named waits about that long before
it asks a primary again that it could not reach, or that refused it the zone, and `rndc` does not shorten the wait.

Known limit, only for zones that named signs itself (`inline-signing`): after named on the primary was stopped, or after an
older version of this role ran in between, a run can fail at the last step, and so can every run after it, although every
name is served on every server. named then leaves the serial of the signed zone lower than the one in the zone file, and
the role takes that for a zone that has not arrived.

The turns need Ansible's default strategy (`linear`). The primary has to reach the secondaries on `bind9_dns_port`, and
they have to answer it (its address belongs to `bind9_ip_address_space`).

```yaml
- name: Name servers
  hosts: name_servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.bind9
      vars:
        bind9_is_primary: "{{ inventory_hostname == 'ns1.example.com' }}"
        bind9_primary_servers: ["192.0.2.2"]
        bind9_secondary_servers: ["192.0.2.3"]
        bind9_second_level_domain: "example"
        bind9_ip_address_space: "192.0.2"
        bind9_reverse_ip_address_space: "2.0.192"
        bind9_zone_records:
          - {hostname: "ns1", ip: "192.0.2.2", aliases: ["dns"]}
          - {hostname: "ns2", ip: "192.0.2.3"}
          - {hostname: "box", ip: "192.0.2.25", aliases: ["wiki", "*.apps"]}
```

The primary needs a record of its own in `bind9_zone_records`: the zone names it as its name server.

## Who may ask

A name server answers only the clients in `bind9_acl_clients`; it refuses everybody else. **Whoever is in the list may use
the server for every name on the internet**, not only for the names of your zones: the role always switches recursion on,
and BIND lets the clients of `allow-query` use it.

The default is the host itself and its own network (`bind9_ip_address_space` with `bind9_prefix_length`), for the primary
and the secondaries alike. A site that sets the list writes the whole list. It can do so for one machine only:

```yaml
bind9_acl_clients:
  - "127.0.0.0/8"
  - "192.0.2.0/24"      # the network, with every name server in it
  - "172.16.0.0/12"     # containers on the name server's own host
```

Containers on a name server's own host need an entry when that server is asked by the host's address: they ask from the
address they have in Docker's network, because Docker hides that address only on the way to other machines. When it is
refused, Docker asks the next server of the host's `/etc/resolv.conf`, and one that does not know your zones answers that
the name does not exist. Containers on every other machine ask from that machine's address and need nothing.

The run stops before it changes anything when

- the host itself (`127.0.0.1`) or an address of `bind9_primary_servers` or `bind9_secondary_servers` is in none of the
  networks: named would take such a list and refuse the network from that moment on;
- `none` or `!any`, which are the same, stands before the networks: it refuses everybody;
- the list is open to everybody (`any`, `!none`, `0.0.0.0/0`, `::/0`): on a machine that the internet reaches that is an
  open resolver, which others use for attacks.

An entry with `!` in front refuses; as in BIND the first entry that fits decides. Put an entry such as `!localnets`
behind the networks: the run stops when it stands before them, because it may refuse them. BIND's short form `172.16/12`
is `172.16.0.0/12`. Capitals make no difference in BIND's own names (`any`, `none`, `localhost`, `localnets`). The name
servers themselves are plain addresses, without a name or a port. BIND's own name `localnets` (every network this host
has an address in) can be added, but does not stand in for the networks above, because only the server knows them; on a
rented server it is the network of the provider, with its other customers. An entry that BIND cannot read is refused by
`named-checkconf` before a file is replaced.

## Zones with dynamic updates

With `bind9_enable_dydns`, named keeps the names it gets from the DHCP server in the zone files. The role therefore writes
such a file once, when it is not there, and never over the one named keeps. A later run compares the two: when a record of
the settings is not in the zone, the run fails, names the record and changes nothing. A record that was taken out of the
settings stays in the zone, and the role cannot tell. There are two ways to change a fixed record in such a zone:

- send the change as a dynamic update (`nsupdate`) with the key of one of `bind9_dydns_update_servers`, or
- stop named on the primary, move the zone file and its journal (`<file>.jnl`) away, and run the role again. It writes the
  zone from the settings; the names of the DHCP clients come back when they renew their leases.

A zone without dynamic updates may have a journal too: named keeps one when it signs zones and may write in the folder. That
one holds only the steps from one zone file to the next. The role leaves it to named while named has the zone loaded, and
removes it when named has not: an old journal beside a changed file makes named refuse the zone.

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

With `--check` a run changes nothing either, but BIND still checks the new files, so a file it refuses fails there too.

By hand:

Test main bind9 configuration file with the following command.  

``` shell
$ sudo named-checkconf
```

Testing **zone** files with the following:  

``` shell
$ sudo named-checkzone -k fail example.com /etc/bind/zones/db.example.zone
```

## Subdomains and more reverse zones

A zone record can set `subdomain`: `{hostname: "agent-ci", ip: "192.168.100.66", subdomain: "agents"}` becomes
`agent-ci.agents.example.com` in the forward zone, with a matching PTR record. The main reverse zone
(`bind9_reverse_ip_address_space`) only takes records whose address is in `bind9_ip_address_space`. For other /24
networks, list their first three octets in `bind9_extra_reverse_networks` (for example `["192.168.100"]`): each gets
its own `<c>.<b>.<a>.in-addr.arpa` zone and file, signed like the main zones, and removed by teardown.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
