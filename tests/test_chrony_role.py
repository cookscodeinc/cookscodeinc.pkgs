# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""chrony: the configuration file is written with and without Network Time Security (NTS)."""

from pathlib import Path

import jinja2
import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles" / "chrony"
FAMILIES = sorted(path.stem for path in (ROLE / "vars").glob("*.yml") if path.stem != "main")


def load(relative: str) -> dict:
    return yaml.safe_load((ROLE / relative).read_text("utf-8"))


def configuration(family: str, nts: bool) -> list[str]:
    """The role's template with its own defaults and variables; a name that does not exist is an error, as in Ansible."""
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(ROLE / "templates"), undefined=jinja2.StrictUndefined)
    values = load("defaults/main.yml") | load(f"vars/{family}.yml") | {"chrony_enable_nts": nts}
    directory = {
        name: env.from_string(value).render(values) for name, value in load("vars/main.yml")["chrony_directory"].items()
    }
    return env.get_template("chrony.conf.j2").render(values, chrony_directory=directory).splitlines()


@pytest.mark.parametrize("family", FAMILIES)
def test_with_nts_every_server_asks_for_it_and_the_cookies_are_kept(family: str) -> None:
    lines = configuration(family, nts=True)
    servers = [line for line in lines if line.startswith("server ")]
    assert len(servers) == len(load("defaults/main.yml")["chrony_upstream_servers"])
    assert all(line.endswith(" iburst nts") for line in servers)
    assert f"ntsdumpdir {load(f'vars/{family}.yml')['chrony_os_directory']['state']}" in lines


@pytest.mark.parametrize("family", FAMILIES)
def test_without_nts_nothing_of_it_is_written(family: str) -> None:
    lines = [line for line in configuration(family, nts=False) if not line.startswith("#")]
    assert any(line.startswith("server ") for line in lines)
    assert not [line for line in lines if "nts" in line.replace("nts.ntp.se", "").replace("nts.time.nl", "")]
