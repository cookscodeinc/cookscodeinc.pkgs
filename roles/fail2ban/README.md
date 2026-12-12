# fail2ban

Installs fail2ban and writes its settings, jails and extra filters as drop-in files.

## Role Variables

| Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| **`fail2ban_state`** | `string` | `"present"` | `present`, `absent` or `teardown`. |
| **`fail2ban_core_conf`** | `dict` | see defaults | Sections of fail2ban.conf, each written to `fail2ban.d/10-<section>.conf`. |
| **`fail2ban_jail_conf`** | `dict` | see defaults | `DEFAULT` and one entry per jail, written to `jail.d/00-DEFAULT.conf` and `jail.d/10-<jail>.conf`. `ignore_ips` is a list. |
| **`fail2ban_filters`** | `dict` | `{}` | Extra filters, name -> `{failregex, ignoreregex, datepattern}`, written to `filter.d/<name>.conf`. |

## Example: a jail for a container's access log

Bans for ports published by Docker must go in the `DOCKER-USER` chain, because Docker's NAT runs before `INPUT`:

```yaml
fail2ban_filters:
  headscale-public:
    failregex: '^<HOST> \S+ \S+ \[[^]]+\] "[^"]*" (400|401|403|404|429|444) '
    ignoreregex: ""
fail2ban_jail_conf:
  headscale-public:
    enabled: "true"
    backend: "auto"
    filter: "headscale-public"
    logpath: "/opt/nginx/logs/public-access.log"
    banaction: 'iptables-multiport[chain="DOCKER-USER"]'
    port: "443"
    maxretry: 10
    findtime: "10m"
    bantime: "12h"
```

## Author Information

Jared W. Cook, Cook's Code, Inc.
