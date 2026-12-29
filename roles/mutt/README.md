# Mutt

[Mutt](http://www.mutt.org/) is a powerful, highly customizable, text-based email client for Linux and other Unix-like systems, primarily controlled by the keyboard. It is designed for power users who prefer working within a command-line environment and is well-known for its speed and security focus.

Install **Mutt** email client.

``` shell
$ ansible-playbook cookscodeinc.pkgs.mutt.yml -K
```

Uninstall **Mutt** email client.

``` shell
$ ansible-playbook cookscodeinc.pkgs.mutt.yml -K -e "mutt_state=absent"
```

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `mutt_state` | str | `present` installs and writes each account's `~/.muttrc`; `absent` uninstalls; `teardown` also deletes each `~/.muttrc`. Both leave the dependencies (`mutt_dep_pkg_names`) installed. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `mutt_users` | list of dicts | Existing local accounts that get a `~/.muttrc` (mode 0600). Each entry needs `name`, `address`, `password`, `realname` and `smtp_host`; `smtp_port` defaults to 465. Root is skipped. | `[]` |
| `mutt_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Accounts

The role manages files and groups for the accounts in `mutt_users`, not only the user running Ansible. Accounts must already exist; root is skipped. The role does not use `cookscodeinc.utils` `sudo_user` facts. Each account gets a `~/.muttrc` readable only by that account. Keep passwords in Ansible Vault.

```yaml
mutt_users:
  - name: alice
    address: alice@example.com
    password: "{{ vault_alice_mail_password }}"
    realname: Alice Example
    smtp_host: smtp.example.com
```

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
