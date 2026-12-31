# [Claude Desktop for Linux](https://code.claude.com/docs/en/desktop-linux) (`claude_desktop`)

Claude Desktop is Anthropic's desktop application for Claude. The Linux build is a beta, published as the
`claude-desktop` apt package for Debian 12+ and Ubuntu 22.04+ on amd64 and arm64. Its Cowork feature runs
work in a local virtual machine and needs KVM access and the `vhost_vsock` kernel module.

## Features

* **Verified repository key:** downloads the signing key, refuses it unless its only fingerprint is
  `claude_desktop_key_fingerprint` (`31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE`), and only then hands it to
  `cookscodeinc.utils.repo_add`, which installs it as `/etc/apt/keyrings/claude-desktop.asc` and writes the
  deb822 entry `/etc/apt/sources.list.d/claude-desktop.sources` (the same pattern as `docker_ce` and `code`).
* **One entry per repository:** the package's postinst (and the upstream manual instructions) register the same
  repository in `claude-desktop.list` with another `signed-by` key. Two entries with different keys break every
  `apt update`, so `cookscodeinc.utils.repo_add` puts that file aside as `claude-desktop.list.save`, and back when the
  role's own entry does not work; the postinst leaves its own out while another apt source lists the repository.
  A machine on which `apt update` is broken that way already is repaired by the next run. Only where GnuPG is missing
  too, the run stops: the role checks the key with it before `repo_add` may use the key, and apt cannot install it then.
* **Cowork prerequisites (optional):** adds existing accounts to the `kvm` group and loads `vhost_vsock` now and at
  boot (`/etc/modules-load.d/vhost_vsock.conf`).
* **Built-in proof:** after installing, the run fails unless the installed key carries exactly the expected
  fingerprint, `dpkg-query` reports `install ok installed`, and `apt-cache policy` shows the installed version
  coming from the configured repository, suite and component.
* **Exact removal:** the role records what it added in `claude_desktop_record_file` (kvm memberships, dependency
  packages the installation pulled in, the modules-load file). `absent` and `teardown` purge the package, purge
  those dependency packages that apt reports as no longer needed, remove the repository entry and key, take back
  only the recorded kvm memberships and remove the modules-load file only if the role created it. Anything that
  was already there stays. Per-user data (`~/.config/Claude`) is never touched.
* The application must be started by a desktop user, never as root; the role only installs it.

## Role Variables

| Variable | Description | Default |
| :--- | :--- | :--- |
| **`claude_desktop_state`** | `present` installs; `absent` and `teardown` remove everything the role added. | `"present"` |
| **`claude_desktop_install_recommends`** | Install the package's Recommends (qemu-system-x86, ovmf, virtiofsd for Cowork, and desktop integration). | `true` |
| **`claude_desktop_cowork_users`** | Existing local accounts added to the `kvm` group for Cowork (`[{name: "alice"}]`). | `[]` |
| **`claude_desktop_load_vhost_vsock`** | Load `vhost_vsock` now and at every boot for Cowork. | `false` |
| **`claude_desktop_download_url`** | Base URL of the Claude Desktop downloads. | `"https://downloads.claude.ai/claude-desktop"` |
| **`claude_desktop_key_url`** | Signing key URL. | `"{{ claude_desktop_download_url }}/key.asc"` |
| **`claude_desktop_key_fingerprint`** | The only fingerprint the key may carry. | `"31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"` |
| **`claude_desktop_repo_url`** | apt repository URI. | `"{{ claude_desktop_download_url }}/apt/stable"` |
| **`claude_desktop_repo_suite`** | apt suite. | `"stable"` |
| **`claude_desktop_repo_component`** | apt component. | `"main"` |
| **`claude_desktop_record_file`** | Host file recording what the role added; removed with it. | `"/var/lib/claude_desktop_role.json"` |

## Example Playbooks

### 1. Standard Installation

```yaml
- name: Install Claude Desktop
  hosts: desktops
  become: true
  roles:
    - role: cookscodeinc.pkgs.claude_desktop
```

### 2. Installation with Cowork

```yaml
- name: Install Claude Desktop with Cowork prerequisites
  hosts: desktops
  become: true
  roles:
    - role: cookscodeinc.pkgs.claude_desktop
      vars:
        claude_desktop_cowork_users:
          - name: "alice"
        claude_desktop_load_vhost_vsock: true
```

### 3. Removal

```yaml
- name: Remove Claude Desktop
  hosts: desktops
  become: true
  roles:
    - role: cookscodeinc.pkgs.claude_desktop
      vars:
        claude_desktop_state: "absent"
```

## Testing

* `tests/test_claude_desktop_role.py` checks the interface, the key check, the reuse of `repo_add` and
  `pkg_manager`, and the removal paths.
* `molecule/mock` installs and removes the role on a disposable target against a local mock repository signed with
  a throwaway key (`tests/molecule/claude_desktop_mock_repo.py`), for targets without access to
  `downloads.claude.ai`. `molecule/runtime` runs it against the real repository.

## Author Information

Maintained by **Jared W. Cook** as part of the desktop package roles.

<!--
helpful links:
[install guide](https://code.claude.com/docs/en/desktop-linux)
[key](https://downloads.claude.ai/claude-desktop/key.asc)
-->
