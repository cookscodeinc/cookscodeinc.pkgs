# Business base packages

Installs or removes office, accounting and password tools: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `business_base_state` | str | `present` installs the list for this host's OS family; `absent` removes the listed packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `business_base_packages` | dict | Distribution packages, one list per OS family (lower-case `ansible_facts['os_family']`). A family missing here stops the role; an empty list installs nothing. | See below |
| `business_base_gui_packages` | dict | Graphical programs, one list per OS family, installed only when `business_base_gui` is true. | See below |
| `business_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `business_base_debug` | bool | Display the requested state and the list for this host. | `false` |

Default lists (Red Hat family names are Fedora's; on Enterprise Linux some come from EPEL):

| OS family | `business_base_packages` (command line) | `business_base_gui_packages` (graphical) |
| :--- | :--- | :--- |
| `debian` | (none) | `libreoffice`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |
| `redhat` | (none) | `libreoffice`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |
| `archlinux` | (none) | `libreoffice-fresh`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |

Removal (`absent`, `teardown`) removes only the packages on both lists for the host, never packages that other software
installed as dependencies, and never files in home directories. Packages that were installed before the role ran are
removed too if they are on the list, so change the list rather than the state to keep one.

## Example

```yaml
- name: Business base packages
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.business_base
      vars:
        business_base_packages:
          debian: [libreoffice, gnucash]
          redhat: [libreoffice, gnucash]
          archlinux: [libreoffice-fresh, gnucash]
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
