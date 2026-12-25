# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A stand-in for BIND 9.18 on Debian, for tests/test_bind9_zone_changes.py: named, rndc, dig, named-checkzone,
named-checkconf, the package and the service. No network, no root.

Every name server is a folder with its own etc/bind, var/cache/bind and so on, and named.json, which is what its named
has in memory. $BIND_ROOT says on which server a program runs; $BIND_NET holds servers.json (address: folder) and
events (what the servers did, in order). It behaves as the real one was seen to on two servers (BIND 9.18.39):

- a reload takes a zone file only with a higher serial than the zone it has, and keeps the old zone otherwise;
- one wrong name makes it refuse the whole zone; named-checkzone says OK to it unless it is asked with -k fail;
- where it may write beside a zone file it keeps a journal there, and at its next start it refuses a zone whose file has a
  serial the journal does not know;
- a secondary fetches a zone when the primary tells it (or rndc refresh does) and only with a higher serial;
- rndc reload answers "successful" whatever becomes of the zones;
- it leaves the file of a zone with dynamic updates alone while it runs;
- it answers only the networks of the list "clients", also a secondary that wants a zone.

A file in the server's folder switches a fault on: signs, writes-journals, deaf (gets no message from the primary),
no-transfer, refuses-reload.
"""

import ipaddress
import json
import os
import re
import sys
from pathlib import Path

LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
OWNER = re.compile(rf"(\*\.)?({LABEL}\.)*{LABEL}\.")
CONFIGURATION = "etc/bind/named.conf"


class RefusedError(Exception):
    """named or one of its programs does not take a file: BIND's words, and its short reason."""

    def __init__(self, words, reason=""):
        super().__init__(words)
        self.reason = reason or words


def servers():
    return json.loads(Path(os.environ["BIND_NET"], "servers.json").read_text())


def absolute(name, origin):
    if name == "@":
        return f"{origin}."
    return name if name.endswith(".") else f"{name}.{origin}."


def read_zone(origin, path, names_fail=True):
    """The serial and the records of a zone file; what BIND says to a file it does not take."""
    text = Path(path).read_text()
    serial = re.search(r"^ *(\d+) *;Serial", text, re.M)
    if not serial:
        raise RefusedError(f"zone {origin}/IN: has no SOA record")
    records, warnings = [], []
    for number, line in enumerate(text.splitlines(), 1):
        entry = re.match(r"(\S+)\s+IN\s+(\S+)\s+(.+?)\s*$", line)
        if not entry:
            continue
        owner, kind, value = entry.groups()
        where = f"{path}:{number}"
        if kind == "SOA":
            value = value.replace(" (", "")
        elif kind not in ("A", "NS", "PTR"):
            raise RefusedError(f"{where}: unknown RR type '{kind}'", "unknown class/type")
        if any(word.startswith(".") for word in value.split()):
            raise RefusedError(f"dns_rdata_fromtext: {where}: near '{value.split()[0]}': empty label", "empty label")
        if kind == "A":
            try:
                ipaddress.IPv4Address(value)
            except ValueError:
                words = f"dns_rdata_fromtext: {where}: near '{value}': bad dotted quad"
                raise RefusedError(words, "bad dotted quad") from None
        name = value if kind == "PTR" else absolute(owner, origin)
        if kind in ("A", "PTR") and not OWNER.fullmatch(name):
            warnings.append(f"{where}: {name.rstrip('.')}: bad owner name (check-names)")
        if kind != "SOA":
            records.append(f"{absolute(owner, origin)}\t86400 IN {kind}\t{value}")
    if warnings and names_fail:
        raise RefusedError("\n".join(warnings), "bad owner name (check-names)")
    return int(serial[1]), sorted(records), warnings


