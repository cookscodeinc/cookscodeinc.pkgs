# Libvirt

Install Libvirt, QEMU, cloud image verification and initialization utilities
from the operating system package repositories, including the nftables
command for scoped network guards and libxml2-utils for the xmllint
dependency of virt-xml-validate. This role does not explicitly enable
or start the nftables service. This role uses the shared
`cookscodeinc.utils.pkg_manager` role and OS-specific package variables.
Supported hosts are Ubuntu 22.04 and 24.04 on amd64. Packages are installed
with state present; no explicit upgrade, repository replacement, group
membership changes, network configuration or VM creation is requested.
Package maintainer scripts may start services or create a default network
on fresh hosts. Existing host service configuration is not managed here.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `libvirt_state` | str | `present` installs the packages; `absent` and `teardown` uninstall Libvirt, leave QEMU and the other dependencies installed, and stop while guests are defined (see Removal). | `"present"` |
| `libvirt_debug` | bool | Display non-sensitive package installation details. | `false` |
| `libvirt_offline` | bool | Enable authenticated offline lab installation. | `false` |
| `libvirt_offline_bundle_dir` | str | Controller directory containing the reviewed package bundle. | `""` |
| `libvirt_offline_baseline` | str | Controller path to the authenticated baseline package database. | `""` |
| `libvirt_offline_manifest_sha256` | str | Independently trusted manifest digest. | `""` |
| `libvirt_offline_guest_uuid` | str | Expected dedicated KVM guest product UUID. | `""` |
| `libvirt_offline_auto_prepare` | bool | Prepare authenticated archives on the controller. | `false` |
| `libvirt_offline_workspace` | str | Existing private controller workspace. | `""` |
| `libvirt_offline_baseline_sha256` | str | Independently trusted baseline digest. | `""` |
| `libvirt_image_inspection` | bool | Install optional connected-controller image inspection tools. | `false` |

## Offline nested lab

The ordinary repository package path is unchanged. The explicit offline
path is for a trusted Ubuntu 22.04 amd64 KVM guest with a pinned UUID and
controller-staged bundle. Resolve the package closure against its signed
cloud image baseline, authenticate repository metadata and archive
hashes on the controller, and provide the independently verified manifest
digest. Include the normal role packages and UFW, tcpdump, iptables and
ebtables for lab diagnostics.

Ansible transfers the manifest, baseline and archives to a private
temporary guest directory. The installer verifies the guest UUID,
package identity, every archive digest and the exact baseline. It uses
a single APT transaction with no package sources, downloads, upgrades
or removals. The simulation must match the authenticated closure before
installation. The role validates package metadata and stages byte-verified
archives under canonical APT cache filenames, including version epochs.
The virtual qemu-kvm package must be supplied by an authenticated
qemu-system-x86 provider when there is no standalone package. The final package database must match the exact expected
set. An already accepted package set is unchanged; unexpected or
partially installed states fail rather than retrying blindly. No
repository or firewall configuration is modified by the role itself.
Package maintainer scripts may start services. Keep the outer lab
isolated; the role does not grant agent credentials, provision an inner
VM, or establish lifecycle security acceptance. Check mode does not
install or transfer packages. The temporary package staging directory
is removed on completion or failure.

Use `cookscodeinc.utils.libvirt_guest` separately for reviewed guest
provisioning. Hardware virtualization and guest OS support are checked
during guest preflight. The package role does not modify firewall policy,
grant agent access to Libvirt or configure existing guests.

## Removal

`libvirt_state: absent` and `teardown` uninstall Libvirt
(`libvirt_pkg_names`: Libvirt and the tools that make a guest). They
leave the dependencies (`libvirt_dep_pkg_names`: QEMU, which quickemu and
other software run on, and the general tools) and libguestfs-tools
installed, because other software uses them. Both stop
before anything changes while Libvirt has guests defined, running or not, and
name them: remove them first, this role does not remove guests it did not
make. `teardown` also removes the logs and the cache of Libvirt. Networks and
settings under `/etc/libvirt` and disks under `/var/lib/libvirt` stay, and so
do the diagnostic packages of the offline installation.

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.


### Automated controller preparation

Set `libvirt_offline_auto_prepare: true`, `libvirt_offline_workspace` to an
existing mode 0700 controller directory, and supply the local baseline
file and its independently verified SHA-256. The role includes its
controller-side APT staging tool. The normal controller user needs
Python 3.11, APT, dpkg tools, gpgv, the Ubuntu archive keyring and
access to official Ubuntu repositories. No host packages are installed
by the staging tool. It verifies signed indexes, rejects any proposed
upgrade/removal, checks every downloaded archive against authenticated
metadata and produces the manifest for the existing isolated installer.
The baseline must describe the verified Ubuntu 22.04 amd64 image;
the guest must still match it or the exact resulting package set.
The generated bundle is retained in the configured private workspace.
For repeat runs use the retained manifest/bundle with automatic
preparation disabled. If repository versions cannot satisfy the exact
baseline without upgrades, the role stops rather than changing policy.


Set `libvirt_image_inspection: true` on the connected trusted image
preparation controller to install the optional libguestfs-tools package
through the shared package manager. This option is rejected in offline
mode and never expands the isolated guest's package bundle. The Utils
cloud image role can then export a read-only signed Jammy image baseline
for authenticated offline package preparation.
