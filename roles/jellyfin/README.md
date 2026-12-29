# Jellyfin

[Jellyfin](https://jellyfin.org/) is a free, open-source media server that is natively built for Linux. The most popular and recommended installation methods for Linux are Docker (containerized) for easy updates, or a native APT install for Debian-based distributions like Ubuntu.

## Removal

| `jellyfin_state` | Removes |
| :--- | :--- |
| `absent` | the package and the group |
| `teardown` | the same, and Jellyfin's package repository with its key |
| `teardown` with `jellyfin_teardown_remove_data: true` (default `false`) | also `/etc/jellyfin`, `/etc/default/jellyfin`, `/var/cache/jellyfin`, `/var/log/jellyfin` and `/var/lib/jellyfin` |

`/var/lib/jellyfin` holds the database, and with the role's default `jellyfin_libraries` also the films and series.

## The administrator's password

`jellyfin_admin_password` (default `""`) is required for the install while `jellyfin_manage_bootstrap` is `true`: set your
own in your inventory or vault. The role stops before it changes anything while it is empty or still has the value this
collection used to ship. Uninstall and teardown do not need it.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--
# Author's Notes:

The "Arr stack" is a popular group of self-hosted Bytesized Hosting applications used to automate downloading, organizing, and managing personal media libraries like movies and TV shows. Prowlarr, Radarr, and Sonarr work together as a pipeline, communicating with a download client (like qBittorrent) and a media server (like Plex or Jellyfin)

``` shell
Prowlarr → finds releases on indexers/trackers
    ↓
Sonarr/Radarr → picks the best quality match
    ↓
Download client (rTorrent/Deluge/qBittorrent) → fetches the file
    ↓
Sonarr/Radarr → renames and moves to library folder
    ↓
Plex/Jellyfin → scans and adds to your library
    ↓
Bazarr → finds and downloads matching subtitles
```
-->
