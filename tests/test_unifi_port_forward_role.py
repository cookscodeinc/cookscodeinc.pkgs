# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""unifi_port_forward: credentials and session never logged; always signs out; rules change only when they differ."""

from pathlib import Path
from typing import Any

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "unifi_port_forward"


def load(name: str) -> Any:
    return yaml.safe_load((ROLE / name).read_text("utf-8"))


def flatten(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for task in tasks:
        out.append(task)
        out.extend(flatten(task.get("block", [])))
        out.extend(flatten(task.get("always", [])))
    return out


def test_every_call_to_the_gateway_is_no_log() -> None:
    tasks = flatten(load("tasks/main.yml")) + load("tasks/rule.yml")
    calls = [t for t in tasks if "ansible.builtin.uri" in t]
    assert len(calls) >= 6
    assert all(t.get("no_log") is True for t in calls)
    keep = next(t for t in tasks if t["name"] == "Keep the session cookie and CSRF token")
    assert keep["no_log"] is True
    spec = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert spec["unifi_port_forward_password"]["no_log"] is True


def test_always_signs_out() -> None:
    block = next(t for t in load("tasks/main.yml") if "block" in t)
    assert [t["name"] for t in block["always"]] == ["Sign out of the gateway"]


def test_certificates_are_verified_by_default() -> None:
    assert load("defaults/main.yml")["unifi_port_forward_validate_certs"] is True
    calls = [t for t in flatten(load("tasks/main.yml")) + load("tasks/rule.yml") if "ansible.builtin.uri" in t]
    assert all("unifi_port_forward_validate_certs" in t["ansible.builtin.uri"]["validate_certs"] for t in calls)


def test_rules_are_matched_by_name_and_changed_only_when_different() -> None:
    rules = {t["name"]: t for t in load("tasks/rule.yml")}
    create = rules["Create {{ rule.name }}"]
    assert "__unifi_existing | length == 0" in create["when"]
    update = rules["Update {{ rule.name }}"]
    assert any("!= __unifi_wanted" in condition for condition in update["when"])
    delete = rules["Delete {{ rule.name }}"]
    assert "unifi_port_forward_state in ['absent', 'teardown']" in delete["when"]
    wanted = rules["Work out the change for {{ rule.name }}"]["ansible.builtin.set_fact"]["__unifi_wanted"]
    assert wanted["src"] == "{{ rule.src | default('any') }}"
    assert wanted["proto"] == "{{ rule.proto | default('tcp') }}"
