# Prometheus

[Prometheus](https://github.com/prometheus/prometheus), a Cloud Native Computing Foundation project, is a systems and service monitoring system. It collects metrics from configured targets at given intervals, evaluates rule expressions, displays the results, and can trigger alerts when specified conditions are observed.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `prometheus_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `prometheus_exporter` | str | Prometheus exporter package. | `"prometheus-node-exporter"` |
| `prometheus_port` | int | Service port; retains the existing default value type. | `9100` |
| `prometheus_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

| State | What it does |
| :--- | :--- |
| `present` | Installs Prometheus and starts and enables the service. |
| `absent` | Stops the service and removes the package. The role does not touch `/var/lib/prometheus`; Debian's package deletes the collected metrics only on purge. |
| `teardown` | `absent`, then purges the package configuration (Debian) and removes the collected metrics. |

Package names per OS family are the `prometheus_os_*` names in `vars/<os_family>.yml`, which also list the exporter
packages (`prometheus_exporters`); the role does not install exporters yet, and `prometheus_exporter` and
`prometheus_port` are not applied. `tasks/preflight/` checks the state and the package names before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