def read_configuration(path):
    """The zones and the control port in named.conf and every file it includes."""
    texts, wanted = [], [Path(path)]
    while wanted:
        current = wanted.pop(0)
        if not current.is_file():
            raise RefusedError(f"open: {current}: file not found")
        text = re.sub(r"^\s*(//|#).*$", "", current.read_text(), flags=re.M)
        texts.append(text)
        wanted += [Path(name) for name in re.findall(r'^\s*include "([^"]+)";', text, re.M)]
        for block in re.findall(r"^\s*forwarders \{(.*?)\};", text, re.M | re.S):
            for address in filter(None, map(str.strip, block.split(";"))):
                try:
                    ipaddress.ip_address(address)
                except ValueError:
                    line = text[: text.index(f"{address};")].count("\n") + 1
                    raise RefusedError(f"{current}:{line}: expected IP address near '{address}'") from None
        for block in re.findall(r'^acl "clients" \{(.*?)\};', text, re.M | re.S):
            for client in filter(None, map(str.strip, block.split(";"))):
                try:
                    if client not in ("any", "localhost", "localnets"):
                        ipaddress.ip_network(client)
                except ValueError:
                    line = text[: text.index(f"{client};")].count("\n") + 1
                    raise RefusedError(
                        f"{current}:{line}: '{client}': address/prefix length mismatch '{client.split('/')[-1]}'"
                    ) from None
    whole = "\n".join(texts)
    zones = {}
    for part in [part for text in texts for part in re.split(r'^zone "', text, flags=re.M)[1:]]:
        name, block = part.split('" IN {')
        masters = re.search(r"masters \{(.*?)\}", block, re.S)
        zones[name] = {
            "type": re.search(r"type (\w+);", block)[1],
            "file": re.search(r'file "([^"]+)";', block)[1],
            "dynamic": 'key "' in block,
            "masters": re.findall(r"[0-9.]+", masters[1]) if masters else [],
        }
    clients = re.search(r'^acl "clients" \{(.*?)\};', whole, re.M | re.S)
    port = re.search(r"inet \S+ port (\d+)", whole)
    notify = re.search(r"also-notify \{(.*?)\};", whole, re.S)
    return {
        "zones": zones,
        "port": int(port[1]) if port else 953,
        "notify": re.findall(r"[0-9.]+", notify[1]) if notify else [],
        "clients": [one.strip() for one in clients[1].split(";") if one.strip()] if clients else None,
    }


def address_of(root):
    return next((address for address, folder in servers().items() if folder == str(root)), "")


def answers(state, asker):
    """Whether a named answers this address: it is in a network of the clients. The package's own files name none."""
    if state.get("clients") is None:
        return True
    networks = [ipaddress.ip_network(one) for one in state["clients"] if one[0].isdigit()]
    return "any" in state["clients"] or any(ipaddress.ip_address(asker) in network for network in networks)


