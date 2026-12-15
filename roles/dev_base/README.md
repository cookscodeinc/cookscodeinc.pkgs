# Developer base packages

Installs or removes the compilers, debuggers and checkers a developer workstation needs: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `dev_base_state` | str | `present` installs the packages for this host's OS family; `absent` removes both lists; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `dev_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `dev_base_extra_pkg_names` | list | Packages to add to the defaults for this site (distribution names). | `[]` |
| `dev_base_exclude_pkg_names` | list | Default packages to leave out on this site; they are neither installed nor removed. | `[]` |
| `dev_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The default packages for each OS family are in `vars/<os_family>.yml` (`dev_base_os_pkg_names` for the command line,
`dev_base_os_gui_pkg_names` for graphical programs), loaded for the host's family like the collection's other roles;
`vars/main.yml` combines them with `dev_base_extra_pkg_names` and `dev_base_exclude_pkg_names`. Red Hat family names
are Fedora's; on Enterprise Linux some come from EPEL.

| Vars file | `dev_base_os_pkg_names` (command line) | `dev_base_os_gui_pkg_names` (graphical) |
| :--- | :--- | :--- |
| `vars/debian.yml` | `build-essential`, `g++`, `make`, `pkg-config`, `autoconf`, `automake`, `libtool`, `ninja-build`, `clang`, `lldb`, `gdb`, `valgrind`, `strace`, `ltrace`, `shellcheck`, `python3-venv`, `python3-pip`, `python3-dev`, `sqlite3`, `direnv`, `yamllint` | `meld` |
| `vars/redhat.yml` | `gcc`, `gcc-c++`, `make`, `pkgconf-pkg-config`, `autoconf`, `automake`, `libtool`, `ninja-build`, `clang`, `lldb`, `gdb`, `valgrind`, `strace`, `ltrace`, `ShellCheck`, `python3-pip`, `python3-devel`, `sqlite`, `direnv`, `yamllint` | `meld` |
| `vars/archlinux.yml` | `base-devel`, `pkgconf`, `autoconf`, `automake`, `libtool`, `ninja`, `clang`, `lldb`, `gdb`, `valgrind`, `strace`, `ltrace`, `shellcheck`, `python-pip`, `sqlite`, `direnv`, `yamllint` | `meld` |

Removal (`absent`, `teardown`) removes the packages on both lists, never packages that other software installed as
dependencies, and never files in home directories.

## Example

```yaml
- name: Developer base packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.dev_base
      vars:
        dev_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
