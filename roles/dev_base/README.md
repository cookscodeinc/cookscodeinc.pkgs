# Developer base packages

Installs or removes the compilers, debuggers and checkers a developer workstation needs: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `dev_base_state` | str | `present` installs; `absent` uninstalls the packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `dev_base_gui` | bool | Install the graphical programs too; `false` installs the command-line packages only (servers). | `true` |
| `dev_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The native package names for each OS family are in `vars/<os_family>.yml` (`dev_base_os_cli_pkg_names` and
`dev_base_os_gui_pkg_names`). `vars/main.yml` builds `dev_base_pkg_names` from them, adding the graphical programs when
`dev_base_gui` is true; `_dev_base_pkg_names_override` replaces the whole list. Red Hat family names are Fedora's; on
Enterprise Linux some come from EPEL.

| Vars file | `dev_base_os_cli_pkg_names` | `dev_base_os_gui_pkg_names` |
| :--- | :--- | :--- |
| `vars/debian.yml` | `build-essential`, `g++`, `make`, `pkg-config`, `autoconf`, `automake`, `libtool`, `ninja-build`, `clang`, `lldb`, `gdb`, `valgrind`, `strace`, `ltrace`, `shellcheck`, `python3-venv`, `python3-pip`, `python3-dev`, `sqlite3`, `direnv`, `yamllint` | `meld` |
| `vars/redhat.yml` | `gcc`, `gcc-c++`, `make`, `pkgconf-pkg-config`, `autoconf`, `automake`, `libtool`, `ninja-build`, `clang`, `lldb`, `gdb`, `valgrind`, `strace`, `ltrace`, `ShellCheck`, `python3-pip`, `python3-devel`, `sqlite`, `direnv`, `yamllint` | `meld` |
| `vars/archlinux.yml` | `base-devel`, `pkgconf`, `autoconf`, `automake`, `libtool`, `ninja`, `clang`, `lldb`, `gdb`, `valgrind`, `strace`, `ltrace`, `shellcheck`, `python-pip`, `sqlite`, `direnv`, `yamllint` | `meld` |

## Example

```yaml
- name: Developer Base Packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.dev_base
      vars:
        dev_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