class Named:
    """The named of one server."""

    def __init__(self, root):
        self.root = Path(root)
        self.file = self.root / "named.json"
        self.state = {"running": False, "enabled": False, "port": 953, "notify": [], "zones": {}}
        if self.file.exists():
            self.state = json.loads(self.file.read_text())

    def save(self):
        self.file.write_text(json.dumps(self.state, indent=1))

    def has(self, fault):
        return (self.root / fault).exists()

    def event(self, text):
        with Path(os.environ["BIND_NET"], "events").open("a") as events:
            events.write(f"{self.root.name} {text}\n")

    def read_files(self, starting):
        """At a start and at a reload: the configuration, then every zone."""
        conf = read_configuration(self.root / CONFIGURATION)
        old = {} if starting else self.state["zones"]
        for name, zone in conf["zones"].items():
            if old.get(name, {}).get("file") == zone["file"]:  # with another file it is a new zone
                conf["zones"][name] = {**old[name], **zone}
        self.state.update(conf, running=True)
        for name, zone in self.state["zones"].items():
            if zone["type"] == "master":
                self.load(name, zone)
            elif "serial" not in zone:
                self.fetch(name)
        self.save()
        for name, zone in self.state["zones"].items():
            for address in self.state["notify"] if zone["type"] == "master" else []:
                other = Named(servers()[address]) if address in servers() else None
                if other and other.state["running"] and not other.has("deaf"):
                    other.fetch(name)
                    other.save()

    def load(self, name, zone):
        loaded, journal = "serial" in zone, Path(zone["file"] + ".jnl")
        if loaded and zone["dynamic"]:
            return
        try:
            serial, records, _ = read_zone(name, zone["file"])
            steps = json.loads(journal.read_text()) if journal.exists() else None
            if loaded and records != zone["records"] and serial <= zone["serial"]:
                raise RefusedError(f"new serial ({serial}) out of range [{zone['serial'] + 1} - 4173606048]")
            if loaded and serial < zone["serial"]:
                raise RefusedError(f"serial {serial} went backwards")
            if not loaded and steps and serial not in steps["serials"]:
                raise RefusedError("journal rollforward failed: journal out of sync with zone")
        except (OSError, RefusedError) as reason:
            self.event(f"refuses {name}: {str(reason).replace(str(self.root), '')}")
            return
        if serial != zone.get("serial"):
            self.event(f"loads {name} {serial}")
        if not loaded and steps:
            records = sorted({*records, *steps.get("added", [])})
        elif self.has("writes-journals") and serial != zone.get("serial"):
            known = steps["serials"] if steps else [zone["serial"]] if loaded else []
            journal.write_text(json.dumps({"serials": [*known, serial]}))
        served = serial
        if self.has("signs"):
            served = zone["served"] if zone.get("serial") == serial else max(serial, zone.get("served", 0) + 1) + 2
        zone.update(serial=serial, records=records, served=served)

    def fetch(self, name):
        """A secondary asks its primary for the zone and takes it when the serial is higher."""
        zone = self.state["zones"].get(name)
        if not zone or zone["type"] != "slave" or self.has("no-transfer"):
            return
        for address in zone["masters"]:
            there = Named(servers()[address]).state
            theirs = there["zones"].get(name, {})
            if there["running"] and not answers(there, address_of(self.root)):
                self.event(f"is refused {name}")
            elif there["running"] and theirs.get("served", 0) > zone.get("served", 0):
                zone.update({key: theirs[key] for key in ("records", "served")}, serial=theirs["served"])
                self.event(f"fetches {name} {zone['served']}")
                return


def service(state=None, enabled=None):
    """The service module: started, restarted or enabled. True when it changed something."""
    named = Named(os.environ["BIND_ROOT"])
    changed = enabled is not None and named.state["enabled"] != enabled
    if changed:
        named.state["enabled"] = enabled
        named.save()
    if state is None or (state == "started" and named.state["running"]):
        return changed
    named.event(state)
    named.state["running"] = False
    named.read_files(starting=True)
    return True


def package(names):
    """The package module: what Debian's package brings, with named running on it afterwards."""
    root = Path(os.environ["BIND_ROOT"])
    listed = root / "packages.json"
    had = json.loads(listed.read_text()) if listed.exists() else []
    listed.write_text(json.dumps(sorted({*had, *names})))
    if "bind9" not in had:
        (root / "etc/bind").mkdir(parents=True)
        for name in ("named.conf", "named.conf.default-zones", "zones.rfc1918", "bind.keys"):
            (root / "etc/bind" / name).write_text("// the package's own\n")
        key = 'key "rndc-key" { algorithm hmac-sha256; secret "c3RhbmQtaW4="; };\n'
        (root / "etc/bind/rndc.key").write_text(key)
        service("started", enabled=True)
    return not set(names) <= set(had)


def module():
    """Called by Ansible as a module: the last argument is the file with the module's arguments."""
    args = json.loads(Path(sys.argv[-1]).read_text())
    kind = args["standin"]
    if kind == "package_facts":
        listed = Path(os.environ["BIND_ROOT"], "packages.json")
        names = json.loads(listed.read_text()) if listed.exists() else []
        facts = {"packages": {name: [{}] for name in names}, "os_family": "Debian"}
        return {"changed": False, "ansible_facts": facts}
    if args.get("_ansible_check_mode"):
        return {"changed": False}
    if kind == "package":
        return {"changed": package(args["name"])}
    try:
        return {"changed": service(args.get("state"), args.get("enabled"))}
    except RefusedError as reason:
        return {"failed": True, "msg": f"Unable to start service: {reason}"}


