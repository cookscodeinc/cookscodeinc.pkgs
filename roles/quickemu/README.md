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
| `quickemu_vms` | list | Virtual machines to build and run (below). | `[]` |
| `quickemu_vm_dir` | str | Folder holding one folder per virtual machine. | `"/var/lib/quickemu"` |
| `quickemu_vm_user` | str | System account the virtual machines run as (member of `kvm`). | `"quickemu"` |
| `quickemu_vm_download_timeout` | int | Seconds `quickget` may take to download a guest. | `7200` |

## Virtual machines

Each entry of `quickemu_vms` becomes a folder `<quickemu_vm_dir>/<name>` and a systemd service `quickemu-<name>`:

1. `quickget <os> <release> [edition]` downloads the guest once (Windows 11: the ISO from Microsoft, the VirtIO
   drivers and an unattended install with the local account `Quickemu`, password `quickemu`; change it after the
   first login).
2. `cpus`, `ram` and `disk` are written into the VM's `.conf` (`cpu_cores`, `ram`, `disk_size`); a change restarts
   the VM. `disk_size` only counts before the disk is first created.
3. The service runs `quickemu --vm <guest>.conf --display none --access <access>` as `quickemu_vm_user`, starts
   at boot when `boot` is true, and stops with an ACPI power-off (`--monitor-cmd system_powerdown`), waiting up to
   three minutes.

The display is SPICE without a window. The port is in `<quickemu_vm_dir>/<name>/<guest>/<guest>.ports`. With
`access: local` (the default) connect from the host itself, or through an SSH tunnel:
`remote-viewer spice://127.0.0.1:<port>`.

```yaml
quickemu_vms:
  - name: example-vm
    os: windows
    release: "11"
    cpus: 4
    ram: "8G"
    disk: "80G"
```

`state: absent` stops and removes the service and keeps the disk; `state: teardown` also deletes the folder. The
role's `uninstall` stops every VM service; `teardown` deletes every VM, the folder and the account.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
