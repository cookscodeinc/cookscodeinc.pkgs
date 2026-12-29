# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The proxy settings of containerd and kubernetes, and the starts the containerd role accepts."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLES = Path(__file__).resolve().parents[1] / "roles"
PROXY = "http://proxy.example.invalid:3128"


def load(path: str) -> Any:
    return yaml.safe_load((ROLES / path).read_text(encoding="utf-8"))


def run(top: Path, role: str, tasks: list[dict[str, Any]], **values: Any) -> str:
    """Run tasks with the role's own defaults and vars on this machine, without any right of root."""
    playbook = shutil.which(
        "ansible-playbook",
        path=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
    )
    assert playbook, "ansible-playbook is not on PATH (install the project venv)"
    shutil.copytree(
        ROLES / "containerd/templates", top / "templates", dirs_exist_ok=True
    )
    variables = {
        **load(f"{role}/defaults/main.yml"),
        **load(f"{role}/vars/main.yml"),
        **values,
    }
    play = [
        {"hosts": "localhost", "gather_facts": False, "vars": variables, "tasks": tasks}
    ]
    (top / "play.yml").write_text(yaml.safe_dump(play, width=4000), encoding="utf-8")
    result = subprocess.run(
        [playbook, "-i", "localhost,", "-c", "local", str(top / "play.yml")],
        env={
            **os.environ,
            "ANSIBLE_LOCAL_TEMP": str(top / "t"),
            "ANSIBLE_REMOTE_TEMP": str(top / "r"),
            "ANSIBLE_PYTHON_INTERPRETER": sys.executable,
            "ANSIBLE_NOCOLOR": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def shown(output: str) -> Any:
    return json.loads(
        output.split("ok: [localhost] => ", 1)[1].split("\n}\n", maxsplit=1)[0] + "\n}"
    )["msg"]


@pytest.mark.parametrize("role", ["containerd", "kubernetes"])
def test_no_proxy_setting_adds_nothing(tmp_path: Path, role: str) -> None:
    output = run(
        tmp_path,
        role,
        [{"ansible.builtin.debug": {"msg": "{{ " + role + "_proxy_environment }}"}}],
    )
    assert shown(output) == {}


def test_the_cluster_is_always_reached_directly(tmp_path: Path) -> None:
    output = run(
        tmp_path,
        "kubernetes",
        [{"ansible.builtin.debug": {"msg": "{{ kubernetes_proxy_environment }}"}}],
        ansible_facts={"default_ipv4": {"address": "192.0.2.10"}},
        kubernetes_https_proxy=PROXY,
        kubernetes_no_proxy=".example.invalid",
        kubernetes_control_plane_endpoint="api.example.invalid:6443",
    )
    found = shown(output)
    assert (
        found["https_proxy"] == found["HTTPS_PROXY"] == PROXY
        and "http_proxy" not in found
    )
    direct = found["no_proxy"].split(",")
    for wanted in (
        ".example.invalid",
        "127.0.0.1",
        "10.96.0.0/12",
        "192.0.2.10",
        "api.example.invalid",
    ):
        assert wanted in direct


def node_tasks() -> list[dict[str, Any]]:
    install = load("containerd/tasks/state/install.yml")
    names = ("Determine what this node is", "Select the nodes this run installs")
    chosen = [task for task in install if task["name"].startswith(names)]
    assert len(chosen) == 2
    return [
        *chosen,
        {
            "ansible.builtin.debug": {
                "msg": "{{ {'fresh': containerd_fresh_node | bool} }}"
            }
        },
    ]


@pytest.mark.parametrize(
    ("packaged", "config", "data", "approved", "fresh"),
    [
        (False, None, False, True, True),  # empty node
        (False, "1", True, True, True),  # after the role's own absent
        (False, "2", True, True, True),
        (False, "2", True, False, False),
        (False, "other", True, True, False),  # somebody else's configuration
        (True, None, False, True, True),  # stopped between package and configuration
        (True, None, True, True, False),  # has run
        (True, "2", True, True, False),  # a managed node: nothing is written again
    ],
)
def test_which_starts_are_configured(  # noqa: PLR0913, PLR0917
    tmp_path: Path,
    packaged: bool,
    config: str | None,
    data: bool,
    approved: bool,
    fresh: bool,
) -> None:
    stat: dict[str, Any] = {"exists": config is not None}
    if config in ("1", "2"):
        # What the role itself would have written, through the template module.
        written = tmp_path / "config.toml"
        run(
            tmp_path,
            "containerd",
            [
                {
                    "ansible.builtin.template": {
                        "src": "config.toml.j2",
                        "dest": str(written),
                    }
                }
            ],
            containerd_config_major=config,
        )
        stat["checksum"] = hashlib.sha256(written.read_bytes()).hexdigest()
    elif config:
        stat["checksum"] = "0" * 64
    output = run(
        tmp_path,
        "containerd",
        node_tasks(),
        ansible_facts={
            "packages": {"containerd": [{}]} if packaged else {},
            "services": {},
        },
        containerd_original_directory={"stat": {"exists": config is not None}},
        containerd_original_config={"stat": stat},
        containerd_original_data={"stat": {"exists": data}},
        containerd_manage_kubernetes_config=True,
        containerd_fresh_install_approved=approved,
    )
    assert shown(output) == {"fresh": fresh}


def as_this_user(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for task in tasks:
        task.pop("become", None)
        for module in task.values():
            if isinstance(module, dict):
                module.pop("owner", None), module.pop("group", None)
        as_this_user(task.get("block", []))
    return tasks


def proxy_tasks() -> list[dict[str, Any]]:
    """The proxy tasks without the look at the services."""
    return as_this_user(load("containerd/tasks/configure/proxy.yml")[1:])


# Stands in for systemd_service and writes down what was asked.
SYSTEMD = """
from ansible.module_utils.basic import AnsibleModule

module = AnsibleModule({"daemon_reload": {"type": "bool"}, "name": {}, "state": {}, "log": {}})
with open(module.params["log"], "a") as log:
    log.write((module.params["state"] or "reload") + "\\n")
module.exit_json(changed=True)
"""


def with_stand_in_systemd(top: Path, tasks: list[dict[str, Any]]) -> Path:
    (top / "library").mkdir(exist_ok=True)
    (top / "library/stand_in_systemd.py").write_text(SYSTEMD, encoding="utf-8")
    log = top / "systemd.log"

    def replace(items: list[dict[str, Any]]) -> None:
        for task in items:
            if "ansible.builtin.systemd_service" in task:
                arguments = task.pop("ansible.builtin.systemd_service")
                task["stand_in_systemd"] = {**arguments, "log": str(log)}
            replace(task.get("block", []))

    replace(tasks)
    return log


def test_a_run_stopped_before_the_restart_is_finished_by_the_next(
    tmp_path: Path,
) -> None:
    drop_in = tmp_path / "containerd.service.d/cookscodeinc-proxy.conf"
    marker = Path(f"{drop_in}.restart-pending")
    values: dict[str, Any] = {
        "containerd_file": {"proxy": str(drop_in)},
        "containerd_https_proxy": PROXY,
        "ansible_facts": {"services": {"containerd.service": {"state": "running"}}},
    }
    run(tmp_path, "containerd", proxy_tasks()[:-1], **values)
    assert drop_in.exists() and marker.exists()
    tasks = proxy_tasks()
    log = with_stand_in_systemd(tmp_path, tasks)
    run(tmp_path, "containerd", tasks, **values)
    assert log.read_text().split() == ["reload", "restarted"]
    assert not marker.exists()
    assert "changed=0" in run(tmp_path, "containerd", tasks, **values)
    assert log.read_text().split() == ["reload", "restarted"]


def test_removing_the_runtime_takes_the_proxy_away(tmp_path: Path) -> None:
    drop_in = tmp_path / "cookscodeinc-proxy.conf"
    drop_in.write_text("[Service]\n", encoding="utf-8")
    Path(f"{drop_in}.restart-pending").touch()
    tasks = as_this_user(load("containerd/tasks/state/uninstall.yml")[-2:])
    log = with_stand_in_systemd(tmp_path, tasks)
    run(tmp_path, "containerd", tasks, containerd_file={"proxy": str(drop_in)})
    assert not drop_in.exists() and not Path(f"{drop_in}.restart-pending").exists()
    assert log.read_text().split() == ["reload"]
    teardown = load("containerd/tasks/state/teardown.yml")
    assert teardown[0]["ansible.builtin.include_tasks"] == "uninstall.yml"


def test_the_daemon_gets_the_proxy_and_loses_it_again(tmp_path: Path) -> None:
    tasks = proxy_tasks()[:-1]  # everything but the reload and restart
    drop_in = tmp_path / "containerd.service.d/cookscodeinc-proxy.conf"
    files = {"proxy": str(drop_in)}
    run(
        tmp_path,
        "containerd",
        tasks,
        containerd_file=files,
        containerd_https_proxy=PROXY + "/a%40b",
    )
    text = drop_in.read_text(encoding="utf-8")
    assert (
        f'Environment="HTTPS_PROXY={PROXY}/a%%40b"' in text
        and "HTTP_PROXY=" not in text
    )
    assert "changed=0" in run(
        tmp_path,
        "containerd",
        tasks,
        containerd_file=files,
        containerd_https_proxy=PROXY + "/a%40b",
    )
    run(tmp_path, "containerd", tasks, containerd_file=files)
    assert not drop_in.exists()


@pytest.mark.parametrize(
    ("role", "tasks_file"),
    [("containerd", "tasks/main.yml"), ("kubernetes", "tasks/state/install.yml")],
)
def test_a_password_in_a_proxy_address_is_refused_unshown(
    tmp_path: Path, role: str, tasks_file: str
) -> None:
    """Ansible prints a task's environment at -vvv even with no_log, so such an address must not get that far."""
    # Only the reading of the facts, which gets no environment, may stand before the check.
    tasks = [
        task
        for task in load(f"{role}/{tasks_file}")
        if "ansible.builtin.setup" not in task
    ]
    checks = tasks[0]["ansible.builtin.assert"]["that"]
    wanted = [
        check
        for check in checks
        if "_proxy is match" in check and "no_proxy" not in check
    ]
    assert len(wanted) == 2
    task = {
        "ansible.builtin.assert": {"that": wanted},
        "ignore_errors": True,
        "register": "answer",
    }
    said = {"ansible.builtin.debug": {"msg": "{{ answer is failed }}"}}
    secret = "http://user:not-to-be-shown@proxy.example.invalid:3128"
    output = run(tmp_path, role, [task, said], **{f"{role}_https_proxy": secret})
    assert shown(output) is True and "not-to-be-shown" not in output
    plain = run(tmp_path, role, [task, said], **{f"{role}_https_proxy": PROXY})
    assert '"msg": false' in plain


@pytest.mark.parametrize(
    ("known", "address", "written"),
    [
        (["nameserver 127.0.0.53"], "192.0.2.2", True),  # only the machine's own cache
        ([], "192.0.2.2", True),
        (["nameserver 127.0.0.53", "nameserver 192.0.2.53"], "192.0.2.2", False),
        (None, "", False),  # no proxy: nobody looked
    ],
)
def test_what_kubeadm_is_told_in_a_closed_network(
    tmp_path: Path, known: list[str] | None, address: str, written: bool
) -> None:
    """The node's address where it was given, and a file with a name server where the machine knows none."""
    found = tmp_path / "kubeadm.yaml"
    looked = {"skipped": True} if known is None else {"stdout_lines": known}
    template = str(ROLES / "kubernetes/templates/kubeadm-init-config.yaml.j2")
    run(
        tmp_path,
        "kubernetes",
        [{"ansible.builtin.template": {"src": template, "dest": str(found)}}],
        ansible_facts={"hostname": "one"},
        kubernetes_name_servers=looked,
        kubernetes_api_advertise_address=address,
    )
    first, _, kubelet = list(yaml.safe_load_all(found.read_text(encoding="utf-8")))
    arguments = first["nodeRegistration"].get("kubeletExtraArgs", [])
    assert arguments == ([{"name": "node-ip", "value": address}] if address else [])
    file = "/etc/kubernetes/resolv.conf" if written else None
    assert kubelet.get("resolvConf") == file


def test_every_call_to_the_cluster_gets_the_way_past_the_proxy() -> None:
    includes = [
        task["ansible.builtin.include_tasks"]
        for task in load("kubernetes/tasks/state/install.yml")
        if "cluster/main.yml" in str(task)
    ]
    environment = {"environment": "{{ kubernetes_proxy_environment }}"}
    assert includes == [{"file": "cluster/main.yml", "apply": environment}]
