# Common base packages

Installs or removes the everyday command-line tools every Linux machine gets: plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `common_base_state` | str | `present` installs; `absent` uninstalls the packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `common_base_gui` | bool | Install the graphical programs too; `false` installs the command-line packages only (servers). | `true` |
| `common_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The native package names for each OS family are in `vars/<os_family>.yml` (`common_base_os_cli_pkg_names` and
`common_base_os_gui_pkg_names`). `vars/main.yml` builds `common_base_pkg_names` from them, adding the graphical programs when
`common_base_gui` is true; `_common_base_pkg_names_override` replaces the whole list. Red Hat family names are Fedora's; on
Enterprise Linux some come from EPEL.

| Vars file | `common_base_os_cli_pkg_names` | `common_base_os_gui_pkg_names` |
| :--- | :--- | :--- |
| `vars/debian.yml` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `dnsutils`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg`, `file`, `pv`, `xz-utils`, `p7zip-full`, `ripgrep`, `fzf`, `traceroute`, `mtr-tiny`, `whois`, `tcpdump`, `btop` | (none) |
| `vars/redhat.yml` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `bind-utils`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg2`, `file`, `pv`, `xz`, `p7zip`, `ripgrep`, `fzf`, `traceroute`, `mtr`, `whois`, `tcpdump`, `btop` | (none) |
| `vars/archlinux.yml` | `curl`, `wget`, `rsync`, `tmux`, `jq`, `tree`, `unzip`, `zip`, `ncdu`, `lsof`, `bind`, `man-db`, `vim`, `less`, `bash-completion`, `ca-certificates`, `gnupg`, `file`, `pv`, `xz`, `p7zip`, `ripgrep`, `fzf`, `traceroute`, `mtr`, `whois`, `tcpdump`, `btop` | (none) |

## Example

```yaml
- name: Common Base Packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.common_base
      vars:
        common_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
