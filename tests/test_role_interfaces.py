# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Protect the reconciled role interfaces from missing defaults and specifications."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = (
    "ansible",
    "apparmor",
    "awx",
    "bash",
    "business_base",
    "cad_base",
    "claude_desktop",
    "cloudflared",
    "code",
    "common_base",
    "containerd",
    "cups",
    "desktop_base",
    "dev_base",
    "dhcpd",
    "dovecot",
    "freecad",
    "grafana",
    "handbrake",
    "i3",
    "k3s",
    "kicad",
    "kmod",
    "libvirt",
    "lightdm",
    "lutris",
    "mdadm",
    "media_base",
    "mixxx",
    "mkchromecast",
    "mutt",
    "nano",
    "nginx",
    "nvidia",
    "openvpn",
    "plex",
    "podman",
    "postgres",
    "postfix",
    "prometheus",
    "pulseaudio",
    "pxelinux",
    "quickemu",
    "rbenv",
    "rdiff_backup",
    "rollo",
    "ros2",
    "ruby",
    "rust",
    "rustup",
    "selinux",
    "server_base",
    "systemd_vconsole_setup",
    "tftpd_hpa",
    "thunderbird",
    "ultimaker_cura",
    "uxplay",
    "vagrant",
    "vault",
    "vsftpd",
    "wireguard_portal",
    "wireguard_ui",
    "xfce",
)
TYPES = {
    str: "str",
    bool: "bool",
    int: "int",
    float: "float",
    list: "list",
    dict: "dict",
}


@pytest.mark.parametrize("role_name", ROLES)
def test_role_interface(role_name: str) -> None:
    """Check that every reconciled default is described and has a compatible type."""
    role = ROOT / "roles" / role_name
    defaults = yaml.safe_load((role / "defaults/main.yml").read_text(encoding="utf-8"))
    spec = yaml.safe_load(
        (role / "meta/argument_specs.yml").read_text(encoding="utf-8")
    )
    options = spec["argument_specs"]["main"]["options"]
    readme = (role / "README.md").read_text(encoding="utf-8")
    assert defaults
    assert set(defaults) <= set(options)
    for name, value in defaults.items():
        assert f"`{name}`" in readme
        option = options[name]
        assert option["description"]
        if isinstance(value, str) and "{{" in value:
            continue
        expected = TYPES[type(value)]
        assert option["type"] == expected or (
            expected == "str" and option["type"] == "path"
        )
        if "default" in option:
            assert option["default"] == value


def test_collection_has_runnable_interfaces() -> None:
    """Require every role in this collection to have a populated public interface."""
    for role in (ROOT / "roles").iterdir():
        if not (role / "tasks").is_dir():
            continue
        tasks = yaml.safe_load((role / "tasks/main.yml").read_text(encoding="utf-8"))
        defaults = yaml.safe_load(
            (role / "defaults/main.yml").read_text(encoding="utf-8")
        )
        spec = yaml.safe_load(
            (role / "meta/argument_specs.yml").read_text(encoding="utf-8")
        )
        assert isinstance(tasks, list) and tasks, role.name
        assert isinstance(defaults, dict) and defaults, role.name
        assert isinstance(spec, dict) and spec, role.name
