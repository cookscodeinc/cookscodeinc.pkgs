# [UltiMaker Cura](https://ultimaker.com/software/ultimaker-cura/) (`ultimaker_cura`)

UltiMaker Cura is an open-source slicer: it turns 3D models into G-code for 3D printers. Upstream publishes each
release for Linux as an x86_64 AppImage on [GitHub](https://github.com/Ultimaker/Cura/releases), with its SHA-256
on the release page. Distribution packages lag far behind (Ubuntu 22.04 ships Cura 4.13).

## Which version a host gets

The AppImages need a minimum C library (glibc) version, and it went up with Cura 5.14:

| Release | glibc needed (checked 2026-12-14) | Runs on |
| :--- | :--- | :--- |
| 5.14.1 | 2.38 | Ubuntu 24.04, Debian 13 and newer |
| 5.13.0 | 2.35 | Ubuntu 22.04, Debian 12 and newer |

Cura 5.14's Python and CuraEngine are built against glibc 2.38. The glibc 2.35 that the AppImage carries in
`runtime/compat` does not make up for that, so 5.14.1 does not start on Ubuntu 22.04 or Debian 12.

So the version is picked per OS release, the same way `ros2` picks its ROS 2 distribution: with
`ultimaker_cura_version` left empty, the role installs the version listed for the host's release codename in
`ultimaker_cura_version_map` (`vars/main.yml`):

| Release codename | Version |
| :--- | :--- |
| `jammy` (Ubuntu 22.04) | 5.13.0 |
| `noble` (Ubuntu 24.04) | 5.14.1 |
| `bookworm` (Debian 12) | 5.13.0 |
| `trixie` (Debian 13) | 5.14.1 |

Setting `ultimaker_cura_version` overrides the map (it is required on a release that is not in the map). Before
downloading anything the role reads the host's glibc (`getconf GNU_LIBC_VERSION`) and refuses a version that
needs a newer one, naming the versions that do run there. Adding a release is one entry in
`ultimaker_cura_known_releases` (its checksum and glibc need) and its line in the map.

## Features

* **Pinned, verified release:** downloads `UltiMaker-Cura-<version>-linux-X64.AppImage` and lets `get_url` check
  its SHA-256 before anything is unpacked. The run fails before downloading when no checksum is known; for a
  version the role does not list, set `ultimaker_cura_appimage_checksum` too.
* **No FUSE needed:** the AppImage is unpacked once with its own `--appimage-extract` into
  `ultimaker_cura_install_dir/<version>` (about 1.1 GB; the download needs about 0.35 GB more while installing)
  and the AppImage file is not kept. Other versions found in `ultimaker_cura_install_dir` are removed when a new
  one is installed.
* **Commands on PATH:** `cura` and `ultimaker-cura` start the GUI through the AppImage's `AppRun`. `CuraEngine` runs
  the bundled slicing engine headless (`CuraEngine slice ...`), through the host's dynamic loader with the
  AppImage's own libraries, because `AppRun` only starts the GUI. They are small scripts in
  `ultimaker_cura_bin_dir` (`/usr/local/bin`), which comes before `/usr/bin` on the default PATH, so they win over
  a distribution package's commands of the same names.
* **Menu entry:** `UltiMaker Cura <version>` in `/usr/local/share/applications/com.ultimaker.cura.desktop`
  (`ultimaker_cura_desktop_entry`).
* **The distribution's own package:** left alone by default. Set `ultimaker_cura_remove_distro_package: true` to
  purge it (`cura`, `cura-engine`, `python3-uranium`, `uranium-plugins`, `uranium-tools` on Debian and Ubuntu);
  libraries it pulled in stay (`apt autoremove` lists them). Removing the role never reinstalls it.
* **Built-in proof:** after installing, the run fails unless `cura`, as found on the standard PATH, is the role's
  command and the role's `CuraEngine` slices a 20 mm cube to G-code with the installed version, using the
  `fdmprinter` definition shipped in the AppImage (`ultimaker_cura_verify`). It runs in a scratch directory that is
  removed afterwards.
* **Nothing overwritten, exact removal:** every file the role writes outside `ultimaker_cura_install_dir` carries
  the line `Managed by cookscodeinc.pkgs.ultimaker_cura`. The role refuses to replace a command or menu entry
  without it, and refuses an existing `ultimaker_cura_install_dir` that it did not create. `absent` and `teardown`
  remove the commands and menu entry that carry the line, the whole `ultimaker_cura_install_dir`, and the
  directories the role created for them (recorded in `ultimaker_cura_install_dir/role.json`) once they are empty.
  Per-user settings (`~/.config/cura`, `~/.local/share/cura`) are never touched.
* **Unsupported systems are skipped:** the role covers the Debian, Red Hat and Arch Linux families
  (`vars/<os_family>.yml`). On any other family it says so and ends for that host with `meta: end_role`; the
  host is reported as skipped, not failed, and later roles in the play still run.

## Role Variables

| Variable | Description | Default |
| :--- | :--- | :--- |
| **`ultimaker_cura_state`** | `present` installs; `absent` and `teardown` remove everything the role created. | `"present"` |
| **`ultimaker_cura_version`** | Release to install; empty takes it from `ultimaker_cura_version_map` for this host's release. | `""` |
| **`ultimaker_cura_download_url`** | Base URL of the release assets (`<url>/<version>/<AppImage>`); `file://` works. | `"https://github.com/Ultimaker/Cura/releases/download"` |
| **`ultimaker_cura_appimage_checksum`** | `sha256:<hex>` of the AppImage for a version the role does not list. | `""` |
| **`ultimaker_cura_install_dir`** | Directory the role owns (unpacked versions and its record). | `"/opt/ultimaker-cura"` |
| **`ultimaker_cura_bin_dir`** | Directory for `cura`, `ultimaker-cura` and `CuraEngine`. | `"/usr/local/bin"` |
| **`ultimaker_cura_desktop_entry`** | Install the `UltiMaker Cura <version>` menu entry. | `true` |
| **`ultimaker_cura_remove_distro_package`** | Purge the distribution's own Cura packages. | `false` |
| **`ultimaker_cura_verify`** | Prove after installing that CuraEngine slices a model headless. | `true` |

## Example Playbooks

### 1. Standard Installation (version picked for each host's release)

```yaml
- name: Install UltiMaker Cura
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.ultimaker_cura
```

### 2. A fixed version, replacing the distribution's Cura

```yaml
- name: Install UltiMaker Cura 5.13.0 and purge the distribution package
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.ultimaker_cura
      vars:
        ultimaker_cura_version: "5.13.0"
        ultimaker_cura_remove_distro_package: true
```

### 3. Removal

```yaml
- name: Remove UltiMaker Cura
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.ultimaker_cura
      vars:
        ultimaker_cura_state: "absent"
```

### Headless slicing

```sh
R=/opt/ultimaker-cura/5.13.0/share/cura/resources
CURA_ENGINE_SEARCH_PATH="$R/definitions:$R/extruders" CuraEngine slice \
  -j "$R/definitions/creality_ender3.def.json" -s roofing_layer_count=0 -s flooring_layer_count=0 \
  -e0 -j "$R/extruders/creality_base_extruder_0.def.json" -l model.stl -o model.gcode
```

## Requirements

* **ansible-core 2.18 or newer** (`meta: end_role` for the skip above); tested with 2.19.
* **`cookscodeinc.utils`** for `pkg_manager` (the opt-in distribution package purge).
* **Architecture:** x86_64 only (UltiMaker publishes no other Linux build); the run fails on others.
* **glibc:** 2.35 or newer for Cura 5.13.0, 2.38 or newer for 5.14.1; the role checks before downloading and
  names the versions the host can run.
* **Systems:** Debian 12/13 and Ubuntu 22.04/24.04 (`meta/main.yml`, the release codenames in
  `ultimaker_cura_version_map`); Ubuntu 22.04 is tested on the test VM. Other releases need
  `ultimaker_cura_version`.
* Privilege escalation (`become: true`).

## Testing

* `tests/test_ultimaker_cura_role.py` checks the interface, the version map and the release list, the version
  picked per release, the URL and checksum, the glibc check, the launchers, the ownership marker, the removal
  paths, that packages only go through `cookscodeinc.utils.pkg_manager`, and the skip for families without vars.
* `molecule/staged` installs, repeats (changed=0), removes and tears down on a disposable Debian-family target with
  the real release AppImage copied from the controller (`ULTIMAKER_CURA_STAGED_APPIMAGE`), for targets without
  access to github.com: the version picked from the map, a version the host's glibc cannot run, wrong-checksum
  and foreign-command refusals, PATH precedence over a stand-in distribution package, its opt-in removal,
  replacement of an older version, and a headless slice run by an ordinary user. `molecule/runtime` runs the role
  against the real release page.

## Author Information

Maintained by **Jared W. Cook** as part of the desktop package roles.

<!--
helpful links:
[releases](https://github.com/Ultimaker/Cura/releases)
[CuraEngine](https://github.com/Ultimaker/CuraEngine)
-->
