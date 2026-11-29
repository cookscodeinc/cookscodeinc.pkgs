# [rbenv](https://github.com/rbenv/rbenv)

[ruby-build](https://github.com/rbenv/ruby-build)  

[Install-Script](https://stackoverflow.com/questions/37720892/you-dont-have-write-permissions-for-the-var-lib-gems-2-3-0-directory)  

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `rbenv_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `rbenv_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
