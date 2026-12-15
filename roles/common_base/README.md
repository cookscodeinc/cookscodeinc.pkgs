# Common base packages

Installs or removes the everyday command-line tools every Linux machine gets: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `common_base_state` | str | `present` installs the list for this host's OS family; `absent` removes the listed packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `common_base_packages` | dict | Distribution packages, one list per OS family (lower-case `ansible_facts['os_family']`). A family missing here stops the role; an empty list installs nothing. | See below |
| `common_base_gui_packages` | dict | Graphical programs, one list per OS family, installed only when `common_base_gui` is true. | See below |
| `common_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `common_base_debug` | bool | Display the requested state and the list for this host. | `false` |

Default lists (Red Hat family names are Fedora's; on Enterprise Linux some come from EPEL):

| OS family | `common_base_packages` (command line) | `common_base_gui_packages` (graphical) |
| :--- | :--- | :--- |
| `debian` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `dnsutils`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg`, `file`, `pv`, `xz-utils`, `p7zip-full`, `ripgrep`, `fzf`, `traceroute`, `mtr-tiny`, `whois`, `tcpdump`, `btop` | (none) |
| `redhat` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `bind-utils`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg2`, `file`, `pv`, `xz`, `p7zip`, `ripgrep`, `fzf`, `traceroute`, `mtr`, `whois`, `tcpdump`, `btop` | (none) |
| `archlinux` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `bind`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg`, `file`, `pv`, `xz`, `p7zip`, `ripgrep`, `fzf`, `traceroute`, `mtr`, `whois`, `tcpdump`, `btop` | (none) |

Removal (`absent`, `teardown`) removes only the packages on both lists for the host, never packages that other software
installed as dependencies, and never files in home directories. Packages that were installed before the role ran are
removed too if they are on the list, so change the list rather than the state to keep one.

## Example

```yaml
- name: Common base packages
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.common_base
      vars:
        common_base_packages:
          debian: [curl, wget]
          redhat: [curl, wget]
          archlinux: [curl, wget]
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
