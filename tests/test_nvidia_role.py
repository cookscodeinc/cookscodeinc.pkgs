# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check roles/nvidia: package and repository selection, module options, lifecycle wiring.

The selection tests render the role's variables with Jinja for several platforms, without a host. The
lifecycle test runs the role on localhost in configuration-only mode with the options file in a temporary
folder and the initramfs command replaced, so nothing on the host changes.
"""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import ChainableUndefined, Environment, StrictUndefined, meta
from jinja2.nativetypes import NativeEnvironment

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/nvidia"

PLATFORMS = {
    "debian13": {
        "distribution": "Debian",
        "os_family": "Debian",
        "distribution_major_version": "13",
        "distribution_version": "13.2",
        "architecture": "x86_64",
        "kernel": "6.12.57+deb13-amd64",
    },
    "ubuntu2404": {
        "distribution": "Ubuntu",
        "os_family": "Debian",
        "distribution_major_version": "24",
        "distribution_version": "24.04",
        "architecture": "aarch64",
        "kernel": "6.8.0-88-generic",
    },
    "rocky9": {
        "distribution": "Rocky",
        "os_family": "RedHat",
        "distribution_major_version": "9",
        "distribution_version": "9.6",
        "architecture": "x86_64",
        "kernel": "5.14.0-570.el9.x86_64",
    },
    "fedora42": {
        "distribution": "Fedora",
        "os_family": "RedHat",
        "distribution_major_version": "42",
        "distribution_version": "42",
        "architecture": "x86_64",
        "kernel": "6.17.7-200.fc42.x86_64",
    },
}


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def resolve(platform: str, **overrides: Any) -> dict[str, Any]:
    """Render the role's variables the way Ansible would for one platform (defaults < vars < OS vars).

    Each variable is rendered after the variables its template refers to, so default() only applies to
    variables that are really undefined.
    """
    facts = PLATFORMS[platform]
    os_vars = "debian.yml" if facts["os_family"] == "Debian" else "redhat.yml"
    raw: dict[str, Any] = {
        **load("defaults/main.yml"),
        **load("vars/main.yml"),
        **load("vars/" + os_vars),
    }
    raw.update(overrides)
    # Like Ansible, a missing key in a chain of lookups is undefined (for default()) rather than an error.
    env = NativeEnvironment(undefined=ChainableUndefined)
    env.filters["bool"] = bool
    env.filters["combine"] = lambda left, *right: {
        k: v for d in (left, *right) for k, v in d.items()
    }
    resolved: dict[str, Any] = {"ansible_facts": facts}

    def render(value: Any) -> Any:
        if isinstance(value, str) and "{{" in value:
            for name in meta.find_undeclared_variables(env.parse(value)):
                if name in raw and name not in resolved:
                    resolved[name] = render(raw[name])
            return render(env.from_string(value).render(**resolved))
        if isinstance(value, list):
            return [render(item) for item in value]
        if isinstance(value, dict):
            return {key: render(item) for key, item in value.items()}
        return value

    for name, value in raw.items():
        if name not in resolved:
            resolved[name] = render(value)
    return resolved


@pytest.mark.parametrize(
    ("platform", "repo", "key"),
    [
        ("debian13", "/compute/cuda/repos/debian13/x86_64", "cuda-archive-keyring.gpg"),
        (
            "ubuntu2404",
            "/compute/cuda/repos/ubuntu2404/sbsa",
            "cuda-archive-keyring.gpg",
        ),
        ("rocky9", "/compute/cuda/repos/rhel9/x86_64", "D42D0685.pub"),
        ("fedora42", "/compute/cuda/repos/fedora42/x86_64", "D42D0685.pub"),
    ],
)
def test_repository_follows_distribution_and_architecture(
    platform: str, repo: str, key: str
) -> None:
    variables = resolve(platform)
    assert (
        variables["nvidia_repo_url_effective"]
        == "https://developer.download.nvidia.com" + repo
    )
    assert (
        variables["nvidia_repo_key_url_effective"]
        == variables["nvidia_repo_url_effective"] + "/" + key
    )


def test_repository_urls_can_be_overridden() -> None:
    variables = resolve(
        "debian13",
        nvidia_repo_url="file:///srv/mock",
        nvidia_repo_key_url="file:///srv/key.asc",
    )
    assert variables["nvidia_repo_url_effective"] == "file:///srv/mock"
    assert variables["nvidia_debian_uris"] == "file:///srv/mock/"
    assert variables["nvidia_repo_key_url_effective"] == "file:///srv/key.asc"


@pytest.mark.parametrize(
    ("platform", "settings", "driver", "pinning"),
    [
        ("debian13", {}, ["cuda-drivers"], []),
        (
            "debian13",
            {"nvidia_driver_branch": "580"},
            ["cuda-drivers"],
            ["nvidia-driver-pinning-580"],
        ),
        (
            "ubuntu2404",
            {"nvidia_driver_flavor": "open", "nvidia_driver_branch": "590.48.01"},
            ["nvidia-open"],
            ["nvidia-driver-pinning-590.48.01"],
        ),
        (
            "debian13",
            {"nvidia_install_source": "distribution"},
            ["nvidia-kernel-dkms", "nvidia-driver", "firmware-misc-nonfree"],
            [],
        ),
        (
            "debian13",
            {"nvidia_install_source": "distribution", "nvidia_driver_flavor": "open"},
            ["nvidia-open-kernel-dkms", "nvidia-driver", "firmware-misc-nonfree"],
            [],
        ),
        (
            "ubuntu2404",
            {"nvidia_install_source": "distribution", "nvidia_driver_branch": "580"},
            ["nvidia-driver-580"],
            [],
        ),
        ("rocky9", {"nvidia_driver_branch": "580"}, ["cuda-drivers"], []),
        ("rocky9", {"nvidia_install_source": "distribution"}, [], []),
        (
            "debian13",
            {"nvidia_pkg_names": ["nvidia-driver"], "nvidia_driver_branch": "580"},
            ["nvidia-driver"],
            ["nvidia-driver-pinning-580"],
        ),
    ],
)
def test_package_selection(
    platform: str, settings: dict[str, Any], driver: list[str], pinning: list[str]
) -> None:
    variables = resolve(platform, **settings)
    assert variables["nvidia_driver_pkg_names"] == driver
    assert variables["nvidia_pinning_pkg_names"] == pinning
    assert variables["nvidia_remove_pkg_names"] == driver + pinning


@pytest.mark.parametrize(
    ("settings", "stream"),
    [
        ({}, "nvidia-driver:latest-dkms"),
        ({"nvidia_driver_branch": "580"}, "nvidia-driver:580-dkms"),
        ({"nvidia_driver_flavor": "open"}, "nvidia-driver:latest-open"),
        (
            {"nvidia_driver_flavor": "open", "nvidia_driver_branch": "580"},
            "nvidia-driver:580-open",
        ),
    ],
)
def test_el_module_stream(settings: dict[str, Any], stream: str) -> None:
    assert resolve("rocky9", **settings)["nvidia_module_stream"] == stream


def test_headers_follow_the_running_kernel() -> None:
    assert resolve("debian13")["nvidia_header_pkg_names"] == [
        "linux-headers-6.12.57+deb13-amd64"
    ]
    assert resolve("rocky9")["nvidia_header_pkg_names"] == [
        "kernel-devel-5.14.0-570.el9.x86_64"
    ]
    assert (
        resolve("debian13", nvidia_install_kernel_headers=False)[
            "nvidia_header_pkg_names"
        ]
        == []
    )


def render_options(**settings: Any) -> str:
    variables = resolve("debian13", **settings)
    env = Environment(trim_blocks=True, undefined=StrictUndefined)
    env.filters["bool"] = bool
    template = env.from_string(
        (ROLE / "templates/nvidia-role-options.conf.j2").read_text(encoding="utf-8")
    )
    return template.render(**variables)


def test_module_options_file() -> None:
    assert not resolve("debian13")["nvidia_manage_modprobe_file"]
    text = render_options(nvidia_preserve_video_memory=True, nvidia_drm_modeset=True)
    lines = [line for line in text.splitlines() if not line.startswith("#")]
    assert lines == [
        "options nvidia NVreg_PreserveVideoMemoryAllocations=1 NVreg_TemporaryFilePath=/var/tmp",
        "options nvidia-drm modeset=1",
    ]
    text = render_options(nvidia_module_options={"NVreg_EnableGpuFirmware": 0})
    assert [line for line in text.splitlines() if not line.startswith("#")] == [
        "options nvidia NVreg_EnableGpuFirmware=0"
    ]
    assert resolve("debian13", nvidia_drm_modeset=True)["nvidia_manage_modprobe_file"]


def test_defaults_and_argument_specs_agree() -> None:
    defaults = load("defaults/main.yml")
    options = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert set(defaults) == set(options)
    for name, spec in options.items():
        assert spec["default"] == defaults[name], name
    assert defaults["nvidia_manage_packages"] is True
    for name in (
        "nvidia_preserve_video_memory",
        "nvidia_drm_modeset",
        "nvidia_manage_suspend_services",
    ):
        assert defaults[name] is False, name


def test_lifecycle_wiring() -> None:
    main = load("tasks/main.yml")
    states = {
        task["when"]: task["ansible.builtin.include_tasks"]
        for task in main
        if "when" in task and "include_tasks" in str(task) and "state/" in str(task)
    }
    assert states == {
        "nvidia_state == 'present'": "state/install.yml",
        "nvidia_state == 'absent'": "state/uninstall.yml",
        "nvidia_state == 'teardown'": "state/teardown.yml",
    }
    install = [
        task["ansible.builtin.include_tasks"]
        for task in load("tasks/state/install.yml")
    ]
    assert install == ["repo/present.yml", "packages/present.yml", "configure/main.yml"]
    uninstall = [
        task["ansible.builtin.include_tasks"]
        for task in load("tasks/state/uninstall.yml")
    ]
    assert uninstall == [
        "configure/absent.yml",
        "packages/absent.yml",
        "repo/absent.yml",
    ]
    assert (
        load("tasks/state/teardown.yml")[0]["ansible.builtin.include_tasks"]
        == "uninstall.yml"
    )


def test_key_is_checked_before_the_repository_is_trusted() -> None:
    tasks = load("tasks/repo/present.yml")
    names = [task["name"] for task in tasks]
    check = names.index("Check the signing key's fingerprints")
    repo = next(
        i for i, task in enumerate(tasks) if "ansible.builtin.include_role" in task
    )
    assert check < repo
    repo_vars = tasks[repo]["vars"]
    assert repo_vars["repo_add_debian_signed_by"].startswith(
        "{{ nvidia_key_dir.path }}"
    )
    assert "Nothing was trusted" in str(tasks[check])


def test_pinning_package_goes_in_before_the_driver() -> None:
    names = [task["name"] for task in load("tasks/packages/present.yml")]
    assert names.index(
        "Hold the host on the chosen NVIDIA driver branch"
    ) < names.index("Install the NVIDIA driver packages")


def test_role_never_reboots() -> None:
    for path in ROLE.rglob("*.yml"):
        text = path.read_text(encoding="utf-8")
        assert "ansible.builtin.reboot" not in text, path
        assert "display-manager" not in text, path


@pytest.fixture(name="fixture")
def fixture_role(tmp_path: Path) -> dict[str, Path]:
    cli = shutil.which("ansible-playbook")
    if cli is None:
        pytest.skip("Ansible CLI not installed")
    if shutil.which("findmnt") is None:
        pytest.skip("findmnt not installed")
    if not (
        Path("/etc/debian_version").exists() or Path("/etc/redhat-release").exists()
    ):
        pytest.skip("The role supports Debian and Red Hat family hosts only")
    role = tmp_path / "roles/nvidia"
    shutil.copytree(ROLE, role)
    conf = tmp_path / "etc/modprobe.d/nvidia-role-options.conf"
    conf.parent.mkdir(parents=True)
    marker = tmp_path / "initramfs-rebuilds"
    variables = role / "vars/main.yml"
    data = yaml.safe_load(variables.read_text())
    data["nvidia_modprobe_file"] = str(conf)
    data["nvidia_initramfs_command"] = ["sh", "-c", f"echo rebuilt >> {marker}"]
    variables.write_text(yaml.safe_dump(data))
    # Without root the file cannot be given to root; everything else runs as in production.
    modprobe = role / "tasks/configure/01_modprobe.yml"
    tasks = yaml.safe_load(modprobe.read_text())
    for task in tasks:
        task.get("ansible.builtin.template", {}).pop("owner", None)
        task.get("ansible.builtin.template", {}).pop("group", None)
    modprobe.write_text(yaml.safe_dump(tasks))
    spool = tmp_path / "spool"
    spool.mkdir()
    return {
        "cli": Path(cli),
        "root": tmp_path,
        "conf": conf,
        "marker": marker,
        "spool": spool,
    }


def run(
    fixture: dict[str, Path], state: str, **settings: Any
) -> tuple[int, dict[str, Any]]:
    """Apply the role in configuration-only mode; return the exit code and the localhost recap."""
    play = fixture["root"] / "play.yml"
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": True,
                    "gather_subset": ["!all", "min"],
                    "roles": [
                        {
                            "role": "nvidia",
                            "vars": {
                                "nvidia_state": state,
                                "nvidia_manage_packages": False,
                                "nvidia_temporary_file_path": str(fixture["spool"]),
                                **settings,
                            },
                        }
                    ],
                }
            ]
        )
    )
    env = {
        "ANSIBLE_ROLES_PATH": str(fixture["root"] / "roles"),
        "ANSIBLE_STDOUT_CALLBACK": "json",
        "ANSIBLE_LOCALHOST_WARNING": "False",
        "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False",
        "PATH": str(fixture["cli"].parent) + ":/usr/bin:/bin",
        "HOME": str(fixture["root"]),
    }
    result = subprocess.run(
        [
            str(fixture["cli"]),
            "-i",
            "localhost,",
            "-e",
            '{"ansible_become": false}',
            str(play),
        ],
        cwd=fixture["root"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.stdout.strip(), result.stderr[-3000:]
    output: dict[str, Any] = json.loads(result.stdout)
    return result.returncode, output


def rebuilds(fixture: dict[str, Path]) -> int:
    marker = fixture["marker"]
    return len(marker.read_text().splitlines()) if marker.exists() else 0


def test_configuration_only_lifecycle(fixture: dict[str, Path]) -> None:
    conf = fixture["conf"]
    settings = {"nvidia_preserve_video_memory": True, "nvidia_drm_modeset": True}
    code, output = run(fixture, "present", **settings)
    assert code == 0, json.dumps(output)[-3000:]
    assert output["stats"]["localhost"]["changed"] > 0
    assert f"NVreg_TemporaryFilePath={fixture['spool']}" in conf.read_text()
    assert "options nvidia-drm modeset=1" in conf.read_text()
    assert rebuilds(fixture) == 1
    code, output = run(fixture, "present", **settings)
    assert code == 0 and output["stats"]["localhost"]["changed"] == 0
    assert rebuilds(fixture) == 1
    code, output = run(fixture, "present", nvidia_drm_modeset=True)
    assert code == 0 and "NVreg" not in conf.read_text()
    assert rebuilds(fixture) == 2
    code, output = run(fixture, "absent")
    assert code == 0 and not conf.exists()
    assert rebuilds(fixture) == 3
    code, output = run(fixture, "teardown")
    assert code == 0 and output["stats"]["localhost"]["changed"] == 0
    assert rebuilds(fixture) == 3


def test_nothing_set_writes_nothing(fixture: dict[str, Path]) -> None:
    code, output = run(fixture, "present")
    assert code == 0 and output["stats"]["localhost"]["changed"] == 0
    assert not fixture["conf"].exists()


def test_missing_temporary_directory_is_refused(fixture: dict[str, Path]) -> None:
    code, output = run(
        fixture,
        "present",
        nvidia_preserve_video_memory=True,
        nvidia_temporary_file_path=str(fixture["root"] / "missing"),
    )
    assert code != 0
    assert "must be an existing directory on disk" in json.dumps(output)
    assert not fixture["conf"].exists()
