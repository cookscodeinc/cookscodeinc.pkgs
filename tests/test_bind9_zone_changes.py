# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""bind9: a change of a zone arrives on every name server, or the run ends red and says why.

The real role runs with real Ansible on two name servers, ns1 (the primary) and ns2, and on a machine that is none
(bind9_state absent), each in a folder of its own. Every file is really written and removed there. Stand-ins:
tests/data/bind9_standin.py for BIND, its package and its service; the folders for /etc/bind and the others; and the
files belong to whoever runs the tests.

One run of the role takes about half a minute, and there are thirty of them. So the tests run at the same time, each on
servers of its own (at_the_same_time).
"""

import copy
import getpass
import grp
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
STANDIN = ROOT / "tests/data/bind9_standin.py"
ADDRESSES = {"192.0.2.2": "ns1", "192.0.2.3": "ns2"}
ZONES = ("example.com", "2.0.192.in-addr.arpa")
ACTS = ("started", "restarted", "reload")
RECORDS = [
    {"hostname": "ns1", "ip": "192.0.2.2", "aliases": ["dns"]},
    {"hostname": "ns2", "ip": "192.0.2.3", "aliases": []},
    {"hostname": "box", "ip": "192.0.2.25", "aliases": ["*.apps", "@", "www.example.com."]},
    {"hostname": "guest", "ip": "198.51.100.66", "subdomain": "lab"},
]


def with_aliases(*aliases: str) -> list[dict[str, Any]]:
    """The records with more aliases for box: a change of the forward zone only."""
    return [{**r, "aliases": [*r["aliases"], *aliases]} if r["hostname"] == "box" else r for r in RECORDS]


class Net:
    """The name servers, and one run of the role after the other on them."""

    def __init__(self, tmp: Path) -> None:
        self.tmp, self.hosts = tmp, tmp / "hosts"
        self.hosts.mkdir()
        self.role = tmp / "coll/ansible_collections/cookscodeinc/pkgs/roles/bind9"
        shutil.copytree(ROOT / "roles/bind9", self.role, ignore=shutil.ignore_patterns("molecule"))
        filters = self.role.parents[1] / "plugins/filter"
        filters.mkdir(parents=True)
        shutil.copy(ROOT / "plugins/filter/bind9_filters.py", filters)
        for path in [p for p in self.role.rglob("*") if p.suffix == ".yml"]:
            text = re.sub(
                r"^( *)ansible\.builtin\.(package_facts|package|systemd|service):\n",
                r"\1ansible.legacy.bind9_standin:\n\1  standin: \2\n",
                path.read_text(encoding="utf-8"),
                flags=re.M,
            )
            text = re.sub(r'^ +(owner|group): "root"\n', "", text, flags=re.M)
            text = text.replace('group: "{{ bind9_user }}"', 'group: "{{ bind9_group }}"')
            text = text.replace('bind9_user: "bind"', f'bind9_user: "{getpass.getuser()}"')
            text = text.replace('bind9_group: "bind"', f'bind9_group: "{grp.getgrgid(os.getgid()).gr_name}"')
            text = re.sub(r'"(/(etc|var/cache|var/lib)/bind|/var/log/named|/run/named)', r'"{{ standin_root }}\1', text)
            path.write_text(text, encoding="utf-8")
        for name in ("bin", "library"):
            (tmp / name).mkdir()
        for name in ("rndc", "dig", "named-checkzone", "named-checkconf", "tsig-keygen"):
            (tmp / "bin" / name).write_text(f'#!/bin/sh\nexec "{sys.executable}" "{STANDIN}" {name} "$@"\n')
            (tmp / "bin" / name).chmod(0o755)
        (tmp / "library/bind9_standin.py").write_text(
            "#!/usr/bin/python3\n# WANT_JSON\nimport runpy, sys\nsys.argv.insert(1, 'module')\n"
            f"runpy.run_path({str(STANDIN)!r}, run_name='__main__')\n"
        )
        hosts = {
            name: {"standin_root": str(self.hosts / name), "ansible_connection": "local"}
            for name in ("ns2", "desk", "ns1")
        }
        hosts["ns1"]["bind9_is_primary"], hosts["ns2"]["bind9_is_primary"] = True, False
        hosts["desk"]["bind9_state"] = "absent"
        for name in hosts:
            (self.hosts / name).mkdir()
        inventory = yaml.safe_dump({"all": {"hosts": hosts}}, sort_keys=False)  # in this order: ns2 before ns1
        (self.hosts / "inventory.yml").write_text(inventory)
        (self.hosts / "servers.json").write_text(
            json.dumps({address: str(self.hosts / name) for address, name in ADDRESSES.items()})
        )

    def twin(self, name: str) -> "Net":
        """The same servers once more, in folders of their own."""
        twin = copy.copy(self)
        twin.hosts = self.tmp / name
        shutil.copytree(self.hosts, twin.hosts)
        for path in [p for p in twin.hosts.rglob("*") if p.is_file()]:
            path.write_text(path.read_text().replace(f"{self.hosts}/", f"{twin.hosts}/"))
        return twin

    def run(self, *options: str, day: str = "24", fails: bool = False, **settings: Any) -> str:
        """Run the role with these settings; returns what is on the screen."""
        (self.hosts / "events").write_text("")
        values = {
            "ansible_python_interpreter": sys.executable,
            "ansible_date_time": {"year": "2026", "month": "12", "day": day},
            "bind9_primary_servers": ["192.0.2.2"],
            "bind9_secondary_servers": ["192.0.2.3"],
            "bind9_ip_address_space": "192.0.2",
            "bind9_reverse_ip_address_space": "2.0.192",
            "bind9_zone_records": RECORDS,
            "bind9_zone_timeout": 2,
            **settings,
        }
        play = {
            "hosts": "all",
            "gather_facts": False,
            "environment": {"BIND_ROOT": "{{ standin_root }}", "BIND_NET": str(self.hosts)},
            "vars": values,
            "tasks": [{"ansible.builtin.include_role": {"name": "cookscodeinc.pkgs.bind9"}}],
        }
        (self.hosts / "play.yml").write_text(yaml.safe_dump([play]))
        env = {
            **os.environ,
            "PATH": f"{self.tmp}/bin:{os.environ['PATH']}",
            "ANSIBLE_COLLECTIONS_PATH": str(self.tmp / "coll"),
            "ANSIBLE_LIBRARY": str(self.tmp / "library"),
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_NOCOWS": "1",
            "ANSIBLE_PIPELINING": "1",
        }
        command = [str(Path(sys.executable).parent / "ansible-playbook"), "-i", str(self.hosts / "inventory.yml")]
        done = subprocess.run(
            [*command, *options, str(self.hosts / "play.yml")],
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.screen = done.stdout
        assert (done.returncode != 0) is fails, self.screen
        self.recap = {
            host: {key: int(value) for key, value in re.findall(r"(\w+)=(\d+)", counts)}
            for host, counts in re.findall(r"^(\w+) +: (ok=.*)$", self.screen, re.M)
        }
        return " ".join(self.screen.split())

    def path(self, server: str, name: str) -> Path:
        return self.hosts / server / name

    def named(self, server: str) -> dict[str, Any]:
        """What the named of this server has in memory."""
        return json.loads(self.path(server, "named.json").read_text())

    def remember(self, server: str, zone: str = "example.com", **values: Any) -> None:
        """Give the named of this server another memory of a zone; None takes the value away."""
        state = self.named(server)
        state.update({key: values.pop(key) for key in ("running", "enabled") if key in values})
        kept = {**state["zones"][zone], **values}
        state["zones"][zone] = {key: value for key, value in kept.items() if value is not None}
        self.path(server, "named.json").write_text(json.dumps(state))

    def journal(self, serials: list[int], zone: str = "example.com") -> Path:
        """Put a journal with the steps between these serials beside a zone file of the primary."""
        name = Path(self.named("ns1")["zones"][zone]["file"] + ".jnl")
        name.write_text(json.dumps({"serials": serials}))
        return name

    def serials(self, server: str) -> list[int | None]:
        """The serial it serves for each of ZONES."""
        return [self.named(server)["zones"].get(zone, {}).get("served") for zone in ZONES]

    def knows(self, server: str, name: str) -> bool:
        records = self.named(server)["zones"]["example.com"].get("records", [])
        return any(line.startswith(f"{name}.example.com.\t") for line in records)

    def events(self) -> list[str]:
        return (self.hosts / "events").read_text().splitlines()

    def files(self) -> dict[str, str]:
        """Every file of the servers but what named and the log hold."""
        return {
            str(path.relative_to(self.hosts)): path.read_text()
            for path in sorted(self.hosts.glob("*/etc/bind/**/*")) + sorted(self.hosts.glob("*/var/cache/bind/**/*"))
            if path.is_file()
        }


@pytest.fixture(scope="module")
def results(tmp_path_factory: pytest.TempPathFactory, request: pytest.FixtureRequest) -> Iterator[dict[str, Future]]:
    """Two name servers after the first run of the role, on 24 December; then each test that was asked for, on its twins."""
    net = Net(tmp_path_factory.mktemp("bind9"))
    net.run()
    net.first_events, net.first_recap = net.events(), net.recap
    # The folders and the empty log files are there now; the runs of the tests are shorter without them.
    (net.role / "tasks/configure/seed.yml").write_text("---\n[]\n")
    tests = [item for item in request.session.items if item.path == request.path and hasattr(item.function, "body")]
    with ThreadPoolExecutor(min(4, len(os.sched_getaffinity(0)))) as pool:
        yield {
            item.name: pool.submit(
                item.function.body,
                net.twin(f"twin{number}"),
                **(item.callspec.params if hasattr(item, "callspec") else {}),
            )
            for number, item in enumerate(tests)
        }


def at_the_same_time(body: Callable[..., None]) -> Callable[..., None]:
    """Make a test of this function: it runs beside the others, and the test says what became of it."""

    def test(results: dict[str, Future], request: pytest.FixtureRequest, **_: Any) -> None:
        results[request.node.name].result()

    own = [p for name, p in inspect.signature(body).parameters.items() if name != "net"]
    shown = [p for p in inspect.signature(test).parameters.values() if p.kind is not p.VAR_KEYWORD]
    test.__signature__ = inspect.Signature([*shown, *own])  # pytest reads the parameters of the test here
    test.__name__, test.__doc__, test.body = body.__name__, body.__doc__, body
    return test


@at_the_same_time
def test_the_first_run_loads_the_primary_first_and_both_have_the_zones(net: Net) -> None:
    """ns2 stands before ns1 in the inventory; a machine that is no name server has no turn."""
    acts = [event for event in net.first_events if event.endswith(ACTS)]
    assert sorted(acts[:2]) == ["ns1 started", "ns2 started"]  # by the package
    assert acts[2:] == ["ns1 reload", "ns2 reload"]
    assert net.serials("ns1") == net.serials("ns2") == [2026122401, 2026122401]
    for name in ("dns", "box", "*.apps", "www", "guest.lab"):
        assert net.knows("ns2", name)
    assert "bind9-dnsutils" in json.loads(net.path("ns1", "packages.json").read_text())
    assert net.first_recap["desk"]["changed"] == 0


@at_the_same_time
def test_a_run_without_a_change_changes_nothing_on_another_day_either(net: Net) -> None:
    before = net.files()
    net.run(day="25")
    assert net.files() == before
    assert [net.recap[server]["changed"] for server in ("ns1", "ns2", "desk")] == [0, 0, 0]
    assert net.events() == []


@at_the_same_time
def test_a_second_change_on_one_day_arrives(net: Net) -> None:
    """Only the changed zone gets a new serial."""
    net.run(bind9_zone_records=with_aliases("wiki"))
    assert net.serials("ns1") == net.serials("ns2") == [2026122402, 2026122401]
    assert net.knows("ns1", "wiki")
    assert net.knows("ns2", "wiki")


@at_the_same_time
def test_a_zone_file_of_an_earlier_version_gets_a_new_serial_once(net: Net) -> None:
    """That version could write new records under the serial named has: every serial agrees, and no server has them."""
    for server in ("ns1", "ns2"):
        net.remember(server, records=[])
    for file in net.path("ns1", "etc/bind/zones").iterdir():
        text = file.read_text()
        assert text.count(";Serial, higher with every change\n") == 1
        file.write_text(text.replace(";Serial, higher with every change\n", ";Serial\n"))
    net.run()
    assert net.serials("ns1") == net.serials("ns2") == [2026122402, 2026122402]
    assert net.knows("ns1", "box")
    assert net.knows("ns2", "box")


@at_the_same_time
def test_the_new_serial_is_higher_than_every_one_in_use(net: Net) -> None:
    """A primary that signs its zones serves a higher serial than its file has; a secondary may have one from before."""
    net.remember("ns1", served=2026123104)
    net.remember("ns2", served=2026123104)
    net.remember("ns2", zone=ZONES[1], served=2026123105, records=[])
    net.run(bind9_zone_records=with_aliases("wiki"))
    # The reverse zone has no change: the secondary is ahead of its primary and would never fetch it again.
    assert net.serials("ns1") == net.serials("ns2") == [2026123105, 2026123106]
    assert net.knows("ns2", "wiki")
    assert net.named("ns2")["zones"][ZONES[1]]["records"]


@at_the_same_time
def test_wrong_names_are_refused_before_anything_is_written(net: Net) -> None:
    before = net.files()
    records = [
        *with_aliases("code_review", "code review", "-dash", "", "www.example.org.", "good-one"),
        {"hostname": "under_score", "ip": "192.0.2.40"},
        {"hostname": "one-text", "ip": "192.0.2.41", "aliases": "wiki"},
        {"hostname": "fine", "ip": "192.0.2.42", "subdomain": "not fine", "aliases": None},
    ]
    said = net.run(bind9_zone_records=records, fails=True)
    assert (
        "this cannot be a name in example.com: 'code_review' (alias of 'box'), 'code review' (alias of 'box'), "
        "'-dash' (alias of 'box'), '' (alias of 'box'), 'www.example.org.' (alias of 'box'), "
        "'under_score' (192.0.2.40), the aliases of 'one-text' (one text, not a list), 'fine.not fine' (192.0.2.42)."
    ) in said
    assert net.files() == before
    assert net.events() == []
    assert net.recap["desk"]["failed"] == 0


@at_the_same_time
def test_a_zone_that_names_no_name_server_is_refused(net: Net) -> None:
    """Only the primary is refused, before its turn; ns2 has new settings too, and does not go on alone."""
    before = net.files()
    said = net.run(bind9_zone_records=RECORDS[1:], bind9_forwarders=["192.0.2.53"], fails=True)
    assert "no record with the address of the primary name server" in said
    assert "ns1 did not come through its turn, so nothing was changed on ns2" in said
    assert net.files() == before
    assert net.events() == []


@pytest.mark.parametrize(
    ("settings", "words"),
    [
        (
            {"bind9_zone_records": [*with_aliases("wiki"), {"hostname": "far", "ip": "192.0.2.300"}]},
            r"db\.example\.zone:\d+: near '192.0.2.300': bad dotted quad zone example\.com/IN: loading from master file"
            r" db\.example\.zone failed: bad dotted quad zone example\.com/IN: not loaded due to errors\.",
        ),
        (
            {"bind9_zone_records": with_aliases("wiki"), "bind9_forwarders": ["nonsense"]},
            r"named\.conf\.options:\d+: expected IP address near 'nonsense'",
        ),
        (
            {"bind9_zone_records": with_aliases("wiki"), "bind9_acl_clients": ["127.0.0.0/8", "192.0.2.5/24"]},
            r"named\.conf\.options:\d+: '192.0.2.5/24': address/prefix length mismatch '24'",
        ),
        (
            {"bind9_zone_records": with_aliases("code_review"), "__bind9_refused_names": []},
            r"db\.example\.zone:\d+: code_review\.example\.com: bad owner name \(check-names\)",
        ),
    ],
    ids=["zone", "configuration", "client", "name"],
)
@at_the_same_time
def test_what_bind_refuses_replaces_nothing_on_any_server(net: Net, settings: dict[str, Any], words: str) -> None:
    """Other files of the same server are good and new. The third run leaves out the role's own look at the names."""
    before = net.files()
    said = net.run("-e", json.dumps(settings), fails=True)
    assert "BIND refuses the new files, so none of them was put in place" in said
    assert re.search(words, said), said
    assert net.files() == before
    assert net.events() == []


