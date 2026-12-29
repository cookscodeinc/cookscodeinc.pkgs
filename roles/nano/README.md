# GNU nano

[GNU nano](https://www.nano-editor.org/) is a user-friendly, command-line text editor for Linux/Unix, often pre-installed for editing configuration files. It operates directly in the terminal without a GUI. Key commands include nano <file> to open, Ctrl+O to save, Ctrl+X to exit, and Ctrl+W to search. It supports syntax highlighting and search.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `nano_state` | str | `present` installs and writes each user's `~/.nanorc`; `absent` uninstalls; `teardown` also deletes each `~/.nanorc` and nano's history. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `nano_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
