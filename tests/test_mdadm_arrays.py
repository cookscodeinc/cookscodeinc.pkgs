# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""mdadm arrays, run end to end against stand-ins.

The role's array tasks run through ansible-playbook with mdadm, lsblk, wipefs, blkid, mkfs and the initramfs tool
replaced by recording scripts (mkfs too, to prove it never runs), on disk files reached through a by-id style folder.
Creating an array erases disks, so every refusal must create nothing and leave mdadm.conf as it was. Never skips.
"""

import os
import pty
import select
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/mdadm"
PLAYBOOK = Path(sys.executable).parent / "ansible-playbook"
if not PLAYBOOK.exists():
    PLAYBOOK = Path(shutil.which("ansible-playbook") or "ansible-playbook")
AS_ROOT = ROOT / "tests/data/bin/python-as-root"

SUDO = """#!/bin/sh
while [ $# -gt 0 ]; do
  case "$1" in -u|-p) shift 2;; -*) shift;; *) break;; esac
done
exec "$@"
"""
# Arrays live in $FAKE_MD_STATE/<name> (one line: the member devices).
MDADM = """#!/bin/sh
echo "$*" >> "$FAKE_LOG"
S="$FAKE_MD_STATE"
case "$1" in
  --detail)
    case "$2" in
      --export) n=$(basename "$3"); [ -f "$S/$n" ] || exit 1; i=0
        for d in $(cat "$S/$n"); do echo "MD_DEVICE_dev${i}_DEV=$d"; i=$((i+1)); done; echo "MD_LEVEL=raid1"; exit 0;;
      --brief) n=$(basename "$3"); [ -f "$S/$n" ] || exit 1
        case "$n" in md-uuid-*) u="${n#md-uuid-}";; *) u="aaaa1111:bbbb2222:cccc3333:$n";; esac
        echo "ARRAY /dev/md/$n metadata=1.2 name=host:$n UUID=$u"; exit 0;;
      --scan) for f in "$S"/*; do [ -f "$f" ] && echo "ARRAY /dev/md/$(basename "$f") metadata=1.2"; done; exit 0;;
    esac;;
  --create) n=$(basename "$2"); shift 2; devs=""
    for a; do case "$a" in --*) ;; *) devs="$devs $a";; esac; done; echo $devs > "$S/$n"; exit 0;;
  --examine) grep -qx -- "$3" "$FAKE_MEMBERS" 2>/dev/null && exit 0; exit 1;;
esac
exit 1
"""
LSBLK = """#!/bin/sh
echo "lsblk $*" >> "$FAKE_LOG"
for last; do :; done
case "$*" in
  *"--output TYPE"*) t=$(grep -E "^$last " "$FAKE_TYPES" 2>/dev/null | cut -d' ' -f2); echo "${t:-disk}";;
  *"--output MOUNTPOINTS"*) grep -E "^$last " "$FAKE_MOUNTED" 2>/dev/null | cut -d' ' -f2; echo "";;
  *"--output NAME"*) basename "$last"; grep -E "^$last " "$FAKE_PARTS" 2>/dev/null | cut -d' ' -f2;;
  *"--output SIZE"*) echo 2000398934016;;
esac
"""
WIPEFS = """#!/bin/sh
echo "wipefs $*" >> "$FAKE_LOG"
for last; do :; done
grep -E "^$last " "$FAKE_SIGS" 2>/dev/null | cut -d' ' -f2-
"""
RECORD = """#!/bin/sh
echo "$(basename "$0") $*" >> "$FAKE_LOG"
"""
BLKID = """#!/bin/sh
for last; do :; done
grep -q "mkfs.ext4 -L .* $last" "$FAKE_LOG" && echo "f00dfeed-0000-4000-8000-000000000001"
exit 0
"""


def executable(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def at_a_terminal(
    argv: list[str], cwd: Path, env: dict, answer: str
) -> tuple[int, str]:
    """Run argv on a pseudo-terminal and type answer once the DANGER prompt appears, like a person would."""
    pid, fd = pty.fork()
    if pid == 0:  # child
        os.chdir(cwd)
        os.execvpe(argv[0], argv, env)
    out, typed = b"", False
    while True:
        ready, _, _ = select.select([fd], [], [], 120)
        if not ready:
            os.kill(pid, 9)
            break
        try:
            chunk = os.read(fd, 65536)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
        if not typed and b"press Enter" in out:
            # Ansible clears typed-ahead input when the prompt opens; type after it is ready, as a person would.
            time.sleep(1.5)
            os.write(fd, answer.encode() + b"\r")
            typed = True
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status), out.decode(errors="replace").replace(
        "\r\n", "\n"
    )


def disks(tmp: Path, *names: str) -> list[str]:
    """Disk files (tmp/dev/sdX) reached through by-id links (tmp/by-id/ata-X), like /dev/disk/by-id."""
    (tmp / "dev").mkdir(exist_ok=True)
    (tmp / "by-id").mkdir(exist_ok=True)
    out = []
    for name in names:
        (tmp / "dev" / name).write_text("")
        link = tmp / "by-id" / f"ata-DISK_{name}"
        if not link.exists():
            link.symlink_to(tmp / "dev" / name)
        out.append(str(link))
    return out


def run(  # noqa: PLR0913
    tmp: Path,
    tasks_from: str,
    variables: dict,
    *,
    types: str = "",
    mounted: str = "",
    parts: str = "",
    sigs: str = "",
    members: str = "",
    answer: str | None = None,
) -> tuple[int, str, list[str]]:
    bindir = tmp / "bin"
    bindir.mkdir(exist_ok=True)
    for name, text in (
        ("sudo", SUDO),
        ("mdadm", MDADM),
        ("lsblk", LSBLK),
        ("wipefs", WIPEFS),
        ("blkid", BLKID),
        ("mkfs.ext4", RECORD),
        ("mkfs.xfs", RECORD),
        ("update-initramfs", RECORD),
    ):
        executable(bindir / name, text)
    (tmp / "md").mkdir(exist_ok=True)
    (tmp / "etc").mkdir(exist_ok=True)
    for name, text in (
        ("types", types),
        ("mounted", mounted),
        ("parts", parts),
        ("sigs", sigs),
        ("members", members),
    ):
        (tmp / name).write_text(text)
    log = tmp / "log"
    log.write_text("")
    play = [
        {
            "hosts": "localhost",
            "gather_facts": False,
            "tasks": [
                {
                    "ansible.builtin.include_role": {
                        "name": "mdadm",
                        "tasks_from": tasks_from,
                    }
                }
            ],
        }
    ]
    (tmp / "play.yml").write_text(yaml.safe_dump(play))
    extra = {
        "mdadm_device_prefix": str(tmp / "by-id") + "/",
        "mdadm_configuration_directory": str(tmp / "etc"),
        "mdadm_initramfs_command_override": [str(bindir / "update-initramfs"), "-u"],
        "mdadm_create_allowed": True,
        **variables,
    }
    env = {
        **os.environ,
        "PATH": f"{bindir}:{PLAYBOOK.parent}:{os.environ['PATH']}",
        "ANSIBLE_ROLES_PATH": str(ROOT / "roles"),
        "ANSIBLE_BECOME_EXE": str(bindir / "sudo"),
        "ANSIBLE_LOCALHOST_WARNING": "False",
        "ANSIBLE_NOCOLOR": "1",
        "FAKE_LOG": str(log),
        "FAKE_MD_STATE": str(tmp / "md"),
        "FAKE_TYPES": str(tmp / "types"),
        "FAKE_MOUNTED": str(tmp / "mounted"),
        "FAKE_PARTS": str(tmp / "parts"),
        "FAKE_SIGS": str(tmp / "sigs"),
        "FAKE_MEMBERS": str(tmp / "members"),
    }
    argv = [
        str(PLAYBOOK),
        "-i",
        "localhost,",
        "-c",
        "local",
        "-e",
        "ansible_python_interpreter=" + str(AS_ROOT),
        "-e",
        yaml.safe_dump(extra, default_flow_style=True).strip(),
        str(tmp / "play.yml"),
    ]
    if answer is not None:
        code, out = at_a_terminal(argv, tmp, env, answer)
        return code, out, log.read_text().splitlines()
    result = subprocess.run(
        argv,
        cwd=tmp,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    return (
        result.returncode,
        result.stdout + result.stderr,
        log.read_text().splitlines(),
    )


def mirror(devices: list[str], **extra: object) -> dict:
    return {"mdadm_array": {"name": "vmstore", "level": 1, "devices": devices, **extra}}


def conf(tmp: Path) -> str:
    path = tmp / "etc" / "mdadm.conf"
    return path.read_text() if path.exists() else ""


def changes(log: list[str]) -> list[str]:
    return [
        line
        for line in log
        if line.split()[0] in ("--create", "mkfs.ext4", "mkfs.xfs", "update-initramfs")
    ]


def test_a_missing_array_is_not_created_without_approval(tmp_path: Path) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    code, out, log = run(tmp_path, "configure/01_array", mirror(devices))
    assert code != 0 and "create_approved" in out and "Nothing was changed" in out
    assert changes(log) == [] and conf(tmp_path) == ""


def test_an_approved_mirror_is_created_on_blank_disks_then_left_alone(
    tmp_path: Path,
) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc" / "mdadm.conf").write_text(
        "# kept\nARRAY /dev/md0 metadata=1.2 UUID=1111:2222:3333:4444\n"
    )
    code, out, log = run(
        tmp_path,
        "configure/01_array",
        mirror(devices, create_approved=True),
        answer="vmstore",
    )
    assert code == 0, out
    assert "DANGER" in out and "2000398934016 bytes" in out and devices[0] in out
    resolved = [str(tmp_path / "dev" / "sdb"), str(tmp_path / "dev" / "sdc")]
    assert changes(log) == [
        "--create /dev/md/vmstore --run --level=1 --raid-devices=2 --metadata=1.2 --name=vmstore "
        + " ".join(resolved),
        "update-initramfs -u",
    ]
    assert conf(tmp_path) == (
        "# kept\nARRAY /dev/md0 metadata=1.2 UUID=1111:2222:3333:4444\n"
        "ARRAY /dev/md/vmstore metadata=1.2 name=host:vmstore UUID=aaaa1111:bbbb2222:cccc3333:vmstore\n"
    )
    assert (
        "never makes filesystems" in out
    )  # no mkfs: cookscodeinc.utils.filesystem does that

    code, out, log = run(
        tmp_path, "configure/01_array", mirror(devices, create_approved=True)
    )  # no terminal
    assert code == 0, out
    assert (
        changes(log) == []
    )  # adopted: never created again, no filesystem, no initramfs
    assert "changed=0" in out
    assert "About to ERASE" not in out  # adopting never pauses


@pytest.mark.parametrize("answer", ["", "yes", "y", "VMSTORE", "vmstor"])
def test_any_other_answer_creates_nothing(tmp_path: Path, answer: str) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    code, out, log = run(
        tmp_path,
        "configure/01_array",
        mirror(devices, create_approved=True),
        answer=answer,
    )
    assert code != 0, out
    assert "was not confirmed" in out
    assert changes(log) == []
    assert conf(tmp_path) == ""


def test_a_run_with_no_terminal_creates_nothing(tmp_path: Path) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    code, out, log = run(
        tmp_path, "configure/01_array", mirror(devices, create_approved=True)
    )
    assert code != 0, out
    assert "was not confirmed" in out
    assert changes(log) == []


@pytest.mark.parametrize(
    "case", ["signature", "mounted", "partition", "raid_member", "not_a_disk"]
)
def test_a_disk_with_anything_on_it_stops_the_run_and_changes_nothing(
    tmp_path: Path, case: str
) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    sdc = str(tmp_path / "dev" / "sdc")
    kwargs = {
        "signature": {"sigs": f"{sdc} 0x438 ext4 [filesystem]\n"},
        "mounted": {"mounted": f"{sdc} /mnt/old\n"},
        "partition": {"parts": f"{sdc} sdc1\n"},
        "raid_member": {"members": f"{sdc}\n"},
        "not_a_disk": {"types": f"{sdc} rom\n"},
    }[case]
    code, out, log = run(
        tmp_path, "configure/01_array", mirror(devices, create_approved=True), **kwargs
    )
    assert code != 0, out
    assert "is not a blank disk" in out and "Nothing was changed" in out
    assert changes(log) == [] and conf(tmp_path) == ""


def test_an_existing_array_is_adopted_and_never_changed(tmp_path: Path) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    (tmp_path / "md").mkdir()
    (tmp_path / "md" / "vmstore").write_text(f"{tmp_path}/dev/sdb {tmp_path}/dev/sdc\n")
    # Its disks carry RAID superblocks and a filesystem: an existing array is never checked as blank or rebuilt.
    code, out, log = run(
        tmp_path,
        "configure/01_array",
        mirror(devices, create_approved=True),
        members=f"{tmp_path}/dev/sdb\n{tmp_path}/dev/sdc\n",
    )
    assert code == 0, out
    assert [
        line for line in changes(log) if not line.startswith("update-initramfs")
    ] == []
    assert "never changes an existing array" in out
    assert "UUID=aaaa1111:bbbb2222:cccc3333:vmstore" in conf(
        tmp_path
    )  # recorded so it assembles at boot


def test_listed_devices_missing_from_an_existing_array_are_reported_not_added(
    tmp_path: Path,
) -> None:
    devices = disks(tmp_path, "sdb", "sdc", "sdd")
    (tmp_path / "md").mkdir()
    (tmp_path / "md" / "vmstore").write_text(f"{tmp_path}/dev/sdb {tmp_path}/dev/sdc\n")
    code, out, log = run(
        tmp_path, "configure/01_array", mirror(devices[:1] + devices[2:])
    )
    assert code == 0, out
    assert "listed devices not in the array" in out and f"{tmp_path}/dev/sdd" in out
    assert [
        line for line in log if line.startswith("--add") or line.startswith("--create")
    ] == []


def test_a_listed_device_that_does_not_exist_stops_the_run(tmp_path: Path) -> None:
    devices = [*disks(tmp_path, "sdb"), str(tmp_path / "by-id" / "ata-DISK_missing")]
    code, _out, log = run(
        tmp_path, "configure/01_array", mirror(devices, create_approved=True)
    )
    assert code != 0
    assert changes(log) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"devices": ["/dev/sdb", "/dev/sdc"]},  # not by-id
        {"devices": ["ONE"]},  # too few
        {"level": 0},  # level not offered
        {"level": 5},  # too few devices for 5
        {"name": "bad name!"},
        {
            "filesystem": {"type": "ext4", "label": "x"}
        },  # filesystems are not this role's job
    ],
)
def test_unsafe_settings_are_refused_before_anything_runs(
    tmp_path: Path, bad: dict
) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    array = {"name": "vmstore", "level": 1, "devices": devices, **bad}
    if array["devices"] == ["ONE"]:
        array["devices"] = devices[:1]
    code, out, log = run(tmp_path, "preflight/02_arrays", {"mdadm_arrays": [array]})
    assert code != 0, out
    assert changes(log) == []


def test_a_device_in_two_arrays_is_refused(tmp_path: Path) -> None:
    devices = disks(tmp_path, "sdb", "sdc", "sdd")
    arrays = [
        {"name": "a", "level": 1, "devices": devices[:2]},
        {"name": "b", "level": 1, "devices": devices[1:]},
    ]
    code, out, _log = run(tmp_path, "preflight/02_arrays", {"mdadm_arrays": arrays})
    assert code != 0 and "only once" in out


def test_uninstall_refuses_while_an_array_is_active(tmp_path: Path) -> None:
    (tmp_path / "md").mkdir()
    (tmp_path / "md" / "md0").write_text("/dev/nvme0n1 /dev/nvme1n1\n")
    code, out, _log = run(tmp_path, "state/uninstall", {"mdadm_service": "mdmonitor"})
    assert code != 0 and "active array" in out and "Nothing was changed" in out


def test_defaults_hold_no_disks_and_the_service_is_the_monitor() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["mdadm_arrays"] == []
    assert defaults["mdadm_device_prefix"] == "/dev/disk/by-id/"
    for os_vars in ("debian", "redhat"):
        assert (
            yaml.safe_load((ROLE / f"vars/{os_vars}.yml").read_text())["mdadm_service"]
            == "mdmonitor"
        )
    specs = yaml.safe_load((ROLE / "meta/argument_specs.yml").read_text())[
        "argument_specs"
    ]["main"]["options"]
    for name, value in defaults.items():
        assert specs[name]["default"] == value, name


# --- arrays an installer made (/dev/md0, named host:0), adopted by RAID UUID ---

MD0 = "a1093273:785ce0bd:4b02c535:3ee64f2f"


def adopted(devices: list[str], **extra: object) -> dict:
    return {
        "mdadm_array": {
            "name": "0",
            "level": 1,
            "uuid": MD0,
            "devices": devices,
            **extra,
        }
    }


def test_an_installer_array_is_adopted_by_uuid_and_its_conf_line_kept_as_it_is(
    tmp_path: Path,
) -> None:
    devices = disks(tmp_path, "nvme0n1p1", "nvme1n1p1")
    (tmp_path / "md").mkdir()
    (tmp_path / "md" / f"md-uuid-{MD0}").write_text(
        f"{tmp_path}/dev/nvme0n1p1 {tmp_path}/dev/nvme1n1p1\n"
    )
    (tmp_path / "etc").mkdir()
    original = f"# installer\nARRAY /dev/md0 metadata=1.2 name=host-a:0 UUID={MD0}\n"
    (tmp_path / "etc" / "mdadm.conf").write_text(original)
    code, out, log = run(
        tmp_path,
        "configure/01_array",
        adopted(devices, create_approved=True),
        members=f"{tmp_path}/dev/nvme0n1p1\n{tmp_path}/dev/nvme1n1p1\n",
    )
    assert code == 0, out
    assert changes(log) == []  # nothing created, no filesystem, no initramfs
    assert conf(tmp_path) == original  # the existing line is never rewritten
    assert "changed=0" in out


def test_an_array_listed_by_uuid_is_never_created(tmp_path: Path) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    code, out, log = run(
        tmp_path, "configure/01_array", adopted(devices, create_approved=True)
    )
    assert code != 0 and "never created" in out and "Nothing was changed" in out
    assert changes(log) == [] and conf(tmp_path) == ""


def test_a_malformed_raid_uuid_is_refused(tmp_path: Path) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    array = {"name": "0", "level": 1, "uuid": "not-a-uuid", "devices": devices}
    code, out, _log = run(tmp_path, "preflight/02_arrays", {"mdadm_arrays": [array]})
    assert code != 0, out


def test_a_play_that_does_not_allow_creating_only_warns(tmp_path: Path) -> None:
    devices = disks(tmp_path, "sdb", "sdc")
    code, out, log = run(
        tmp_path,
        "configure/01_array",
        {**mirror(devices, create_approved=True), "mdadm_create_allowed": False},
    )
    assert code == 0, out
    assert "does not exist. This play does not create arrays" in out
    assert "About to ERASE" not in out
    assert changes(log) == []
    assert conf(tmp_path) == ""


def test_the_default_play_never_creates() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["mdadm_create_allowed"] is False


def test_teardown_refuses_while_an_array_is_active_and_keeps_the_config(
    tmp_path: Path,
) -> None:
    (tmp_path / "md").mkdir()
    (tmp_path / "md" / "md0").write_text("/dev/nvme0n1 /dev/nvme1n1\n")
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc" / "mdadm.conf").write_text("ARRAY /dev/md0 UUID=1:2:3:4\n")
    code, out, _ = run(tmp_path, "state/teardown", {"mdadm_service": "mdmonitor"})
    assert code != 0 and "active array" in out
    assert conf(tmp_path) == "ARRAY /dev/md0 UUID=1:2:3:4\n"


def test_the_role_uses_the_state_layout() -> None:
    tasks = ROLE / "tasks"
    assert sorted(p.name for p in (tasks / "state").iterdir()) == [
        "install.yml",
        "teardown.yml",
        "uninstall.yml",
    ]
    assert (
        not (tasks / "install.yml").exists() and not (tasks / "uninstall.yml").exists()
    )
