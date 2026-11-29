# Plex

Plex offers a stable, resource-efficient, and ideal solution for self-hosted media streaming.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `plex_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `plex_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
