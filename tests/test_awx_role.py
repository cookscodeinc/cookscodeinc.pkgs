# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The roles awx and k3s, run for real as far as that goes without root and without a cluster.

Every test with a machine runs twice: on regular Kubernetes, the default, and on K3s.

kubectl, pg_dump, pg_restore and ssh are small stand-ins that note how they were called. What only a machine can show
(Kubernetes and K3s themselves, the images, the operator, the first sign-in) is not shown here.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
AWX, K3S = ROOT / "roles/awx", ROOT / "roles/k3s"
# A word of Ansible in task files: this text is not a template.
yaml.SafeLoader.add_constructor("!unsafe", yaml.SafeLoader.construct_scalar)
GOOD = {
    "awx_admin_password": "an-admin-password",
    "awx_database_password": "Database0Password",
    "awx_secret_key": "k" * 40,
    "awx_url": "https://awx.example.com",
    "awx_memory_min_mib": 1,
    "awx_disk_min_gib": 0,
    "awx_reach": [],
    "awx_images_folder": "/",
}
KUBECTL = """#!/usr/bin/env python3
import json, os, subprocess, sys
here = os.environ["STAND_IN"]
args = [os.path.basename(sys.argv[0]), *sys.argv[1:]]
with open(here + "/direct", "a") as file:
    file.write(os.environ.get("NO_PROXY", "nothing") + "\\n")
with open(here + "/calls", "a") as file:
    file.write(json.dumps(args) + "\\n")
if "exec" in args:
    code = subprocess.run(["bash", "-c", args[-1]]).returncode
    if "-i" in args and os.path.isfile("/dev/stdin") and os.read(0, 1):
        sys.exit("kubectl would wait here for ever: nobody took the rest of its input")
    sys.exit(code)
with open(here + "/answers.json") as file:
    answers = json.load(file)
for words, answer in answers.items():
    if words in " ".join(args):
        print(answer)
        sys.exit(0)
"""
CLASS = "local-path (default)   rancher.io/local-path   Delete"
KINDS = {
    "kubernetes": (["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf"], "v1.36.7"),
    "k3s": (
        ["k3s", "kubectl", "--kubeconfig=/etc/rancher/k3s/k3s.yaml"],
        "v1.37.4+k3s1",
    ),
}


def nodes(version: str, taints: tuple[str, ...] = ()) -> str:
    """What `get nodes -o json` says of a cluster with one node."""
    node = {
        "metadata": {"name": "one"},
        "spec": {"taints": [{"key": "k", "effect": effect} for effect in taints]},
        "status": {
            "conditions": [{"type": "Ready", "status": "True"}],
            "nodeInfo": {"kubeletVersion": version},
        },
    }
    return json.dumps({"items": [node]})


def kind_of(machine: Path) -> str:
    return (machine / "kind").read_text(encoding="utf-8")


