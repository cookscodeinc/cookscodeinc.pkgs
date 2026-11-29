# Prometheus

[Prometheus](https://github.com/prometheus/prometheus), a Cloud Native Computing Foundation project, is a systems and service monitoring system. It collects metrics from configured targets at given intervals, evaluates rule expressions, displays the results, and can trigger alerts when specified conditions are observed.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `prometheus_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `prometheus_exporter` | str | Prometheus exporter package. | `"prometheus-node-exporter"` |
| `prometheus_port` | int | Service port; retains the existing default value type. | `9100` |
| `prometheus_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
