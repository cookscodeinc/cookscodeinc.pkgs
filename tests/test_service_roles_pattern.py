# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks for cups, prometheus and rdiff_backup after the role pattern cleanup (decided, batch 2):
preflight before every state, the three lifecycle states, privileged tasks that raise their own privileges, and
teardown that removes what the role created but never the user's backups."""

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("cups", "prometheus", "rdiff_backup")
MODULES = (
    "ansible.builtin.package",
    "ansible.builtin.systemd",
    "ansible.builtin.template",
    "ansible.builtin.apt",
)


def load(relative: str) -> Any:
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


def tasks(role: str, relative: str) -> list[dict[str, Any]]:
    return load(f"roles/{role}/tasks/{relative}") or []


@pytest.mark.parametrize("role", ROLES)
def test_preflight_runs_before_every_state(role: str) -> None:
    main = tasks(role, "main.yml")
    names = [
        t.get("ansible.builtin.import_tasks")
        or t.get("ansible.builtin.include_tasks")
        or ""
        for t in main
    ]
    for state in ("install", "uninstall", "teardown"):
        assert names.index("preflight/main.yml") < names.index(f"state/{state}.yml")
    assert (
        tasks(role, "preflight/main.yml")[0]["ansible.builtin.import_tasks"]
        == "01_state.yml"
    )


@pytest.mark.parametrize("role", ROLES)
def test_the_three_states_are_accepted(role: str) -> None:
    spec = load(f"roles/{role}/meta/argument_specs.yml")["argument_specs"]["main"][
        "options"
    ]
    assert spec[f"{role}_state"]["choices"] == ["present", "absent", "teardown"]


@pytest.mark.parametrize("role", ROLES)
def test_privileged_tasks_raise_their_own_privileges(role: str) -> None:
    files = sorted((ROOT / f"roles/{role}/tasks").rglob("*.yml"))
    for path in files:
        for task in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
            if any(module in task for module in MODULES):
                assert task.get("become") is True, (path.name, task["name"])


def test_cups_keeps_server_and_client_modes() -> None:
    configure = tasks("cups", "configure/main.yml")
    assert [t["when"] for t in configure] == [
        "cups_server | bool",
        "not cups_server | bool",
    ]


def test_prometheus_keeps_metrics_on_absent_and_removes_them_on_teardown() -> None:
    uninstall = yaml.safe_dump(tasks("prometheus", "state/uninstall.yml"))
    assert "prometheus_data_dir" not in uninstall
    teardown = tasks("prometheus", "state/teardown.yml")
    assert any(
        t.get("ansible.builtin.file", {}).get("path") == "{{ prometheus_data_dir }}"
        for t in teardown
    )


def test_prometheus_exporter_names_have_no_stray_commas() -> None:
    """The Debian list used to name exporters "mysql," and "postgresql,"."""
    for family in ("debian", "redhat"):
        for exporter in load(f"roles/prometheus/vars/{family}.yml")[
            "prometheus_os_exporters"
        ]:
            assert "," not in exporter["name"]


def test_rdiff_backup_never_removes_backups() -> None:
    for state in ("uninstall", "teardown"):
        for task in tasks("rdiff_backup", f"state/{state}.yml"):
            assert "ansible.builtin.file" not in task