@pytest.fixture(params=list(KINDS))
def machine(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[Path]:
    """A folder with the stand-ins; ANSWERS says what kubectl prints for a call that holds these words."""
    (tmp_path / "bin").mkdir()
    (tmp_path / "kind").write_text(request.param, encoding="utf-8")
    programs = {
        "kubectl": KUBECTL,
        "k3s": KUBECTL,
        "pg_dump": '#!/bin/bash\necho PGDMP\ncat "$STAND_IN/tables"\necho data\n',
        # As the real one: --list stops reading after the list, which stands at the beginning.
        "pg_restore": '#!/bin/bash\necho "pg_restore $*" >> "$STAND_IN/restored"\n'
        'if [ "$1" != --list ]; then [ -e "$STAND_IN/cut" ] || exec cat; echo cut short >&2; exit 1; fi\n'
        'read -r first; read -r list; echo "$list"\n',
        # Holds what it is told, and stops at the first line that is no SQL, or at once when it is told to.
        "psql": '#!/bin/bash\necho "psql $*" >> "$STAND_IN/restored"\n'
        'if [ -e "$STAND_IN/refused" ]; then cat "$STAND_IN/refused" >&2; exit 3; fi\n'
        'cat > "$STAND_IN/told"; ! grep "could not be read" "$STAND_IN/told" >&2 || exit 3\n',
    }
    for name, text in programs.items():
        (tmp_path / "bin" / name).write_text(text, encoding="utf-8")
        (tmp_path / "bin" / name).chmod(0o755)
    (tmp_path / "tables").write_text(
        "1; 0 1 TABLE DATA public main_job ascender\n", encoding="utf-8"
    )
    answers(tmp_path, all_well(tmp_path))
    yield tmp_path
    # Whatever the test did: each call went to this kind of Kubernetes, with its own sign-in.
    file = tmp_path / "calls"
    for line in file.read_text(encoding="utf-8").splitlines() if file.exists() else []:
        start = KINDS[kind_of(tmp_path)][0]
        assert json.loads(line)[: len(start)] == start


def all_well(machine: Path) -> dict[str, str]:
    return {
        "get nodes": nodes(KINDS[kind_of(machine)][1]),
        "get storageclass": CLASS,
        "get ascender/awx": "True 2999-01-01T00:00:00Z",
    }


def answers(machine: Path, said: dict[str, str]) -> None:
    (machine / "answers.json").write_text(json.dumps(said), encoding="utf-8")


def calls(machine: Path) -> list[str]:
    file = machine / "calls"
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    return [" ".join(json.loads(line)) for line in lines]


def environment(machine: Path) -> dict[str, str]:
    path = os.pathsep.join(
        [str(machine / "bin"), str(Path(sys.executable).parent), os.environ["PATH"]]
    )
    return os.environ | {
        "PATH": path,
        "STAND_IN": str(machine),
        "POSTGRESQL_PASSWORD": "p",
        "POSTGRESQL_USER": "u",
        "POSTGRESQL_DATABASE": "d",
        "ANSIBLE_ROLES_PATH": str(ROOT / "roles"),
        "ANSIBLE_LOCAL_TEMP": str(machine / "tmp"),
        "ANSIBLE_REMOTE_TEMP": str(machine / "tmp"),
        "ANSIBLE_NOCOLOR": "1",
    }


def play(machine: Path, tasks: list, settings: dict) -> subprocess.CompletedProcess:
    book = [
        {
            "hosts": "localhost",
            "connection": "local",
            "gather_facts": True,
            "tasks": tasks,
        }
    ]
    (machine / "play.yml").write_text(yaml.safe_dump(book), encoding="utf-8")
    extra = {
        "ansible_become": False,
        "ansible_python_interpreter": sys.executable,
        "awx_kubernetes": kind_of(machine),
    } | settings
    command = [
        str(Path(sys.executable).with_name("ansible-playbook")),
        "-i",
        "localhost,",
        "play.yml",
    ]
    command += ["-e", json.dumps(extra)]
    return subprocess.run(
        command,
        cwd=machine,
        env=environment(machine),
        capture_output=True,
        text=True,
        check=False,
    )


def step(role: str, tasks_from: str) -> dict:
    return {"ansible.builtin.include_role": {"name": role, "tasks_from": tasks_from}}


LOOK = [
    step("awx", f"preflight/{name}.yml")
    for name in ("01_state", "02_settings", "03_look")
]


def write(machine: Path, role: Path, template: str, settings: dict) -> Path:
    """One template of a role, written with its defaults and these settings."""
    found = machine / Path(template).name.removesuffix(".j2")
    files = [str(role / "defaults/main.yml"), str(role / "vars/main.yml")]
    task = {
        "ansible.builtin.template": {
            "src": str(role / "templates" / template),
            "dest": str(found),
            "mode": "0700",
        }
    }
    done = play(
        machine,
        [{"ansible.builtin.include_vars": file} for file in files]
        + [{**task, "vars": settings}],
        settings,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-1000:]
    return found


@pytest.mark.parametrize("role", [AWX, K3S], ids=["awx", "k3s"])
def test_every_setting_is_described_with_its_default(role: Path) -> None:
    defaults = yaml.safe_load((role / "defaults/main.yml").read_text(encoding="utf-8"))
    points = yaml.safe_load(
        (role / "meta/argument_specs.yml").read_text(encoding="utf-8")
    )["argument_specs"]
    readme = (role / "README.md").read_text(encoding="utf-8")
    assert set(points["main"]["options"]) == set(defaults)
    for name, value in defaults.items():
        assert f"| `{name}` |" in readme, name
        for options in (point["options"] for point in points.values()):
            if name in options and "{{" not in str(value):
                assert options[name]["default"] == value, name


def test_regular_kubernetes_is_the_default_and_no_kubernetes_is_pulled_in() -> None:
    defaults = yaml.safe_load((AWX / "defaults/main.yml").read_text(encoding="utf-8"))
    assert defaults["awx_kubernetes"] == "kubernetes"
    for file in (AWX / "tasks").rglob("*.yml"):
        for task in yaml.safe_load(file.read_text(encoding="utf-8")) or []:
            role = task.get("ansible.builtin.include_role", {}).get("name")
            assert role in (None, "cookscodeinc.utils.pkg_manager"), file


def test_nothing_in_the_way(machine: Path) -> None:
    done = play(machine, LOOK, GOOD)
    assert (
        done.returncode == 0 and "Nothing in the way of AWX." in done.stdout
    ), done.stdout[-3000:]
    assert "changed=0" in done.stdout
    assert not [call for call in calls(machine) if " get " not in f" {call} "]


def test_everything_in_the_way_is_named_at_once(machine: Path) -> None:
    answers(machine, {})
    bad = {
        "awx_admin_password": "",
        "awx_database_password": "with space and more",
        "awx_secret_key": "short",
        "awx_operator_commit": "25.7.3",
        "awx_version": "latest",
        "awx_url": "awx.example.com/",
        "awx_node_port": 80,
        "awx_backup_time": "half past two",
        "awx_memory_min_mib": 99999999,
        "awx_disk_min_gib": 99999999,
        "awx_reach": ["http://127.0.0.1:1/"],
    }
    done = play(machine, LOOK, bad)
    assert done.returncode != 0
    assert (
        "11 thing(s) to settle before AWX; nothing was changed:" in done.stdout
    ), done.stdout[-4000:]
    for word in (
        "awx_admin_password is missing",
        "awx_database_password is missing",
        "awx_secret_key is missing",
        "awx_operator_commit",
        "awx_version is not a release",
        "awx_url is not an address",
        "awx_node_port",
        "awx_backup_time",
        "MiB of memory",
        "Kubernetes does not answer",
        f"cookscodeinc.pkgs.{kind_of(machine)}",
        "http://127.0.0.1:1/ does not answer",
    ):
        assert word in done.stdout, word
    assert "with space and more" not in done.stdout


def test_what_each_kind_lacks_is_named_with_the_way_to_it(machine: Path) -> None:
    kind = kind_of(machine)
    other = next(name for name in KINDS if name != kind)
    well = all_well(machine)
    storage = {
        "kubernetes": "kubernetes_storage_provider",
        "k3s": "k3s_config.disable",
    }
    for said, settings, word in (
        (well | {"get storageclass": ""}, {}, storage[kind]),
        (well, {"awx_storage_class": "fast"}, "no storage class fast"),
        (
            well | {"get nodes": nodes(KINDS[kind][1], ("NoSchedule",))},
            {},
            "No node takes work",
        ),
        (
            well | {"get nodes": nodes(KINDS[other][1])},
            {},
            f"awx_kubernetes says {kind}",
        ),
        (well, {"awx_disk_min_gib": 99999999}, "GiB are free in /"),
        (well, {"awx_images_folder": "/not/there"}, "/not/there"),
    ):
        answers(machine, said)
        done = play(machine, LOOK, GOOD | settings)
        assert done.returncode != 0 and "1 thing(s)" in done.stdout, word
        assert word in done.stdout, done.stdout[-2000:]


def test_the_settings_alone_ask_no_machine_and_show_no_value(machine: Path) -> None:
    whole = [{"ansible.builtin.include_role": {"name": "awx"}}]
    bad = {"awx_look_only": True, "awx_state": "absent"}
    done = play(machine, whole, bad | {"awx_database_password": "has a space in it"})
    assert done.returncode != 0 and "4 thing(s) to settle before AWX" in done.stdout
    for word in ("awx_state is absent", "awx_admin_password", "awx_secret_key"):
        assert word in done.stdout
    assert "has a space in it" not in done.stdout
    done = play(machine, whole, GOOD | {"awx_look_only": True})
    assert done.returncode == 0, done.stdout[-2000:]
    assert "The settings of AWX are complete." in done.stdout
    assert calls(machine) == []


def test_a_changed_secret_key_is_refused_and_not_shown(machine: Path) -> None:
    said = all_well(machine) | {"get ascenders": "ascender.ascender.ansible.com/awx"}
    answers(
        machine,
        said | {"awx-secret-key": "b2xkLWtleS1vbGQta2V5LW9sZC1rZXktb2xkLWtleS1vbGQ="},
    )
    done = play(machine, LOOK, GOOD)
    assert (
        done.returncode != 0
        and "awx_secret_key is not the one this AWX was made with" in done.stdout
    )
    assert "1 thing(s)" in done.stdout
    assert "old-key" not in done.stdout and GOOD["awx_secret_key"] not in done.stdout


@pytest.mark.parametrize("confirm", ["", "other"])
def test_a_teardown_has_to_be_confirmed_by_name(machine: Path, confirm: str) -> None:
    settings = GOOD | {"awx_state": "teardown", "awx_teardown_confirm": confirm}
    done = play(machine, [{"ansible.builtin.include_role": {"name": "awx"}}], settings)
    assert done.returncode != 0 and "awx_teardown_confirm=awx" in done.stdout
    assert calls(machine) == []


def test_what_kubernetes_is_given(machine: Path) -> None:
    more = [{"setting": "AUTH_LDAP_START_TLS", "value": True}]
    settings = GOOD | {"awx_extra_settings": more, "awx_storage_class": "fast"}
    text = write(machine, AWX, "ascender.yaml.j2", settings).read_text(encoding="utf-8")
    given = yaml.safe_load(text)
    assert (given["apiVersion"], given["kind"]) == (
        "ascender.ansible.com/v1beta1",
        "Ascender",
    )
    spec = given["spec"]
    assert (spec["image_version"], spec["nodeport_port"], spec["service_type"]) == (
        "25.7.3",
        30080,
        "NodePort",
    )
    assert (
        spec["postgres_storage_class"] == "fast"
        and spec["session_cookie_secure"] == "true"
    )
    # The operator writes "setting = value" into a Python file.
    python = {one["setting"]: one["value"] for one in spec["extra_settings"]}
    assert python["TOWER_URL_BASE"] == "'https://awx.example.com'"
    assert python["CSRF_TRUSTED_ORIGINS"] == ["https://awx.example.com"]
    assert python["AUTH_LDAP_START_TLS"] is True
    assert not [
        value
        for name, value in GOOD.items()
        if name in ("awx_admin_password", "awx_secret_key") and value in text
    ]
    plain = write(machine, AWX, "ascender.yaml.j2", GOOD | {"awx_url": ""}).read_text(
        encoding="utf-8"
    )
    assert (
        yaml.safe_load(plain)["spec"]["extra_settings"] == []
        and "cookie_secure" not in plain
    )
    release = yaml.safe_load(
        write(machine, AWX, "kustomization.yaml.j2", GOOD).read_text(encoding="utf-8")
    )
    assert release["images"] == [
        {"name": "ghcr.io/ctrliq/ascender-operator", "newTag": "25.7.3"}
    ]


def run(machine: Path, program: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(program)],
        env=environment(machine),
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_dump_counts_only_when_it_can_be_read(machine: Path) -> None:
    dumps = machine / "dumps"
    dumps.mkdir()
    for day in ("20260101", "20260102", "20260103"):
        (dumps / f"awx-{day}T000000Z.dump").write_text("old", encoding="utf-8")
    (dumps / "mine.txt").write_text("not a dump", encoding="utf-8")
    program = write(
        machine,
        AWX,
        "backup/dump.sh.j2",
        GOOD | {"awx_backup_folder": str(dumps), "awx_backup_keep": 2},
    )
    (machine / "tables").write_text("nothing\n", encoding="utf-8")
    failed = run(machine, program)
    assert failed.returncode != 0 and "does not count" in failed.stderr
    assert len(list(dumps.iterdir())) == 4
    (machine / "tables").write_text(
        "TABLE DATA public main_job ascender\n", encoding="utf-8"
    )
    done = run(machine, program)
    assert done.returncode == 0, done.stderr
    left = sorted(path.name for path in dumps.iterdir())
    assert (
        left[0] == "awx-20260103T000000Z.dump"
        and left[2] == "mine.txt"
        and len(left) == 3
    )
    assert (dumps / left[1]).stat().st_mode & 0o777 == 0o600
    assert "exec -i statefulset/awx-postgres-18 -- bash -c" in calls(machine)[-1]


def test_only_the_account_of_the_copies_may_read_the_dumps(machine: Path) -> None:
    settings = GOOD | {"awx_copy_host": "backup-1", "awx_backup_folder": "/srv/dumps"}
    text = write(machine, AWX, "backup/dump.sh.j2", settings).read_text(
        encoding="utf-8"
    )
    assert "umask 027\n" in text and "umask 077" not in text
    assert 'install -d -o root -g awx-copy -m 2750 "$folder"' in text


def test_the_copy_comes_whole_or_not_at_all(machine: Path) -> None:
    dumps, copies = machine / "dumps", machine / "copies"
    dumps.mkdir()
    copies.mkdir()
    (dumps / "awx-20260104T000000Z.dump").write_bytes(os.urandom(100_000))
    (copies / "awx-20260101T000000Z.dump").write_text("old", encoding="utf-8")
    settings = {
        "awx_backup_folder": str(dumps),
        "awx_copy_folder": str(copies),
        "awx_copy_keep": 1,
    }
    settings |= {"awx_copy_address": "192.0.2.11", "awx_copy_free_percent": 0}
    send = write(machine, AWX, "backup/send.sh.j2", settings)
    copy = write(machine, AWX, "backup/copy.sh.j2", settings)
    ssh = machine / "bin/ssh"
    ssh.write_text(
        f'#!/bin/bash\necho "$*" > "$STAND_IN/ssh"\n{send} | head -c "${{CUT:-9999999}}"\n',
        encoding="utf-8",
    )
    ssh.chmod(0o755)
    env = environment(machine)
    cut = subprocess.run(
        [str(copy)],
        env=env | {"CUT": "5000"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert cut.returncode != 0 and "did not arrive whole" in cut.stderr
    assert [path.name for path in copies.iterdir()] == ["awx-20260101T000000Z.dump"]
    for _ in range(2):
        done = run(machine, copy)
        assert done.returncode == 0, done.stderr
        assert [path.name for path in copies.iterdir()] == ["awx-20260104T000000Z.dump"]
    assert (copies / "awx-20260104T000000Z.dump").read_bytes() == (
        dumps / "awx-20260104T000000Z.dump"
    ).read_bytes()
    said = (machine / "ssh").read_text(encoding="utf-8")
    assert "StrictHostKeyChecking=yes" in said and said.strip().endswith(
        "awx-copy@192.0.2.11"
    )
    # A disk that would get too full, and one that is not mounted.
    (copies / "awx-20260104T000000Z.dump").unlink()
    for name, value, word in (
        ("free_percent", 100, "Too little space"),
        ("mount", str(copies), "is not mounted"),
    ):
        full = write(
            machine, AWX, "backup/copy.sh.j2", settings | {f"awx_copy_{name}": value}
        )
        refused = run(machine, full)
        assert refused.returncode != 0 and word in refused.stderr
    assert list(copies.iterdir()) == []


def test_stopping_begins_with_the_operator(machine: Path) -> None:
    runs = "Deployment/awx-task Deployment/awx-web Deployment/ascender-operator-controller-manager StatefulSet/awx-postgres-18 "
    answers(
        machine,
        {
            "get deployment,statefulset": runs,
            "get ascenders": "ascender.ascender.ansible.com/awx",
        },
    )
    # The whole role: also that each file finds the next one.
    done = play(
        machine,
        [{"ansible.builtin.include_role": {"name": "awx"}}],
        GOOD | {"awx_state": "absent"},
    )
    assert done.returncode == 0, done.stdout[-3000:]
    scaled = [call.split()[-1] for call in calls(machine) if " scale " in call]
    assert scaled == [
        "Deployment/ascender-operator-controller-manager",
        "Deployment/awx-web",
        "Deployment/awx-task",
        "StatefulSet/awx-postgres-18",
    ]


def test_a_dump_goes_back_only_when_confirmed(machine: Path) -> None:
    dump = machine / "one.dump"
    dump.write_text("TABLE DATA public main_job ascender\n", encoding="utf-8")
    settings = GOOD | {
        "awx_restore_file": str(dump),
        "awx_wait_seconds": 1,
        "awx_node_port": 1,
    }
    refused = play(machine, [step("awx", "restore.yml")], settings)
    assert (
        refused.returncode != 0
        and "awx_restore_confirm=awx" in refused.stdout
        and calls(machine) == []
    )
    # The first word back is no jobs table: nothing is stopped.
    dump.write_text("something else\n", encoding="utf-8")
    broken = play(
        machine, [step("awx", "restore.yml")], settings | {"awx_restore_confirm": "awx"}
    )
    assert broken.returncode != 0 and not [
        call for call in calls(machine) if " scale " in call
    ]


def test_the_order_of_a_buttons_machines_is_no_change(machine: Path) -> None:
    (block,) = [task["block"] for task in jobs_tasks("jobs.yml") if "block" in task]
    (button,) = [task for task in block if "awx.awx.job_template" in task]
    limit = button["awx.awx.job_template"]["limit"]
    out = machine / "limit"
    say = {"content": limit, "dest": str(out), "mode": "0600"}
    said = set()
    for machines in (["two", "one", "three"], ["three", "two", "one"]):
        done = play(
            machine, [{"ansible.builtin.copy": say}], {"item": {"limit": machines}}
        )
        assert done.returncode == 0, done.stdout[-2000:]
        said.add(out.read_text(encoding="utf-8"))
    assert said == {"one:three:two"}


class Awx(BaseHTTPRequestHandler):
    """Answers as AWX does once it is up."""

    def do_GET(self) -> None:
        said = {
            "/api/v2/ping/": {"version": "25.7.3"},
            "/api/v2/me/": {"results": [{"is_superuser": True}]},
        }[self.path]
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(said).encode())

    def log_message(self, *_: object) -> None:
        """Nothing on the screen."""


def test_a_dump_of_one_kind_goes_back_on_the_other(machine: Path) -> None:
    kind = kind_of(machine)
    dumps = machine / "dumps"
    program = write(
        machine, AWX, "backup/dump.sh.j2", GOOD | {"awx_backup_folder": str(dumps)}
    )
    assert run(machine, program).returncode == 0
    (dump,) = dumps.iterdir()
    made = json.loads((machine / "calls").read_text(encoding="utf-8").splitlines()[0])
    assert made[: len(KINDS[kind][0])] == KINDS[kind][0]
    # From here on the machine has the other kind.
    (machine / "calls").unlink()
    other = next(name for name in KINDS if name != kind)
    (machine / "kind").write_text(other, encoding="utf-8")
    runs = "Deployment/awx-task Deployment/awx-web StatefulSet/awx-postgres-18 "
    answers(machine, all_well(machine) | {"get deployment,statefulset": runs})
    server = HTTPServer(("127.0.0.1", 0), Awx)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings = GOOD | {
        "awx_restore_file": str(dump),
        "awx_restore_confirm": "awx",
        "awx_node_address": "127.0.0.1",
        "awx_node_port": server.server_port,
    }
    done = play(machine, [step("awx", "restore.yml")], settings)
    server.shutdown()
    assert done.returncode == 0, done.stdout[-3000:]
    asked = (machine / "restored").read_text(encoding="utf-8").splitlines()
    (psql,) = [line for line in asked if line.startswith("psql ")]
    assert "--single-transaction" in psql and "ON_ERROR_STOP=1" in psql
    # Everything goes first: PostgreSQL refuses pg_restore --clean once there are events of jobs.
    told = (machine / "told").read_text(encoding="utf-8")
    assert not [line for line in asked if "--clean" in line]
    assert "DROP SCHEMA public CASCADE" in told.splitlines()[0]
    assert told.endswith(dump.read_text(encoding="utf-8"))
    # The database is not stopped, and the operator starts the rest again.
    scaled = [call for call in calls(machine) if " scale " in call]
    assert not [call for call in scaled if "postgres" in call]
    assert "--replicas=1 deployment/ascender-operator" in scaled[-1]


@pytest.mark.parametrize(
    ("fault", "words"), [("refused", "ERROR: the reason"), ("cut", "could not be read")]
)
def test_a_dump_that_does_not_go_back_says_why(
    machine: Path, fault: str, words: str
) -> None:
    dump = machine / "one.dump"
    dump.write_text(
        "PGDMP\nTABLE DATA public main_job ascender\n" + "data\n" * 99, encoding="utf-8"
    )
    (machine / fault).write_text("ERROR: the reason\n", encoding="utf-8")
    settings = {"awx_restore_file": str(dump), "awx_restore_confirm": "awx"}
    failed = play(machine, [step("awx", "restore.yml")], GOOD | settings)
    said = " ".join(failed.stdout.split())
    assert failed.returncode != 0 and words in said and "it held before" in said
    assert "for ever" not in said
    # AWX starts again all the same.
    scaled = [call for call in calls(machine) if " scale " in call]
    assert "--replicas=1 deployment/ascender-operator" in scaled[-1]


@pytest.mark.parametrize(
    ("said", "since", "code"),
    [
        ("True 2026-01-02T00:00:00Z", "", 0),
        ("True 2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z", 0),
        ("True 2026-01-02T00:00:00Z", "2026-01-03T00:00:00Z", 2),
        ("False 2026-01-02T00:00:00Z", "", 2),
    ],
)
def test_awx_is_up_only_when_its_operator_has_finished(
    machine: Path, said: str, since: str, code: int
) -> None:
    """The operator may start AWX anew while it works, so an answer of AWX alone says nothing."""
    answers(machine, all_well(machine) | {"get ascender/awx": said})
    server = HTTPServer(("127.0.0.1", 0), Awx)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings = GOOD | {
        "awx_since": since,
        "awx_wait_seconds": 1,
        "awx_node_address": "127.0.0.1",
        "awx_node_port": server.server_port,
    }
    done = play(machine, [step("awx", "accept.yml")], settings)
    server.shutdown()
    assert done.returncode == code, done.stdout[-2000:]


@pytest.mark.parametrize(
    ("other", "differs", "waits"),
    [
        (False, "", False),
        (True, "", True),
        (False, "diff -u -N /tmp/LIVE-1/v1.ConfigMap.ns.one /tmp/MERGED-2/x", False),
        (False, "diff -u -N /tmp/LIVE-1/apps.v1.Deployment.ns.one /tmp/M/x", True),
    ],
)
def test_the_role_waits_for_an_operator_that_works_again(
    machine: Path, other: bool, differs: str, waits: bool
) -> None:
    """A run that was broken off leaves the operator stopped. Started again it works on AWX, which answers meanwhile."""
    text = (AWX / "tasks/state/install.yml").read_text(encoding="utf-8")
    (block,) = [task["block"] for task in yaml.safe_load(text) if "block" in task]
    since = block[-1]["vars"]["awx_since"]
    out = machine / "since"
    settings = {
        "__awx_object": {"changed": other},
        "__awx_operator": {"stdout": differs},
        "__awx_clock": {"stdout": "2026-01-01T00:00:00Z"},
    }
    say = {"content": since, "dest": str(out), "mode": "0600"}
    done = play(machine, [{"ansible.builtin.copy": say}], settings)
    assert done.returncode == 0, done.stdout[-2000:]
    said = out.read_text(encoding="utf-8")
    assert said == ("2026-01-01T00:00:00Z" if waits else "")


def test_new_settings_clear_the_finished_job_of_the_database() -> None:
    """Kubernetes changes no job that has run: the operator would fail at it in every run after."""
    text = (AWX / "tasks/state/install.yml").read_text(encoding="utf-8")
    (block,) = [task["block"] for task in yaml.safe_load(text) if "block" in task]
    names = [task["name"] for task in block]
    clear = next(task for task in block if "-migration-" in str(task))
    assert clear["when"] == "__awx_object is changed"
    assert names.index("Apply AWX") < names.index(clear["name"]) < len(names) - 1


JOBS = GOOD | {
    "awx_jobs_state": "present",
    "awx_machines": ["one", "two"],
    "awx_machines_user": "admin",
    "awx_project_url": "http://127.0.0.1:3000/example/config.git",
    "awx_project_user": "reader",
    "awx_project_password": "a-project-password",
    "awx_node_address": "192.0.2.11",
    "awx_jobs_host": "localhost",
    "awx_jobs_git_way": "127.0.0.1:3000",
    "awx_buttons": [{"name": "Look only", "tags": ["base"], "check": True}],
}
MACHINES = {
    "ansible.builtin.add_host": {
        "name": "{{ item.name }}",
        "ansible_host": "{{ item.address }}",
        "ansible_port": "{{ item.port }}",
    },
    "loop": [
        {"name": "one", "address": "192.0.2.21", "port": 22},
        {"name": "two", "address": "192.0.2.22", "port": 2222},
    ],
}


def rendered(machine: Path, template: str, settings: dict) -> str:
    """A template of the role awx for an inventory with the machines one and two."""
    files = [str(AWX / "defaults/main.yml"), str(AWX / "vars/main.yml")]
    out = machine / "rendered"
    write_it = {"src": str(AWX / "templates" / template), "dest": str(out)}
    done = play(
        machine,
        [MACHINES]
        + [{"ansible.builtin.include_vars": file} for file in files]
        + [{"ansible.builtin.template": write_it | {"mode": "0600"}}],
        settings,
    )
    assert done.returncode == 0, done.stdout[-3000:]
    return out.read_text(encoding="utf-8")


def test_without_jobs_awx_is_given_nothing_of_them(machine: Path) -> None:
    text = rendered(machine, "ascender.yaml.j2", GOOD)
    settings = yaml.safe_load(text)["spec"]["extra_settings"]
    assert [one["setting"] for one in settings] == [
        "TOWER_URL_BASE",
        "CSRF_TRUSTED_ORIGINS",
        "REMOTE_HOST_HEADERS",
    ]


def test_what_awx_is_told_for_its_jobs(machine: Path) -> None:
    proxy = {"awx_galaxy_proxy": "http://192.0.2.1:3128"}
    mirror = {"awx_projects_image": "mirror.example.com/small:1"}
    text = rendered(machine, "ascender.yaml.j2", JOBS | proxy | mirror)
    said = {
        one["setting"]: one["value"]
        for one in yaml.safe_load(text)["spec"]["extra_settings"]
    }
    assert said["ANSIBLE_HOST_KEY_CHECKING"] is True
    assert said["GALAXY_TASK_ENV"]["HTTPS_PROXY"] == proxy["awx_galaxy_proxy"]
    # Without a lasting folder a job after a restart of AWX would fetch newer collections by itself.
    lasting = yaml.safe_load(text)["spec"]
    assert lasting["projects_persistence"] is True
    assert lasting["init_projects_container_image"] == mirror["awx_projects_image"]
    assert "projects_" not in rendered(machine, "ascender.yaml.j2", GOOD)
    # Without an image of its own a project update asks Galaxy; with one it finds that image's collections.
    assert "PYTHONPATH" not in said["GALAXY_TASK_ENV"] and "job-image" not in text
    own = JOBS | {"awx_job_image": "registry.example.com/example/ee:1"}
    spec = yaml.safe_load(rendered(machine, "ascender.yaml.j2", own))["spec"]
    env = next(
        one["value"]
        for one in spec["extra_settings"]
        if one["setting"] == "GALAXY_TASK_ENV"
    )
    (volume,) = yaml.safe_load(spec["extra_volumes"])
    (mount,) = yaml.safe_load(spec["ee_extra_volume_mounts"])
    assert volume["image"]["reference"] == own["awx_job_image"]
    assert (mount["name"], mount["mountPath"], mount["readOnly"]) == (
        volume["name"],
        env["PYTHONPATH"],
        True,
    )
    assert spec["image_pull_secrets"] == ["awx-job-image"]
    # The Git server is reached past that proxy, by git's own setting; git itself says what it makes of it.
    env = {**os.environ, **said["ASCENDER_TASK_ENV"]}
    done = subprocess.run(
        [
            "git",
            "ls-remote",
            "--get-url",
            "http://127.0.0.1:3000/example/collection.git",
        ],
        env=env,
        cwd=machine,
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.strip() == "http://192.0.2.11:13300/example/collection.git"
    assert "a-project-password" not in text


def test_the_ways_lead_to_the_listed_machines_only(machine: Path) -> None:
    unit = rendered(machine, "ways/service.j2", JOBS)
    (line,) = [one for one in unit.splitlines() if one.startswith("ExecStart=")]
    options = shlex.split(line.removeprefix("ExecStart=/usr/bin/ssh "))
    # ssh itself says how it reads them; it connects to nothing.
    done = subprocess.run(
        ["ssh", "-G", *options], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    known = done.stdout.splitlines()
    # The first one twice: OpenSSH 8.7 to 9.1 drops the first entry, and a list of one then opens everything.
    assert "permitremoteopen 192.0.2.21:22 192.0.2.21:22 192.0.2.22:2222" in known
    alone = rendered(machine, "ways/service.j2", JOBS | {"awx_machines": ["one"]})
    assert '"PermitRemoteOpen=192.0.2.21:22 192.0.2.21:22"' in alone
    assert (
        sorted(one for one in known if one.startswith("remoteforward"))
        == [
            "remoteforward [127.0.0.1]:3000 [127.0.0.1]:3000",
            "remoteforward [192.0.2.11]:1080 [socks]:0",
            "remoteforward [192.0.2.11]:13300 [127.0.0.1]:3000",
        ]
        or "socks" not in done.stdout
    )
    assert "IPAddressDeny=any" in unit
    assert "IPAddressAllow=192.0.2.11 127.0.0.1 192.0.2.21 192.0.2.22\n" in unit
    bare = rendered(
        machine, "ways/service.j2", JOBS | {"awx_machines": [], "awx_jobs_git_way": ""}
    )
    assert '"PermitRemoteOpen=none"' in bare and " -R 127.0.0.1" not in bare


def test_the_account_of_the_ways_opens_its_ports_and_nothing_else(
    machine: Path,
) -> None:
    text = rendered(machine, "ways/sshd.conf.j2", JOBS)
    assert "Match User awx-jobs\n" in text
    for line in (
        "AllowTcpForwarding remote",
        "GatewayPorts clientspecified",
        "PermitListen 192.0.2.11:1080 192.0.2.11:13300 127.0.0.1:3000",
        "ClientAliveInterval 15",
        "ClientAliveCountMax 3",
        "PermitOpen none",
        "ForceCommand /bin/false",
    ):
        assert f"    {line}\n" in text


def test_what_the_jobs_lack_is_named(machine: Path) -> None:
    lacking = GOOD | {
        "awx_jobs_state": "present",
        "awx_look_only": True,
        "awx_machines": ["nowhere"],
        "awx_project_url": "https://me:secret-word@git.example.com/a/b.git",
        "awx_project_user": "reader",
        "awx_jobs_git_way": "git.example.com",
        "awx_buttons": [{"name": "Everything", "tags": []}],
    }
    done = play(machine, [{"ansible.builtin.include_role": {"name": "awx"}}], lacking)
    assert done.returncode != 0 and calls(machine) == []
    for word in (
        "not in the inventory. nowhere",
        "awx_machines_user is missing",
        "has a sign-in in it",
        "is missing for reader",
        "awx_vault_password_file is missing",
        "awx_jobs_git_way is not",
        "at least one tag",
    ):
        assert word in done.stdout, word
    assert "secret-word" not in done.stdout


@pytest.mark.parametrize(
    ("address", "options"), [("192.0.2.10", 'from="192.0.2.10"'), ("", "")]
)
def test_the_key_is_good_from_one_address(
    machine: Path, address: str, options: str
) -> None:
    files = [str(AWX / "defaults/main.yml"), str(AWX / "vars/main.yml")]
    out = machine / "options"
    say = {"content": "{{ awx_key_options }}", "dest": str(out), "mode": "0600"}
    known = [{"ansible.builtin.include_vars": file} for file in files]
    done = play(
        machine,
        [*known, {"ansible.builtin.copy": say}],
        JOBS | {"awx_machines_from": address},
    )
    assert done.returncode == 0, done.stdout[-2000:]
    assert out.read_text(encoding="utf-8") == options


def jobs_tasks(name: str) -> list:
    text = (AWX / "tasks" / name).read_text(encoding="utf-8")
    return yaml.safe_load(text)


def test_the_sudo_password_is_asked_for_and_the_vaults_is_read_from_its_file(
    machine: Path,
) -> None:
    vault = machine / "vault-pass"
    vault.write_text("made-up-vault-password\n", encoding="utf-8")
    held = [{"content": "a2V5"}, {"content": "aG9zdHM="}]
    out = machine / "credentials.json"
    steps = [
        {"ansible.builtin.set_fact": {"__awx_held": {"results": held}}},
        {
            "ansible.builtin.copy": {
                "content": "{{ awx_credentials | to_json }}",
                "dest": str(out),
                "mode": "0600",
            }
        },
    ]
    files = [str(AWX / "defaults/main.yml"), str(AWX / "vars/main.yml")]
    known = [{"ansible.builtin.include_vars": file} for file in files]
    settings = JOBS | {
        "awx_vault_password_file": str(vault),
        "awx_job_image": "registry.example.com/example/ee:1",
    }
    done = play(machine, known + steps, settings)
    assert done.returncode == 0, done.stdout[-2000:]
    given = {
        one["name"]: one["inputs"]
        for one in json.loads(out.read_text(encoding="utf-8"))
    }
    assert given["Machines"]["become_password"] == "ASK"
    assert given["Vault"]["vault_password"] == "made-up-vault-password"
    assert given["Images"]["host"] == "registry.example.com"
    assert (
        given["Images"]["verify_ssl"] is False
    )  # by the way of awx_jobs_host, inside SSH
    assert "ncat --proxy 192.0.2.11:1080" in given["Way to the machines"]["way"]
    # No setting of the role could hold a sudo password.
    defaults = (AWX / "defaults/main.yml").read_text(encoding="utf-8")
    assert "become_password" not in defaults


def button_inventory(block: list) -> str:
    (button,) = [task for task in block if "awx.awx.job_template" in task]
    return button["awx.awx.job_template"]["inventory"]


def test_nothing_starts_a_job_by_itself() -> None:
    (block,) = [task["block"] for task in jobs_tasks("jobs.yml") if "block" in task]
    steps = {key: task for task in block for key in task if "awx.awx" in key}
    assert not [name for name in steps if "schedule" in name or "launch" in name]
    project = steps["awx.awx.project"]["awx.awx.project"]
    assert project["scm_update_on_launch"] is False
    source = steps["awx.awx.inventory_source"]["awx.awx.inventory_source"]
    assert source["update_on_launch"] is False
    # One source for an inventory: two in one undo each other's groups from the second import on.
    assert "item.name" in source["inventory"]
    together = steps["awx.awx.inventory"]["awx.awx.inventory"]
    assert (
        together["kind"] == "constructed"
        and button_inventory(block) == together["name"]
    )
    button = steps["awx.awx.job_template"]["awx.awx.job_template"]
    pods = steps["awx.awx.instance_group"]["awx.awx.instance_group"]
    assert button["instance_groups"] == [pods["name"]]
    for name in ("tags", "variables", "credential", "scm_branch"):
        assert button[f"ask_{name}_on_launch"] is False
    assert not [name for name in button if "webhook" in name]
    text = (AWX / "tasks/jobs.yml").read_text(encoding="utf-8")
    assert "webhook_" not in text and "token" not in text


class Fetching(BaseHTTPRequestHandler):
    """As much of AWX as fetching a project needs: each start takes the next end of ENDS."""

    ends: ClassVar[list[str]] = []
    status = "failed"
    starts = 0

    def say(self, code: int, text: str) -> None:
        self.send_response(code)
        self.send_header(
            "Content-Type", "application/json" if text[0] == "{" else "text/plain"
        )
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text.encode())

    def do_GET(self) -> None:
        if "stdout" in self.path:
            return self.say(
                200, 'fatal: => {"stderr": "Cloning\\nERROR! 503 of Galaxy"}'
            )
        one = {
            "status": Fetching.status,
            "related": {"update": "/api/v2/projects/6/update/"},
        }
        many = self.path.startswith("/api/v2/projects/")
        return self.say(200, json.dumps({"results": [one]} if many else one))

    def do_POST(self) -> None:
        Fetching.starts, Fetching.status = Fetching.starts + 1, Fetching.ends.pop(0)
        self.say(202, json.dumps({"url": "/api/v2/project_updates/9/"}))

    def log_message(self, *_: object) -> None:
        """Nothing on the screen."""


@pytest.mark.parametrize(
    ("status", "ends", "starts", "code"),
    [
        ("successful", [], 0, 0),
        ("failed", ["successful"], 1, 0),
        ("failed", ["failed"], 1, 2),
    ],
)
def test_what_failed_is_fetched_again_and_awx_says_why(
    machine: Path, status: str, ends: list[str], starts: int, code: int
) -> None:
    Fetching.status, Fetching.ends, Fetching.starts = status, list(ends), 0
    server = HTTPServer(("127.0.0.1", 0), Fetching)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    files = [str(AWX / "defaults/main.yml"), str(AWX / "vars/main.yml")]
    known = [{"ansible.builtin.include_vars": file} for file in files]
    fetch = {"what": "projects", "name": "config", "query": "name=config", "new": False}
    step = {
        "ansible.builtin.include_tasks": str(AWX / "tasks/fetched.yml"),
        "vars": {"awx_fetch": fetch},
    }
    front = {"awx_front": f"http://127.0.0.1:{server.server_port}"}
    done = play(machine, [*known, step], JOBS | front)
    server.shutdown()
    assert (done.returncode, Fetching.starts) == (code, starts), done.stdout[-2000:]
    assert ("ERROR! 503 of Galaxy" in done.stdout) is (code != 0)


def test_a_job_gets_the_projects_variables_beside_its_inventory(machine: Path) -> None:
    files = [str(AWX / "defaults/main.yml"), str(AWX / "vars/main.yml")]
    out = machine / "pod.json"
    say = {"content": "{{ awx_job_pod | to_json }}", "dest": str(out), "mode": "0600"}
    known = [{"ansible.builtin.include_vars": file} for file in files]
    done = play(
        machine,
        [*known, {"ansible.builtin.copy": say}],
        JOBS | {"awx_vars_folder": "site"},
    )
    assert done.returncode == 0, done.stdout[-2000:]
    (worker,) = json.loads(out.read_text(encoding="utf-8"))["spec"]["containers"]
    command = worker["lifecycle"]["postStart"]["exec"]["command"]
    # As in the job's container: the project beside the inventory, and site.yml that imports a play from another folder.
    runner = machine / "runner"
    for name, text in {
        "inventory/hosts": "[all]\none ansible_connection=local\n",
        "project/site/group_vars/all.yml": "said: from the project\n",
        "project/site.yml": "- import_playbook: plays/one/play.yml\n",
        "project/plays/one/play.yml": yaml.safe_dump(
            [
                {
                    "hosts": "all",
                    "gather_facts": False,
                    "tasks": [
                        {
                            "ansible.builtin.debug": {
                                "msg": "HERE {{ said | default('none') }}"
                            }
                        }
                    ],
                }
            ]
        ),
    }.items():
        (runner / name).parent.mkdir(parents=True, exist_ok=True)
        (runner / name).write_text(text, encoding="utf-8")
    book = [str(Path(sys.executable).with_name("ansible-playbook")), "-i"]
    book += [str(runner / "inventory/hosts"), str(runner / "project/site.yml")]
    without = subprocess.run(book, capture_output=True, text=True, check=True).stdout
    assert "HERE none" in without
    links = [
        word.replace("/runner/inventory", f"{runner}/inventory") for word in command
    ]
    subprocess.run(links, check=True)
    said = subprocess.run(book, capture_output=True, text=True, check=True).stdout
    assert "HERE from the project" in said


def test_what_holds_a_secret_is_not_shown() -> None:
    tasks = jobs_tasks("jobs.yml")
    tasks += next(task["block"] for task in tasks if "block" in task)
    for task in tasks:
        words = str({key: value for key, value in task.items() if key != "block"})
        if "credentials }}" in words and "awx_job_credentials" not in words:
            assert task["no_log"] is True, task["name"]
        if "awx_credentials" in words or "awx_project_password_file" in words:
            assert task["no_log"] is True, task["name"]


def test_the_socket_leads_to_one_port_by_ssh(machine: Path) -> None:
    settings = {"awx_door_upstream": "192.0.2.11:30080", "awx_door_folder": "/run/x"}
    unit = write(machine, AWX, "door/service.j2", settings).read_text(encoding="utf-8")
    (line,) = [one for one in unit.splitlines() if one.startswith("ExecStart=")]
    assert line.endswith(" -L /run/x/http.sock:192.0.2.11:30080 awx-door@192.0.2.11")
    # The proxy's group opens the socket (0660), and the machine is the one Ansible knows.
    for word in (
        "StreamLocalBindMask=0117",
        "StrictHostKeyChecking=yes",
        "-i /etc/awx-door/key",
    ):
        assert word in line
    assert "Group=awx-door" in unit and "ReadWritePaths=/run/x" in unit
    # ssh itself says whether it knows every option; it connects to nothing.
    options = line.removeprefix("ExecStart=/usr/bin/ssh ").split()
    done = subprocess.run(
        ["ssh", "-G", *options], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(("code", "applied"), [(0, False), (1, True), (2, True)])
def test_the_operator_is_applied_only_when_something_differs(
    machine: Path, code: int, applied: bool
) -> None:
    """kubectl diff: 0 is no difference, 1 is one, more is a cluster that has nothing of it yet."""
    install = yaml.safe_load(
        (AWX / "tasks/state/install.yml").read_text(encoding="utf-8")
    )
    block = next(task["block"] for task in install if "block" in task)
    steps = [task for task in block if "operator" in task["name"]]
    assert len(steps) == 2
    for name in ("kubectl", "k3s"):
        program = machine / "bin" / name
        text = program.read_text(encoding="utf-8")
        there = f'if "diff" in args:\n    sys.exit({code})\nif "exec" in args:'
        program.write_text(text.replace('if "exec" in args:', there), encoding="utf-8")
    files = [str(AWX / "defaults/main.yml"), str(AWX / "vars/main.yml")]
    known = [{"ansible.builtin.include_vars": file} for file in files]
    done = play(machine, known + steps, GOOD | {"awx_node_address": "192.0.2.11"})
    assert done.returncode == 0, done.stdout[-2000:]
    assert bool([call for call in calls(machine) if " apply " in call]) is applied
    assert f"changed={int(applied)}" in done.stdout


def test_kubernetes_is_reached_past_the_machines_proxy(machine: Path) -> None:
    settings = GOOD | {"awx_state": "absent", "awx_node_address": "192.0.2.11"}
    whole = [{"ansible.builtin.include_role": {"name": "awx"}}]
    done = play(machine, whole, settings)
    assert done.returncode == 0, done.stdout[-3000:]
    said = (machine / "direct").read_text(encoding="utf-8").split()
    assert set(said) == {"localhost,127.0.0.1,::1,192.0.2.11"}


def test_the_ways_a_key_and_a_program_are_held_to() -> None:
    copy = (AWX / "tasks/copy.yml").read_text(encoding="utf-8")
    assert "restrict,command=" in copy
    # Nobody signs in as root, and an account cannot change its own key.
    for file in [*(AWX / "tasks").rglob("*.yml"), *(AWX / "templates").rglob("*.j2")]:
        text = file.read_text(encoding="utf-8")
        assert "root@" not in text and "/root/.ssh" not in text, file
    account = yaml.safe_load((AWX / "tasks/account.yml").read_text(encoding="utf-8"))
    files = [
        next(iter(set(task) & {"ansible.builtin.file", "ansible.builtin.copy"}), "")
        for task in account
    ]
    for task, module in zip(account, files, strict=True):
        assert not module or task[module]["owner"] == "root"
    door = (AWX / "tasks/door.yml").read_text(encoding="utf-8")
    held = 'restrict,port-forwarding,permitopen="{{ awx_door_upstream }}",command='
    assert held + '"/bin/false"' in door
    install = yaml.safe_load(
        (AWX / "tasks/state/install.yml").read_text(encoding="utf-8")
    )
    block = next(task["block"] for task in install if "block" in task)
    assert (
        next(task for task in block if task["name"] == "Apply the secrets")["no_log"]
        is True
    )


@pytest.mark.parametrize(
    ("settings", "good"),
    [
        ({"k3s_version": "v1.37.4+k3s1", "k3s_sha256": "a" * 64}, True),
        ({"k3s_pkg_names": ["k3s"]}, True),
        ({}, False),
        ({"k3s_version": "v1.37.4+k3s1"}, False),
        ({"k3s_version": "latest", "k3s_sha256": "a" * 64}, False),
        (
            {
                "k3s_version": "v1.37.4+k3s1",
                "k3s_sha256": "a" * 64,
                "k3s_pkg_names": ["k3s"],
            },
            False,
        ),
    ],
)
def test_k3s_is_installed_in_one_way_and_pinned(
    machine: Path, settings: dict, good: bool
) -> None:
    done = play(
        machine,
        [
            # pkg_manager needs the facts, and a play may leave them out.
            {"ansible.builtin.meta": "clear_facts"},
            {**step("k3s", "preflight/01_state.yml")},
            step("k3s", "preflight/02_inputs.yml"),
            {"ansible.builtin.assert": {"that": "ansible_facts.os_family is defined"}},
        ],
        settings,
    )
    # The released program also asks for systemd, which the machine of the tests may lack.
    from_packages = good and "k3s_pkg_names" in settings
    assert not from_packages or done.returncode == 0, done.stdout[-2000:]
    refused = "Set either k3s_pkg_names" in done.stdout
    assert refused is not good, done.stdout[-2000:]


@pytest.mark.parametrize("there", [False, True])
@pytest.mark.parametrize("state", ["uninstall", "teardown"])
def test_k3s_leaves_a_machine_alone_where_it_is_not(
    machine: Path, state: str, there: bool
) -> None:
    """What ends K3s' containers would end those of a regular Kubernetes too. Only the conditions run here."""
    file = K3S / f"tasks/state/{state}.yml"
    tasks = yaml.safe_load(file.read_text(encoding="utf-8"))
    dangerous = ("end_containers", "/var/lib/kubelet")
    (task,) = [one for one in tasks if any(word in str(one) for word in dangerous)]
    look = tasks[tasks.index(task) - 1]
    assert "ansible.builtin.stat" in look
    found = {"stat": {"exists": there}}
    said = {"ansible.builtin.debug": {"msg": "IT RUNS"}, "when": task["when"]}
    settings = {
        "k3s_version": "v1.37.4+k3s1",
        "k3s_delete_data_on_teardown": True,
        look["register"]: found | {"results": [found]},
    }
    done = play(machine, [said], settings)
    assert done.returncode == 0, done.stdout[-2000:]
    assert ("IT RUNS" in done.stdout) is there


def test_the_k3s_unit_reads_the_config_only_when_the_role_writes_it(
    machine: Path,
) -> None:
    for managed in (True, False):
        unit = write(
            machine, K3S, "k3s.service.j2", {"k3s_manage_config": managed}
        ).read_text(encoding="utf-8")
        assert ("--config /etc/rancher/k3s/config.yaml" in unit) is managed


@pytest.mark.skipif(
    not shutil.which("shellcheck"), reason="shellcheck is not installed"
)
def test_the_shell_programs_are_sound(machine: Path) -> None:
    names = ("dump", "send", "copy")
    files = [
        write(
            machine,
            AWX,
            f"backup/{name}.sh.j2",
            {"awx_copy_folder": "/srv/awx", "awx_copy_mount": "/srv"},
        )
        for name in names
    ]
    done = subprocess.run(
        ["shellcheck", *files, K3S / "files/end_containers.sh"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout
