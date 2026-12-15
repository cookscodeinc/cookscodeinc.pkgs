# Server base packages

Installs or removes disk, sensor and load monitoring tools for servers: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `server_base_state` | str | `present` installs the list for this host's OS family; `absent` removes the listed packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `server_base_packages` | dict | Distribution packages, one list per OS family (lower-case `ansible_facts['os_family']`). A family missing here stops the role; an empty list installs nothing. | See below |
| `server_base_debug` | bool | Display the requested state and the list for this host. | `false` |

Default `server_base_packages` (Red Hat family names are Fedora's; on Enterprise Linux some come from EPEL):

| OS family | Packages |
| :--- | :--- |
| `debian` | `smartmontools`, `lm-sensors`, `sysstat`, `iotop` |
| `redhat` | `smartmontools`, `lm_sensors`, `sysstat`, `iotop` |
| `archlinux` | `smartmontools`, `lm_sensors`, `sysstat`, `iotop` |

Removal (`absent`, `teardown`) removes only the packages listed for the host, never packages that other software
installed as dependencies, and never files in home directories. Packages that were installed before the role ran are
removed too if they are on the list, so change the list rather than the state to keep one.

## Example

```yaml
- name: Server base packages
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.server_base
      vars:
        server_base_packages:
          debian: [smartmontools, lm-sensors]
          redhat: [smartmontools, lm_sensors]
          archlinux: [smartmontools, lm_sensors]
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
