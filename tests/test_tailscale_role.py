# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""tailscale: joins a control server only when needed, never puts the key on a command line, re-runs change nothing."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "tailscale"


def load(name: str) -> Any:
    return yaml.safe_load((ROLE / name).read_text("utf-8"))


def flatten(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for task in tasks:
        out.append(task)
        out.extend(flatten(task.get("block", [])))
        out.extend(flatten(task.get("always", [])))
    return out


def configure() -> list[dict[str, Any]]:
    return flatten(load("tasks/configure/main.yml"))


def test_join_only_when_not_on_the_tailnet_and_a_key_is_given() -> None:
    join = next(t for t in configure() if t["name"] == "Join the tailnet")
    assert "not (tailscale_joined | bool)" in join["when"]
    assert "tailscale_auth_key | default('', true) | length > 0" in join["when"]


def test_key_goes_through_a_root_only_file_that_is_always_removed() -> None:
    tasks = configure()
    write = next(t for t in tasks if t["name"] == "Write the join key to it")
    assert write["ansible.builtin.copy"]["mode"] == "0600"
    assert write["ansible.builtin.copy"]["owner"] == "root"
    assert write["no_log"] is True
    up = next(t for t in tasks if t["name"].startswith("Authenticate"))
    argv = up["vars"]["__tailscale_up_argv"]
    assert "'--auth-key=file:' ~ __tailscale_key_file.path" in argv
    assert "tailscale_auth_key" not in argv
    join = next(t for t in tasks if t["name"] == "Join the tailnet")
    assert join["always"][0]["ansible.builtin.file"]["state"] == "absent"


def test_login_server_is_passed_when_set() -> None:
    up = next(t for t in configure() if t["name"].startswith("Authenticate"))
    assert (
        "'--login-server=' ~ tailscale_login_server"
        in up["vars"]["__tailscale_up_argv"]
    )
    assert load("defaults/main.yml")["tailscale_login_server"] == ""


def test_joined_machines_get_settings_only_when_they_differ() -> None:
    change = next(
        t for t in configure() if t["name"].startswith("Apply changed settings")
    )
    assert change["when"] == [
        "tailscale_joined | bool",
        "__tailscale_settings_differ | bool",
    ]
    assert "'set'" in change["ansible.builtin.command"]["argv"]


def evaluate(name: str, **values: Any) -> Any:
    """The role variable `name` as Ansible renders it, with the role's defaults, vars and the given values."""
    with tempfile.TemporaryDirectory() as tmp:
        play = Path(tmp) / "play.yml"
        extra = Path(tmp) / "extra.json"
        extra.write_text(json.dumps(values), "utf-8")
        play.write_text(
            yaml.safe_dump(
                [
                    {
                        "hosts": "localhost",
                        "gather_facts": False,
                        "vars_files": [
                            str(ROLE / "defaults/main.yml"),
                            str(ROLE / "vars/main.yml"),
                        ],
                        "tasks": [
                            {"ansible.builtin.debug": {"msg": "{{ " + name + " }}"}}
                        ],
                    }
                ]
            ),
            "utf-8",
        )
        run = subprocess.run(
            [
                shutil.which("ansible-playbook") or "ansible-playbook",
                "-i",
                "localhost,",
                "-c",
                "local",
                str(play),
                "-e",
                "@" + str(extra),
            ],
            capture_output=True,
            text=True,
            check=True,
            env={
                **os.environ,
                "ANSIBLE_STDOUT_CALLBACK": "json",
                "ANSIBLE_LOAD_CALLBACK_PLUGINS": "1",
            },
        )
    result = json.loads(run.stdout)
    return result["plays"][0]["tasks"][0]["hosts"]["localhost"]["msg"]


PREFS = {
    "CorpDNS": False,
    "RouteAll": True,
    "RunSSH": False,
    "AdvertiseRoutes": ["::/0", "0.0.0.0/0"],
}


def test_settings_match_a_freshly_configured_exit_node() -> None:
    differ = evaluate(
        "__tailscale_settings_differ",
        tailscale_prefs=PREFS,
        tailscale_accept_routes=True,
        tailscale_advertise_exit_node=True,
    )
    assert differ in (False, "False")


def test_a_changed_setting_is_noticed() -> None:
    differ = evaluate(
        "__tailscale_settings_differ",
        tailscale_prefs=PREFS,
        tailscale_accept_routes=True,
        tailscale_advertise_exit_node=False,
    )
    assert differ in (True, "True")


def test_settings_flags() -> None:
    argv = evaluate(
        "__tailscale_settings_argv",
        tailscale_advertise_routes=["192.0.2.0/24"],
        tailscale_hostname="build-1",
    )
    assert argv == [
        "--accept-dns=false",
        "--accept-routes=false",
        "--advertise-exit-node=false",
        "--ssh=false",
        "--advertise-routes=192.0.2.0/24",
        "--hostname=build-1",
    ]


def test_status_compares_the_control_server_without_trailing_slash() -> None:
    status = load("tasks/status.yml")
    joined = next(t for t in status if t["name"] == "Status: settle tailscale_joined")
    rule = joined["ansible.builtin.set_fact"]["tailscale_joined"]
    assert "tailscale_backend_state == 'Running'" in rule
    assert "regex_replace('/+$', '')" in rule
    for task in status:
        assert "changed_when" in task or "ansible.builtin.set_fact" in task, task[
            "name"
        ]


def test_no_logs_is_a_daemon_flag() -> None:
    template = (ROLE / "templates" / "tailscaled.j2").read_text("utf-8")
    assert "--no-logs-no-support" in template
    assert "--no-logs'" not in yaml.safe_dump(load("vars/main.yml"))


def test_status_entry_point_is_documented() -> None:
    specs = load("meta/argument_specs.yml")["argument_specs"]
    assert "status" in specs
    assert specs["main"]["options"]["tailscale_auth_key"]["no_log"] is True
    assert "tailscale_login_server" in specs["main"]["options"]


def test_a_machine_set_to_another_control_server_is_moved() -> None:
    """manual run 2026-12-11: a host was set to another control server."""
    up = next(t for t in configure() if t["name"].startswith("Authenticate"))
    assert "'--force-reauth'" in up["vars"]["__tailscale_up_argv"]
    login = "https://headscale.example.com"
    elsewhere = evaluate(
        "__tailscale_signed_in_elsewhere",
        tailscale_login_server=login,
        tailscale_prefs={"ControlURL": "https://controlplane.tailscale.com"},
    )
    assert elsewhere in (True, "True")
    same = evaluate(
        "__tailscale_signed_in_elsewhere",
        tailscale_login_server=login,
        tailscale_prefs={"ControlURL": login + "/"},
    )
    assert same in (False, "False")
    fresh = evaluate(
        "__tailscale_signed_in_elsewhere",
        tailscale_login_server=login,
        tailscale_prefs={},
    )
    assert fresh in (False, "False")


def test_up_gives_up_instead_of_hanging() -> None:
    """manual run 2026-12-11: tailscale up waited forever when Headscale could not be reached."""
    up = next(t for t in configure() if t["name"].startswith("Authenticate"))
    assert "'--timeout=' ~ tailscale_up_timeout" in up["vars"]["__tailscale_up_argv"]
    assert load("defaults/main.yml")["tailscale_up_timeout"] == "60s"
