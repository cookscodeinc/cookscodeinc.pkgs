# [NVIDIA Drivers](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/) (`nvidia`)

Installs the NVIDIA GPU driver from NVIDIA's CUDA network repository (or the distribution's own packages), holds
it on a chosen driver branch, and manages the kernel module options and services that make suspend and resume
work. Like `docker_ce`, the repository is added with `cookscodeinc.utils.repo_add` and packages are managed with
`cookscodeinc.utils.pkg_manager`.

## Features

* **Official repository:** adds NVIDIA's repository for the host's distribution, release and architecture
  (`debian13/x86_64`, `ubuntu2404/sbsa`, `rhel9/x86_64`, ...), optionally refusing a signing key whose
  fingerprint is not listed in `nvidia_repo_key_fingerprints`.
* **Branch locking:** `nvidia_driver_branch: "580"` installs NVIDIA's `nvidia-driver-pinning-580` package on
  Debian and Ubuntu before the driver, and selects the `nvidia-driver:580-dkms` module stream on EL 8/9.
* **Kernel module flavors:** `proprietary` (`cuda-drivers`) or `open` (`nvidia-open`).
* **Suspend and resume fixes:** `nvidia_preserve_video_memory` and `nvidia_drm_modeset` write
  `/etc/modprobe.d/nvidia-role-options.conf`, rebuild the initramfs and report that a reboot is needed;
  `nvidia_manage_suspend_services` enables `nvidia-suspend`, `nvidia-resume` and `nvidia-hibernate`.
* **Configuration-only mode:** `nvidia_manage_packages: false` manages only the module options and services of
  a driver installed some other way.
* **Clean removal:** `absent` and `teardown` remove the driver and pinning packages, the module options file and
  the repository with its key.

## Choosing a driver

| GPU architecture | Flavor | Branch |
| :--- | :--- | :--- |
| Maxwell, Pascal, Volta (GTX 900/10, Quadro M/P, Titan V) | `proprietary` | `580` (the last branch that supports them) |
| Turing and newer (RTX 20 series and later) | `open` | empty (newest) or a branch you have tested |

NVIDIA's newest driver guides no longer ship the proprietary modules, and a repository may not carry every branch
for every release. Check that the repository for your release offers the branch you pin before switching a host
that already has a working driver.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `nvidia_state` | str | Lifecycle state: `present`, `absent`, `teardown`. `absent` and `teardown` remove everything `present` created. | `"present"` |
| `nvidia_debug` | bool | Display non-sensitive role settings. | `false` |
| `nvidia_manage_packages` | bool | Install and remove driver packages. `false` manages only module options and services. | `true` |
| `nvidia_install_source` | str | `nvidia` (NVIDIA's CUDA repository) or `distribution` (Debian needs `contrib` and `non-free`; Ubuntu needs `nvidia_driver_branch`; not on Red Hat family). | `"nvidia"` |
| `nvidia_driver_flavor` | str | `proprietary` or `open` kernel modules. | `"proprietary"` |
| `nvidia_driver_branch` | str | Branch or exact version to hold the host on, for example `"580"`. Empty follows the newest. | `""` |
| `nvidia_install_kernel_headers` | bool | Install the running kernel's headers for DKMS. They are shared, so `absent` leaves them. | `true` |
| `nvidia_pkg_names` | list | Explicit package list that replaces the packages the role works out. | `[]` |
| `nvidia_download_url` | str | Base URL of NVIDIA's repositories. | `"https://developer.download.nvidia.com"` |
| `nvidia_repo_url` | str | Full repository URL; empty is worked out from the download URL, distribution and architecture. | `""` |
| `nvidia_repo_key_url` | str | Full signing key URL; empty uses the repository's `cuda-archive-keyring.gpg` (`D42D0685.pub` on Red Hat family). | `""` |
| `nvidia_repo_key_fingerprints` | list | 40-hex-digit fingerprints the signing key may carry; any other fingerprint fails the run before anything is trusted. | `[]` |
| `nvidia_preserve_video_memory` | bool | `NVreg_PreserveVideoMemoryAllocations=1`: keep video memory across suspend and hibernate (prevents black screens after resume). | `false` |
| `nvidia_temporary_file_path` | str | Where video memory is saved during suspend (`NVreg_TemporaryFilePath`). Must exist, be on disk (not tmpfs) and have free space at least the size of the GPU memory. | `"/var/tmp"` |
| `nvidia_drm_modeset` | bool | `nvidia-drm modeset=1`: the kernel handles display mode setting, which makes console switches and lock screens more reliable. | `false` |
| `nvidia_module_options` | dict | Further `nvidia` module options, merged over the role's own. | `{}` |
| `nvidia_manage_suspend_services` | bool | Enable the installed `nvidia-suspend`, `nvidia-resume` and `nvidia-hibernate` services. | `false` |

## Reboots

Module options only take effect once the initramfs is rebuilt and the host reboots. The role rebuilds the
initramfs (`update-initramfs -u -k all` or `dracut --force --regenerate-all`) when the options file changes and
reports that a reboot is needed; it never reboots the host itself. A first driver installation also needs a
reboot.

## Example Playbooks

### 1. Maxwell workstation: NVIDIA repository, proprietary modules, branch 580, working suspend

```yaml
- name: Install the NVIDIA driver
  hosts: gpu_workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.nvidia
      vars:
        nvidia_driver_flavor: "proprietary"
        nvidia_driver_branch: "580"
        nvidia_preserve_video_memory: true
        nvidia_drm_modeset: true
        nvidia_manage_suspend_services: true
```

### 2. Driver already installed: fix suspend and resume only

```yaml
- name: Configure an existing NVIDIA driver for suspend and resume
  hosts: gpu_workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.nvidia
      vars:
        nvidia_manage_packages: false
        nvidia_preserve_video_memory: true
        nvidia_manage_suspend_services: true
```

### 3. Turing or newer GPU with the open kernel modules and a verified key

```yaml
- name: Install the NVIDIA driver with open kernel modules
  hosts: compute_nodes
  become: true
  roles:
    - role: cookscodeinc.pkgs.nvidia
      vars:
        nvidia_driver_flavor: "open"
        nvidia_repo_key_fingerprints:
          - "<40 hex digits of the key you verified>"
```

### 4. Removal

```yaml
- name: Remove the NVIDIA driver, its repository and module options
  hosts: gpu_workstations
  become: true
  roles:
    - role: cookscodeinc.pkgs.nvidia
      vars:
        nvidia_state: "absent"
```

## Testing

* `make test` runs `tests/test_nvidia_role.py` (package selection, template output, lifecycle wiring) and the
  role contract.
* `molecule/mock` installs, repeats (`changed=0`), removes, refuses a wrong key and a tmpfs temporary path, and
  tears down against a signed local mock repository on an explicitly supplied disposable target
  (`MOLECULE_ALLOW_RUNTIME=1`, `MOLECULE_TEST_INVENTORY`). The mock packages install no kernel modules.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
