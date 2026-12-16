# [FreeCAD](https://www.freecad.org/) (`freecad`)

FreeCAD is an open-source parametric 3D CAD modeler. Since 26.3 (December 2026) it uses calendar version numbers;
26.3 follows 1.1. Upstream publishes each release for Linux as an AppImage for
x86_64 and aarch64 on [GitHub](https://github.com/FreeCAD/FreeCAD/releases), with its SHA-256 on the release
page. Distribution packages lag far behind (Ubuntu 22.04 ships 0.19, the maintainers' PPA stops at 0.21).

## Features

* **Pinned, verified release:** downloads `FreeCAD_<version>-Linux-<architecture>.AppImage` of
  `freecad_version` (default `26.3`) and lets `get_url` check its SHA-256 before anything is unpacked. The role
  carries the checksums of the versions it knows (`freecad_known_checksums` in `vars/main.yml`); the run fails
  before downloading when no checksum is known. Upgrading is one new `freecad_known_checksums` entry and
  `freecad_version`, or `freecad_version` plus `freecad_appimage_checksum` in your inventory.
* **No FUSE needed:** the AppImage is unpacked once with its own `--appimage-extract` into
  `freecad_install_dir/<version>` (about 2.8 GB; the download needs about 0.8 GB more while installing) and
  the AppImage file is not kept. Starting FreeCAD from the unpacked files is also faster than mounting the
  AppImage each time. Other versions found in `freecad_install_dir` are removed when a new one is installed.
* **Commands on PATH:** `freecad` and `FreeCAD` start the GUI; `freecadcmd` and `FreeCADCmd` run FreeCAD
  headless (scripts, `-c` commands, batch conversions). They are small scripts in `freecad_bin_dir`
  (`/usr/local/bin`) that run the unpacked AppImage's `AppRun <program>`. `/usr/local/bin` comes before
  `/usr/bin` on the default PATH, so they win over a distribution package's commands of the same names.
* **Your shell's libraries stay out:** the commands clear `LD_LIBRARY_PATH`, `QT_PLUGIN_PATH` and
  `QT_QPA_PLATFORM_PLUGIN_PATH` before starting FreeCAD. Otherwise a Qt built into `/usr/local` (for example
  the `/usr/local/Qt-6.7.3/lib` that `cookscodeinc.source.qtbase` adds to `.bashrc`) wins over the AppImage's
  own Qt, and FreeCAD fails with `version Qt_6.11 not found`.
* **Menu entry:** `FreeCAD <version>` in `/usr/local/share/applications/org.freecad.FreeCAD.desktop`
  (`freecad_desktop_entry`).
* **The distribution's own package:** left alone by default (on Ubuntu 22.04, `/usr/bin/freecad` stays 0.19 and
  can still be run by its full path). Set `freecad_remove_distro_package: true` to purge it through
  `cookscodeinc.utils.pkg_manager` (`freecad`, `freecad-python3`, `freecad-common`, `freecad-runtime`,
  `libfreecad-python3-*` on Debian and Ubuntu); libraries it pulled in stay (`apt autoremove` lists them).
  Removing the role never reinstalls it.
* **Built-in proof:** after installing, the run fails unless `freecadcmd`, as found on the standard PATH, is the
  role's command and makes a Part box and saves it as `.FCStd` headless (`freecad_verify`). The proof runs with a
  scratch `HOME` that is removed afterwards, so it leaves no settings behind, and with `LD_LIBRARY_PATH` pointing
  at a broken stand-in `libQt6Core.so.6`, so a command that let a user's libraries through would fail it.
* **Unsupported systems are skipped:** the role covers the Debian, Red Hat and Arch Linux families
  (`vars/<os_family>.yml`). On any other family it says so and ends for that host with `meta: end_role`; the
  host is reported as skipped, not failed, and later roles in the play still run.
* **Nothing overwritten, exact removal:** every file the role writes outside `freecad_install_dir` carries the
  line `Managed by cookscodeinc.pkgs.freecad`. The role refuses to replace a command or menu entry without it,
  and refuses an existing `freecad_install_dir` that it did not create. `absent` and `teardown` remove the
  commands and menu entry that carry the line, the whole `freecad_install_dir`, and the directories the role
  created for them (recorded in `freecad_install_dir/role.json`) once they are empty. Per-user settings
  (`~/.config/FreeCAD`, `~/.local/share/FreeCAD`) are never touched.

## Role Variables

| Variable | Description | Default |
| :--- | :--- | :--- |
| **`freecad_state`** | `present` installs; `absent` and `teardown` remove everything the role created. | `"present"` |
| **`freecad_version`** | FreeCAD release to install. | `"26.3"` |
| **`freecad_download_url`** | Base URL of the release assets (`<url>/<version>/<AppImage>`); `file://` works. | `"https://github.com/FreeCAD/FreeCAD/releases/download"` |
| **`freecad_appimage_checksum`** | `sha256:<hex>` of the AppImage for a version the role does not list. | `""` |
| **`freecad_install_dir`** | Directory the role owns (unpacked versions and its record). | `"/opt/freecad"` |
| **`freecad_bin_dir`** | Directory for `freecad`, `FreeCAD`, `freecadcmd` and `FreeCADCmd`. | `"/usr/local/bin"` |
| **`freecad_desktop_entry`** | Install the `FreeCAD <version>` menu entry. | `true` |
| **`freecad_remove_distro_package`** | Purge the distribution's own FreeCAD packages. | `false` |
| **`freecad_verify`** | Prove after installing that `freecadcmd` works headless. | `true` |

## Example Playbooks

### 1. Standard Installation

```yaml
- name: Install FreeCAD
  hosts: desktops
  become: true
  roles:
    - role: cookscodeinc.pkgs.freecad
```

### 2. Replace the distribution's FreeCAD

```yaml
- name: Install FreeCAD and purge the distribution package
  hosts: desktops
  become: true
  roles:
    - role: cookscodeinc.pkgs.freecad
      vars:
        freecad_remove_distro_package: true
```

### 3. Removal

```yaml
- name: Remove FreeCAD
  hosts: desktops
  become: true
  roles:
    - role: cookscodeinc.pkgs.freecad
      vars:
        freecad_state: "absent"
```

### Headless use

```sh
freecadcmd script.py --pass out.FCStd   # arguments after --pass reach the script in sys.argv
freecadcmd -c "import FreeCAD; print(FreeCAD.Version())"
```

## Requirements

* **ansible-core 2.18 or newer** (`meta: end_role` for the skip above); tested with 2.19.
* **`cookscodeinc.utils`** for `pkg_manager` (the opt-in distribution package purge).
* **Architecture:** x86_64 or aarch64 (the AppImages FreeCAD publishes); the run fails on others before
  downloading.
* **Systems:** Debian 12/13 and Ubuntu 22.04/24.04 are tested (`meta/main.yml`); the Red Hat and Arch Linux
  families have vars but are not tested.
* **Disk:** about 2.8 GB under `freecad_install_dir`, plus about 0.8 GB for the download while installing.
* Privilege escalation (`become: true`).

## Testing

* `tests/test_freecad_role.py` checks the interface, the checksum list, the URL, the ownership marker, the
  removal paths, that the commands clear the library and Qt plugin paths, that packages only go through
  `cookscodeinc.utils.pkg_manager`, and the skip for families without vars.
* `molecule/staged` installs, repeats (changed=0), removes and tears down on a disposable Debian-family target with
  the real release AppImage copied from the controller (`FREECAD_STAGED_APPIMAGE`), for targets without access
  to github.com: wrong-checksum and foreign-command refusals, PATH precedence over a stand-in distribution
  package, its opt-in removal, replacement of an older version, and a headless Part model run by an ordinary
  user (the built-in proof runs there with a hostile `LD_LIBRARY_PATH`). `molecule/runtime` runs the role
  against the real release page.

## Author Information

Maintained by **Jared W. Cook** as part of the desktop package roles.

<!--
helpful links:
[releases](https://github.com/FreeCAD/FreeCAD/releases)
[command line usage](https://wiki.freecad.org/Start_up_and_Configuration)
-->