def clients(net: Net, server: str) -> list[str]:
    """The networks that a name server answers, from its own configuration."""
    text = net.path(server, "etc/bind/named.conf.options").read_text()
    (block,) = re.findall(r'^acl "clients" \{(.*?)^\};', text, re.M | re.S)
    assert 'allow-query { "clients"; };' in " ".join(text.split())
    return [client.strip() for client in block.split(";") if client.strip()]


@at_the_same_time
def test_the_clients_are_a_setting_of_both_servers(net: Net) -> None:
    """The default is this host and its network. Another list reaches both, one after the other, without a restart, and
    the zones keep their serial."""
    for server in ("ns1", "ns2"):
        assert clients(net, server) == ["127.0.0.0/8", "192.0.2.0/24"]
    before, wanted = net.serials("ns1"), ["127.0.0.0/8", "192.0.2.0/24", "172.16.0.0/12", "localnets"]
    net.run(bind9_acl_clients=wanted)
    for server in ("ns1", "ns2"):
        assert clients(net, server) == wanted
        assert net.serials(server) == before
    assert [event for event in net.events() if event.endswith(ACTS)] == ["ns1 reload", "ns2 reload"]
    net.run(bind9_acl_clients=wanted)
    assert all(counts["changed"] == 0 for counts in net.recap.values())


