# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Guard the owner's role pattern (openldap, kerberos): how a role handles operating systems and states.

1. Native names per OS family live in vars/<os_family>.yml as <role>_os_* names, never in defaults: no role's
   defaults hold a mapping keyed by OS family (debian, redhat, archlinux, ...).
2. vars/main.yml turns the <role>_os_* names into the names the tasks use (openldap_pkg_names from
   openldap_os_*_pkg_names); every <role>_os_* name a vars file sets is used there.
3. tasks/main.yml loads vars/<os_family>.yml with include_vars and with_first_found on ansible_facts['os_family'].
4. The lifecycle lives in tasks/state/install.yml, uninstall.yml and teardown.yml, included from tasks/main.yml.
5. Preflight (decided): the checks that guard every state live in tasks/preflight/. Its main.yml includes
   numbered steps, 01_state.yml first (the <role>_state check every role has), then the role's own input checks
   (02_inputs.yml, ...). tasks/main.yml includes preflight/main.yml, with no when, before every state include, so a
   wrong input stops install, uninstall and teardown alike before anything changes. Preflight is not a configure
   step: nothing named 00_validate lives under tasks/configure (no exception).

Roles written before this check that do not follow it yet are listed in tests/data/role_pattern_exceptions.txt,
one "role: rule" per line. That list only shrinks: never add a line; bring the role to the pattern instead.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = ROOT / "roles"
FAMILIES = {"debian", "redhat", "archlinux", "suse", "alpine", "fedora", "ubuntu"}
LISTED = ROOT / "tests/data/role_pattern_exceptions.txt"


def roles() -> list[Path]:
    return sorted(
        role for role in ROLES.iterdir() if (role / "tasks/main.yml").is_file()
    )


def load(path: Path) -> object:
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None


def os_files(role: Path) -> list[Path]:
    return sorted(
        path for path in (role / "vars").glob("*.yml") if path.stem in FAMILIES
    )


def keyed_by_family(value: object) -> bool:
    if isinstance(value, dict):
        if value and set(map(str, value)) <= FAMILIES and len(value) > 1:
            return True
        return any(keyed_by_family(item) for item in value.values())
    if isinstance(value, list):
        return any(keyed_by_family(item) for item in value)
    return False


INCLUDES = (
    "ansible.builtin.include_tasks",
    "ansible.builtin.import_tasks",
    "include_tasks",
    "import_tasks",
)
STEP = re.compile(r"^0[1-9]_[a-z0-9_]+\.yml$")


def included(task: object) -> str | None:
    """The file a top-level task includes (include_tasks or import_tasks, plain or with file:)."""
    if not isinstance(task, dict):
        return None
    for key in INCLUDES:
        value = task.get(key)
        if isinstance(value, dict):
            value = value.get("file")
        if isinstance(value, str):
            return value
    return None


def preflight_problems(role: Path) -> set[str]:
    """Rule 5; empty when tasks/preflight is in place and runs before every state."""
    name = role.name
    if not (role / "tasks/preflight/main.yml").is_file():
        return {f"{name}: no tasks/preflight"}
    found: set[str] = set()
    steps = [included(task) for task in load(role / "tasks/preflight/main.yml") or []]
    if (
        not steps
        or steps[0] != "01_state.yml"
        or not all(step and STEP.match(step) for step in steps)
        or steps != sorted(steps)
        or not all((role / "tasks/preflight" / step).is_file() for step in steps if step)
    ):
        found.add(f"{name}: tasks/preflight steps are not numbered from 01_state.yml")
    tasks = load(role / "tasks/main.yml") or []
    files = [included(task) for task in tasks]
    states = [i for i, file in enumerate(files) if file and file.startswith("state/")]
    if "preflight/main.yml" not in files:
        found.add(f"{name}: tasks/main.yml does not include preflight/main.yml")
    else:
        at = files.index("preflight/main.yml")
        if "when" in tasks[at] or (states and at > min(states)):
            found.add(f"{name}: preflight/main.yml is not run before every state")
    return found


def broken() -> set[str]:
    found: set[str] = set()
    for role in roles():
        name = role.name
        defaults = load(role / "defaults/main.yml") or {}
        if any(keyed_by_family(value) for value in defaults.values()):
            found.add(f"{name}: os-family mapping in defaults")
        files = os_files(role)
        if files:
            combined = (
                (role / "vars/main.yml").read_text(encoding="utf-8")
                if (role / "vars/main.yml").is_file()
                else ""
            )
            if not combined:
                found.add(f"{name}: no vars/main.yml")
            for path in files:
                for key in load(path) or {}:
                    if not str(key).startswith(f"{name}_os_"):
                        found.add(f"{name}: vars/{path.name} name without {name}_os_")
                    elif combined and str(key) not in combined:
                        found.add(f"{name}: {key} unused in vars/main.yml")
            main = (role / "tasks/main.yml").read_text(encoding="utf-8")
            if not (
                "include_vars" in main
                and "with_first_found" in main
                and "os_family" in main
            ):
                found.add(f"{name}: tasks/main.yml does not load vars/<os_family>.yml")
        main = (role / "tasks/main.yml").read_text(encoding="utf-8")
        for state in ("install", "uninstall", "teardown"):
            if (
                not (role / "tasks/state" / f"{state}.yml").is_file()
                or f"state/{state}.yml" not in main
            ):
                found.add(f"{name}: no tasks/state/{state}.yml")
        found |= preflight_problems(role)
    return found


def listed() -> set[str]:
    lines = LISTED.read_text(encoding="utf-8").splitlines()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


def test_every_role_follows_the_pattern() -> None:
    new = sorted(broken() - listed())
    assert not new, (
        "These roles break the role pattern (see this test's docstring; copy openldap or kerberos). Bring the "
        f"role to the pattern; never add it to tests/data/role_pattern_exceptions.txt: {new}"
    )


def test_no_defaults_hold_an_os_family_mapping() -> None:
    """No exception for this one: OS-specific values belong in vars/<os_family>.yml."""
    mappings = sorted(
        line for line in broken() if line.endswith("os-family mapping in defaults")
    )
    assert not mappings, mappings


def test_no_validation_is_a_configure_step() -> None:
    """No exception for this one: the checks that guard every state live in tasks/preflight, not configure."""
    left = sorted(
        str(path.relative_to(ROOT))
        for path in ROLES.glob("*/tasks/configure/00_validate*.yml")
    )
    assert not left, f"Move these to tasks/preflight (01_state.yml, 02_inputs.yml, ...): {left}"


def test_the_exception_list_only_shrinks() -> None:
    fixed = sorted(listed() - broken())
    assert (
        not fixed
    ), f"Fixed: remove these lines from tests/data/role_pattern_exceptions.txt: {fixed}"
