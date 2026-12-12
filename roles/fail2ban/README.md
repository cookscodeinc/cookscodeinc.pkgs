# fail2ban

Installs fail2ban and writes its settings, jails and extra filters as drop-in files.

## Role Variables

| Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| **`fail2ban_state`** | `string` | `"present"` | `present`, `absent` or `teardown`. |
| **`fail2ban_core_conf`** | `dict` | see defaults | Sections of fail2ban.conf, each written to `fail2ban.d/10-<section>.conf`. |
| **`fail2ban_jail_conf`** | `dict` | see defaults | `DEFAULT` and one entry per jail, written to `jail.d/00-DEFAULT.conf` and `jail.d/10-<jail>.conf`. `ignore_ips` is a list. |
| **`fail2ban_extra_jails`** | `dict` | `{}` | Jails merged over `fail2ban_jail_conf`, so one host or group can add a jail without repeating the shared settings. |
| **`fail2ban_filters`** | `dict` | `{}` | Extra filters, name -> `{failregex, ignoreregex, datepattern}`, written to `filter.d/<name>.conf`. |

## Example: a jail for a container's access log

Two things to know:

- fail2ban cuts the date out of each line before matching, so an nginx access-log line reaches the filter with `[]`
  where the date was.
- Docker forwards a published port to the container before the host's `INPUT` chain. The ban therefore goes in
  Docker's `DOCKER-USER` chain (`chain`) and names the **container** port, not the host port.

```yaml
fail2ban_filters:
  headscale-public:
    failregex: '^<HOST> \S+ \S+ \[\] "[^"]*" (400|401|403|404|429|444) '
    ignoreregex: ""
fail2ban_extra_jails:
  headscale-public:
    enabled: "true"
    backend: "auto"
    filter: "headscale-public"
    logpath: "/opt/nginx/logs/public-access.log"
    banaction: "iptables-multiport"
    chain: "DOCKER-USER"
    port: "9443"
    protocol: "tcp"
    maxretry: 10
    findtime: "10m"
    bantime: "12h"
```

The log file must exist before fail2ban starts the jail, so apply the role that writes the log first.

## Author Information

Jared W. Cook, Cook's Code, Inc.