HOUSE = "192.0.2.0/24"


@pytest.mark.parametrize(
    ("wanted", "one_server", "words"),
    [
        ([], False, "leaves out 127.0.0.1, 192.0.2.2, 192.0.2.3. "),
        ([HOUSE, "172.16.0.0/12"], False, "leaves out 127.0.0.1. "),
        (["127.0.0.0/8", "172.16.0.0/12"], False, "leaves out 192.0.2.2, 192.0.2.3. "),
        (["127.0.0.0/8", "172.16.0.0/12"], True, "leaves out 192.0.2.2. "),
        (["127.0.0.0/8", "192.0.2.2/32"], False, "leaves out 192.0.2.3. "),
        (["127.0.0.0/8", "localnets"], False, "leaves out 192.0.2.2, 192.0.2.3. "),
        (["127.0.0.0/8", HOUSE, "any"], False, "has any, so everybody who reaches this server could use it"),
    ],
    ids=["empty", "no-host", "no-house", "no-house-one-server", "no-secondary", "localnets", "any"],
)
@at_the_same_time
def test_clients_that_would_close_or_open_the_house_are_refused_before_anything_is_written(
    net: Net, wanted: list[str], one_server: bool, words: str
) -> None:
    """named would take each of these lists, and everybody would find out from the reload on."""
    before = net.files()
    alone = {"bind9_secondary_servers": []} if one_server else {}
    limit = ("--limit", "ns1") if one_server else ()
    said = net.run(*limit, bind9_acl_clients=wanted, bind9_zone_records=with_aliases("wiki"), fails=True, **alone)
    assert f"bind9_acl_clients {words}" in said and "Nothing was changed." in said
    assert net.files() == before
    assert net.events() == []


