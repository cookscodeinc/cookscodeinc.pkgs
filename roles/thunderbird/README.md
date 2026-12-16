# [Thunderbird](https://www.thunderbird.net/) (`thunderbird`)

Thunderbird is Mozilla's open-source email, calendar and contacts client. On Debian and Ubuntu this role installs
it from **Mozilla's own APT repository**, so it never needs snapd; on the Red Hat family (RHEL, Fedora) and Arch
Linux it installs the distribution's own `thunderbird` package. Repositories go through
`cookscodeinc.utils.repo_add` and packages through `cookscodeinc.utils.pkg_manager`, like every role here; the
settings for each OS family are in `vars/debian.yml`, `vars/redhat.yml` and `vars/archlinux.yml`.

## Where Thunderbird comes from, and why

Checked on 2026-12-14:

* **Ubuntu 24.04 (noble) and newer:** the apt `thunderbird` package (`2:1snap1-0ubuntuN`) is only a transitional
  package. It pre-depends on snapd and installs the Thunderbird snap.
* **Ubuntu 22.04 (jammy):** `jammy-updates` still has a real `.deb` (`1:140.7.1+build1-0ubuntu0.22.04.1`), which
  lags behind Mozilla's releases.
* **Debian:** a real `.deb`, also behind Mozilla's releases.
* **RHEL (AppStream, Thunderbird ESR) and Fedora:** a real RPM kept current by the distribution, with all
  languages built in. Mozilla publishes no RPM repository, so the role uses the distribution's package.
* **Arch Linux:** `thunderbird` and `thunderbird-i18n-<code>` in `extra`, current with Mozilla.

| Source | Chosen? | Why |
| :--- | :--- | :--- |
| **Mozilla's APT repository** (`https://packages.mozilla.org/apt`, suite `thunderbird-deb`) | **Yes** | Built and signed by Mozilla, documented by Mozilla for Debian and Ubuntu, updated as soon as Mozilla releases, normal apt updates, every channel and language pack. |
| Mozilla Team PPA (`ppa:mozillateam/ppa`) | No | Ubuntu only (not Debian), maintained by a community team rather than Mozilla. |
| Mozilla's `.tar.xz` download | No | No apt updates; its own updater needs an install directory that ordinary users can write. |
| Flathub (`org.mozilla.Thunderbird`) | No | A Flatpak app belongs in `cookscodeinc.flatpak`. |
| The distribution's package on Debian/Ubuntu | No | A snap on Ubuntu 24.04+, and behind Mozilla elsewhere. |
| The distribution's package on Red Hat and Arch | **Yes** | A real package, kept current by the distribution. |

