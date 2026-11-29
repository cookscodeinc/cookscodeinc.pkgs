# SELinux (Security-Enhanced Linux)

[Security-Enhanced Linux (SELinux)](https://github.com/SELinuxProject/selinux) is a Linux kernel security module providing Mandatory Access Control (MAC) (MAC) to restrict processes, files, and ports based on security policies, allowing only explicitly permitted actions. Originally developed by the NSA, it enhances system security, prevents privilege escalation, and is standard in Red Hat-based distributions (RHEL, Fedora, CentOS).

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `selinux_state` | str | Role lifecycle state.; choices: present, absent, teardown | `"present"` |
| `selinux_debug` | bool | Display non-sensitive role settings. | `false` |
| `selinux_pkg_names` | list | Packages from trusted configured OS repositories. | `[]` |
| `selinux_allow_security_removal` | bool | Explicitly authorize package removal; never disable the kernel policy. | `false` |

Specify distribution-supported SELinux tools or policy packages. Installing packages does not change enforcing/permissive mode, relabel the filesystem, or modify boot configuration. Removal requires explicit approval; policy files are preserved.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