@at_the_same_time
def test_a_name_server_given_by_name_is_refused_before_anything_is_written(net: Net) -> None:
    before = net.files()
    said = net.run(bind9_secondary_servers=["ns2.example.com"], bind9_zone_records=with_aliases("wiki"), fails=True)
    assert "no names and no ports. This is none: ns2.example.com. Nothing was changed." in said
    assert net.files() == before


@at_the_same_time
def test_a_name_server_that_is_refused_ends_the_run(net: Net) -> None:
    """What the look saves the house from: without it the primary refuses the secondary, and only the last check says so."""
    look = json.dumps({"__bind9_clients": {"no_address": [], "missing": [], "everybody": []}})
    wanted = ["127.0.0.0/8", "192.0.2.2/32"]
    said = net.run("-e", look, bind9_acl_clients=wanted, bind9_zone_records=with_aliases("wiki"), fails=True)
    assert "Not every name server has the zones" in said
    assert clients(net, "ns1") == wanted
    assert "ns2 is refused example.com" in net.events()


@at_the_same_time
def test_a_new_zone_and_a_changed_one_beside_a_journal_need_no_restart(net: Net) -> None:
    """named may write beside its zone files here: a restart with the changed file would lose the zone."""
    for server in ("ns1", "ns2"):
        net.path(server, "writes-journals").touch()
        net.path(server, "signs").touch()
    journal = net.journal([2026122401])
    net.run(bind9_zone_records=with_aliases("wiki"), bind9_extra_reverse_networks=["198.51.100"])
    assert [event for event in net.events() if event.endswith(ACTS)] == ["ns1 reload", "ns2 reload"]
    assert net.knows("ns2", "wiki")
    assert net.serials("ns1") == net.serials("ns2")
    assert net.named("ns2")["zones"]["100.51.198.in-addr.arpa"]["records"]
    assert json.loads(journal.read_text())["serials"] == [2026122401, 2026122402]


