# [Bind9](https://wiki.debian.org/Bind9) DNS (Domain Name System)

BIND (Berkeley Internet Name Domain) is a complete, highly portable implementation of the Domain Name System (DNS) protocol.

## Generated files and backups

The role writes `named.conf`, `named.conf.local`, `named.conf.options`, `named.conf.controls`, `named.conf.log` and,
on the primary, the forward and reverse zone files. It keeps no backup copies: the files come from Ansible, so the
repository is their history. With `bind9_remove_old_backups` (default `true`) it also removes the dated copies earlier
versions left behind (`<file>.<pid>.<YYYY-MM-DD@HH:MM:SS>~`, only for the files above).

## Debugging

Test main bind9 configuration file with the following command.  

``` shell
$ sudo named-checkconf
```

Testing **zone** files with the following:  

``` shell
$ sudo named-checkzone example.com /etc/bind/zones/db.example.zone
```

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
