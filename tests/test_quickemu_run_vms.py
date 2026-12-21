# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for the optional virtual machines run by roles/quickemu (quickemu_vms): interface, quickget naming, the systemd service,
and that removal reaches every VM."""

from pathlib import Path
from typing import Any

import jinja2
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/quickemu"
VM = {
    "name": "example-vm",
    "os": "windows",
    "release": "11",
    "cpus": 4,
    "ram": "8G",
    "disk": "80G",
}


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def tasks_of(relative: str) -> list[dict]:
    found: list[dict] = []

    def walk(items: list[dict]) -> None:
        for task in items or []:
            found.append(task)
            for key in ("block", "rescue", "always"):
                walk(task.get(key, []))

    walk(load(relative))
    return found


def guest(vm: dict) -> str:
    """quickget's name for a guest, computed the way tasks/configure/vm.yml does."""
    fact = next(
        t for t in tasks_of("tasks/configure/vm.yml") if "ansible.builtin.set_fact" in t
    )
    expression = fact["ansible.builtin.set_fact"]["quickemu_vm_guest"].strip()
    env = jinja2.Environment()
    env.filters["select"] = lambda items: [i for i in items if i]
    return env.from_string(expression).render(quickemu_vm=vm).strip()


def render(template_name: str, vm: dict) -> str:
    env = jinja2.Environment(
        undefined=jinja2.StrictUndefined, keep_trailing_newline=True
    )
    template = env.from_string(
        (ROLE / "templates" / template_name).read_text(encoding="utf-8")
    )
    return template.render(
        ansible_managed="managed",
        quickemu_vm=vm,
        quickemu_vm_guest=guest(vm),
        quickemu_vm_path=f"/var/lib/quickemu/{vm['name']}",
        quickemu_vm_user="quickemu",
        quickemu_vm_bridge=vm.get("bridge", ""),
        quickemu_vm_bridge_unit=f"quickemu-bridge-{vm.get('bridge', '')}.service",
    )


def service(vm: dict) -> str:
    return render("quickemu-vm.service.j2", vm)


def test_defaults_and_specification_agree() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    for name in (
        "quickemu_vms",
        "quickemu_vm_dir",
        "quickemu_vm_user",
        "quickemu_vm_download_timeout",
    ):
        assert name in defaults and name in options
        assert options[name].get("default") == defaults[name]
    assert defaults["quickemu_vms"] == []
    vm_options = options["quickemu_vms"]["options"]
    assert {k for k, v in vm_options.items() if v.get("required")} == {
        "name",
        "os",
        "release",
    }
    assert vm_options["state"]["choices"] == ["present", "absent", "teardown"]


@pytest.mark.parametrize(
    ("vm", "expected"),
    [
        ({"os": "windows", "release": "11"}, "windows-11"),
        ({"os": "windows", "release": 11}, "windows-11"),
        ({"os": "ubuntu", "release": "24.04", "edition": ""}, "ubuntu-24.04"),
        ({"os": "fedora", "release": "41", "edition": "KDE"}, "fedora-41-KDE"),
    ],
)
def test_guest_name_follows_quickget(vm: dict, expected: str) -> None:
    assert guest(vm) == expected


def test_quickget_runs_once_and_is_checked() -> None:
    tasks = tasks_of("tasks/configure/vm.yml")
    download = next(t for t in tasks if "ansible.builtin.command" in t)
    assert download["ansible.builtin.command"]["creates"].endswith(
        "/{{ quickemu_vm_guest }}.conf"
    )
    assert download["async"] == "{{ quickemu_vm_download_timeout }}"
    assert any(
        "ansible.builtin.assert" in t for t in tasks
    ), "a failed download must stop the run"


def test_service_runs_quickemu_as_its_account_with_a_clean_stop() -> None:
    text = service(VM)
    lines = dict(
        line.split("=", 1)
        for line in text.splitlines()
        if "=" in line and not line.startswith("#")
    )
    assert lines["Type"] == "forking"
    assert lines["User"] == "quickemu"
    assert lines["WorkingDirectory"] == "/var/lib/quickemu/example-vm"
    assert (
        lines["PIDFile"] == "/var/lib/quickemu/example-vm/windows-11/windows-11.pid"
    )
    assert (
        lines["ExecStart"]
        == "/usr/bin/quickemu --vm windows-11.conf --display none --access local"
    )
    assert "--monitor-cmd system_powerdown" in lines["ExecStop"]
    assert lines["WantedBy"] == "multi-user.target"


def test_service_takes_remote_access_and_a_fixed_port() -> None:
    text = service({**VM, "access": "remote", "spice_port": 5931})
    assert "--access remote --spice-port 5931\n" in text


def test_removal_reaches_every_vm() -> None:
    for state, wanted in (("uninstall", "absent"), ("teardown", "teardown")):
        first = load(f"tasks/state/{state}.yml")[0]
        assert first["ansible.builtin.include_tasks"] == "configure/vm.yml"
        assert f"'state': '{wanted}'" in first["loop"]
    teardown = load("tasks/state/teardown.yml")
    assert any(
        t.get("ansible.builtin.user", {}).get("state") == "absent" for t in teardown
    )


BRIDGED = {
    **VM,
    "bridge": "qbr-windows",
    "bridge_address": "192.168.100.113/28",
    "macaddr": "52:54:00:AB:00:72",
}


def test_bridged_vm_needs_its_bridge_and_only_cap_net_admin() -> None:
    text = service(BRIDGED)
    assert "Requires=quickemu-bridge-qbr-windows.service" in text
    assert "After=quickemu-bridge-qbr-windows.service" in text
    assert "AmbientCapabilities=CAP_NET_ADMIN\n" in text
    assert "CapabilityBoundingSet=CAP_NET_ADMIN\n" in text
    assert "CAP_NET_ADMIN" not in service(VM), "an unbridged VM gets no capability"


def test_bridge_service_creates_the_bridge_with_the_host_address() -> None:
    text = render("quickemu-bridge.service.j2", BRIDGED)
    starts = [
        line.split("=", 1)[1]
        for line in text.splitlines()
        if line.startswith("ExecStart=")
    ]
    assert "ip link add qbr-windows type bridge" in starts[0]
    assert (
        starts[1] == "/usr/sbin/ip address replace 192.168.100.113/28 dev qbr-windows"
    )
    assert starts[2] == "/usr/sbin/ip link set qbr-windows up"
    assert "Before=quickemu-example-vm.service" in text
    assert "ExecStop=/usr/sbin/ip link delete qbr-windows" in text


def test_bridge_and_mac_go_into_the_conf_and_are_checked() -> None:
    tasks = tasks_of("tasks/configure/vm.yml")
    sizes = next(
        t for t in tasks if t.get("name", "").startswith("Set the size and network")
    )
    expression = sizes["vars"]["quickemu_vm_settings"]
    assert "'network': quickemu_vm_bridge" in expression
    assert "'macaddr': quickemu_vm.macaddr | lower" in expression
    check = next(
        t
        for t in tasks
        if "ansible.builtin.assert" in t and "network settings" in t["name"]
    )
    rules = " ".join(check["ansible.builtin.assert"]["that"])
    assert "52:54:00:ab:" in rules and "length <= 15" in rules
    helper = [
        t
        for t in tasks
        if t.get("ansible.builtin.lineinfile", {}).get("path")
        == "/etc/qemu/bridge.conf"
    ]
    assert {
        t["ansible.builtin.lineinfile"].get("state", "present") for t in helper
    } == {"present", "absent"}