| OS family (`vars/<family>.yml`) | Source | Architectures | Channels | Language packs |
| :--- | :--- | :--- | :--- | :--- |
| Debian, Ubuntu | Mozilla's APT repository | x86_64 (Mozilla builds amd64 only) | release, esr, beta, nightly | `thunderbird-l10n-<code>` |
| RHEL, Fedora | distribution | x86_64, aarch64 | release (RHEL's is ESR) | built into the package |
| Arch Linux | distribution | x86_64 | release | `thunderbird-i18n-<code>` |

## Features

* **Repository through `cookscodeinc.utils.repo_add` (Debian family):**
  `/etc/apt/sources.list.d/mozilla-thunderbird.sources` and `/etc/apt/keyrings/mozilla-thunderbird.asc` from
  `thunderbird_apt_key_url`; apt checks Mozilla's signature on every update.
* **Pinned to Mozilla:** `/etc/apt/preferences.d/mozilla-thunderbird` gives `thunderbird*` from Mozilla's
  repository priority 1001 and from the `Ubuntu` and `Debian` origins priority -1. Above 1000 is needed because
  Ubuntu's transitional package is numbered higher (`2:1snap1`) than Mozilla's (`1:162.0~build1`); the -1 pin
  keeps apt from bringing the snap back while the role is in place. The pin goes in before the repository.
* **Channels and language packs:** `thunderbird_channel` picks `thunderbird`, `thunderbird-esr`,
  `thunderbird-beta` or `thunderbird-nightly` (each its own package, command and `/usr/lib/<package>`, so they can
  sit side by side); `thunderbird_language_packs` adds `thunderbird-l10n-<code>` (or
  `thunderbird-<channel>-l10n-<code>`).
* **Replaces a distribution build (Debian family):** if the wanted package is already installed from the
  distribution (Ubuntu's transitional package, or Debian's or Ubuntu 22.04's real build), the role removes it
  and installs Mozilla's, both through `cookscodeinc.utils.pkg_manager`.
  Mozilla's packages that are already installed are left alone: updates come through apt, or unattended-upgrades
  with `thunderbird_unattended_upgrades: true` (it only takes the distribution's own origins otherwise).
* **The snap:** left alone by default. `thunderbird_remove_snap: true` removes it, without `--purge`, so snapd
  keeps its automatic snapshot of the snap's data. A profile under `~/snap/thunderbird/common/.thunderbird` is not
  moved to `~/.thunderbird`; copy it before removing the snap if it is still needed.
* **Built-in proof:** after installing, the run fails unless the channel's command, as found on the standard PATH
  (with `/snap/bin` last), belongs to the channel's package (on Debian and Ubuntu, Mozilla's build of it) and
  prints the installed version
  (`thunderbird_verify`). The check runs with a scratch `HOME` that is removed afterwards.
* **Nothing overwritten, exact removal:** the pin and the unattended-upgrades file carry the line
  `Managed by cookscodeinc.pkgs.thunderbird`; the role refuses to replace either file without it. Packages are
  told apart by their maintainer: Mozilla's say `tb-builds@thunderbird.net`. `absent` and `teardown` purge
  Mozilla's Thunderbird packages (every channel and language pack), remove the repository and its key through
  `repo_add`, and remove the role's own files. The distribution's Thunderbird packages, the snap, per-user
  profiles (`~/.thunderbird`) and the libraries Thunderbird pulled in (`apt autoremove` lists them) stay, and
  nothing is reinstalled. On Red Hat and Arch, `absent` and `teardown` remove the `thunderbird` packages the role
  installed (with `pkg_manager`); per-user profiles stay.
* **Unsupported systems are skipped:** the role covers the Debian, Red Hat and Arch Linux families
  (`vars/<os_family>.yml`). On any other family it says so and ends for that host with `meta: end_role`; the
  host is reported as skipped, not failed, and later roles in the play still run.

## Role Variables

| Variable | Description | Default |
| :--- | :--- | :--- |
| **`thunderbird_state`** | `present` installs; `absent` and `teardown` remove everything the role added. | `"present"` |
| **`thunderbird_channel`** | `release`, `esr`, `beta` or `nightly` (Debian family; `release` elsewhere). | `"release"` |
| **`thunderbird_language_packs`** | Language codes as Mozilla names them, for example `["de", "fr", "en-gb"]`. | `[]` |
| **`thunderbird_apt_url`** | Debian family: Mozilla's APT repository or a mirror of it (`file://` works). | `"https://packages.mozilla.org/apt"` |
| **`thunderbird_apt_key_url`** | Debian family: the repository's signing key for `repo_add` (an http(s) URL or a file on the host). | `"https://packages.mozilla.org/apt/repo-signing-key.gpg"` |
| **`thunderbird_remove_snap`** | Remove the thunderbird snap. | `false` |
| **`thunderbird_unattended_upgrades`** | Let unattended-upgrades install Thunderbird updates from Mozilla's repository. | `false` |
| **`thunderbird_verify`** | Prove after installing that the command is Mozilla's and runs. | `true` |

## Example Playbooks

### 1. Standard Installation

```yaml
- name: Install Thunderbird
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.thunderbird
```

### 2. ESR with language packs, replacing the snap on Ubuntu 24.04

```yaml
- name: Install Thunderbird ESR
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.thunderbird
      vars:
        thunderbird_channel: "esr"
        thunderbird_language_packs: ["de", "fr"]
        thunderbird_remove_snap: true
        thunderbird_unattended_upgrades: true
```

### 3. Removal

```yaml
- name: Remove Thunderbird
  hosts: workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.thunderbird
      vars:
        thunderbird_state: "absent"
```

## Requirements

* **ansible-core 2.18 or newer** (`meta: end_role` for the skip above); tested with 2.19.
* **`cookscodeinc.utils`** for `repo_add` (Mozilla's repository) and `pkg_manager` (every package step).
* **Architecture:** x86_64 on Debian, Ubuntu and Arch Linux (Mozilla's APT repository has only amd64);
  x86_64 or aarch64 on the Red Hat family. The run fails on others.
* **Systems:** EL 8/9, Fedora, Debian, Ubuntu and Arch Linux (`meta/main.yml`); Ubuntu 22.04 is tested on the
  test VM, the others by unit tests.
* **Network:** `packages.mozilla.org` on Debian and Ubuntu; the distribution's mirrors elsewhere.
* Privilege escalation (`become: true`).

## Testing

* `tests/test_thunderbird_role.py` checks the interface, the vars of each OS family (packages, commands, language
  packs, repository settings handed to `repo_add`), the pin, the sorting of installed packages by maintainer and
  the removal paths.
* `molecule/staged` runs on a disposable Debian-family target without internet access, with a copy of Mozilla's
  real signed repository (`THUNDERBIRD_STAGED_DIR`): a stand-in Ubuntu 24.04 state (the snap transitional package
  and a thunderbird snap) is replaced by Mozilla's package; repeat runs change nothing; a language pack,
  unattended-upgrades on and off, the snap removal, `absent`, a distribution build that `absent` must leave
  alone, a foreign pin file and `teardown` are checked. `molecule/runtime` runs the role against the real
  sources. The Red Hat and Arch paths are checked by the unit tests only (no such test VM yet).

## Author Information

Maintained by **Jared W. Cook** as part of the desktop package roles.

<!--
helpful links:
[Mozilla: Install Thunderbird on Linux](https://support.mozilla.org/kb/installing-thunderbird-ubuntu-linux)
[Ubuntu thunderbird package](https://packages.ubuntu.com/search?keywords=thunderbird)
-->
