# Grafana

[Grafana](https://github.com/grafana/grafana) allows you to query, visualize, alert on and understand your metrics no matter where they are stored. Create, explore, and share dashboards with your team and foster a data-driven culture:

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `grafana_state` | str | `present` adds the repository and installs; `absent` stops the service and uninstalls; `teardown` also removes the repository, its key, `/etc/grafana` and the logs. The dashboards (`/var/lib/grafana`) stay. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `grafana_user` | str | Account or application user name. | `"admin"` |
| `grafana_password` | str | Application password; override the existing example credential through encrypted inventory. | Existing example; override |
| `grafana_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
