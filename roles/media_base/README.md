# Media base packages

Installs or removes audio and video tools (conversion and editing): plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `media_base_state` | str | `present` installs the list for this host's OS family; `absent` removes the listed packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `media_base_packages` | dict | Distribution packages, one list per OS family (lower-case `ansible_facts['os_family']`). A family missing here stops the role; an empty list installs nothing. | See below |
| `media_base_gui_packages` | dict | Graphical programs, one list per OS family, installed only when `media_base_gui` is true. | See below |
| `media_base_gui` | bool | Install the graphical programs too; `false` installs the command-line list only (servers). Turning it off later does not remove programs already installed. | `true` |
| `media_base_debug` | bool | Display the requested state and the list for this host. | `false` |

Default lists (Red Hat family names are Fedora's; on Enterprise Linux some come from EPEL):

| OS family | `media_base_packages` (command line) | `media_base_gui_packages` (graphical) |
| :--- | :--- | :--- |
| `debian` | `ffmpeg`, `imagemagick`, `sox`, `mediainfo`, `flac`, `lame`, `libimage-exiftool-perl` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |
| `redhat` | `ffmpeg-free`, `ImageMagick`, `sox`, `mediainfo`, `flac`, `lame`, `perl-Image-ExifTool` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |
| `archlinux` | `ffmpeg`, `imagemagick`, `sox`, `mediainfo`, `flac`, `lame`, `perl-image-exiftool` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |

Removal (`absent`, `teardown`) removes only the packages on both lists for the host, never packages that other software
installed as dependencies, and never files in home directories. Packages that were installed before the role ran are
removed too if they are on the list, so change the list rather than the state to keep one.

## Example

```yaml
- name: Media base packages
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.media_base
      vars:
        media_base_packages:
          debian: [ffmpeg, audacity]
          redhat: [ffmpeg-free, audacity]
          archlinux: [ffmpeg, audacity]
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
