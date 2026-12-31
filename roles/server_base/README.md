# Server base packages

Installs or removes disk, sensor and load monitoring tools for servers: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `server_base_state` | str | `present` installs; `absent` uninstalls the packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `server_base_gui` | bool | Install the graphical programs too; `false` installs the command-line packages only (servers). | `true` |
| `server_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The native package names for each OS family are in `vars/<os_family>.yml` (`server_base_os_cli_pkg_names` and
`server_base_os_gui_pkg_names`). `vars/main.yml` builds `server_base_pkg_names` from them, adding the graphical programs when
`server_base_gui` is true; `_server_base_pkg_names_override` replaces the whole list. Red Hat family names are Fedora's; on
Enterprise Linux some come from EPEL.

| Vars file | `server_base_os_cli_pkg_names` | `server_base_os_gui_pkg_names` |
| :--- | :--- | :--- |
| `vars/debian.yml` | `smartmontools`, `lm-sensors`, `sysstat`, `iotop`, `nvme-cli`, `hdparm`, `ethtool`, `iftop`, `nethogs`, `iperf3`, `lshw`, `dmidecode`, `pciutils`, `usbutils`, `logrotate` | (none) |
| `vars/redhat.yml` | `smartmontools`, `lm_sensors`, `sysstat`, `iotop`, `nvme-cli`, `hdparm`, `ethtool`, `iftop`, `nethogs`, `iperf3`, `lshw`, `dmidecode`, `pciutils`, `usbutils`, `logrotate` | (none) |
| `vars/archlinux.yml` | `smartmontools`, `lm_sensors`, `sysstat`, `iotop`, `nvme-cli`, `hdparm`, `ethtool`, `iftop`, `nethogs`, `iperf3`, `lshw`, `dmidecode`, `pciutils`, `usbutils`, `logrotate` | (none) |

## Example

```yaml
- name: Server Base Packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.server_base
      vars:
        server_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
