# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The certbot role: neutral defaults, DNS-01 on Cloudflare only, the token root-only and never logged."""

from pathlib import Path

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "certbot"


def load(relative: str):
    return yaml.safe_load((ROLE / relative).read_text(encoding="utf-8"))


def test_defaults_name_no_site_and_specs_match() -> None:
    defaults = load("defaults/main.yml")
    assert defaults["certbot_email"] == ""
    assert defaults["certbot_certificates"] == []
    assert defaults["certbot_dns_cloudflare_api_token"] == ""
    assert defaults["certbot_staging"] is False
    spec = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert sorted(spec) == sorted(defaults)
    assert spec["certbot_dns_cloudflare_api_token"]["no_log"] is True


def test_token_is_stored_root_only_and_never_logged() -> None:
    install = load("tasks/state/install.yml")
    stored = next(
        task
        for task in install
        if task["name"].startswith("Store the Cloudflare token")
    )
    assert stored["no_log"] is True
    assert stored["ansible.builtin.copy"]["mode"] == "0600"
    assert stored["ansible.builtin.copy"]["owner"] == "root"
    checks = load("tasks/preflight/02_inputs.yml")
    token_check = next(task for task in checks if "token" in task["name"])
    assert token_check["no_log"] is True


def test_certificates_come_only_from_the_cloudflare_dns_challenge() -> None:
    install = (ROLE / "tasks/state/install.yml").read_text(encoding="utf-8")
    assert "'--dns-cloudflare'" in install
    assert "'--keep-until-expiring'" in install
    for other in ("--standalone", "--webroot", "--nginx", "--apache", "--manual"):
        assert other not in install


def test_absent_keeps_the_certificates() -> None:
    uninstall = (ROLE / "tasks/state/uninstall.yml").read_text(encoding="utf-8")
    assert "certbot delete" not in uninstall and '"delete"' not in uninstall
    teardown = (ROLE / "tasks/state/teardown.yml").read_text(encoding="utf-8")
    assert '"delete"' in teardown
