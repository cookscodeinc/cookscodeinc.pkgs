# Postgres

[Postgres](https://www.postgresql.org/) PostgreSQL is a powerful, open source object-relational database system with over 35 years of active development that has earned it a strong reputation for reliability, feature robustness, and performance.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `postgres_state` | str | `present` installs; `absent` and `teardown` stop the service and uninstall the packages. The databases stay. Both leave the dependencies (`postgres_dep_pkg_names`) installed. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `postgres_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
