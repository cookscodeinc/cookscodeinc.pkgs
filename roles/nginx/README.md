# Nginx HTTP Server

HTTP web server, reverse proxy, content cache, load balancer, TCP/UDP proxy server, and mail proxy server.

PXE Server

```shell
$ ansible-playbook cookscodeinc.pkgs.nginx.yml -K
```

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `nginx_state` | str | `present` installs; `absent` and `teardown` uninstall the packages. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `nginx_top_level_domain` | str | Top-level domain component. | `"com"` |
| `nginx_second_level_domain` | str | Second-level domain component. | `"example"` |
| `nginx_domain_name` | str | DNS domain used by the service. | `"{{ nginx_second_level_domain }}.{{ nginx_top_level_domain }}"` |
| `nginx_enabled_sites` | list | Site configuration list. | `[]` |
| `nginx_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
