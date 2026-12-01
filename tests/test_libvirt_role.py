# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verify the package-only hypervisor provisioning contract."""

from pathlib import Path

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/libvirt"


def test_installation_uses_shared_package_manager() -> None:
    tasks = yaml.safe_load((ROLE / "tasks/state/install.yml").read_text())
    assert len(tasks) == 2
    assert tasks[0]["ansible.builtin.include_role"]["name"] == (
        "cookscodeinc.utils.pkg_manager"
    )
    assert tasks[0]["vars"]["pkg_manager_state"] == "present"
    assert tasks[0]["vars"]["pkg_manager_pkgs"] == (
        '{{ libvirt_pkg_names + (["libguestfs-tools"] if libvirt_image_inspection | bool else []) }}'
    )
    assert tasks[0]["when"] == "not libvirt_offline | bool"
    assert tasks[1]["when"] == "libvirt_offline | bool"
    assert tasks[1]["ansible.builtin.include_tasks"] == "install_offline.yml"


def test_ubuntu_packages_include_cloud_image_prerequisites() -> None:
    packages = yaml.safe_load((ROLE / "vars/ubuntu.yml").read_text())[
        "libvirt_os_pkg_names"
    ]
    assert len(packages) == len(set(packages))
    assert {
        "qemu-kvm",
        "qemu-utils",
        "libvirt-daemon-system",
        "libvirt-clients",
        "libxml2-utils",
        "virtinst",
        "osinfo-db",
        "cloud-image-utils",
        "xorriso",
        "ubuntu-keyring",
        "gpgv",
        "iproute2",
        "nftables",
        "openssh-client",
    } <= set(packages)


def test_shared_hypervisor_removal_is_not_implicit() -> None:
    spec = yaml.safe_load((ROLE / "meta/argument_specs.yml").read_text())
    assert spec["argument_specs"]["main"]["options"]["libvirt_state"]["choices"] == [
        "present"
    ]
    assert not (ROLE / "tasks/state/teardown.yml").exists()
    assert not (ROLE / "tasks/state/uninstall.yml").exists()


def test_optional_image_inspection_does_not_expand_offline_packages() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["libvirt_image_inspection"] is False
    packages = yaml.safe_load((ROLE / "vars/ubuntu.yml").read_text())[
        "libvirt_os_pkg_names"
    ]
    assert "libguestfs-tools" not in packages
    tasks = yaml.safe_load((ROLE / "tasks/configure/00_validate.yml").read_text())
    assert (
        "not (libvirt_image_inspection | bool and libvirt_offline | bool)"
        in tasks[0]["ansible.builtin.assert"]["that"]
    )
