# Common base packages

Installs or removes the everyday command-line tools every Linux machine gets: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `common_base_state` | str | `present` installs the packages for this host's OS family; `absent` removes both lists; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `common_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `common_base_extra_pkg_names` | list | Packages to add to the defaults for this site (distribution names). | `[]` |
| `common_base_exclude_pkg_names` | list | Default packages to leave out on this site; they are neither installed nor removed. | `[]` |
| `common_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The default packages for each OS family are in `vars/<os_family>.yml` (`common_base_os_pkg_names` for the command line,
`common_base_os_gui_pkg_names` for graphical programs), loaded for the host's family like the collection's other roles;
`vars/main.yml` combines them with `common_base_extra_pkg_names` and `common_base_exclude_pkg_names`. Red Hat family names
are Fedora's; on Enterprise Linux some come from EPEL.

| Vars file | `common_base_os_pkg_names` (command line) | `common_base_os_gui_pkg_names` (graphical) |
| :--- | :--- | :--- |
| `vars/debian.yml` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `dnsutils`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg`, `file`, `pv`, `xz-utils`, `p7zip-full`, `ripgrep`, `fzf`, `traceroute`, `mtr-tiny`, `whois`, `tcpdump`, `btop` | (none) |
| `vars/redhat.yml` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `bind-utils`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg2`, `file`, `pv`, `xz`, `p7zip`, `ripgrep`, `fzf`, `traceroute`, `mtr`, `whois`, `tcpdump`, `btop` | (none) |
| `vars/archlinux.yml` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `bind`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg`, `file`, `pv`, `xz`, `p7zip`, `ripgrep`, `fzf`, `traceroute`, `mtr`, `whois`, `tcpdump`, `btop` | (none) |

Removal (`absent`, `teardown`) removes the packages on both lists, never packages that other software installed as
dependencies, and never files in home directories.

## Example

```yaml
- name: Common base packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.common_base
      vars:
        common_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
