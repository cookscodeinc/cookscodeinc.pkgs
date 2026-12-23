# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for the xfce role: role pattern layout and the in-session screen locker.

The locker fix (decided): light-locker switches to a lightdm greeter on a separate display (VT) to lock,
and on one workstation (NVIDIA) the switch back after unlocking left a black screen. xfce_screen_locker installs
xfce4-screensaver, which locks inside the session, and removes light-locker. --tags=xfce_screen_locker runs only
that part, so the owner's theme, fonts, autostart entries and running window manager are left alone.
"""

from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/xfce"
TAG = "xfce_screen_locker"


def load(relative: str) -> Any:
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def named(tasks: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next(task for task in tasks if task["name"] == name)


def test_main_dispatches_to_the_state_files() -> None:
    main = load("tasks/main.yml")
    assert (
        named(main, "Install Xfce")["ansible.builtin.include_tasks"]
        == "state/install.yml"
    )
    assert (
        named(main, "Uninstall Xfce")["ansible.builtin.include_tasks"]
        == "state/uninstall.yml"
    )
    assert (
        named(main, "Teardown Xfce")["ansible.builtin.include_tasks"]
        == "state/teardown.yml"
    )
    assert (
        not (ROLE / "tasks/install.yml").exists()
        and not (ROLE / "tasks/uninstall.yml").exists()
    )


def test_preflight_runs_before_every_state_and_under_the_tag() -> None:
    """tasks/preflight (decided): checks guard install, uninstall and teardown; imported so the tag
    reaches the steps and --tags=xfce_screen_locker runs them too."""
    main = load("tasks/main.yml")
    files = [
        task.get("ansible.builtin.import_tasks")
        or task.get("ansible.builtin.include_tasks")
        for task in main
    ]
    at = files.index("preflight/main.yml")
    assert "when" not in main[at] and main[at]["tags"] == [TAG]
    assert at < min(
        i for i, name in enumerate(files) if name and name.startswith("state/")
    )
    steps = [
        task["ansible.builtin.import_tasks"]
        for task in load("tasks/preflight/main.yml")
    ]
    assert steps == ["01_state.yml", "02_screen_locker.yml", "03_user.yml"]
    state = load("tasks/preflight/01_state.yml")[0]["ansible.builtin.assert"]
    assert state["that"] == ["xfce_state in ['present', 'absent', 'teardown']"]
    locker = load("tasks/preflight/02_screen_locker.yml")
    assert (
        "in ['', 'xfce4-screensaver']" in locker[0]["ansible.builtin.assert"]["that"][0]
    )
    user = load("tasks/preflight/03_user.yml")[0]
    assert user["ansible.builtin.getent"]["fail_key"] is True
    assert user["when"] == "xfce_state == 'present'"


def test_install_runs_the_configure_phases_in_order() -> None:
    install = load("tasks/state/install.yml")
    assert (
        named(install, "Configure Xfce")["ansible.builtin.include_tasks"]
        == "configure/main.yml"
    )
    phases = [
        task["ansible.builtin.include_tasks"]
        for task in load("tasks/configure/main.yml")
    ]
    files = [phase if isinstance(phase, str) else phase["file"] for phase in phases]
    assert files == [
        "01_xfconf.yml",
        "02_autostart.yml",
        "03_screen_locker.yml",
        "04_session_reload.yml",
    ]
    for name in files:
        assert (ROLE / "tasks/configure" / name).is_file()


def test_the_locker_tag_reaches_only_the_locker_tasks() -> None:
    """--tags=xfce_screen_locker: OS vars, the install and configure includes, then only the locker file."""
    main = load("tasks/main.yml")
    assert TAG in named(main, "Load Xfce OS-specific variables")["tags"]
    assert TAG in named(main, "Install Xfce")["tags"]
    install = load("tasks/state/install.yml")
    assert TAG in named(install, "Configure Xfce")["tags"]
    assert "tags" not in named(install, "Install Xfce packages")
    configure = load("tasks/configure/main.yml")
    locker = named(configure, "Set up the in-session screen locker")
    assert locker["tags"] == [TAG]
    assert locker["ansible.builtin.include_tasks"]["apply"]["tags"] == [TAG]
    assert "xfce_screen_locker | default('') | length > 0" in locker["when"]
    for task in configure:
        if task is not locker:
            assert "tags" not in task, task["name"]


def test_the_locker_installs_xfce4_screensaver_and_removes_light_locker() -> None:
    tasks = load("tasks/configure/03_screen_locker.yml")
    install = named(tasks, "Install the in-session screen locker")[
        "ansible.builtin.package"
    ]
    remove = named(
        tasks, "Remove the screen locker that switches to a separate display"
    )["ansible.builtin.package"]
    assert install == {"name": "{{ xfce_screen_locker_pkg_names }}", "state": "present"}
    assert remove == {"name": "{{ xfce_vt_locker_pkg_names }}", "state": "absent"}
    for family in ("debian", "redhat"):
        names = load(f"vars/{family}.yml")
        assert names["xfce_os_screen_locker_pkg_names"] == ["xfce4-screensaver"]
        assert names["xfce_os_vt_locker_pkg_names"] == ["light-locker"]
        assert all(key.startswith("xfce_os_") for key in names)


def test_the_locker_is_off_unless_chosen() -> None:
    assert load("defaults/main.yml")["xfce_screen_locker"] == ""
    spec = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert spec["xfce_screen_locker"]["choices"] == ["", "xfce4-screensaver"]
    assert spec["xfce_screen_locker"]["default"] == ""
    assert spec["xfce_state"]["choices"] == ["present", "absent", "teardown"]
    variables = (ROLE / "vars/main.yml").read_text(encoding="utf-8")
    assert "(xfce_screen_locker | default('') == 'xfce4-screensaver')" in variables


def test_absent_and_teardown_remove_only_what_the_role_installed() -> None:
    uninstall = load("tasks/state/uninstall.yml")
    locker = named(uninstall, "Remove the in-session screen locker the role installed")
    assert locker["ansible.builtin.package"]["state"] == "absent"
    assert "xfce_screen_locker | default('') | length > 0" in locker["when"]
    teardown = load("tasks/state/teardown.yml")
    assert teardown[0]["ansible.builtin.include_tasks"] == "uninstall.yml"
    for name in ("uninstall.yml", "teardown.yml"):
        assert "vt_locker" not in (ROLE / "tasks/state" / name).read_text(
            encoding="utf-8"
        )


def test_autostart_names_use_the_lower_filter() -> None:
    """The old task used the non-existent 'lowercase' filter, so any autostart entry failed to render."""
    for path in (ROLE / "tasks").rglob("*.yml"):
        assert "| lowercase" not in path.read_text(encoding="utf-8"), path


def test_every_loop_names_its_variable() -> None:
    for path in sorted((ROLE / "tasks").rglob("*.yml")):
        for task in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
            if "loop" in task or "with_first_found" in task:
                control = task.get("loop_control", {})
                assert control.get("loop_var") and control.get(
                    "label"
                ), f"{path}: {task['name']}"
