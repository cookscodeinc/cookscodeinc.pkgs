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
| `cups_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `cups_server` | bool | Enable server configuration. | `false` |
| `cups_port` | str | Service port; retains the existing default value type. | `"631"` |
| `cups_share_printers` | bool | Share printers via CUPS. | `false` |
| `cups_allowed_networks` | list | Networks allowed to access CUPS. | `["192.168.1.0/24"]` |
| `cups_servers` | list | CUPS print server addresses. | `["192.168.1.50"]` |
| `cups_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
