# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verify the package-only hypervisor provisioning contract."""

from pathlib import Path

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/libvirt"


def every_package() -> list[str]:
    names = yaml.safe_load((ROLE / "vars/ubuntu.yml").read_text())
    return names["libvirt_os_pkg_names"] + names["libvirt_os_dep_pkg_names"]


def test_installation_uses_shared_package_manager() -> None:
    tasks = yaml.safe_load((ROLE / "tasks/state/install.yml").read_text())
    assert len(tasks) == 2
    assert tasks[0]["ansible.builtin.include_role"]["name"] == (
        "cookscodeinc.utils.pkg_manager"
    )
    assert tasks[0]["vars"]["pkg_manager_state"] == "present"
    assert tasks[0]["vars"]["pkg_manager_pkgs"] == (
        "{{ libvirt_pkg_names + libvirt_dep_pkg_names\n"
        '   + (["libguestfs-tools"] if libvirt_image_inspection | bool else []) }}'
    )
    assert tasks[0]["when"] == "not libvirt_offline | bool"
    assert tasks[1]["when"] == "libvirt_offline | bool"
    assert tasks[1]["ansible.builtin.include_tasks"] == "install_offline.yml"


def test_ubuntu_packages_include_cloud_image_prerequisites() -> None:
    packages = every_package()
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


def test_removal_leaves_guests_and_what_the_system_needs() -> None:
    """Decided: every role has install, uninstall and teardown, this one too."""
    spec = yaml.safe_load((ROLE / "meta/argument_specs.yml").read_text())
    state = spec["argument_specs"]["main"]["options"]["libvirt_state"]
    assert state["choices"] == ["present", "absent", "teardown"]
    assert state["default"] == "present"
    uninstall = yaml.safe_load((ROLE / "tasks/state/uninstall.yml").read_text())
    packages = [t for t in uninstall if "ansible.builtin.include_role" in t]
    assert [t["ansible.builtin.include_role"]["name"] for t in packages] == [
        "cookscodeinc.utils.pkg_manager"
    ]
    wanted = packages[0]["vars"]
    assert wanted["pkg_manager_state"] == "absent"
    # Not purged: networks are defined under /etc/libvirt.
    assert "pkg_manager_remove_level" not in wanted
    assert wanted["pkg_manager_pkgs"] == "{{ libvirt_pkg_names }}"
    names = yaml.safe_load((ROLE / "vars/ubuntu.yml").read_text())
    # Both lists are read by name outside this collection too. Libvirt is the role's own.
    assert set(names["libvirt_os_pkg_names"]) == {
        "libvirt-daemon-system",
        "libvirt-clients",
        "virtinst",
        "osinfo-db",
        "cloud-image-utils",
    }
    # quickemu and other software run on QEMU: a removal of Libvirt never takes it.
    assert not {"qemu-kvm", "qemu-utils"} & set(names["libvirt_os_pkg_names"])
    assert {
        "qemu-kvm",
        "qemu-utils",
        "gpgv",
        "ubuntu-keyring",
        "iproute2",
        "nftables",
        "openssh-client",
    } <= set(names["libvirt_os_dep_pkg_names"])
    teardown = yaml.safe_load((ROLE / "tasks/state/teardown.yml").read_text())
    assert teardown[0]["ansible.builtin.include_tasks"] == "uninstall.yml"
    assert [t["loop"] for t in teardown[1:]] == [
        ["/var/log/libvirt", "/var/cache/libvirt"]
    ]


def test_uninstall_stops_while_guests_are_defined() -> None:
    """The first two steps: list the guests, then require that there is none. Only then packages."""
    tasks = yaml.safe_load((ROLE / "tasks/state/uninstall.yml").read_text())
    listing, check, *rest = tasks
    assert listing["ansible.builtin.command"] == {
        "argv": [
            "/usr/bin/virsh",
            "--connect",
            "qemu:///system",
            "list",
            "--all",
            "--name",
        ],
        "removes": "/usr/bin/virsh",
    }
    assert listing["changed_when"] is False
    assert listing["check_mode"] is False
    assert "failed_when" not in listing and "ignore_errors" not in listing
    assert check["ansible.builtin.assert"]["that"] == [
        "libvirt_guests.stdout_lines | select | list | length == 0"
    ]
    assert check["when"] == "libvirt_guests.start is not none"
    assert (
        "{{ libvirt_guests.stdout_lines" in check["ansible.builtin.assert"]["fail_msg"]
    )
    assert ["ansible.builtin.include_role" in t for t in rest] == [True]


def test_optional_image_inspection_does_not_expand_offline_packages() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["libvirt_image_inspection"] is False
    packages = every_package()
    assert "libguestfs-tools" not in packages
    tasks = yaml.safe_load((ROLE / "tasks/preflight/02_platform.yml").read_text())
    assert (
        "not (libvirt_image_inspection | bool and libvirt_offline | bool)"
        in tasks[0]["ansible.builtin.assert"]["that"]
    )
