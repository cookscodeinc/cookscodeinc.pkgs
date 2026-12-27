# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The storage class the role kubernetes can add on one machine. kubectl is a stand-in; no cluster is asked."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"
KUBECTL = """#!/usr/bin/env python3
import os, sys
here = os.environ["STAND_IN"]
with open(here + "/calls", "a") as file:
    file.write(" ".join(sys.argv[1:]) + "\\n")
if "get" in sys.argv:
    print(open(here + "/classes").read())
if "apply" in sys.argv:
    print("deployment.apps/local-path-provisioner unchanged")
"""
DEFAULT = {"storageclass.kubernetes.io/is-default-class": "true"}


def load(relative: str) -> dict:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def storage(name: str, provisioner: str, default: bool) -> dict:
    return {
        "metadata": {"name": name, "annotations": DEFAULT if default else {}},
        "provisioner": provisioner,
    }


def run(
    tmp_path: Path, classes: list[dict], settings: dict
) -> subprocess.CompletedProcess[str]:
    (tmp_path / "bin").mkdir(exist_ok=True)
    (tmp_path / "bin/kubectl").write_text(KUBECTL, encoding="utf-8")
    (tmp_path / "bin/kubectl").chmod(0o755)
    (tmp_path / "classes").write_text(json.dumps({"items": classes}), encoding="utf-8")
    user, group = os.getuid(), os.getgid()
    # The real tasks; only root's name is replaced, because the test is not root.
    tasks = (ROLE / "tasks/plugins/local-path.yml").read_text(encoding="utf-8")
    tasks = tasks.replace("{{ role_path }}", str(ROLE)).replace(
        "src: plugins/", f"src: {ROLE}/templates/plugins/"
    )
    tasks = tasks.replace("owner: root", f"owner: '{user}'").replace(
        "group: root", f"group: '{group}'"
    )
    (tmp_path / "tasks.yml").write_text(tasks, encoding="utf-8")
    play = {
        "hosts": "localhost",
        "connection": "local",
        "gather_facts": False,
        "vars_files": [str(ROLE / "defaults/main.yml"), str(ROLE / "vars/main.yml")],
        "tasks": [{"ansible.builtin.include_tasks": "tasks.yml"}],
    }
    (tmp_path / "play.yml").write_text(yaml.safe_dump([play]), encoding="utf-8")
    extra = {
        "ansible_become": False,
        "ansible_python_interpreter": sys.executable,
        "kubernetes_directory": {"config": str(tmp_path)},
        "kubernetes_local_path_folder": str(tmp_path / "volumes"),
    }
    env = os.environ | {
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "STAND_IN": str(tmp_path),
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "t"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "t"),
        "ANSIBLE_NOCOLOR": "1",
    }
    command = [str(Path(sys.executable).with_name("ansible-playbook"))]
    command += ["-i", "localhost,", "play.yml", "-e", json.dumps(extra | settings)]
    return subprocess.run(
        command, cwd=tmp_path, env=env, capture_output=True, text=True, check=False
    )


def test_it_is_off_and_every_setting_is_described() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    readme = (ROLE / "README.md").read_text(encoding="utf-8")
    assert defaults["kubernetes_storage_provider"] == "none"
    assert options["kubernetes_storage_provider"]["choices"] == ["none", "local-path"]
    names = [
        name
        for name in defaults
        if name.startswith(("kubernetes_storage_", "kubernetes_local_path_"))
    ]
    assert len(names) == 7
    for name in names:
        assert options[name]["default"] == defaults[name]
        assert f"| `{name}` |" in readme
    (step,) = [
        task
        for task in load("tasks/cluster/main.yml")[2]["block"]
        if "storage class" in task["name"]
    ]
    assert step["when"] == "kubernetes_storage_provider != 'none'"


def test_what_the_cluster_is_given_and_a_second_run_changes_nothing(
    tmp_path: Path,
) -> None:
    done = run(tmp_path, [], {})
    assert done.returncode == 0, done.stdout[-3000:]
    assert (tmp_path / "volumes").stat().st_mode & 0o777 == 0o700
    text = (tmp_path / "local-path-storage.yml").read_text(encoding="utf-8")
    parts = {one["kind"]: one for one in yaml.safe_load_all(text)}
    settings = parts["ConfigMap"]["data"]
    paths = json.loads(settings["config.json"])["nodePathMap"][0]["paths"]
    assert paths == [str(tmp_path / "volumes")]
    pod = parts["Deployment"]["spec"]["template"]["spec"]
    helper = yaml.safe_load(settings["helperPod.yaml"])["spec"]
    images = [one["image"] for spec in (pod, helper) for one in spec["containers"]]
    assert len(images) == 2 and all("@sha256:" in image for image in images)
    assert parts["StorageClass"]["metadata"]["annotations"] == DEFAULT
    mine = storage("local-path", "rancher.io/local-path", True)
    again = run(tmp_path, [mine], {})
    assert again.returncode == 0 and "changed=0" in again.stdout, again.stdout[-2000:]


@pytest.mark.parametrize(
    ("there", "settings", "good"),
    [
        ([storage("other", "example.com/disk", True)], {}, False),
        (
            [storage("other", "example.com/disk", True)],
            {"kubernetes_local_path_default_class": False},
            True,
        ),
        ([storage("other", "example.com/disk", False)], {}, True),
        ([storage("local-path", "example.com/disk", False)], {}, False),
    ],
)
def test_another_storage_class_is_respected(
    tmp_path: Path, there: list[dict], settings: dict, good: bool
) -> None:
    done = run(tmp_path, there, settings)
    assert (done.returncode == 0) is good, done.stdout[-3000:]
    applied = "apply" in (tmp_path / "calls").read_text(encoding="utf-8")
    assert applied is good


@pytest.mark.parametrize(
    "settings",
    [
        {"kubernetes_local_path_digest": ""},
        {"kubernetes_local_path_helper_image": "docker.io/library/busybox"},
        {"kubernetes_local_path_folder": "/opt"},
    ],
)
def test_nothing_unpinned_is_applied(tmp_path: Path, settings: dict) -> None:
    done = run(tmp_path, [], settings)
    assert done.returncode != 0 and not (tmp_path / "calls").exists()


@pytest.mark.parametrize("role", ["containerd", "kubernetes"])
def test_the_role_reads_the_facts_when_the_play_did_not(role: str) -> None:
    tasks = yaml.safe_load(
        (ROLE.parent / role / "tasks/main.yml").read_text(encoding="utf-8")
    )
    assert "ansible.builtin.setup" in tasks[0]
    assert tasks[0]["when"] == "ansible_facts['os_family'] is not defined"
