# CAD base packages

Installs or removes 2D and scripted 3D CAD tools (FreeCAD, UltiMaker Cura and KiCad have roles of their own): plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `cad_base_state` | str | `present` installs; `absent` uninstalls the packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `cad_base_gui` | bool | Install the graphical programs too; `false` installs the command-line packages only (servers). | `true` |
| `cad_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The native package names for each OS family are in `vars/<os_family>.yml` (`cad_base_os_cli_pkg_names` and
`cad_base_os_gui_pkg_names`). `vars/main.yml` builds `cad_base_pkg_names` from them, adding the graphical programs when
`cad_base_gui` is true; `_cad_base_pkg_names_override` replaces the whole list. Red Hat family names are Fedora's; on
Enterprise Linux some come from EPEL.

| Vars file | `cad_base_os_cli_pkg_names` | `cad_base_os_gui_pkg_names` |
| :--- | :--- | :--- |
| `vars/debian.yml` | (none) | `openscad`, `librecad`, `prusa-slicer`, `blender` |
| `vars/redhat.yml` | (none) | `openscad`, `librecad`, `prusa-slicer`, `blender` |
| `vars/archlinux.yml` | (none) | `openscad`, `librecad`, `prusa-slicer`, `blender` |

## Example

```yaml
- name: CAD Base Packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.cad_base
      vars:
        cad_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
