# Media base packages

Installs or removes audio and video tools (conversion and editing): plain distribution packages, one list per OS family, through
`cookscodeinc.utils.pkg_manager` (apt, dnf or pacman). Packages that need more than the distribution package (a
vendor repository, an AppImage, a source build) get a role of their own; this role only holds the plain ones.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `media_base_state` | str | `present` installs; `absent` uninstalls the packages; `teardown` also purges their system-wide configuration. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `media_base_gui` | bool | Install the graphical programs too; `false` installs the command-line packages only (servers). | `true` |
| `media_base_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

The native package names for each OS family are in `vars/<os_family>.yml` (`media_base_os_cli_pkg_names` and
`media_base_os_gui_pkg_names`). `vars/main.yml` builds `media_base_pkg_names` from them, adding the graphical programs when
`media_base_gui` is true; `_media_base_pkg_names_override` replaces the whole list. Red Hat family names are Fedora's; on
Enterprise Linux some come from EPEL.

| Vars file | `media_base_os_cli_pkg_names` | `media_base_os_gui_pkg_names` |
| :--- | :--- | :--- |
| `vars/debian.yml` | `ffmpeg`, `imagemagick`, `sox`, `mediainfo`, `flac`, `lame`, `libimage-exiftool-perl` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |
| `vars/redhat.yml` | `ffmpeg-free`, `ImageMagick`, `sox`, `mediainfo`, `flac`, `lame`, `perl-Image-ExifTool` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |
| `vars/archlinux.yml` | `ffmpeg`, `imagemagick`, `sox`, `mediainfo`, `flac`, `lame`, `perl-image-exiftool` | `audacity`, `mpv`, `obs-studio`, `kdenlive` |

## Example

```yaml
- name: Media Base Packages
  hosts: servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.media_base
      vars:
        media_base_gui: false
```

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.'s package collection.
