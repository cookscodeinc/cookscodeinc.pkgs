# Rust

[Rust](https://rust-lang.org/) is a general-purpose, multi-paradigm programming language known for its emphasis on performance, memory safety, and concurrency. It is designed to provide the low-level control of languages like C and C++ while eliminating common pitfalls such as null pointer dereferences and buffer overflows through its unique "ownership" system, checked at compile time.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `rust_state` | str | `present` installs and adds Cargo's bin directory to each account's `.bashrc`; `absent` and `teardown` uninstall and remove that block (`~/.cargo` is kept). Choices: `present`, `absent`, `teardown`. | `"present"` |
| `rust_users` | list of dicts | Existing local accounts that get Cargo's bin directory on `PATH` in `.bashrc`. Each entry needs `name`; root is skipped. | `[{"name": "{{ ansible_user \| default(ansible_user_id) }}"}]` |
| `rust_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Accounts

The role manages files and groups for the accounts in `rust_users`, not only the user running Ansible. Accounts must already exist; root is skipped. The role does not use `cookscodeinc.utils` `sudo_user` facts. Each account gets `~/.cargo/bin` on `PATH` through a marked block in its `.bashrc`.

```yaml
rust_users:
  - name: alice
  - name: bob
```

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
