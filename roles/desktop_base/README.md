# Desktop base packages

Installs or removes everyday desktop applications for workstations (media player, image editor and viewer, scanning, documents, archives): plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `desktop_base_state` | str | `present` installs; `absent` uninstalls the packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `desktop_base_gui` | bool | Install the graphical programs too; `false` installs the command-line packages only (servers). | `true` |
| `desktop_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The native package names for each OS family are in `vars/<os_family>.yml` (`desktop_base_os_cli_pkg_names` and
`desktop_base_os_gui_pkg_names`). `vars/main.yml` builds `desktop_base_pkg_names` from them, adding the graphical programs when
`desktop_base_gui` is true; `_desktop_base_pkg_names_override` replaces the whole list. Red Hat family names are Fedora's; on
Enterprise Linux some come from EPEL.

| Vars file | `desktop_base_os_cli_pkg_names` | `desktop_base_os_gui_pkg_names` |
| :--- | :--- | :--- |
| `vars/debian.yml` | (none) | `vlc`, `gimp`, `inkscape`, `gthumb`, `simple-scan`, `okular`, `file-roller`, `gparted`, `baobab`, `gnome-disk-utility`, `remmina`, `flameshot`, `transmission-gtk`, `filezilla` |
| `vars/redhat.yml` | (none) | `vlc`, `gimp`, `inkscape`, `gthumb`, `simple-scan`, `okular`, `file-roller`, `gparted`, `baobab`, `gnome-disk-utility`, `remmina`, `flameshot`, `transmission-gtk`, `filezilla` |
| `vars/archlinux.yml` | (none) | `vlc`, `gimp`, `inkscape`, `gthumb`, `simple-scan`, `okular`, `file-roller`, `gparted`, `baobab`, `gnome-disk-utility`, `remmina`, `flameshot`, `transmission-gtk`, `filezilla` |

## Example

```yaml
- name: Desktop Base Packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.desktop_base
      vars:
        desktop_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