@at_the_same_time
def test_a_server_that_does_not_come_through_stops_the_ones_after_it(net: Net) -> None:
    """named refuses the reload: it is not restarted, and ns2 keeps its files. The next run takes up what is left, though
    no file changes any more and no zone shows the difference."""
    before = {name: text for name, text in net.files().items() if name.startswith("ns2/")}
    net.path("ns1", "refuses-reload").touch()
    said = net.run(fails=True, bind9_forwarders=["192.0.2.53"])
    assert "rndc: 'reload' failed: permission denied" in said
    assert "ns1 did not come through its turn, so nothing was changed on ns2" in said
    assert net.events() == ["ns1 reload"]
    assert {name: text for name, text in net.files().items() if name.startswith("ns2/")} == before
    net.path("ns1", "refuses-reload").unlink()
    net.remember("ns1", enabled=False)  # to enable a named that runs is a change, but no start
    net.run(bind9_forwarders=["192.0.2.53"])
    assert net.named("ns1")["enabled"]
    assert net.events() == ["ns1 reload", "ns2 reload"]
    assert not net.path("ns1", "etc/bind/.cookscodeinc-reload-pending").exists()


@at_the_same_time
def test_a_zone_that_named_does_not_load_ends_the_run(net: Net) -> None:
    """BIND's checks took the file, rndc says the reload was successful, and named has the old zone all the same."""
    net.remember("ns1", serial=2026122409)
    said = net.run(bind9_zone_records=with_aliases("wiki"), fails=True)
    assert "named on ns1 has not loaded example.com with serial 2026122402 (it has 2026122409)" in said
    assert "ns1 did not come through its turn" in said


