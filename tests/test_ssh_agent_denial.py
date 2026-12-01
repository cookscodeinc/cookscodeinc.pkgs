# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Protect the opt-in inbound SSH denial and validation contract."""

from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined

ROLE = Path(__file__).resolve().parents[1] / "roles/ssh"


def test_ssh_denial_is_explicit_and_opt_in() -> None:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["ssh_deny_users"] == []
    environment = Environment(undefined=StrictUndefined, autoescape=False)
    template = environment.from_string((ROLE / "templates/sshd_config.j2").read_text())
    context = {
        **defaults,
        "ansible_fqdn": "fixture.invalid",
        "ssh_directory": {"conf": "/etc/ssh"},
        "ssh_file": {
            "pid": "/run/sshd.pid",
            "sftp_server": "/usr/lib/openssh/sftp-server",
        },
    }
    assert "DenyUsers" not in template.render(**context)
    context["ssh_deny_users"] = ["chat-gpt", "ai-agent-worker"]
    rendered = template.render(**context)
    assert rendered.splitlines().count("DenyUsers chat-gpt ai-agent-worker") == 1
    tasks = yaml.safe_load((ROLE / "tasks/configure/01_seed.yml").read_text())
    assert tasks[0]["ansible.builtin.assert"]["that"]
    assert tasks[2]["ansible.builtin.template"]["validate"] == "/usr/sbin/sshd -t -f %s"
