# CUPS (Common UNIX Printing System)

[CUPS](https://openprinting.github.io/cups/) is the current standards-based, open source printing system developed by OpenPrinting for Linux® and other Unix®-like operating systems. CUPS uses IPP Everywhere™ to support printing to local and network printers.

## Project Utilization

### CUPS Server

Install and configure **CUPS** Server.

``` shell
$ ansible-playbook cookscodeinc.pkgs.cups.yml -K
```

### CUPS Client

Install and configure **CUPS** Client.

``` shell
$ ansible-playbook cookscodeinc.pkgs.cups.yml -K -e "cups_server=false"
```

### Uninstall CUPS

Uninstall **CUPS** Server/Client and remove configuration.

``` shell
$ ansible-playbook cookscodeinc.pkgs.cups.yml -K -e "cups_state=absent"
```

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `cups_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `cups_server` | bool | Enable server configuration. | `false` |
| `cups_port` | str | Service port; retains the existing default value type. | `"631"` |
| `cups_share_printers` | bool | Share printers via CUPS. | `false` |
| `cups_allowed_networks` | list | Networks allowed to access CUPS. | `["192.168.1.0/24"]` |
| `cups_servers` | list | CUPS print server addresses. | `["192.168.1.50"]` |
| `cups_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

| State | What it does |
| :--- | :--- |
| `present` | Installs CUPS. With `cups_server: true` it deploys `cupsd.conf` and starts the daemon; otherwise it writes `client.conf` pointing at `cups_servers`. |
| `absent` | Stops the daemon and removes the packages. |
| `teardown` | `absent`, then purges the packages' configuration (Debian) and removes `cupsd.conf` and `client.conf`. |

Package names per OS family are the `cups_os_*` names in `vars/<os_family>.yml`; `tasks/preflight/` checks the state,
the package names and that a client has at least one print server before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
