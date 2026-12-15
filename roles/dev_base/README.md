# Developer base packages

Installs or removes the compilers, debuggers and checkers a developer workstation needs: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `dev_base_state` | str | `present` installs the list for this host's OS family; `absent` removes the listed packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `dev_base_packages` | dict | Distribution packages, one list per OS family (lower-case `ansible_facts['os_family']`). A family missing here stops the role; an empty list installs nothing. | See below |
| `dev_base_gui_packages` | dict | Graphical programs, one list per OS family, installed only when `dev_base_gui` is true. | See below |
| `dev_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `dev_base_debug` | bool | Display the requested state and the list for this host. | `false` |

Default lists (Red Hat family names are Fedora's; on Enterprise Linux some come from EPEL):

| OS family | `dev_base_packages` (command line) | `dev_base_gui_packages` (graphical) |
| :--- | :--- | :--- |
| `debian` | `build-essential`, `pkg-config`, `gdb`, `valgrind`, `shellcheck`, `python3-venv`, `python3-pip` | (none) |
| `redhat` | `gcc`, `gcc-c++`, `make`, `pkgconf-pkg-config`, `gdb`, `valgrind`, `ShellCheck`, `python3-pip` | (none) |
| `archlinux` | `base-devel`, `pkgconf`, `gdb`, `valgrind`, `shellcheck`, `python-pip` | (none) |

Removal (`absent`, `teardown`) removes only the packages on both lists for the host, never packages that other software
installed as dependencies, and never files in home directories. Packages that were installed before the role ran are
removed too if they are on the list, so change the list rather than the state to keep one.

## Example

```yaml
- name: Developer base packages
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.dev_base
      vars:
        dev_base_packages:
          debian: [build-essential, pkg-config]
          redhat: [gcc, gcc-c++]
          archlinux: [base-devel, pkgconf]
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
