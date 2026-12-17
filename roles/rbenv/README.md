# [rbenv](https://github.com/rbenv/rbenv)

[ruby-build](https://github.com/rbenv/ruby-build)  

[Install-Script](https://stackoverflow.com/questions/37720892/you-dont-have-write-permissions-for-the-var-lib-gems-2-3-0-directory)  

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `rbenv_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `rbenv_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

rbenv is installed for the desktop user (the account that ran sudo), in `~/.rbenv`, with the ruby-build, rbenv-vars
and rbenv-default-gems plugins (`vars/plugins/`).

| State | What it does |
| :--- | :--- |
| `present` | Installs the packages ruby-build needs to compile Ruby, clones rbenv and the plugins, and adds them to `~/.bashrc` (marked blocks). |
| `absent` | Removes `~/.rbenv` (rbenv, plugins and every Ruby it built) and all of the role's `~/.bashrc` blocks. The build packages stay, since other software uses them. |
| `teardown` | The same as `absent`: everything the role creates lives in `~/.rbenv` and those blocks. |

Package names per OS family are the `rbenv_os_*` names in `vars/<os_family>.yml`; `tasks/preflight/` checks the state,
the packages and the plugin definitions before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
