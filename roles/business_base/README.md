# Business base packages

Installs or removes office, accounting and password tools: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `business_base_state` | str | `present` installs; `absent` uninstalls the packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `business_base_gui` | bool | Install the graphical programs too; `false` installs the command-line packages only (servers). | `true` |
| `business_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The native package names for each OS family are in `vars/<os_family>.yml` (`business_base_os_cli_pkg_names` and
`business_base_os_gui_pkg_names`). `vars/main.yml` builds `business_base_pkg_names` from them, adding the graphical programs when
`business_base_gui` is true; `_business_base_pkg_names_override` replaces the whole list. Red Hat family names are Fedora's; on
Enterprise Linux some come from EPEL.

| Vars file | `business_base_os_cli_pkg_names` | `business_base_os_gui_pkg_names` |
| :--- | :--- | :--- |
| `vars/debian.yml` | (none) | `libreoffice`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |
| `vars/redhat.yml` | (none) | `libreoffice`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |
| `vars/archlinux.yml` | (none) | `libreoffice-fresh`, `gnucash`, `keepassxc`, `pdfarranger`, `xournalpp`, `scribus` |

## Example

```yaml
- name: Business Base Packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.business_base
      vars:
        business_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
