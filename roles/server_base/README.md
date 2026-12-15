# Server base packages

Installs or removes disk, sensor and load monitoring tools for servers: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `server_base_state` | str | `present` installs the packages for this host's OS family; `absent` removes both lists; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `server_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `server_base_extra_pkg_names` | list | Packages to add to the defaults for this site (distribution names). | `[]` |
| `server_base_exclude_pkg_names` | list | Default packages to leave out on this site; they are neither installed nor removed. | `[]` |
| `server_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The default packages for each OS family are in `vars/<os_family>.yml` (`server_base_os_pkg_names` for the command line,
`server_base_os_gui_pkg_names` for graphical programs), loaded for the host's family like the collection's other roles;
`vars/main.yml` combines them with `server_base_extra_pkg_names` and `server_base_exclude_pkg_names`. Red Hat family names
are Fedora's; on Enterprise Linux some come from EPEL.

| Vars file | `server_base_os_pkg_names` (command line) | `server_base_os_gui_pkg_names` (graphical) |
| :--- | :--- | :--- |
| `vars/debian.yml` | `smartmontools`, `lm-sensors`, `sysstat`, `iotop`, `nvme-cli`, `hdparm`, `ethtool`, `iftop`, `nethogs`, `iperf3`, `lshw`, `dmidecode`, `pciutils`, `usbutils`, `logrotate` | (none) |
| `vars/redhat.yml` | `smartmontools`, `lm_sensors`, `sysstat`, `iotop`, `nvme-cli`, `hdparm`, `ethtool`, `iftop`, `nethogs`, `iperf3`, `lshw`, `dmidecode`, `pciutils`, `usbutils`, `logrotate` | (none) |
| `vars/archlinux.yml` | `smartmontools`, `lm_sensors`, `sysstat`, `iotop`, `nvme-cli`, `hdparm`, `ethtool`, `iftop`, `nethogs`, `iperf3`, `lshw`, `dmidecode`, `pciutils`, `usbutils`, `logrotate` | (none) |

Removal (`absent`, `teardown`) removes the packages on both lists, never packages that other software installed as
dependencies, and never files in home directories.

## Example

```yaml
- name: Server base packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.server_base
      vars:
        server_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
