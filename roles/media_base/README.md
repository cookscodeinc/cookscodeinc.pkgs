# Media base packages

Installs or removes audio and video tools (conversion and editing): plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `media_base_state` | str | `present` installs the packages for this host's OS family; `absent` removes both lists; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `media_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `media_base_extra_pkg_names` | list | Packages to add to the defaults for this site (distribution names). | `[]` |
| `media_base_exclude_pkg_names` | list | Default packages to leave out on this site; they are neither installed nor removed. | `[]` |
| `media_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The default packages for each OS family are in `vars/<os_family>.yml` (`media_base_os_pkg_names` for the command line,
`media_base_os_gui_pkg_names` for graphical programs), loaded for the host's family like the collection's other roles;
`vars/main.yml` combines them with `media_base_extra_pkg_names` and `media_base_exclude_pkg_names`. Red Hat family names
are Fedora's; on Enterprise Linux some come from EPEL.

| Vars file | `media_base_os_pkg_names` (command line) | `media_base_os_gui_pkg_names` (graphical) |
| :--- | :--- | :--- |
| `vars/debian.yml` | `ffmpeg`, `imagemagick`, `sox`, `mediainfo`, `flac`, `lame`, `libimage-exiftool-perl` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |
| `vars/redhat.yml` | `ffmpeg-free`, `ImageMagick`, `sox`, `mediainfo`, `flac`, `lame`, `perl-Image-ExifTool` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |
| `vars/archlinux.yml` | `ffmpeg`, `imagemagick`, `sox`, `mediainfo`, `flac`, `lame`, `perl-image-exiftool` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |

Removal (`absent`, `teardown`) removes the packages on both lists, never packages that other software installed as
dependencies, and never files in home directories.

## Example

```yaml
- name: Media base packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.media_base
      vars:
        media_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
