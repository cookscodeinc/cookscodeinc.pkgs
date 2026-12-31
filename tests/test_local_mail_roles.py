# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check the reusable private mail service configuration contract."""

from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[1] / "roles"
ADDRESS = "billing@example.invalid"
ALIAS = "accounts@example.invalid"


def render(role: str, template: str, **variables: object) -> str:
    """Render role templates using defaults and synthetic fixture data."""
    directory = ROOT / role
    defaults = yaml.safe_load((directory / "defaults/main.yml").read_text())
    defaults.update(variables)
    return (
        Environment(undefined=StrictUndefined, keep_trailing_newline=True)
        .from_string((directory / "templates" / template).read_text())
        .render(**defaults)
    )


def test_postfix_local_delivery_only() -> None:
    """Require loopback, explicit recipients, and no external transport."""
    config = render("postfix", "main.cf.j2")
    assert "inet_interfaces = loopback-only" in config
    assert "mydestination =\n" in config
    assert "smtpd_relay_restrictions = reject_unauth_destination" in config
    assert "smtpd_reject_unlisted_recipient = yes" in config
    assert "default_transport = error:External delivery disabled" in config
    assert "relay_transport = error:External delivery disabled" in config
    assert "virtual_transport = lmtp:unix:private/dovecot-lmtp" in config
    assert "proxy:texthash:" in config


def test_postfix_explicit_maps() -> None:
    """Only specified mailboxes and aliases appear in recipient tables."""
    boxes = render("postfix", "mailboxes.j2", postfix_mailboxes=[ADDRESS])
    aliases = render("postfix", "aliases.j2", postfix_aliases={ALIAS: ADDRESS})
    assert f"{ADDRESS} 1" in boxes
    assert f"{ALIAS} {ADDRESS}" in aliases
    assert "@example.invalid 1" not in boxes.splitlines()
    assert "unknown@example.invalid" not in boxes + aliases


def test_dovecot_tls_and_explicit_users() -> None:
    """Require TLS and restrict lookups to the dedicated virtual identity."""
    identity = {"uid": 501, "group": 502}
    config = render(
        "dovecot",
        "dovecot.conf.j2",
        dovecot_vmail_account=identity,
        dovecot_tls_cert="/example/cert.pem",
        dovecot_tls_key="/example/key.pem",
    )
    assert "listen = 127.0.0.1" in config
    assert "ssl = required" in config
    assert "ssl_min_protocol = TLSv1.2" in config
    assert "port = 0" in config
    assert "port = 993" in config
    assert "first_valid_uid = 501" in config
    assert "last_valid_uid = 501" in config
    assert config.count("driver = passwd-file") == 2
    assert "unix_listener /var/spool/postfix/private/dovecot-lmtp" in config
    assert "mode = 0600" in config
    users = render(
        "dovecot",
        "users.j2",
        dovecot_vmail_account=identity,
        dovecot_mailboxes={ADDRESS: "{SHA512-CRYPT}$6$fixture"},
    )
    assert users.strip() == (
        f"{ADDRESS}:{{SHA512-CRYPT}}$6$fixture:501:502::"
        "/var/vmail/example.invalid/billing"
    )


def test_mail_data_is_not_removed() -> None:
    """Normal removal and teardown must preserve the mailbox and spool."""
    for role in ("postfix", "dovecot"):
        tasks = ROOT / role / "tasks/state"
        uninstall = (tasks / "uninstall.yml").read_text()
        teardown = (tasks / "teardown.yml").read_text()
        assert "purge: false" in uninstall
        assert "autoremove: false" in uninstall
        assert "/var/vmail" not in teardown
        assert "/var/spool/postfix" not in teardown