@at_the_same_time
def test_a_secondary_that_missed_the_message_gets_the_zone(net: Net) -> None:
    net.path("ns2", "deaf").touch()
    net.run(bind9_zone_records=with_aliases("wiki"))
    assert net.serials("ns2") == [2026122402, 2026122401]
    assert net.knows("ns2", "wiki")


@at_the_same_time
def test_a_secondary_that_stays_behind_ends_a_run_that_changed_nothing_too(net: Net) -> None:
    """As after a run that ended red: every file is as it should be, and the zone is not on the second server."""
    net.remember("ns2", serial=2026122301, served=2026122301, records=[])
    net.path("ns2", "no-transfer").touch()
    said = net.run(fails=True)
    assert net.recap["ns1"]["changed"] == 0
    assert "example.com: 192.0.2.2 serves serial 2026122401, ns2 serves serial 2026122301." in said
    assert "example.com: 192.0.2.3 serves serial 2026122301, ns1 serves serial 2026122401 (the zone file has" in said
    assert "although that server is back, run it again after ten minutes: named waits about that long" in said
    net.path("ns2", "no-transfer").unlink()
    net.run()
    assert net.knows("ns2", "box")


@at_the_same_time
def test_a_name_server_outside_the_run_is_asked_too(net: Net) -> None:
    net.remember("ns2", running=False)
    said = net.run("--limit=ns1", bind9_zone_records=with_aliases("wiki"), fails=True)
    assert "example.com: 192.0.2.3 does not serve it, ns1 serves serial 2026122402" in said
    net.remember("ns2", running=True)
    net.run("--limit=ns1", bind9_zone_records=with_aliases("wiki", "photos"))
    assert net.knows("ns2", "photos")


