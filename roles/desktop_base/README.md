# Desktop base packages

Installs or removes everyday desktop applications for workstations (media player, image editor and viewer, scanning, documents, archives): plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `desktop_base_state` | str | `present` installs the list for this host's OS family; `absent` removes the listed packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `desktop_base_packages` | dict | Distribution packages, one list per OS family (lower-case `ansible_facts['os_family']`). A family missing here stops the role; an empty list installs nothing. | See below |
| `desktop_base_gui_packages` | dict | Graphical programs, one list per OS family, installed only when `desktop_base_gui` is true. | See below |
| `desktop_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `desktop_base_debug` | bool | Display the requested state and the list for this host. | `false` |

Default lists (Red Hat family names are Fedora's; on Enterprise Linux some come from EPEL):

| OS family | `desktop_base_packages` (command line) | `desktop_base_gui_packages` (graphical) |
| :--- | :--- | :--- |
| `debian` | (none) | `vlc`, `gimp`, `inkscape`, `gthumb`, `simple-scan`, `okular`, `file-roller`, `gparted`, `baobab`, `gnome-disk-utility`, `remmina`, `flameshot`, `transmission-gtk`, `filezilla` |
| `redhat` | (none) | `vlc`, `gimp`, `inkscape`, `gthumb`, `simple-scan`, `okular`, `file-roller`, `gparted`, `baobab`, `gnome-disk-utility`, `remmina`, `flameshot`, `transmission-gtk`, `filezilla` |
| `archlinux` | (none) | `vlc`, `gimp`, `inkscape`, `gthumb`, `simple-scan`, `okular`, `file-roller`, `gparted`, `baobab`, `gnome-disk-utility`, `remmina`, `flameshot`, `transmission-gtk`, `filezilla` |

Removal (`absent`, `teardown`) removes only the packages on both lists for the host, never packages that other software
installed as dependencies, and never files in home directories. Packages that were installed before the role ran are
removed too if they are on the list, so change the list rather than the state to keep one.

## Example

```yaml
- name: Desktop base packages
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.desktop_base
      vars:
        desktop_base_packages:
          debian: [vlc, gimp]
          redhat: [vlc, gimp]
          archlinux: [vlc, gimp]
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
