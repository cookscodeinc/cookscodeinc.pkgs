# Ruby

[Ruby](https://www.ruby-lang.org/en/) is a high-level, dynamically typed, object-oriented programming language designed for developer productivity and simplicity. Created by Yukihiro "Matz" Matsumoto in the mid-1990s, it is known for its elegant, natural-reading syntax and is most famous for its association with the Ruby on Rails web framework.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `ruby_state` | str | `present` installs and sets up each account in `ruby_users`; `absent` uninstalls and removes the `.bashrc` block; `teardown` also deletes each account's `~/.ruby` gems. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `ruby_users` | list of dicts | Existing local accounts that get a `~/.ruby` GEM_HOME and the Ruby `.bashrc` block. Each entry needs `name`; root is skipped. | `[{"name": "{{ ansible_user \| default(ansible_user_id) }}"}]` |
| `ruby_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Accounts

The role manages files and groups for the accounts in `ruby_users`, not only the user running Ansible. Accounts must already exist; root is skipped. The role does not use `cookscodeinc.utils` `sudo_user` facts. Each account gets `GEM_HOME=~/.ruby` and `~/.ruby/bin` on `PATH` through a marked block in its `.bashrc`.

```yaml
ruby_users:
  - name: alice
  - name: bob
```

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
