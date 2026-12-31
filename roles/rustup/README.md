# rustup

[`rustup`](https://rustup.rs/) is an installer for the systems programming language Rust

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `rustup_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `rustup_init_url` | str | Installer download URL (`https://`, or `file://` for a staged copy). | `"https://sh.rustup.rs"` |
| `rustup_default_toolchain` | str | Toolchain the installer sets up (`stable`, `nightly`, a version, or `none`). | `"stable"` |
| `rustup_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

rustup is installed for the desktop user (the account that ran sudo), in `~/.cargo` and `~/.rustup`; a run as root
changes nothing.

| State | What it does |
| :--- | :--- |
| `present` | Runs the installer only while `~/.cargo/bin/rustup` is missing, then removes the downloaded installer and adds `~/.cargo/bin` to `~/.bashrc` (a marked block). Toolchain updates stay with `rustup update`. |
| `absent` | `rustup self uninstall -y` (rustup, every toolchain and `~/.cargo/bin`) and removes the `~/.bashrc` block. |
| `teardown` | `absent`, then removes what is left of `~/.cargo` (crate cache, `cargo install` binaries) and `~/.rustup`. |

`tasks/preflight/` checks the state and the installer settings before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