def rndc(arguments):
    port, command, *names = int(arguments[1]), *arguments[2:]
    named = Named(os.environ["BIND_ROOT"])
    if not named.state["running"] or named.state["port"] != port:
        sys.exit(f"rndc: connect failed: 127.0.0.1#{port}: connection refused")
    if command == "reload":
        named.event("reload")
        try:
            if named.has("refuses-reload"):
                raise RefusedError("permission denied")
            named.read_files(starting=False)
        except RefusedError as reason:
            sys.exit(f"rndc: 'reload' failed: {reason}")
        print("server reload successful")
        return
    zone = named.state["zones"].get(names[0])
    if zone is None:
        sys.exit(f"rndc: '{command}' failed: not found\nno matching zone '{names[0]}' in any view")
    if command == "refresh":
        named.fetch(names[0])
        named.save()
        print("zone refresh queued")
    elif "serial" not in zone:
        sys.exit("rndc: 'zonestatus' failed: zone not loaded")
    else:
        print(f"name: {names[0]}\ntype: {zone['type']}\nfiles: {zone['file']}\nserial: {zone['serial']}")
        if zone["type"] == "master":
            print(f"signed serial: {zone['served']}")


def dig(arguments):
    """dig OPTIONS (ZONE SOA @SERVER)..., with +short +identify."""
    questions = [word for word in arguments if not word.startswith("+")][2:]
    for name, _, server in zip(*[iter(questions)] * 3, strict=True):
        address = server.removeprefix("@")
        root = os.environ["BIND_ROOT"] if address == "127.0.0.1" else servers().get(address)
        state = Named(root).state if root else {"running": False}
        if not state["running"]:
            print(f";; communications error to {address}#53: connection refused\n;; no servers could be reached")
        elif not answers(state, address if address == "127.0.0.1" else address_of(os.environ["BIND_ROOT"])):
            pass  # REFUSED: with +short dig prints nothing for it
        elif "served" in state["zones"].get(name, {}):
            serial = state["zones"][name]["served"]
            print(f"ns1.example.com. root.example.com. {serial} 3600 1800 604800 86400 from server {address} in 0 ms.")


def named_checkzone(arguments):
    origin, path = arguments[-2:]
    try:
        serial, records, warnings = read_zone(origin, path, names_fail="fail" in arguments)
    except RefusedError as error:
        print(f"{error}\nzone {origin}/IN: loading from master file {path} failed: {error.reason}")
        print(f"zone {origin}/IN: not loaded due to errors.")
        sys.exit(1)
    journal = Path(f"{path}.jnl")
    if "-j" in arguments and journal.exists():
        records = sorted({*records, *json.loads(journal.read_text()).get("added", [])})
    if "-D" in arguments:
        soa = f"{origin}.\t86400 IN SOA\tns1.example.com. root.example.com. {serial} 3600 1800 604800 86400"
        print("\n".join([soa, *records]))
    else:
        print("\n".join([*warnings, f"zone {origin}/IN: loaded serial {serial}", "OK"]))


def named_checkconf(arguments):
    try:
        read_configuration(arguments[0])
    except RefusedError as reason:
        print(reason)
        sys.exit(1)


def tsig_keygen(arguments):
    print(f'key "{arguments[-1]}" {{ algorithm {arguments[1]}; secret "c3RhbmQtaW4="; }};')


PROGRAMS = {
    "rndc": rndc,
    "dig": dig,
    "named-checkzone": named_checkzone,
    "named-checkconf": named_checkconf,
    "tsig-keygen": tsig_keygen,
}

if __name__ == "__main__":
    if sys.argv[1] in PROGRAMS:
        PROGRAMS[sys.argv[1]](sys.argv[2:])
    else:
        print(json.dumps(module()))
