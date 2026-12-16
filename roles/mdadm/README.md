# mdadm

Linux software RAID with `mdadm`: arrays declared in a host's settings, created only on blank disks with approval,
adopted (never changed) when they exist, recorded in `mdadm.conf` so they assemble at boot, and watched by the
`mdmonitor` service. This role never makes a filesystem and never writes `/etc/fstab`: filesystems are made by
`cookscodeinc.utils.filesystem` (with its own approval) and mounted by `cookscodeinc.utils.storage_layout`.

## Variables

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `mdadm_state` | `present` | `present` installs mdadm and keeps the listed arrays (`tasks/state/install.yml`). `absent` uninstalls the package (`state/uninstall.yml`); `teardown` also removes `mdadm.conf` (`state/teardown.yml`). Both stop the run, changing nothing, while any array is active. Arrays and their data are never removed. |
| `mdadm_create_allowed` | `false` | Whether this play may create a missing array. `false` only adopts and warns, so a general run (such as `site.yml`) can never erase a disk; a dedicated disk setup play sets `true`. |
| `mdadm_arrays` | `[]` | Arrays: `name`, `level` (1, 5, 6 or 10), `devices` (each under `mdadm_device_prefix`), optional `uuid` (adopt an existing array by its RAID UUID; never created), optional `metadata` (`1.2`), optional `create_approved` (`false`). |
| `mdadm_device_prefix` | `/dev/disk/by-id/` | Every device must start with this, so a renamed `/dev/sdX` can never pick the wrong disk. |
| `mdadm_configuration_directory` | `/etc/mdadm` | Where `mdadm.conf` lives (set `/etc` on EL). |
| `mdadm_mount_directory`, `mdadm_fstab_configuration_directory` | | Kept for compatibility; unused. |
| `mdadm_debug` | `false` | Show the state and the array names. |

Example (in a host's host_vars):

```yaml
mdadm_state: "present"
mdadm_arrays:
  - name: "data"
    level: 1
    devices:
      - "/dev/disk/by-id/ata-EXAMPLE_DISK_SERIAL_A"
      - "/dev/disk/by-id/ata-EXAMPLE_DISK_SERIAL_B"
    create_approved: true
  # An array an installer made (/dev/md0, named host:0), adopted by its RAID UUID:
  - name: "0"
    level: 1
    uuid: "0a1b2c3d:4e5f6071:8293a4b5:c6d7e8f9"
    devices: ["/dev/disk/by-id/nvme-EXAMPLE_SERIAL_C-part1", "/dev/disk/by-id/nvme-EXAMPLE_SERIAL_D-part1"]
```

## What a present run does, per array

1. Settings are checked first: a usable name, a level with enough devices (2 for 1; 3 for 5; 4 for 6 and 10), each
   device listed once under the prefix, a well-formed RAID uuid when given, and no filesystem setting.
2. Each listed device must exist (`readlink -e`).
3. **The array exists** (`mdadm --detail` on `/dev/disk/by-id/md-uuid-<uuid>` when `uuid` is set, else
   `/dev/md/<name>`): it is adopted and never changed. Listed devices that are not members are reported, never added.
4. **The array is missing and `mdadm_create_allowed` is false** (the default): a warning, and nothing else for this
   array. A general run such as `site.yml` can never erase a disk.
5. **The array is missing in a play that allows creating:** the run stops, changing nothing, unless
   `create_approved: true`. An array listed with `uuid` is never created: a missing one stops the run. With approval,
   every disk must be blank before anything is written: type disk or partition, not mounted, no partitions, no
   signatures (`wipefs --no-act`), not part of any array (`mdadm --examine`). Then the run **pauses with a DANGER
   notice** listing each disk (by-id name, what it resolves to, size) and waits for you to **type the array name**
   and press Enter. Any other answer stops the run; so does a run with no terminal (AWX, cron, a timer), because
   Ansible gets no answer there. Only then:
   `mdadm --create /dev/md/<name> --run --level --raid-devices --metadata --name`. Check mode never creates and never
   pauses; adopting never pauses.
6. The array's line (`mdadm --detail --brief`) is added to `mdadm.conf` when no line names its UUID; a line that
   already does is left exactly as it is, and every other line stays. When the file changed, the initramfs is rebuilt
   (`update-initramfs -u`, or `dracut --force` on EL) so the array assembles under its name at boot.
7. The array is reported; make its filesystem with `cookscodeinc.utils.filesystem` on `/dev/md/<name>`.

With at least one array listed, the `mdmonitor` service is kept started and enabled.

## Before creating an array

Back up the disks, then clear them by hand, one command per disk after checking its name:
`sudo wipefs --all /dev/disk/by-id/<disk>`. The role refuses any disk that still holds a partition table, a
filesystem or a RAID superblock.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
