# Apparmor

AppArmor is an effective and easy-to-use Linux application security system. AppArmor proactively protects the operating system and applications from external or internal threats, even zero-day attacks, by enforcing good behavior and preventing both known and unknown application flaws from being exploited.

**Install:**
``` shell
$ ansible-playbook cookscodeinc.pkgs.apparmor.yml -K
```

**Uninstall:**
``` shell
$ ansible-playbook cookscodeinc.pkgs.apparmor.yml -K -e "apparmor_state=absent"
```

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `apparmor_state` | str | Role lifecycle state.; choices: present, absent, teardown | `"present"` |
| `apparmor_debug` | bool | Display non-sensitive role settings. | `false` |
| `apparmor_pkg_names` | list | Packages from trusted configured OS repositories. | `["apparmor", "apparmor-utils", "apparmor-profiles"]` |
| `apparmor_allow_security_removal` | bool | Explicitly authorize package removal; never disable the kernel policy. | `false` |

Default packages target Debian-family distributions, matching the original role. On other distributions supply supported packages. This role does not rewrite profiles, disable enforcement, or remove policy files. Removal requires explicit approval.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
