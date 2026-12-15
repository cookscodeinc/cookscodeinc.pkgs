# QuickEMU

[Quickemu](https://github.com/quickemu-project/quickemu) is a wrapper for the excellent QEMU that automatically "does the right thing" when creating virtual machines. No requirement for exhaustive configuration options. You decide what operating system you want to run and Quickemu takes care of the rest 🤖

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `quickemu_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `quickemu_debug` | bool | Display the requested role state without exposing configuration secrets. | `true` |
| `quickemu_base_download_url` | str | Base URL for the package repository. | `"https://ppa.launchpadcontent.net"` |
| `quickemu_key_download_url` | str | Repository signing-key download URL. | `"https://keyserver.ubuntu.com/pks/lookup?op=get&search=0xAC4983BC6500F2E768D0CF7F08C0EFB260A1EEF3"` |
| `quickemu_manage_engine` | bool | Manage the configured virtualization or container engine. | `true` |
| `quickemu_engine` | str | Requested engine identifier. | `"docker"` |
| `quickemu_guests` | list | Guests `quickget` downloads (below). | `[]` |
| `quickemu_guest_dir` | str | Folder holding one folder per guest. | `"/var/lib/quickemu"` |
| `quickemu_guest_download_timeout` | int | Seconds `quickget` may take to download a guest. | `7200` |

## Guests for libvirt

Quickemu is used for what it does best: `quickget` fetches an operating system with everything it needs (for
Windows 11: the ISO straight from Microsoft and the VirtIO driver ISO). The virtual machines themselves run under
libvirt (`cookscodeinc.utils.libvirt_guest`), like every other VM, so this role does not start anything.

Each entry of `quickemu_guests` is downloaded once into `<quickemu_guest_dir>/<name>`:

```yaml
quickemu_guests:
  - name: example-vm
    os: windows
    release: "11"
```

gives `/var/lib/quickemu/example-vm/windows-11/windows-11.iso` and `.../virtio-win.iso`. `state: absent` deletes
the folder; the role's `teardown` deletes `quickemu_guest_dir`.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
