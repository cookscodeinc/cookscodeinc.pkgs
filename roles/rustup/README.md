# rustup

[`rustup`](https://rustup.rs/) is an installer for the systems programming language Rust

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `rustup_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `rustup_init_url` | str | Installer download URL. | `"https://sh.rustup.rs"` |
| `rustup_file` | dict | Role file-path mapping. | `{"package": "/tmp/rustup-init.sh"}` |
| `rustup_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
