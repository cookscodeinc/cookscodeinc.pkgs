# Bash

Bash (Bourne-Again Shell) is a powerful Unix shell and command language, acting as a command-line interpreter for Linux and macOS.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `bash_state` | str | `present` writes `~/.bashrc` and `~/.bash_aliases`; `absent` removes the `EDITOR` line; `teardown` also removes `~/.bash_aliases` and puts the `.bashrc` from before the role back when there is a copy of it. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `bash_user_name` | str | Account name for the generated user configuration. | `"{{ ansible_user_id }}"` |
| `bash_user_group` | str | Group for the generated user configuration. | `"{{ ansible_user_id }}"` |
| `bash_user_home` | str | Home directory for the generated user configuration. | `"{{ ansible_env.HOME }}"` |
| `bash_show_git_branch` | bool | Include the current Git branch in the shell prompt. | `true` |
| `bash_history_size` | int | Shell history size. | `10000` |
| `bash_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
