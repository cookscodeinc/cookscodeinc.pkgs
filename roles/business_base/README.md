# Business base packages

Installs or removes office, accounting and password tools: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `business_base_state` | str | `present` installs the packages for this host's OS family; `absent` removes both lists; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `business_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `business_base_extra_pkg_names` | list | Packages to add to the defaults for this site (distribution names). | `[]` |
| `business_base_exclude_pkg_names` | list | Default packages to leave out on this site; they are neither installed nor removed. | `[]` |
| `business_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The default packages for each OS family are in `vars/<os_family>.yml` (`business_base_os_pkg_names` for the command line,
`business_base_os_gui_pkg_names` for graphical programs), loaded for the host's family like the collection's other roles;
`vars/main.yml` combines them with `business_base_extra_pkg_names` and `business_base_exclude_pkg_names`. Red Hat family names
are Fedora's; on Enterprise Linux some come from EPEL.

| Vars file | `business_base_os_pkg_names` (command line) | `business_base_os_gui_pkg_names` (graphical) |
| :--- | :--- | :--- |
| `vars/debian.yml` | (none) | `libreoffice`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |
| `vars/redhat.yml` | (none) | `libreoffice`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |
| `vars/archlinux.yml` | (none) | `libreoffice-fresh`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |

Removal (`absent`, `teardown`) removes the packages on both lists, never packages that other software installed as
dependencies, and never files in home directories.

## Example

```yaml
- name: Business base packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.business_base
      vars:
        business_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
