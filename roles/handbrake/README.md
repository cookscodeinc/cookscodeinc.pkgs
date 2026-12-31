# Handbrake

[Handbrake](https://handbrake.fr/) HandBrake is a open-source tool, built by volunteers, for converting video from nearly any format to a selection of modern, widely supported codecs.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `handbrake_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `handbrake_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Lifecycle

| State | What it does |
| :--- | :--- |
| `present` | Installs dvdbackup and HandBrake CLI. On Debian it also installs libdvd-pkg and builds libdvdcss2 from source (only while libdvdcss2 is missing, so a repeat run changes nothing). |
| `absent` | Removes those packages and, on Debian, libdvdcss2. |
| `teardown` | `absent`, then purges their configuration (Debian) and removes `/usr/src/libdvd-pkg`. |

Package names per OS family are the `handbrake_os_*` names in `vars/<os_family>.yml`; `tasks/preflight/` checks the
state and the package names before any change.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--

# Authors Notes:

 Rip the Raw DVD Contents
``` shell
$ dvdbackup -i /dev/dvd -o ~ -M
```

Transcode to a Single Video File (MP4 or MKV)
``` shell
$ HandBrakeCLI -i ~/[movie_name]/VIDEO_TS -o ~/movie.mp4 --preset="Fast 1080p30"
```

Alternative: Convert Directly to ISO
``` shell
$ genisoimage -dvd-video -udf -o ~/movie.iso ~/[movie_name]
```

# TODO:
>
