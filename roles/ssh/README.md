# SSH

[SSH](https://www.openssh.org/) (Secure Shell) is a cryptographic network protocol used to securely access and manage remote computers over an unsecured network. It provides a secure, encrypted command-line interface to execute commands, transfer files, and securely forward network traffic.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.


## Role Variables

`ssh_state` (default `present`): `absent` and `teardown` put the oldest copy of
`sshd_config` (`/etc/ssh/sshd_config.*`) back, or a plain configuration when
there is none. The package and the service stay, because without them nobody
reaches the machine over SSH.

`ssh_deny_users` (default `[]`): literal local account names denied
inbound SSH authentication, including forwarding and subsystem sessions.
For an account that must never sign in over SSH, set:

```yaml
ssh_deny_users:
  - "robot"
```

Keep the list in host or group configuration so subsequent SSH role
runs preserve the policy. The generated daemon configuration is checked
with the installed OpenSSH server before replacing the active file.
Afterwards the role restarts the service when needed, asks the server
(`sshd -T`) about each name and stops when one is not refused.
An empty list preserves the existing template behavior.
