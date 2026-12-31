# [KiCad](https://www.kicad.org/) (`kicad`)

KiCad is an open-source electronics design suite: schematics, PCB layout, 3D viewer and the headless `kicad-cli`.
The role installs it from **KiCad's own repositories** where KiCad has one, and from the distribution elsewhere.
Repositories go through `cookscodeinc.utils.repo_add` and packages through `cookscodeinc.utils.pkg_manager`; the
settings for each distribution are in `vars/<distribution or family>.yml`.

## Where KiCad comes from

Checked on 2026-12-14:

| Vars file | Hosts | Source | Version (2026-12-14) |
| :--- | :--- | :--- | :--- |
| `vars/ubuntu.yml` | Ubuntu (jammy, noble and newer) | KiCad's PPA `ppa:kicad/kicad-<kicad_series>-releases`, key `FDA854F61C4D0D9572BB95E5245D5502FAD7A805` | 10.0.9 |
| `vars/fedora.yml` | Fedora 43 and newer | KiCad's COPR `@kicad/kicad-stable` (packages signed, key `4AEE13D294DE54A17735EA495AACF3146C5924F7`; metadata unsigned, so `repo_gpgcheck=0` as in COPR's own `.repo`) | 10.0.9 |
| `vars/debian.yml` | Debian and other Debian-family systems | the distribution's `kicad` (KiCad has no Debian repository) | Debian 12: 6.0.11, Debian 13: 9.0.2 |
| `vars/archlinux.yml` | Arch Linux | the distribution's `kicad` in `extra` | 10.0.9 |
| (none) | RHEL and its rebuilds | KiCad has no repository for them and they ship no kicad | skipped |

The vars file is picked by distribution first, then OS family. A host with no vars file is skipped: the role says
so and ends for that host, without failing the play.

## Features

* **KiCad's repository through `repo_add`:** Ubuntu gets `/etc/apt/sources.list.d/kicad.sources` and
  `/etc/apt/keyrings/kicad.asc` for the PPA of `kicad_series`; Fedora gets `/etc/yum.repos.d/kicad.repo`.
* **Packages through `pkg_manager`:** `kicad`, plus the symbol, footprint and template libraries
  (`kicad_libraries`, where they are separate packages) and the 3D models (`kicad_packages3d`, about 3.3 GB,
  off by default).
* **Recommends off:** `kicad` recommends `kicad-libraries` (which brings the libraries and the 3D models),
  `kicad-demos` and, on the PPA, `kicad-doc-en`. The role installs with `pkg_manager_install_recommends`
  set from `kicad_install_recommends` (off by default), so `kicad_libraries` and `kicad_packages3d` decide
  what is installed. Removal also purges those recommended packages if an earlier run or the user installed
  them.
* **Series:** where KiCad's repository is used, an installed KiCad of another series (for example Ubuntu's own
  older `kicad`) is upgraded to the repository's. Otherwise installed packages are left as they are and updates
  come through the package manager. Changing `kicad_series` on Ubuntu switches the PPA and upgrades.
* **Built-in proof:** after installing, the run fails unless every wanted package is installed and `kicad-cli`
  (KiCad 7 and newer) reports the installed version, of `kicad_series` where KiCad's repository is used
  (`kicad_verify`). It runs with a scratch `HOME` that is removed afterwards.
* **Removal:** `absent` and `teardown` purge the KiCad packages the role manages (`kicad`, libraries, 3D models)
  and remove KiCad's repository and key through `repo_add`. Per-user settings and projects (`~/.config/kicad`,
  `~/.local/share/kicad`) are never touched.

## Role Variables

| Variable | Description | Default |
| :--- | :--- | :--- |
| **`kicad_state`** | `present` installs; `absent` and `teardown` remove the packages and KiCad's repository. | `"present"` |
| **`kicad_series`** | KiCad release series (Ubuntu PPA; Fedora's COPR carries the current stable). | `"10.0"` |
| **`kicad_base_download_url`** | Ubuntu: Launchpad PPA archive base URL. | `"https://ppa.launchpadcontent.net"` |
| **`kicad_key_download_url`** | Ubuntu: the PPA signing key for `repo_add`. | `"https://keyserver.ubuntu.com/pks/lookup?op=get&search=0xFDA854F61C4D0D9572BB95E5245D5502FAD7A805"` |
| **`kicad_copr_download_url`** | Fedora: KiCad's stable COPR. | `"https://download.copr.fedorainfracloud.org/results/@kicad/kicad-stable"` |
| **`kicad_libraries`** | Install the symbol, footprint and template libraries. | `true` |
| **`kicad_packages3d`** | Install the 3D models (about 3.3 GB). | `false` |
| **`kicad_install_recommends`** | Install the packages `kicad` recommends (Debian/Ubuntu: `kicad-libraries` with the 3D models, `kicad-demos`, `kicad-doc-en`; Fedora: weak dependencies). | `false` |
| **`kicad_verify`** | Prove after installing that `kicad-cli` reports the installed version. | `true` |

## Example Playbooks

### 1. Standard Installation

```yaml
- name: Install KiCad
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.kicad
```

### 2. With the 3D models

```yaml
- name: Install KiCad with 3D models
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.kicad
      vars:
        kicad_packages3d: true
```

### 3. Removal

```yaml
- name: Remove KiCad
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.kicad
      vars:
        kicad_state: "absent"
```

## Requirements

* **ansible-core 2.18 or newer** (`meta: end_role` for the skip above); tested with 2.19.
* **`cookscodeinc.utils`** for `repo_add` (KiCad's PPA and COPR) and `pkg_manager` (every package step), with
  `pkg_manager_install_recommends` (cookscodeinc.utils PR #14, merged 2026-12-14).
* **Systems:** Ubuntu (KiCad's PPA for the release; check that the PPA has your release), Fedora (KiCad's COPR,
  Fedora 43 and newer), Debian and Arch Linux (distribution packages). `meta/main.yml` lists these; Ubuntu 22.04
  is tested on the test VM, the others by unit tests. RHEL and its rebuilds are skipped.
* **Disk:** the 3D models (`kicad_packages3d`) need about 3.3 GB.
* **Network:** `ppa.launchpadcontent.net` and `keyserver.ubuntu.com` on Ubuntu, `download.copr.fedorainfracloud.org`
  on Fedora, the distribution's mirrors elsewhere.
* Privilege escalation (`become: true`).

## Testing

* `tests/test_kicad_role.py` checks the interface, the vars of each distribution (packages, repository settings
  handed to `repo_add`), the skip for distributions without a vars file, the series check and the removal paths,
  and that no task calls a package or repository module directly.
* `molecule/runtime` runs the role against the real repositories.
* `molecule/staged` runs it on an offline Ubuntu 22.04 target from a copy of KiCad's signed PPA
  (`KICAD_STAGED_DIR`, see `molecule/staged/vars/staged.yml`): a stand-in Ubuntu kicad 6.0 is upgraded to
  the PPA's 10.0, a library symbol is exported with `kicad-cli`, with Recommends off (no 3D models), then
  removal, a reinstall without the libraries (only `kicad`) and teardown are checked, and cleanup puts the target
  back as it was.

## Author Information

Maintained by **Jared W. Cook** as part of the desktop package roles.

<!--
helpful links:
[KiCad for Linux](https://www.kicad.org/download/linux/)
[KiCad PPA](https://launchpad.net/~kicad/+archive/ubuntu/kicad-10.0-releases)
[KiCad COPR](https://copr.fedorainfracloud.org/coprs/g/kicad/kicad-stable/)
-->
