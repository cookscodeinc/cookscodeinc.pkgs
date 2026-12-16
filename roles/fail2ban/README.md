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

## How many tries the sshd jail allows

The default sshd jail blocks an address after 5 failures within 10 minutes (`maxretry: 5`, `findtime: "10m"`).
sshd logs a failure for every key it refuses as well as for each wrong password, so a lower number can block someone
after a single mistyped password. Failures older than `findtime` are forgotten, so the count starts again by itself.
A blocked address is let back in after `bantime` (default `4h`), or at once with
`fail2ban-client set sshd unbanip <address>`.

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
