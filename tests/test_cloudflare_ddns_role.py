# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""cloudflare_ddns: the token stays root-only and out of logs; records stay DNS-only; unchanged records are left alone."""

import importlib.machinery
import importlib.util
import tempfile
from pathlib import Path
from typing import Any

import jinja2
import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "cloudflare_ddns"


def load(name: str) -> Any:
    return yaml.safe_load((ROLE / name).read_text("utf-8"))


def updater() -> Any:
    loader = importlib.machinery.SourceFileLoader("cloudflare_ddns", str(ROLE / "files" / "cloudflare-ddns"))
    spec = importlib.util.spec_from_loader("cloudflare_ddns", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def render(name: str) -> str:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROLE / "templates")))
    variables = {
        "cloudflare_ddns_records": ["headscale.example.com"],
        "cloudflare_ddns_program": "/usr/local/libexec/cookscodeinc/cloudflare-ddns",
        "cloudflare_ddns_zone": "example.com",
        "cloudflare_ddns_ttl": 300,
        "cloudflare_ddns_token_file": "/etc/cookscodeinc/cloudflare-ddns/api_token",
        "cloudflare_ddns_interval": "5min",
    }
    return env.get_template(name).render(**variables)


def test_token_is_stored_root_only_and_never_logged() -> None:
    tasks = load("tasks/install.yml")
    store = next(t for t in tasks if t["name"] == "Store the API token root-only")
    assert store["no_log"] is True
    assert store["ansible.builtin.copy"]["mode"] == "0600"
    directory = next(t for t in tasks if t["name"] == "Keep the token directory root-only")
    assert directory["ansible.builtin.file"]["mode"] == "0700"
    check = next(t for t in load("tasks/main.yml") if t["name"] == "Require the API token")
    assert check["no_log"] is True
    spec = load("meta/argument_specs.yml")["argument_specs"]["main"]["options"]
    assert spec["cloudflare_ddns_api_token"]["no_log"] is True


def test_service_gets_the_token_as_a_credential_and_is_sandboxed() -> None:
    unit = render("cloudflare-ddns.service.j2")
    assert "LoadCredential=api_token:/etc/cookscodeinc/cloudflare-ddns/api_token" in unit
    exec_line = next(line for line in unit.splitlines() if line.startswith("ExecStart="))
    assert "token" not in exec_line
    for setting in ("DynamicUser=yes", "NoNewPrivileges=yes", "ProtectSystem=strict", "CapabilityBoundingSet="):
        assert setting in unit


class FakeCloudflare:
    def __init__(self, records: list[dict[str, Any]]) -> None:
        self.records = records
        self.writes: list[tuple[str, str, dict[str, Any]]] = []

    def call(self, token: str, method: str, path: str, query: Any = None, body: Any = None) -> Any:
        assert token == "t" * 40
        if path == "/zones":
            return [{"id": "zone1"}]
        if method == "GET":
            return [r for r in self.records if r["name"] == query["name"]]
        self.writes.append((method, path, body))
        return {}


def run(monkeypatch: pytest.MonkeyPatch, records: list[dict[str, Any]], address: str = "203.0.113.7") -> FakeCloudflare:
    module = updater()
    fake = FakeCloudflare(records)
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, "api_token").write_text("t" * 40 + "\n", "utf-8")
        monkeypatch.setenv("CREDENTIALS_DIRECTORY", directory)
        monkeypatch.setattr(module, "call", fake.call)
        monkeypatch.setattr(module, "public_ipv4", lambda: address)
        monkeypatch.setattr(
            "sys.argv", ["cloudflare-ddns", "--zone", "example.com", "--record", "headscale.example.com"]
        )
        assert module.main() == 0
    return fake


def test_creates_a_missing_record_dns_only(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = run(monkeypatch, [])
    assert len(fake.writes) == 1
    method, _, body = fake.writes[0]
    assert method == "POST"
    assert body["proxied"] is False
    assert body["content"] == "203.0.113.7"


def test_leaves_a_correct_record_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    record = {"id": "r1", "name": "headscale.example.com", "content": "203.0.113.7", "proxied": False, "ttl": 300}
    assert run(monkeypatch, [record]).writes == []


def test_fixes_a_changed_address_or_a_proxied_record(monkeypatch: pytest.MonkeyPatch) -> None:
    record = {"id": "r1", "name": "headscale.example.com", "content": "203.0.113.7", "proxied": True, "ttl": 300}
    fake = run(monkeypatch, [record], address="198.51.100.9")
    method, path, body = fake.writes[0]
    assert (method, path) == ("PATCH", "/zones/zone1/dns_records/r1")
    assert body["proxied"] is False
    assert body["content"] == "198.51.100.9"


def test_refuses_records_outside_the_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    module = updater()
    monkeypatch.setattr("sys.argv", ["cloudflare-ddns", "--zone", "example.com", "--record", "evil.example.net"])
    with pytest.raises(SystemExit):
        module.main()


def test_absent_keeps_the_token_and_teardown_removes_it() -> None:
    token = {"path": "{{ cloudflare_ddns_directory }}", "state": "absent"}
    removed = {
        state: [t.get("ansible.builtin.file") for t in load(f"tasks/{state}.yml")]
        for state in ("uninstall", "teardown")
    }
    assert token not in removed["uninstall"]
    assert token in removed["teardown"]