@at_the_same_time
def test_a_new_control_port_is_the_one_case_for_a_restart(net: Net) -> None:
    """named still listens on the old port, so rndc does not reach it; the journal of the old file must not stay."""
    net.path("ns1", "writes-journals").touch()
    net.journal([2026122401])
    net.run(bind9_zone_records=with_aliases("wiki"), bind9_rndc_port=1953)
    assert [event for event in net.events() if event.endswith(ACTS)] == ["ns1 restarted", "ns2 restarted"]
    assert net.knows("ns1", "wiki")
    assert net.knows("ns2", "wiki")


@pytest.mark.parametrize("running", [True, False], ids=["zone-refused", "stopped"])
@at_the_same_time
def test_a_journal_of_an_older_file_does_not_keep_a_zone_away(net: Net, running: bool) -> None:
    """The state a restart with a changed file left behind: the zone is gone, and no file changes any more."""
    net.remember("ns1", running=running, serial=None, served=None, records=None)
    old = net.journal([2026120101, 2026120501])
    other = net.journal([2026122401], ZONES[1])
    net.run()
    assert net.serials("ns1") == net.serials("ns2") == [2026122401, 2026122401]
    assert not old.exists()
    assert other.exists() is running  # named had that zone loaded: its journal is named's own business
    acts = [event for event in net.events() if event.endswith(ACTS)]
    assert acts == ["ns1 reload" if running else "ns1 started"]


@at_the_same_time
def test_a_zone_with_dynamic_updates_is_written_once(net: Net) -> None:
    dynamic = {"bind9_enable_dydns": True, "bind9_dydns_update_servers": ["dhcp.example.com"]}
    net.path("ns1", "var/cache/bind/dynamic").mkdir()
    net.run(**dynamic)
    zone = net.path("ns1", "var/cache/bind/dynamic/db.example.zone")
    assert net.knows("ns2", "box")
    lease = "laptop.example.com.\t86400 IN A\t192.0.2.99"
    Path(f"{zone}.jnl").write_text(json.dumps({"serials": [2026122402], "added": [lease]}))
    before = net.files()
    net.run(day="25", **dynamic)
    assert net.files() == before
    assert net.recap["ns1"]["changed"] == 0
    said = net.run(bind9_zone_records=with_aliases("wiki"), fails=True, **dynamic)
    assert "example.com takes dynamic updates, so its file belongs to named" in said
    assert "are not in it: wiki.example.com. 86400 IN A 192.0.2.25." in said
    assert net.files() == before


@at_the_same_time
def test_check_mode_asks_bind_and_changes_nothing(net: Net) -> None:
    before = net.files()
    net.run("--check", bind9_zone_records=with_aliases("wiki"))
    assert net.recap["ns1"]["changed"] > 0
    assert "BIND refuses the new files" in net.run("--check", bind9_forwarders=["nonsense"], fails=True)
    assert net.files() == before
    assert net.events() == []
