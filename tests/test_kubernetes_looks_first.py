# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Kubernetes role looks before it changes, checks the package signing key and removes a second settings file."""

import functools
import json
import os
import shutil
import subprocess
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"
CHANGERS = (
    "ansible.builtin.copy",
    "ansible.builtin.replace",
    "ansible.builtin.systemd_service",
)


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def play(
    tmp_path: Path, tasks: list[dict[str, Any]], extra: dict[str, Any]
) -> subprocess.CompletedProcess[str]:
    """Run tasks of the role on this machine, with the role's defaults and variables, without root."""
    book = [
        {
            "hosts": "localhost",
            "connection": "local",
            "gather_facts": True,
            "vars_files": [
                str(ROLE / "defaults/main.yml"),
                str(ROLE / "vars/main.yml"),
            ],
            "tasks": tasks,
        }
    ]
    (tmp_path / "play.yml").write_text(yaml.safe_dump(book), encoding="utf-8")
    command = shutil.which("ansible-playbook")
    assert command
    env = {
        **os.environ,
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "local"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "r"),
        # As root of a new machine: gpg has no folder of its own yet.
        "HOME": str(tmp_path),
        "ANSIBLE_VERBOSITY": str(extra.get("verbosity", 0)),
    }
    return subprocess.run(
        [
            command,
            "-i",
            "localhost,",
            "-e",
            json.dumps({"ansible_become": False, **extra}),
            str(tmp_path / "play.yml"),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_every_look_comes_before_every_change() -> None:
    tasks = load("tasks/cluster/preflight.yml")
    names = [task["name"] for task in tasks]
    changes = [
        index
        for index, task in enumerate(tasks)
        if any(module in task for module in CHANGERS)
        or task["name"].startswith(("Load", "Apply", "Disable"))
    ]
    looks = [
        index
        for index, name in enumerate(names)
        if name.startswith(("Validate", "Ensure containerd", "Assert"))
    ]
    looks += [
        names.index("Inspect active swap devices"),
        names.index("Refuse to bootstrap with swap still enabled"),
    ]
    looks += [
        names.index("Verify kubeadm major/minor matches requested Kubernetes version")
    ]
    assert max(looks) < min(changes)


def test_a_second_copy_of_the_kernel_settings_is_removed_and_nothing_else(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "sysctl.d"
    folder.mkdir()
    variables = load("vars/main.yml")
    old = folder / "99-someone-kubernetes.conf"
    old.write_text(variables["kubernetes_sysctl_content"], encoding="utf-8")
    edited = folder / "99-edited-kubernetes.conf"
    edited.write_text(
        variables["kubernetes_sysctl_content"] + "vm.swappiness = 1\n", encoding="utf-8"
    )
    tasks = load("tasks/cluster/preflight.yml")
    wanted = [
        t
        for t in tasks
        if "second copy" in t["name"] or "another file name" in t["name"]
    ]
    wanted.insert(
        0,
        {
            "name": "Write the settings as the role does",
            "ansible.builtin.copy": {
                "dest": "{{ kubernetes_file.sysctl }}",
                "content": "{{ kubernetes_sysctl_content }}",
            },
        },
    )
    files = {
        "sysctl": str(folder / "99-cookscodeinc-kubernetes.conf"),
        "modules": str(folder / "cookscodeinc-kubernetes.conf"),
    }
    earlier = folder / "99-earlier-kubernetes.conf"
    earlier.write_text(
        variables["kubernetes_sysctl_content"].replace(" W. ", " "), encoding="utf-8"
    )
    result = play(tmp_path, wanted, {"kubernetes_file": files})
    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(path.name for path in folder.iterdir()) == [
        "99-cookscodeinc-kubernetes.conf",
        "99-edited-kubernetes.conf",
    ]


def gpg(home: Path, *arguments: str) -> str:
    return subprocess.run(
        [
            "gpg",
            "--homedir",
            str(home),
            "--batch",
            "--pinentry-mode",
            "loopback",
            "--passphrase",
            "",
            *arguments,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def make_key(folder: Path, name: str, *arguments: str, expire: str = "2y") -> str:
    """Write name.key (armoured public key) into folder and return its fingerprint."""
    home = folder / f"home-{name}"
    home.mkdir(mode=0o700)
    gpg(
        home,
        *arguments,
        "--quick-generate-key",
        f"{name}@example.invalid",
        "ed25519",
        "sign",
        expire,
    )
    (folder / f"{name}.key").write_text(
        gpg(home, "--armor", "--export"), encoding="utf-8"
    )
    listing = gpg(home, "--with-colons", "--list-keys").splitlines()
    subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], check=True)
    return next(line for line in listing if line.startswith("fpr:")).split(":")[9]


def make_revoked_key(folder: Path, name: str) -> str:
    """A key published together with its own revocation."""
    fingerprint = make_key(folder, name)
    home = folder / f"home-{name}"
    certificate = (home / "openpgp-revocs.d" / f"{fingerprint}.rev").read_text()
    # gpg keeps the certificate unusable until the colon before its first line is taken away.
    (folder / f"{name}.rev").write_text(
        certificate.replace(":-----BEGIN", "-----BEGIN")
    )
    gpg(home, "--import", str(folder / f"{name}.rev"))
    (folder / f"{name}.key").write_text(gpg(home, "--armor", "--export"))
    subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], check=True)
    return fingerprint


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


@pytest.fixture(scope="module")
def served(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[tuple[str, dict[str, str]]]:
    folder = tmp_path_factory.mktemp("keys")
    keys = {
        "good": make_key(folder, "good"),
        "soon": make_key(folder, "soon", expire="10d"),
        "old": make_key(
            folder, "old", "--faked-system-time", "20200101T000000!", expire="1d"
        ),
        "revoked": make_revoked_key(folder, "revoked"),
    }
    (folder / "two.key").write_text(
        (folder / "good.key").read_text() + (folder / "soon.key").read_text()
    )
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", keys
    server.shutdown()


@pytest.mark.parametrize(
    ("name", "expected", "accepted", "message"),
    [
        ("good", "good", True, None),
        ("soon", "soon", True, "runs out on"),
        ("old", "old", False, "ran out on 2020-01-02"),
        ("revoked", "revoked", False, "is revoked"),
        ("good", "soon", False, "does not serve the one signing key"),
        ("two", "good", False, "does not serve the one signing key"),
    ],
)
def test_signing_key_is_checked(  # noqa: PLR0913, PLR0917
    tmp_path: Path,
    served: tuple[str, dict[str, str]],
    name: str,
    expected: str,
    accepted: bool,
    message: str | None,
) -> None:
    url, keys = served
    tasks = key_tasks(tmp_path)
    result = play(
        tmp_path,
        tasks,
        {
            "kubernetes_repo_key_url": f"{url}/{name}.key",
            "kubernetes_repo_key_fingerprint": keys[expected],
            # A package that is certainly not installed, so it would have to be fetched.
            "kubernetes_os_pkg_names": ["example-package-that-is-not-installed"],
            "ansible_python_interpreter": "/usr/bin/python3",
            "kubernetes_install_crictl": False,
        },
    )
    assert (result.returncode == 0) is accepted, result.stdout + result.stderr
    if message:
        assert message in result.stdout
    else:
        assert "runs out on" not in result.stdout


# package_facts needs the package manager's Python bindings; this machine says that bash is installed.
PACKAGES = """
from ansible.module_utils.basic import AnsibleModule

AnsibleModule({"manager": {}}).exit_json(ansible_facts={"packages": {"bash": [{}]}})
"""


def key_tasks(tmp_path: Path) -> list[dict[str, Any]]:
    """The key's tasks without the rpm database and gpg's install, with a stand-in for package_facts."""
    (tmp_path / "library").mkdir(exist_ok=True)
    (tmp_path / "library/stand_in_packages.py").write_text(PACKAGES, encoding="utf-8")
    tasks = [
        t
        for t in load("tasks/state/repository_key.yml")
        if "rpm database" not in t["name"] and "ansible.builtin.include_role" not in t
    ]
    for task in tasks:
        if "ansible.builtin.package_facts" in task:
            task["stand_in_packages"] = task.pop("ansible.builtin.package_facts")
    return tasks


def test_a_key_that_ran_out_only_warns_where_the_packages_are_installed(
    tmp_path: Path, served: tuple[str, dict[str, str]]
) -> None:
    url, keys = served
    result = play(
        tmp_path,
        [
            *key_tasks(tmp_path),
            {"ansible.builtin.debug": {"msg": "fetch={{ kubernetes_repo_fetch }}"}},
        ],
        {
            "kubernetes_repo_key_url": f"{url}/old.key",
            "kubernetes_repo_key_fingerprint": keys["old"],
            "kubernetes_os_pkg_names": ["bash"],
            "ansible_python_interpreter": "/usr/bin/python3",
            "kubernetes_install_crictl": False,
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        "WARNING: the signing key" in result.stdout and "fetch=False" in result.stdout
    )


@pytest.mark.parametrize("path", ["good.key", "missing.key"])
def test_a_password_in_the_key_address_is_never_shown(
    tmp_path: Path, served: tuple[str, dict[str, str]], path: str
) -> None:
    url, keys = served
    result = play(
        tmp_path,
        key_tasks(tmp_path),
        {
            "kubernetes_repo_key_url": url.replace("//", "//user:not-to-be-shown@")
            + "/"
            + path,
            "kubernetes_repo_key_fingerprint": keys["soon"],
            "verbosity": 3,
        },
    )
    assert result.returncode != 0
    assert "127.0.0.1" in result.stdout
    assert "not-to-be-shown" not in result.stdout + result.stderr


# Answers as rpm does about one key held under the given version, and writes down what it was asked to change.
RPM = """#!/bin/sh
case "$*" in
  "-q gpg-pubkey --qf"*) printf 'gpg-pubkey-%s-aaaaaaaa %s\\ngpg-pubkey-other-bbbbbbbb other\\n' "$HELD" "$HELD" ;;
  "-q --qf %{DESCRIPTION} gpg-pubkey-$HELD-aaaaaaaa") cat "$OLD_KEY" ;;
  "--erase --allmatches gpg-pubkey-$HELD-aaaaaaaa"|"--import "*) echo "$1" >> "$LOG" ;;
  *) echo "unexpected: $*" >&2; exit 1 ;;
esac
"""


@pytest.mark.parametrize("length", [8, 40])
def test_an_older_copy_in_the_rpm_database_is_replaced(
    tmp_path: Path,
    served: tuple[str, dict[str, str]],
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    length: int,
) -> None:
    url, keys = served
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/rpm").write_text(RPM, encoding="utf-8")
    (tmp_path / "bin/rpm").chmod(0o755)
    # The held copy runs out before the served one.
    held = tmp_path_factory.mktemp("h")
    make_key(held, "held", expire="10d")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    monkeypatch.setenv("HELD", keys["good"][-length:].lower())
    monkeypatch.setenv("OLD_KEY", str(held / "held.key"))
    monkeypatch.setenv("LOG", str(tmp_path / "rpm.log"))
    tasks = load("tasks/state/repository_key_rpm.yml")
    for task in tasks:
        task.pop("become", None)
    served_key = [
        {
            "ansible.builtin.uri": {"url": f"{url}/good.key", "return_content": True},
            "register": "kubernetes_repo_key_served",
        },
        {
            "ansible.builtin.set_fact": {
                "kubernetes_repo_key_listing": {
                    "stdout_lines": [
                        "pub:-:255:22:x:1:4102444800:",
                        f"fpr:::::::::{keys['good']}:",
                    ]
                }
            }
        },
    ]
    result = play(tmp_path, served_key + tasks, {})
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "rpm.log").read_text().split() == ["--erase", "--import"]


def test_signature_checking_is_never_switched_off() -> None:
    for path in sorted((ROLE / "tasks").rglob("*.yml")):
        text = path.read_text(encoding="utf-8").lower()
        for word in (
            "trusted: true",
            "trusted=yes",
            "gpgcheck: false",
            "allow_unauthenticated",
            "nogpgcheck",
        ):
            assert word not in text, (path.name, word)


def test_key_is_looked_at_before_the_source_is_written_and_helm_comes_after() -> None:
    tasks = load("tasks/state/install.yml")
    names = [task["name"] for task in tasks]
    repository = names.index("Configure the Kubernetes package repository")
    assert names.index("Check the package repository's signing key") < repository
    assert repository < names.index(
        "Install Helm for online Debian control-plane plugin management"
    )


def test_helm_is_asked_in_words_that_helm_4_knows() -> None:
    (look,) = [
        task["ansible.builtin.command"]["argv"]
        for task in load("tasks/plugins/main.yml")
        if "ansible.builtin.command" in task
    ]
    assert look[:2] == ["helm", "list"] and "--all" not in look
    assert {"--deployed", "--failed", "--pending", "--uninstalled"} <= set(look)
